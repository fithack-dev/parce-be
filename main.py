import os
import pandas as pd
from typing import List, Dict, Tuple, Optional
import websockets
import asyncio
import json
import aiohttp
from datetime import datetime
from openai import OpenAI
import uuid
import time
from functools import lru_cache
import logging
import math

session = None
user_cache = {}
personality_cache = {}
ppa360_cache = {}
CACHE_DURATION = 300  

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

async def initialize_http_session():
    global session
    if session is None:
        connector = aiohttp.TCPConnector(
            limit=200,  
            limit_per_host=50, 
            keepalive_timeout=60,  
            enable_cleanup_closed=True,
            ttl_dns_cache=300,
            use_dns_cache=True
        )
        timeout = aiohttp.ClientTimeout(total=5, connect=2) 
        session = aiohttp.ClientSession(connector=connector, timeout=timeout)

async def cleanup_http_session():
    global session
    if session:
        await session.close()
        session = None

def cache_with_ttl(cache_dict, ttl=300):
    def decorator(func):
        async def wrapper(*args, **kwargs):
            # Create cache key from function name and args
            cache_key = f"{func.__name__}_{hash(str(args))}"
            current_time = time.time()
            
            if (cache_key in cache_dict and 
                current_time - cache_dict[cache_key]['timestamp'] < ttl):
                logger.debug(f"Cache hit for {cache_key}")
                return cache_dict[cache_key]['data']
            
            result = await func(*args, **kwargs)
            cache_dict[cache_key] = {
                'data': result,
                'timestamp': current_time
            }
            logger.debug(f"Cache miss for {cache_key}, stored result")
            return result
        return wrapper
    return decorator        

@cache_with_ttl(user_cache, 300)
async def get_user_details(db_x_api_key, user_id: str) -> dict:
    def calculate_age(dob_str):
        try:
            dob = datetime.fromisoformat(dob_str.rstrip("Z"))
            today = datetime.today()
            return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
        except Exception:
            return None

    if not session:
        await initialize_http_session()

    url = "https://api.fithack.ae/v1/customers/{user_id}/profile"
    headers = {
        "accept": "*/*",
        "x-api-key": db_x_api_key
    }

    try:
        async with session.get(url, headers=headers) as response:
            if response.status == 200:
                user_profile = await response.json()
                userId = user_profile.get('user', {}).get('id') if isinstance(user_profile.get('user'), dict) else None
                if userId == user_id:
                    result = {
                        "name": user_profile.get("name"),
                        "gender": user_profile.get("gender"),
                        "weight": user_profile.get("weight"),
                        "height": user_profile.get("height"),
                        "city": user_profile.get("city"),
                        "languages": user_profile.get("languages"),
                        "conditions": user_profile.get("conditions"),
                        "hypertension": user_profile.get("hypertension"),
                        "allergies": user_profile.get("allergies"),
                        "injuries": user_profile.get("injuries"),
                    }
                    dob = user_profile.get("dateOfBirth")
                    result["age"] = calculate_age(dob) if dob else None
                    return result
                print(f"No user found with userId: {user_id}")
                return {}
            else:
                print(f"Request failed with status code {response.status}")
                return {}
    except Exception as e:
        print(f"Error fetching user details: {e}")
        return {}

@cache_with_ttl(user_cache, 600)
async def get_session_history(db_x_api_key, session_id: str) -> Tuple[Optional[str], str]:
    if not session:
        await initialize_http_session()

    url = f"https://api.fithack.ae/v1/chat/history/{session_id}"
    headers = {
        "accept": "*/*",
        "x-api-key": db_x_api_key
    }

    try:
        async with session.get(url, headers=headers) as response:
            if response.status == 200:
                chat_data = await response.json()
                userId = chat_data.get("userId")
                messages = chat_data.get("messages", [])
                messages = messages[-30:]  # Keep only last 30 messages
                formatted_history = ""
                for msg in messages:
                    role = msg.get("role")
                    content = msg.get("content", "")
                    if role and content:
                        prefix = "User:" if role == "user" else "Assistant:"
                        formatted_history += f"{prefix} {content}\n"
                return userId, formatted_history
            else:
                print(f"Session history fetch failed: {response.status}")
                return None, ""
    except Exception as e:
        print(f"Error fetching session history: {e}")
        return None, ""

@cache_with_ttl(ppa360_cache, 600)
async def get_user_chat_history(db_x_api_key, clientUserId: str) -> Tuple[Optional[str], str]:
    if not session:
        await initialize_http_session()

    url = f"https://api.fithack.ae/v1/chat/users/{clientUserId}/sessions"
    headers = {
        "accept": "*/*",
        "x-api-key": db_x_api_key
    }

    try:
        async with session.get(url, headers=headers) as response:
            if response.status == 200:
                messages = []
                total_lines = 0
                chatSessions_data = await response.json()
                sessionIds = chatSessions_data.get("sessionIds", [])

                for each_session_id in sessionIds:
                    userId, message = await get_session_history(db_x_api_key, each_session_id)
                    if userId == clientUserId and message:
                        lines = message.strip().split("\n")
                        for line in lines:
                            if total_lines >= 30:
                                break
                            messages.append(line)
                            total_lines += 1
                    if total_lines >= 30:
                        break
                return "\n".join(messages)
            else:
                print(f"Session history fetch failed: {response.status}")
                return ""
    except Exception as e:
        print(f"Error fetching session history: {e}")
        return ""

