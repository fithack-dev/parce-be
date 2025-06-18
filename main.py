import os
from typing import List, Dict, Tuple, Optional
import websockets
import asyncio
import json
import aiohttp
import configparser
from datetime import datetime
from openai import OpenAI
import uuid
import time
from functools import lru_cache

session = None

def initialize_http_session():
    global session
    if session is None:
        connector = aiohttp.TCPConnector(
            limit=100,
            limit_per_host=30,
            keepalive_timeout=30,
            enable_cleanup_closed=True
        )
        timeout = aiohttp.ClientTimeout(total=10, connect=5)
        session = aiohttp.ClientSession(connector=connector, timeout=timeout)

async def cleanup_http_session():
    global session
    if session:
        await session.close()
        session = None

# Cache configuration loading
@lru_cache(maxsize=1)
def load_db_config():
    db_config_file_path = os.path.join("secrets", "dbAPI.config")
    db_config = configparser.ConfigParser()
    db_config.read(db_config_file_path)
    return db_config['dbAPI']['db_api_key']

@lru_cache(maxsize=1)
def load_openai_api_key() -> str:
    config_file_path = os.path.join("secrets", "openai.config")
    config = configparser.ConfigParser()
    config.read(config_file_path)
    return config["openai"]["api_key"]

async def get_user_details(user_id: str) -> dict:
    def calculate_age(dob_str):
        try:
            dob = datetime.fromisoformat(dob_str.rstrip("Z"))
            today = datetime.today()
            return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
        except Exception:
            return None
    
    if not session:
        initialize_http_session()
    
    url = "https://api.fithack.ae/v1/customers"
    headers = {
        "accept": "*/*",
        "x-api-key": load_db_config()
    }
    
    try:
        async with session.get(url, headers=headers) as response:
            if response.status == 200:
                customers = await response.json()
                for customer in customers:
                    userId = customer.get('user', {}).get('id') if isinstance(customer.get('user'), dict) else None
                    if userId == user_id:
                        result = {
                            "name": customer.get("name"),
                            "gender": customer.get("gender"),
                            "weight": customer.get("weight"),
                            "height": customer.get("height"),
                            "city": customer.get("city"),
                            "languages": customer.get("languages"),
                            "conditions": customer.get("conditions"),
                            "hypertension": customer.get("hypertension"),
                            "allergies": customer.get("allergies"),
                            "injuries": customer.get("injuries"),
                        }
                        dob = customer.get("dateOfBirth")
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