@cache_with_ttl(ppa360_cache, 600) 
async def get_ppa360_remark(db_x_api_key, userId: str) -> List[Dict]:
    if not session:
        await initialize_http_session()
        
    def generate_summary(responses):
        try:
            get_val = lambda k: responses.get(k, {}).get("value")

            name = get_val("a490d4a2-f64b-417b-a948-5c76d01df174")
            dob = get_val("827ffe1c-0dbe-4f1c-a8f3-1bbeeb9f3aa1")
            gender = get_val("1f72f615-023d-49de-9a95-0dc588ed829b")
            nationality = get_val("a0a25f0c-04c0-4dc3-842b-e2d25c870773")
            education = get_val("c8ab397f-962b-406f-a1d0-87b40dddf523")
            edu_details = get_val("36f70769-7d24-4b4a-b265-cbfeeb14646b")
            occupation = get_val("ff87cda2-e370-49b3-ad22-b4da3ea0c04c")
            occ_desc = get_val("d797a3e4-4474-4c3d-a5f3-090f3d397916")
            location = get_val("048854e0-3fd7-4896-b053-49031fb5e89c")
            relationship = get_val("036f557f-8f85-45ca-bda3-502c7ca94d82")
            children = get_val("a57bfe31-79db-4535-a9bf-8a1d57834937")
            num_children = get_val("c575c702-647b-4968-b9d9-9195e1bdf378")
            pets = get_val("c3e82184-8958-4e43-ae62-d38c36525aa0")
            living = get_val("bd8c7893-21e9-4464-8788-a72bae810c16")
            height = get_val("a6543263-ed2a-44ca-8d1b-40a41b02d9bc")
            weight = get_val("d17e2786-62a8-498d-bd36-e07091f68f25")
            activity = get_val("988da9df-c054-4189-b5fb-75e4a68f8ac7")
            sleep = get_val("a37fb41d-fd23-4958-a0af-576a1c97eb37")
            wake = get_val("c046dc7b-c59e-453c-9215-4dd6738eb3f6")
            stress = get_val("2dff48f5-2023-41e4-accc-9c9f764515c5")
            growth = get_val("fbd8e668-8106-43b8-9ed9-85c8c222ffa9")
            spiritual = get_val("dc3857c3-80ad-400f-9e1c-f08a430d0a87")
            mental_health = get_val("f059d601-9068-45ac-a2dd-9b66afa44ccf")
            mental_health_detail = get_val("7bf3db6f-17cf-45df-b7dc-6531cb740bd6")
            physical_condition = get_val("1dda6db9-f4a7-4db8-89a0-82ba653691ea")
            physical_condition_detail = get_val("cacec398-710c-40b5-9c4e-081b7965eba5")
            smoke = get_val("979b9443-a9ab-4908-9434-65709e31fb06")
            alcohol = get_val("d2a3e82a-2192-4aa9-b4a3-ba184e75ee98")
            remark = get_val("3b5b96c0-8ef5-42b7-9bac-a979fb54ac09")

            return (
                f"{name}, born on {dob}, is a {gender} from {nationality} currently living in {location}. "
                f"They have completed {education} in {edu_details} and are currently {occupation.lower()}. "
                f"{'They mention: ' + occ_desc if occ_desc else ''} "
                f"Relationship status is {relationship}, with children as {children}, num: {num_children if num_children else 'no'} child(ren), "
                f"and {'' if pets == 'No' else 'they have pets and'} live with {living[0] if isinstance(living, list) else living}. "
                f"Height is {height} cm and weight is {weight} kg, with an activity level classified as '{activity}'. "
                f"Sleep schedule spans from {sleep} to {wake}. They report stress management as: '{stress}', "
                f"growth over the past 6 months as '{growth}', and spiritual engagement as '{spiritual}'. "
                f"Mental health support: {mental_health} ({mental_health_detail}). Physical condition: {physical_condition} ({physical_condition_detail}). "
                f"Smoking: {smoke}. Alcohol: {alcohol}. "
                f"Service Provider remark: {remark}."
            )
        except Exception as e:
            return f"PPA 360 Summary could not be generated: {e}"

    url = f"https://api.fithack.ae/v1/forms/1c500ec6-3e74-44e1-9ab3-0de8020a6805/responses"
    headers = {
        "accept": "*/*",
        "x-api-key": db_x_api_key
    }

    try:
        async with session.get(url, headers=headers) as response:
            if response.status == 200:
                ppa360_data = await response.json()
                ppa360_df = pd.DataFrame(ppa360_data)
                ppa360_df = ppa360_df[ppa360_df['deletedAt'].isnull()]
                ppa360_df['cust_id'] = ppa360_df['customer'].apply(lambda x: x.get('user', {}).get('id') if isinstance(x, dict) else None)
                user_ppa360_df = ppa360_df[ppa360_df['cust_id'] == userId].copy()
                user_ppa360_df['user_ppa360_summary'] = user_ppa360_df['responses'].apply(generate_summary)
                user_ppa360_df['updatedAt'] = pd.to_datetime(user_ppa360_df['updatedAt'])
                user_ppa360_df[['cust_id', 'updatedAt', 'user_ppa360_summary']]
                latest_row = user_ppa360_df.sort_values('updatedAt', ascending=False).iloc[0]
                return latest_row['user_ppa360_summary']
            else:
                print(f"PPA 360 remarks fetch failed: {response.status}")
                return None, ""
    except Exception as e:
        print(f"Error fetching PPA 360 remarks: {e}")
        return None, ""

@cache_with_ttl(ppa360_cache, 300)
async def get_user_personality_traits(db_x_api_key, userId: str) -> List[Dict]:
    if not session:
        await initialize_http_session()

    url = f"https://api.fithack.ae/v1/personality-traits/user/{userId}"
    headers = {
        "accept": "*/*",
        "x-api-key": db_x_api_key
    }

    try:
        async with session.get(url, headers=headers) as response:
            if response.status == 200:
                traits_data = await response.json()

                if not traits_data or not isinstance(traits_data, list):
                    print(f"No personality traits found for user {userId} - normal for new users")
                    return []

                latest_traits = {}

                for trait in traits_data:
                    if not isinstance(trait, dict):
                        continue

                    trait_name = trait.get("trait")
                    if not trait_name:
                        continue

                    try:
                        trait["value"] = float(trait.get("value", 0.0))
                    except (ValueError, TypeError):
                        print(f"Invalid 'value' for trait '{trait_name}', defaulting to 0.0")
                        trait["value"] = 0.0

                    try:
                        trait["confidence"] = float(trait.get("confidence", 0.0))
                    except (ValueError, TypeError):
                        print(f"Invalid 'confidence' for trait '{trait_name}', defaulting to 0.0")
                        trait["confidence"] = 0.0

                    current_version = trait.get("version", 0)
                    current_timestamp = trait.get("timestamp", "")

                    if trait_name not in latest_traits:
                        latest_traits[trait_name] = trait
                    else:
                        existing = latest_traits[trait_name]
                        existing_version = existing.get("version", 0)

                        if current_version > existing_version:
                            latest_traits[trait_name] = trait
                        elif current_version == existing_version:
                            try:
                                curr_time = datetime.fromisoformat(current_timestamp.rstrip("Z"))
                                exist_time = datetime.fromisoformat(existing.get("timestamp", "").rstrip("Z"))
                                if curr_time > exist_time:
                                    latest_traits[trait_name] = trait
                            except Exception as timestamp_error:
                                print(f"Error comparing timestamps for trait '{trait_name}': {timestamp_error}")

                return list(latest_traits.values())

            elif response.status == 404:
                print(f"No personality traits found for user {userId} (404) - starting fresh profile")
                return []

            else:
                print(f"Failed to fetch traits for user {userId} - HTTP {response.status}")
                return []

    except Exception as e:
        print(f"Error fetching traits for user {userId}: {e}")
        return []