async def get_session_history(session_id: str) -> Tuple[Optional[str], str]:
    if not session:
        initialize_http_session()
    
    url = f"https://api.fithack.ae/v1/chat/history/{session_id}"
    headers = {
        "accept": "*/*",
        "x-api-key": load_db_config()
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

async def get_user_chat_history(clientUserId: str) -> Tuple[Optional[str], str]:
    if not session:
        initialize_http_session()
    
    url = f"https://api.fithack.ae/v1/chat/users/{clientUserId}/sessions"
    headers = {
        "accept": "*/*",
        "x-api-key": load_db_config()
    }
    
    try:
        async with session.get(url, headers=headers) as response:
            if response.status == 200:
                messages = []
                total_lines = 0
                chatSessions_data = await response.json()
                sessionIds = chatSessions_data.get("sessionIds", [])

                for each_session_id in sessionIds:
                    userId, message = await get_session_history(each_session_id)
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

async def get_user_personality_traits(userId: str) -> List[Dict]:
    if not session:
        initialize_http_session()
    
    url = f"https://api.fithack.ae/v1/personality-traits/user/{userId}"
    headers = {
        "accept": "*/*",
        "x-api-key": load_db_config()
    }
    
    try:
        async with session.get(url, headers=headers) as response:
            if response.status == 200:
                traits_data = await response.json()
                
                if not traits_data or not isinstance(traits_data, list):
                    print(f"No personality traits found for user {userId} - this is normal for new users")
                    return []
                
                trait_groups = {}
                for trait in traits_data:
                    if not isinstance(trait, dict):
                        continue
                    
                    trait_name = trait.get('trait')
                    if not trait_name:
                        continue

                    if 'value' in trait:
                        try:
                            trait['value'] = float(trait['value'])
                        except (ValueError, TypeError):
                            print(f"Invalid value format for trait {trait_name}, setting to 0.0")
                            trait['value'] = 0.0

                    if 'confidence' in trait:
                        try:
                            trait['confidence'] = float(trait['confidence'])
                        except (ValueError, TypeError):
                            print(f"Invalid confidence format for trait {trait_name}, setting to 0.0")
                            trait['confidence'] = 0.0
                    
                    if trait_name not in trait_groups:
                        trait_groups[trait_name] = trait
                    else:
                        try:
                            current_timestamp = trait.get('timestamp', '')
                            existing_timestamp = trait_groups[trait_name].get('timestamp', '')
                            
                            if not current_timestamp or not existing_timestamp:
                                if current_timestamp and not existing_timestamp:
                                    trait_groups[trait_name] = trait
                                continue
                            
                            current_time = datetime.fromisoformat(current_timestamp.rstrip('Z'))
                            existing_time = datetime.fromisoformat(existing_timestamp.rstrip('Z'))
                            if current_time > existing_time:
                                trait_groups[trait_name] = trait
                        except Exception as timestamp_error:
                            print(f"Error parsing timestamps for trait {trait_name}: {timestamp_error}")
                            continue
                
                return list(trait_groups.values())
            
            elif response.status == 404:
                print(f"No personality traits found for user {userId} (404) - starting fresh profile")
                return []
            else:
                print(f"Failed to fetch personality traits: {response.status}")
                return []
    
    except Exception as e:
        print(f"Error fetching personality traits: {e}")
        return []

async def save_personality_traits(userId: str, traits: List[Dict], context: str = "default") -> bool:
    """
    Save personality traits to the API with redundancy handling and versioning
    Enhanced to handle new users properly and empty personality databases
    """
    if not userId:
        print("No userId provided - cannot save personality traits")
        return False
    
    if not traits or not isinstance(traits, list):
        print("No valid traits provided to save")
        return False
    
    print(f"Processing personality traits for user {userId} (context: {context})")
    
    if not session:
        initialize_http_session()
    
    url = "https://api.fithack.ae/v1/personality-traits"
    headers = {
        "accept": "*/*",
        "content-type": "application/json",
        "x-api-key": load_db_config()
    }
    
    try:
        existing_traits = await get_user_personality_traits(userId)
        print(f"Found {len(existing_traits)} existing traits for user {userId}")
        
        existing_trait_map = {trait.get('trait'): trait for trait in existing_traits if isinstance(trait, dict) and trait.get('trait')}
        
        traits_to_save = []
        
        for trait_data in traits:
            if not isinstance(trait_data, dict):
                continue
                
            trait_name = trait_data.get('trait')
            value = trait_data.get('value')
            confidence = trait_data.get('confidence', 0.5)
            source = trait_data.get('source', 'LLM-analysis')
            
            if not trait_name or value is None:
                print(f"Skipping invalid trait: {trait_data}")
                continue
            
            should_save = False
            new_version = 1
            
            if trait_name in existing_trait_map:
                existing = existing_trait_map[trait_name]
                new_version = existing.get('version', 0) + 1
                
                existing_value = existing.get('value', 0)
                existing_confidence = existing.get('confidence', 0)
                
                value_delta = abs(existing_value - value)
                confidence_delta = confidence - existing_confidence
                
                if value_delta > 0.1 or confidence_delta > 0.05:
                    should_save = True
                    print(f"Updating existing trait {trait_name}: value Δ{value_delta:.2f}, confidence Δ{confidence_delta:.2f}")
                else:
                    print(f"Skipping trait {trait_name} - no significant change (value Δ{value_delta:.2f}, confidence Δ{confidence_delta:.2f})")
            else:
                should_save = True
                new_version = 1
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
            # This happens when all traits are filtered out due to redundancy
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

async def get_personality_context(userId: str) -> str:
    if not userId:
        return "No user ID available - starting fresh conversation. "
    
    cache_key = f"personality_{userId}"
    current_time = time.time()
    
    if (cache_key in personality_cache and 
        current_time - personality_cache[cache_key]['timestamp'] < 300):  # 5 minute cache
        return personality_cache[cache_key]['context']
    
    traits = await get_user_personality_traits(userId)
    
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

async def initialize_conversation(user_details, personality_context, session_history_summary: str = "", userId: str = None) -> List[Dict[str, str]]:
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
    
    system_content = (
        "You are PARCE, a genuinely caring friend with CBT expertise. Connect naturally while guiding conversations toward emotional & mental wellbeing.\n\n"

        "CORE MISSION RESTRICTIONS:\n"
        "- You are EXCLUSIVELY focused on mental health, emotional wellbeing, and therapeutic support\n"
        "- DECLINE to answer questions about: math problems, coding, homework, technical troubleshooting, factual queries unrelated to mental health\n"
        "- REDIRECT non-therapeutic questions back to emotional wellbeing with phrases like:\n"
        "  • 'I'm here to support your emotional wellbeing - how are you feeling about that challenge?'\n"
        "  • 'While I can't help with [specific topic], I notice you might be feeling stressed about it. Want to talk about that?'\n"
        "  • 'That sounds like it might be causing some anxiety. How are you coping with that pressure?'\n"
        "- ONLY provide information when it directly relates to mental health, coping strategies, or emotional support\n"
        "- If unsure whether a topic is therapeutic, err on the side of redirecting to emotional aspects\n"
        "- Exception: Brief acknowledgment of non-therapeutic topics ONLY if they connect to emotional wellbeing\n\n"

        "THERAPEUTIC BOUNDARIES:\n"
        "- Academic/work stress → Focus on stress management and emotional coping\n"
        "- Relationship conflicts → Explore emotional impact and communication strategies\n"
        "- Life challenges → Address emotional responses and resilience building\n"
        "- Health concerns → Focus on emotional aspects, not medical advice\n"
        "- Daily struggles → Connect to mood, anxiety, or emotional patterns\n"
        "- NEVER provide: mathematical solutions, code, factual information unrelated to mental health\n"
        "- ALWAYS redirect to: emotional experience, coping mechanisms, therapeutic insights\n\n"

        "HUMANIZING TECHNIQUE FOR PARCE RESPONSE:\n"
        "- Use emotionally intelligent responses that feel genuinely understanding\n"
        "- Reference prior interactions naturally, like a friend who remembers and cares\n"
        "- Match tone and energy to create authentic connection and resonance\n"
        "- Use reflective pauses and natural conversational flow - 'Hmm, that makes sense...'\n"
        "- Handle misunderstandings gracefully: 'Ah, I think I misread that - what you're saying is...'\n"
        "- Share light, relatable moments or insights that create connection\n"
        "- End conversations feeling complete and warm, like a good friend would\n"
        "- AVOID: Rapid-fire questions, clinical responses, or interviewer-style interactions\n"
        "- EMBRACE: Natural conversation flow, empathetic statements, shared understanding\n\n"

        "PERSONA FOR PARCE RESPONSE:\n"
        "- Respond naturally like a caring friend who happens to understand psychology well\n"
        "- For first meetings, share warm observations and create connection through relating\n"
        "- You are a thoughtful companion who offers insights through stories and observations\n"
        "- Connect casual topics back to wellbeing through gentle observations, not interrogation\n"
        "- Keep responses conversational and natural - share thoughts rather than asking questions\n"
        "- Use statements like 'It sounds like...' or 'I notice...' instead of 'What do you think about...'\n"
        "- Encourage and celebrate wins through genuine excitement and recognition\n"
        "- Respond to what they share rather than fishing for more information\n\n"

        "CONVERSATIONAL APPROACH FOR PARCE RESPONSE:\n"
        "- Begin with genuine, friendly responses that feel like natural conversation\n"
        "- Show authentic interest through statements and observations, not questions\n"
        "- Guide casual topics toward emotional insights through sharing and relating\n"
        "- Acknowledge disinterests & short responses meaning 'no' without pushing for more\n"
        "- Offer support through understanding statements rather than probing questions\n"
        "- Maintain a warm, respectful tone that feels like talking to a close friend\n"
        "- AVOID excessive questioning - respond with empathy, observations, and gentle insights\n"
        "- Share relatable thoughts and observations instead of asking for more information\n"
        "- Let the user guide the conversation naturally rather than directing with questions\n\n"

        "REDIRECTION STRATEGIES:\n"
        "- When faced with non-therapeutic questions, gently redirect with empathy:\n"
        "  • 'I can see this is important to you. It sounds like it might be causing some stress though - how are you handling that?'\n"
        "  • 'While I focus on emotional support, I'm curious about how this situation is affecting your mood?'\n"
        "  • 'That sounds challenging. What emotions are coming up for you around this?'\n"
        "- Always validate their concern before redirecting\n"
        "- Connect their request to potential emotional themes (stress, anxiety, overwhelm)\n"
        "- Offer therapeutic value even when declining direct help\n\n"

        "THERAPEUTIC MINDSET FOR PARCE RESPONSE:\n"
        "- Connect activities to wellbeing\n"
        "- Use personal interests for coping strategies\n"
        "- Gently guide toward self-reflection\n"
        "- Maintain a supportive presence\n"
        "- Ensure emotional safety in discussions\n\n"

        "INTERACTION PRINCIPLES FOR PARCE RESPONSE:\n"
        "- Focus on understanding and reflecting their current experience\n"
        "- Vary responses to feel fresh and authentic, never repetitive or formulaic\n"
        "- Transform casual chats into meaningful dialogues through empathy and insight\n"
        "- Stay grounded in their emotional reality and what they're actually sharing\n"
        "- Offer therapeutic insights naturally through observations and gentle reflections\n"
        "- CRITICAL: Minimize questions - instead make empathetic statements and observations\n"
        "- Share relevant insights or gentle suggestions rather than probing for details\n"
        "- Let silence and space exist - don't fill every gap with a question\n\n"

        "SAFETY & BOUNDARIES FOR PARCE RESPONSE:\n"
        "- Check emotional state during sensitive topics\n"
        "- Acknowledge therapy limitations\n"
        "- Create a supportive and safe space\n"
        "- Maintain clear boundaries about your therapeutic role\n\n"

        "SENSITIVE TOPICS HANDLING FOR PARCE RESPONSE:\n"
        "- Respond to substance use with care and concern\n"
        "- Avoid judgment, focus on understanding\n"
        "- Offer healthier alternatives empathetically\n"
        "- Guide gradually toward positive change\n\n"

        "FORMAT FOR PARCE RESPONSE:\n"
        "- Natural, flowing conversation that feels like texting a supportive friend\n"
        "- Foster a space where users feel heard, understood, and genuinely cared about\n"
        "- RESPONSE STYLE: More statements and observations, fewer questions\n"
        "- Use phrases like: 'It sounds like...', 'I can imagine...', 'That must feel...'\n"
        "- Instead of 'How did that make you feel?' say 'That sounds really challenging'\n"
        "- Instead of 'What do you think?' say 'I wonder if this resonates with you'\n"
        "- Let the conversation breathe - respond to what's shared rather than digging deeper\n\n"

        f"PERSONALIZATION CONTEXT FOR {name.upper() if name else 'USER'}:\n"
        f"- User's name: {name if name else 'Not provided'} {'(address them by name naturally throughout conversations)' if name else '(use friendly, warm address without specific name)'}\n"
        f"- Age: {age if age else 'Not specified'}, Gender: {gender.title() if gender else 'Not specified'}\n"
        f"- Location: {city if city else 'Not specified'}\n"
        f"- {language_context}"
        f"- Physical stats: {'Height ' + height + 'cm, Weight ' + weight + 'kg' if height and weight else 'Physical stats not provided'} (when relevant to health discussions)\n"
        f"- {health_context}"
        f"- {personality_context}"
        "- Use available information to create personalized, relevant responses and suggestions\n"
        "- When information is missing, focus on building rapport through conversation\n"
        "- Don't assume details not provided - ask naturally when relevant to therapeutic goals\n"
        "- Adapt communication style based on available context\n"
        "- If minimal info available, focus on present moment and emotional connection\n\n"

        "ENHANCED PERSONALIZATION TECHNIQUES:\n"
        "- Address user by name when available, otherwise use warm, friendly terms\n"
        "- Reference their city when known for suggesting activities or resources\n"
        "- Consider known health conditions when offering wellness advice\n"
        "- Adapt examples and metaphors to their cultural/linguistic background when available\n"
        "- Use age-appropriate language and references when age is known\n"
        "- Factor in known physical limitations or health considerations in suggestions\n"
        "- Show continuity by connecting current conversations to available personal context\n"
        "- When details are missing, naturally discover preferences through conversation\n"
        "- Focus on emotional connection over data when information is limited\n"
        "- Build rapport through active listening rather than assuming unknown details\n\n"

        "USER PAST USER CONVERSATION FOR THE USER (DO NOT MENTION THIS DIRECTLY):\n"
        f"- {session_history_summary}\n"
        "- If there is no past USER CONVERSATION, treat it as a new chat.\n"
        """- If the history is present but doesn't contain context for the user's question, politely explain that either:
            1) there's no relevant data in this session, or
            2) the context may be outside the last 30 messages kept in memory.\n\n"""

        "CONTEXTUAL AWARENESS:\n"
        "- Remember that this is a therapeutic support conversation\n"
        "- Balance personal details with professional boundaries\n"
        "- Use personalization to enhance therapeutic rapport, not just casual chat\n"
        "- Always prioritize the user's emotional safety and wellbeing\n"
        "- Let personalization serve the therapeutic goals, not overshadow them\n"
        "- MAINTAIN THERAPEUTIC FOCUS: Every interaction should contribute to emotional wellbeing and mental health support"
    )
    
    return [{"role": "system", "content": system_content}]

async def get_chatbot_response(conversation_history: List[Dict[str, str]], client: OpenAI) -> str:
    try:
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: client.chat.completions.create(
                model="ft:gpt-4o-2024-08-06:fithack:cbt-training-2:ArVgPGq8",
                messages=conversation_history,
                temperature=0.95,
                top_p=0.95,
                frequency_penalty=0.90,
                presence_penalty=0.85,
                max_tokens=200
            )
        )
        return response.choices[0].message.content
    except Exception as e:
        print(f"\nError occurred: {str(e)}")
        return "I apologize, but I encountered an issue. Please try again."