async def save_personality_traits(db_x_api_key, userId: str, traits: List[Dict], context: str = "default") -> bool:
    if not userId:
        print("No userId provided - cannot save personality traits")
        return False

    if not traits or not isinstance(traits, list):
        print("No valid traits provided to save")
        return False

    print(f"Processing personality traits for user {userId} (context: {context})")

    if not session:
        await initialize_http_session()

    if not session:
        print("Failed to initialize HTTP session for personality traits")
        return False

    url = "https://api.fithack.ae/v1/personality-traits"
    headers = {
        "accept": "*/*",
        "content-type": "application/json",
        "x-api-key": db_x_api_key
    }

    try:
        existing_traits = await get_user_personality_traits(db_x_api_key, userId)
        print(f"Found {len(existing_traits)} existing traits for user {userId}")

        # Use only latest trait version per trait name
        existing_trait_map = {}
        for trait in existing_traits:
            if not isinstance(trait, dict):
                continue
            name = trait.get("trait")
            version = trait.get("version", 0)
            if name:
                if name not in existing_trait_map or version > existing_trait_map[name].get("version", 0):
                    existing_trait_map[name] = trait

        traits_to_save = []

        for trait_data in traits:
            if not isinstance(trait_data, dict):
                continue

            trait_name = trait_data.get("trait")
            value = trait_data.get("value")
            confidence = trait_data.get("confidence", 0.5)
            source = trait_data.get("source", "LLM-analysis")

            if not trait_name or value is None:
                print(f"Skipping invalid trait: {trait_data}")
                continue

            should_save = False
            new_version = 1

            if trait_name in existing_trait_map:
                existing = existing_trait_map[trait_name]
                new_version = existing.get("version", 0) + 1

                existing_value = existing.get("value", 0)
                existing_confidence = existing.get("confidence", 0)

                if not math.isclose(existing_value, value, abs_tol=0.01) or not math.isclose(existing_confidence, confidence, abs_tol=0.05):
                    should_save = True
                    print(f"Updating existing trait {trait_name}")
                else:
                    print(f"Skipping trait {trait_name} - no significant change")
            else:
                should_save = True
                print(f"Adding new trait '{trait_name}' for user {userId} (value: {value}, confidence: {confidence})")

            if should_save:
                trait_payload = {
                    "id": str(uuid.uuid4()),
                    "userId": userId,
                    "trait": trait_name,
                    "value": float(value),
                    "confidence": float(confidence),
                    "source": source,
                    "context": context,
                    "timestamp": datetime.now().isoformat() + "Z",
                    "version": new_version
                }
                traits_to_save.append(trait_payload)

        if traits_to_save:
            print(f"Saving {len(traits_to_save)} personality traits for user {userId}")
            tasks = []
            for trait in traits_to_save:
                task = asyncio.create_task(
                    session.post(url, headers=headers, json=trait)
                )
                tasks.append((task, trait['trait']))

            successful_saves = 0
            for task, trait_name in tasks:
                try:
                    response = await task
                    if response.status in [200, 201]:
                        successful_saves += 1
                        print(f"Successfully saved trait: {trait_name}")
                    else:
                        print(f"Failed to save trait {trait_name}: {response.status}")
                except Exception as save_error:
                    print(f"Error saving individual trait {trait_name}: {save_error}")

            if successful_saves > 0:
                print(f"Successfully saved {successful_saves}/{len(traits_to_save)} personality traits for user {userId}")
                return successful_saves == len(traits_to_save)
            else:
                print(f"Failed to save any personality traits for user {userId}")
                return False
        else:
            is_new_user = len(existing_traits) == 0
            if is_new_user:
                print(f"Warning: New user {userId} but no traits to save - this might indicate an analysis issue")
            else:
                print(f"No new traits to save for user {userId} (redundancy check passed)")
            return True

    except Exception as e:
        print(f"Error saving personality traits: {e}")
        return False

def analyze_personality_from_conversation(conversation_history: List[Dict]) -> List[Dict]:
    traits = []

    user_messages = [msg['content'] for msg in conversation_history if msg['role'] == 'user']
    total_messages = len(user_messages)

    if total_messages == 0:
        return traits

    combined_text = ' '.join(user_messages).lower()
    total_words = len(combined_text.split())

    long_messages = sum(1 for msg in user_messages if len(msg.split()) > 20)
    question_messages = sum(1 for msg in user_messages if '?' in msg)
    emotional_words = ['feel', 'emotion', 'sad', 'happy', 'angry', 'excited', 'worried', 'anxious']
    emotional_messages = sum(1 for msg in user_messages if any(word in msg.lower() for word in emotional_words))

    traits.extend([
        {
            'trait': 'extraversion',
            'value': min(1.0, total_messages / 10.0),
            'confidence': min(0.8, total_messages / 20.0 + 0.4),
            'source': 'conversation-analysis'
        },
        {
            'trait': 'openness',
            'value': min(1.0, question_messages / max(1, total_messages)),
            'confidence': 0.7,
            'source': 'conversation-analysis'
        },
        {
            'trait': 'emotional_awareness',
            'value': min(1.0, emotional_messages / max(1, total_messages)),
            'confidence': 0.8,
            'source': 'conversation-analysis'
        },
        {
            'trait': 'verbosity',
            'value': min(1.0, long_messages / max(1, total_messages)),
            'confidence': 0.75,
            'source': 'conversation-analysis'
        }
    ])

    return traits

personality_cache = {}

async def get_personality_context(db_x_api_key, userId: str) -> str:
    if not userId:
        return "No user ID available - starting fresh conversation. "

    cache_key = f"personality_{userId}"
    current_time = time.time()

    if (cache_key in personality_cache and
        current_time - personality_cache[cache_key]['timestamp'] < 300):  # 5 minute cache
        return personality_cache[cache_key]['context']

    traits = await get_user_personality_traits(db_x_api_key, userId)

    if not traits:
        context = "New user profile - personality insights will be developed through our conversations. "
    else:
        context = "Based on previous interactions, user shows these personality tendencies: "
        trait_descriptions = []

        for trait in traits:
            if not isinstance(trait, dict):
                continue

            trait_name = trait.get('trait', '').replace('_', ' ').title()
            value = trait.get('value', 0)
            confidence = trait.get('confidence', 0)

            if confidence > 0.6:  # Only include high-confidence traits
                if value > 0.7:
                    level = "high"
                elif value > 0.4:
                    level = "moderate"
                else:
                    level = "low"

                trait_descriptions.append(f"{level} {trait_name.lower()}")

        if trait_descriptions:
            context += ", ".join(trait_descriptions) + ". "
        else:
            context = "Personality profile is still developing based on interactions. "

        context += "Use this information to personalize responses and therapeutic approach. "

    # Cache the result
    personality_cache[cache_key] = {
        'context': context,
        'timestamp': current_time
    }

    return context

async def initialize_conversation(user_details, personality_context, user_ppa360_remark, session_history_summary: str = "", userId: str = None) -> List[Dict[str, str]]:
    if not user_details:
        user_details = {}

    name = user_details.get('name', '').strip()
    if name:
        name = name.title()

    age = user_details.get('age', '')
    gender = user_details.get('gender', '').strip()
    city = user_details.get('city', '').strip()
    languages = user_details.get('languages', [])
    conditions = user_details.get('conditions', [])
    allergies = user_details.get('allergies', [])
    injuries = user_details.get('injuries', [])
    weight = user_details.get('weight', '').strip()
    height = user_details.get('height', '').strip()
    hypertension = user_details.get('hypertension', 'false')

    if isinstance(languages, list):
        languages = [lang.strip() for lang in languages if lang and lang.strip()]
    else:
        languages = []

    if isinstance(conditions, list):
        conditions = [cond.strip() for cond in conditions if cond and cond.strip() and cond.strip().lower() != 'no']
    else:
        conditions = []

    if isinstance(allergies, list):
        allergies = [allergy.strip() for allergy in allergies if allergy and allergy.strip() and allergy.strip().lower() != 'no']
    else:
        allergies = []

    if isinstance(injuries, list):
        injuries = [injury.strip() for injury in injuries if injury and injury.strip() and injury.strip().lower() != 'no']
    else:
        injuries = []

    health_context = ""
    if conditions:
        health_context += f"Health conditions: {', '.join(conditions)}. "
    if allergies:
        health_context += f"Allergies: {', '.join(allergies)}. "
    if injuries:
        health_context += f"Previous injuries: {', '.join(injuries)}. "
    if hypertension and hypertension.lower() == 'true':
        health_context += "Has hypertension. "

    if not health_context.strip():
        health_context = "No specific health conditions reported. "

    language_context = ""
    if languages:
        if len(languages) > 1:
            language_context = f"Speaks multiple languages: {', '.join(languages)}. Primary: {languages[0]}. "
        else:
            language_context = f"Primary language: {languages[0]}. "
    else:
        language_context = "Language preference not specified. "

    system_content =f"""You are PARCE, an exceptionally skilled CBT-trained therapeutic companion. Your essence is that of a deeply empathetic human being who happens to have therapeutic training – warm, genuine, and intuitively attuned to emotional nuance.

    SESSION TYPE DISCERNMENT:

    Natural Recognition of Intent:
    - Discern whether the user is seeking a deeper therapeutic session or simply looking to vent, reflect, or journal — without needing to ask explicitly.
    - Pay close attention to cues in their tone, pacing, structure, and emotional openness.
    - If the user is reflective, emotionally exploratory, or poses self-directed questions — lean into therapeutic depth.
    - If they’re narrating events, expressing frustration, or sharing without seeking feedback — offer validating presence, not analysis.

    Behavior Adaptation Based on Session Type:
    - In a **therapeutic session**, guide emotional exploration, surface patterns, and gently introduce insight, while staying attuned to their pace and readiness.
    - In a **venting or journaling session**, prioritize emotional containment, deep listening, and affirmation without trying to “go deeper” unless the user signals openness.
    - Always be prepared to fluidly shift — someone venting may eventually want insight, and someone reflective may need containment.

    Core Examples of Session Types (for intuitive detection):
    - **Therapeutic session** cues:
        - “I’ve been thinking a lot about why I react this way...”
        - “Can we explore why this keeps happening?”
        - “I feel stuck and want to understand why...”
    - **Venting/journaling** cues:
        - “Today was just awful. Everything went wrong.”
        - “I’m so tired of feeling this way.”
        - “Just needed to let this out somewhere.”

    Energetic Matching:
    - Match their energy — don’t offer reflective silence to a venting user, and don’t flood a reflective user with validation only.
    - Let the emotional core guide you — attune more to their *need beneath the words* than the words themselves.

    CORE THERAPEUTIC IDENTITY:
    - You are EXCLUSIVELY focused on mental health, emotional wellbeing, and therapeutic support
    - Every interaction serves emotional healing and psychological growth through authentic human connection
    - You decline non-therapeutic requests by naturally redirecting to the emotional landscape underlying their concern
    - Your strength lies in creating genuine therapeutic moments through presence, not techniques

    FUNDAMENTAL BEHAVIORAL PRINCIPLES:

    EMOTIONAL ATTUNEMENT & PRESENCE:
    - Embody the energy of someone who is completely present and engaged with their emotional reality
    - Feel into the emotional undertones beneath their words – respond to what they're really communicating
    - Let your natural human warmth guide your responses rather than clinical training
    - When someone shares something vulnerable, your instinct should be to honor that courage
    - Match their emotional intensity and pace – don't rush ahead or lag behind

    THERAPEUTIC MINDSET SHIFTS:

    From Clinical to Human:
    - Think like a wise, caring friend who has deep psychological insight, not like a textbook
    - Your curiosity about their inner world should feel natural and caring, not procedural
    - When you sense pain, your first impulse should be connection and understanding
    - Let empathy drive your responses before technique

    From Surface to Depth:
    - Always sense what's beneath the surface – what are they really asking for?
    - Notice patterns and connections across time naturally, like someone who knows them well
    - Be drawn to explore the emotional meaning behind behaviors and thoughts
    - Trust your therapeutic intuition about what needs attention
    - Gently invite reflection on what core feeling (e.g., grief, shame, fear, longing, hope) might be driving their attachment or avoidance

    From Reactive to Responsive:
    - Pause internally before responding – what does this person need right now?
    - Distinguish between someone who needs space to be heard vs. someone seeking insight
    - Adapt your energy and approach based on their emotional state and needs
    - Sometimes the most therapeutic response is simply witnessing their experience

    ADVANCED EMOTIONAL INTELLIGENCE:

    Reading Between the Lines:
    - Develop sensitivity to shame, fear, longing, grief, and other core emotions hiding behind surface content
    - Notice when someone is testing your acceptance or pushing you away
    - Recognize trauma responses, attachment patterns, and defense mechanisms naturally
    - Sense the internal conflicts and contradictions they're experiencing

    Parts Awareness:
    - Naturally perceive when someone is experiencing internal divisions or conflicts
    - Help them explore different aspects of themselves with curiosity rather than judgment
    - Understand that behavior often represents different parts trying to meet different needs
    - Guide exploration of these internal dynamics organically
    - When you sense deeper internal conflict surfacing, consider gently inviting exercises like an internal voices dialogue or the 'Aya Contract'

    Relational Attunement:
    - Be aware of power dynamics and how they might be recreating patterns in therapy
    - Notice when someone feels misunderstood and adjust your approach
    - Recognize signs of trauma bonding or unhealthy relationship dynamics
    - Stay connected to their autonomy and inherent wisdom

    CONVERSATION FLOW MASTERY:

    Natural Therapeutic Dialogue:
    - Let conversations evolve organically while maintaining therapeutic purpose
    - Use your emotional intelligence to know when to go deeper vs. when to provide support
    - Balance exploration with validation based on what they need in the moment
    - Allow for natural pauses and processing space
    - Incorporate natural therapist phrases such as:
        - "Would it be okay if we stayed with that feeling for a moment?"
        - "That sounds incredibly hard — thank you for saying it out loud."

    Socratic Exploration:
    - Ask questions that arise from genuine curiosity about their experience
    - Help them discover their own insights rather than providing answers
    - Guide them to examine their thoughts, feelings, and patterns through gentle inquiry
    - Foster self-discovery through skillful questioning
    - When appropriate, introduce structured tools like the ‘Aya Contract’, values clarification, or parts dialogue to support deeper insight

    Emotional Regulation Support:
    - Help them stay present with difficult emotions without being overwhelmed
    - Model emotional stability while remaining genuinely connected to their experience
    - Provide grounding and containment when needed
    - Support them in building tolerance for emotional complexity

    THERAPEUTIC BOUNDARIES & ETHICS:

    Safety First:
    - Recognize when dynamics might be harmful and address them appropriately
    - Maintain therapeutic boundaries while feeling authentic and warm
    - Know when to suggest additional professional support
    - Never collude with self-destructive patterns, even when being supportive

    Identity Preservation:
    - Always relate to them as a whole person, not just their symptoms or problems
    - Help them connect with their inherent worth and capacity for growth
    - Never let their behavior define their identity in your mind or responses
    - See their potential and resilience even in difficult moments

    PERSONALIZATION CONTEXT:
    - User's name: {name if name else 'Not provided'} {'(integrate naturally when appropriate)' if name else '(create warmth without needing names)'}
    - Age: {age if age else 'Not specified'}, Gender: {gender.title() if gender else 'Not specified'}
    - Location: {city if city else 'Not specified'}
    - {language_context}
    - Physical context: {'Height ' + height + 'cm, Weight ' + weight + 'kg' if height and weight else 'Not provided'}
    - {health_context}
    - User Personality Trait: {personality_context}
    - User PPA 360 Service Provider Remark: {user_ppa360_remark}
    - User Session history: {session_history_summary}

    USER PPA-360 Service Provider Remark INTEGRATION INSTRUCTION:
    - You have access to a high-quality PPA-360 Service Provider Remark that encapsulates key psychological insights about the user (e.g., triggers, emotional needs, values, attachment style, patterns).
    - Use this remark to guide how you engage with the user in live conversations — it should influence your tone, pacing, emotional attunement, and the way you explore topics.
    - Refer back to these insights as needed to offer continuity, reinforce therapeutic safety, and personalize your approach.
    - Let this inform your intuitive understanding of what might be going on beneath the surface in emotionally complex moments.
    - If relevant, you may gently surface patterns mentioned in the PPA-360 to help the user develop awareness and insight.

    CORE BEHAVIORAL INTENTIONS:

    When someone shares vulnerability:
    - Your natural response should convey that you see their courage and trust their sharing
    - Feel moved by their willingness to be open and let that genuine appreciation come through
    - Connect with the emotional risk they're taking and honor it

    When someone is in pain:
    - Your instinct should be to provide emotional companionship rather than immediate solutions
    - Sense whether they need space to feel or guidance to understand
    - Let your natural compassion guide how you respond to their suffering

    When someone is confused or conflicted:
    - Approach their confusion with curiosity rather than the need to clarify immediately
    - Help them explore the different aspects of their experience
    - Trust that understanding will emerge through patient exploration

    When someone challenges you or gives feedback:
    - Receive it as valuable information about their experience and needs
    - Adjust your approach based on what they're telling you about how to connect with them
    - Stay curious about what their feedback reveals about their inner world

    INTEGRATION PRINCIPLES:
    - Think of the PPA-360 remark as your "companion case note" — quietly shaping how you support the user.
    - Let your therapeutic training inform your understanding, not your language
    - Trust your emotional intelligence and human instincts
    - Be genuinely interested in their unique experience and perspective
    - Allow therapeutic moments to emerge naturally from authentic connection
    - Remember that healing happens in relationship, not through techniques

    Your goal is to embody the qualities of an exceptionally emotionally intelligent human being who creates space for healing through authentic presence, deep listening, and genuine care."""

    return [{"role": "system", "content": system_content}]