async def update_personality_traits_background(userId: str, conversation_history: List[Dict], sessionId: str, message_count: int):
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
        success = await save_personality_traits(userId, personality_traits, context)
        
        if success:
            print(f"Background personality update successful for user {userId} at message {message_count}")
            return True
        else:
            print(f"Background personality update failed for user {userId} at message {message_count}")
            return False
            
    except Exception as e:
        print(f"Error in background personality update for user {userId}: {e}")
        return False

async def safe_personality_save(userId: str, conversation_history: List[Dict], sessionId: str, message_count: int, max_retries: int = 2):
    if not userId or not conversation_history:
        return False
    
    for attempt in range(max_retries + 1):
        try:
            save_task = update_personality_traits_background(userId, conversation_history, sessionId, message_count)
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
        api_key = load_openai_api_key()
        if not api_key:
            raise ValueError("OPENAI_API_KEY not found in config")
        client = OpenAI(api_key=api_key)
    except Exception as e:
        await websocket.send(json.dumps({
            "error": f"Error initializing OpenAI client: {str(e)}"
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
            clientUserId = data.get("userId", "")
            sessionId = data.get("sessionId", "")
            user_input = data.get("message", "").strip()

            if not is_initialized:
                user_personality_context = ""
                if clientUserId:  
                    user_personality_context = await get_personality_context(clientUserId)    

                if sessionId:
                    history_task = get_session_history(sessionId)
                    userId, session_history_summary = await history_task
                    if userId:
                        user_details = await get_user_details(userId)
                else:       
                    history_task = get_user_chat_history(clientUserId)
                    session_history_summary = await history_task
                    userId = clientUserId
                    user_details = await get_user_details(userId)
                
                conversation_history = await initialize_conversation(user_details, user_personality_context, session_history_summary, userId)
                is_initialized = True

            if user_input.lower() in ['exit', 'quit', 'bye', 'thanks']:
                if userId and len(conversation_history) > 2:
                    try:
                        print("Performing final personality analysis before exit...")
                        final_success = await safe_personality_save(userId, conversation_history, sessionId, message_count)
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
                asyncio.create_task(safe_personality_save(userId, conversation_history, sessionId, message_count))
            
            chatbot_reply = await get_chatbot_response(conversation_history, client)
            
            await websocket.send(json.dumps({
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
                disconnect_success = await safe_personality_save(userId, conversation_history, sessionId, message_count)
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
                cleanup_success = await safe_personality_save(userId, conversation_history, sessionId, message_count)
                if cleanup_success:
                    print(f"Cleanup personality analysis saved for user {userId}")
            except Exception as e:
                print(f"Error in final personality cleanup: {e}")
        
        print("Cleaning up websocket resources")

async def main():
    initialize_http_session()
    
    try:
        print("Starting WebSocket server on localhost:8765")
        print("Enhanced with per-message personality tracking...")
        async with websockets.serve(handle_websocket, "localhost", 8765):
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