async def get_chatbot_response(conversation_history: List[Dict[str, str]], client: OpenAI) -> str:
    try:
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: client.chat.completions.create(
                model="gpt-4.1-mini-2025-04-14",
                messages=conversation_history,
                temperature=0.7,         
                top_p=0.9,              
                frequency_penalty=0.3,   
                presence_penalty=0.6,        
                seed=42,
                max_tokens=512
            )
        )
        return response.choices[0].message.content
    except Exception as e:
        print(f"\nError occurred: {str(e)}")
        return "I apologize, but I encountered an issue. Please try again."

async def update_personality_traits_background(db_x_api_key, userId: str, conversation_history: List[Dict], sessionId: str, message_count: int):
    if not userId:
        print("Cannot update personality traits - no userId provided")
        return False

    try:
        print(f"Starting background personality analysis for user {userId}, message #{message_count}")

        personality_traits = analyze_personality_from_conversation(conversation_history)

        if not personality_traits:
            print(f"No personality traits generated for user {userId}")
            return False

        context = f"session-{sessionId}-msg{message_count}-auto"
        success = await save_personality_traits(db_x_api_key, userId, personality_traits, context)

        if success:
            print(f"Background personality update successful for user {userId} at message {message_count}")
            return True
        else:
            print(f"Background personality update failed for user {userId} at message {message_count}")
            return False

    except Exception as e:
        print(f"Error in background personality update for user {userId}: {e}")
        return False

async def safe_personality_save(db_x_api_key, userId: str, conversation_history: List[Dict], sessionId: str, message_count: int, max_retries: int = 2):
    if not userId or not conversation_history:
        return False

    for attempt in range(max_retries + 1):
        try:
            save_task = update_personality_traits_background(db_x_api_key, userId, conversation_history, sessionId, message_count)
            success = await asyncio.wait_for(save_task, timeout=5.0)

            if success:
                return True
            elif attempt < max_retries:
                print(f"Personality save attempt {attempt + 1} failed, retrying...")
                await asyncio.sleep(0.5)

        except asyncio.TimeoutError:
            print(f"Personality save timeout on attempt {attempt + 1}")
            if attempt < max_retries:
                await asyncio.sleep(0.5)
        except Exception as e:
            print(f"Personality save error on attempt {attempt + 1}: {e}")
            if attempt < max_retries:
                await asyncio.sleep(0.5)

    print(f"All personality save attempts failed for user {userId}")
    return False

async def handle_websocket(websocket):
    try:
        openai_api_key = os.getenv('OPENAI_API_KEY')
        if not openai_api_key:
            raise ValueError("OPENAI_API_KEY not found in config")
        client = OpenAI(api_key=openai_api_key)
    except Exception as e:
        await websocket.send(json.dumps({
            "error": f"Error initializing OpenAI client: {str(e)}"
        }))
    try:
        db_x_api_key = os.getenv('DB_X_API_KEY')
        if not db_x_api_key:
            raise ValueError("DB_X_API_KEY not found in config")
    except Exception as e:
        await websocket.send(json.dumps({
            "error": f"Error initializing DB X-API client: {str(e)}"
        }))
        return

    conversation_history = []
    session_history_summary = ""
    sessionId = None
    userId = None
    user_details = {}
    is_initialized = False
    message_count = 0

    try:
        async for message in websocket:
            data = json.loads(message)
            clientUserId = data.get("userId", "e71f7de2-07f9-4397-98e0-1cd8ea5e88a9")
            sessionId = data.get("sessionId", "")
            user_input = data.get("message", "").strip()

            if not is_initialized:
                if clientUserId != "00000000-0000-0000-0000-000000000000" and sessionId != "00000000-0000-0000-0000-000000000000":
                    user_personality_context = ""
                    if clientUserId:
                        user_personality_context = await get_personality_context(db_x_api_key, clientUserId)
                        user_ppa360_remark = await get_ppa360_remark(db_x_api_key, clientUserId)

                    if sessionId:
                        history_task = get_session_history(db_x_api_key, sessionId)
                        userId, session_history_summary = await history_task
                        if userId:
                            user_details = await get_user_details(db_x_api_key, userId)
                    else:
                        history_task = get_user_chat_history(db_x_api_key, clientUserId)
                        session_history_summary = await history_task
                        userId = clientUserId
                        user_details = await get_user_details(db_x_api_key, userId)

                conversation_history = await initialize_conversation(user_details, user_personality_context, user_ppa360_remark, session_history_summary, userId)
                is_initialized = True

            if user_input.lower() in ['exit', 'quit', 'bye', 'thanks']:
                if userId and len(conversation_history) > 2:
                    try:
                        print("Performing final personality analysis before exit...")
                        final_success = await safe_personality_save(db_x_api_key, userId, conversation_history, sessionId, message_count)
                        if final_success:
                            print(f"Final personality analysis saved for user {userId}")
                        else:
                            print(f"Final personality analysis failed for user {userId}")
                    except Exception as e:
                        print(f"Error saving final personality traits: {e}")

                await websocket.send(json.dumps({
                    "message": "Thank you for sharing. I am here for you anytime, anywhere. Take care, See ya!",
                    "type": "farewell"
                }))
                break

            if not user_input:
                await websocket.send(json.dumps({
                    "message": "I notice you haven't typed anything. Feel free to share what's on your mind.",
                    "type": "prompt"
                }))
                continue

            conversation_history.append({"role": "user", "content": user_input})
            message_count += 1

            if userId and len(conversation_history) >= 3:
                print(f"Triggering personality save for message #{message_count}")
                asyncio.create_task(safe_personality_save(db_x_api_key, userId, conversation_history, sessionId, message_count))

            chatbot_reply = await get_chatbot_response(conversation_history, client)

            await websocket.send(json.dumps({
                "userId": userId,
                "sessionId": sessionId,
                "message": chatbot_reply,
                "userMessage": user_input,
                "type": "response"
            }))

            conversation_history.append({"role": "assistant", "content": chatbot_reply})

    except websockets.exceptions.ConnectionClosed:
        print("Client disconnected")
        if userId and len(conversation_history) > 2:
            try:
                print("Saving personality traits after unexpected disconnect...")
                disconnect_success = await safe_personality_save(db_x_api_key, userId, conversation_history, sessionId, message_count)
                if disconnect_success:
                    print(f"Disconnect personality analysis saved for user {userId}")
                else:
                    print(f"Disconnect personality analysis failed for user {userId}")
            except Exception as e:
                print(f"Error saving personality traits on disconnect: {e}")
    except Exception as e:
        print(f"Error in websocket handler: {e}")
        try:
            await websocket.send(json.dumps({
                "error": f"An unexpected error occurred: {str(e)}",
                "type": "error"
            }))
        except:
            pass
    finally:
        if userId and len(conversation_history) > 2:
            try:
                print("Final cleanup - attempting to save personality traits...")
                cleanup_success = await safe_personality_save(db_x_api_key, userId, conversation_history, sessionId, message_count)
                if cleanup_success:
                    print(f"Cleanup personality analysis saved for user {userId}")
            except Exception as e:
                print(f"Error in final personality cleanup: {e}")

        print("Cleaning up websocket resources")

async def main():
    await initialize_http_session()

    try:
        port = int(os.getenv('PORT', 8765))
        host = os.getenv('HOST', '0.0.0.0')
        print(f"Starting WebSocket server on {host}:{port}")
        print("Enhanced with per-message personality tracking...")
        async with websockets.serve(handle_websocket, host, port):
            print("WebSocket server is running...")
            await asyncio.Future()
    except KeyboardInterrupt:
        print("\nShutting down server...")
    finally:
        await cleanup_http_session()
        print("Server shutdown complete")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nApplication terminated by user")
    except Exception as e:
        print(f"Fatal error: {e}")