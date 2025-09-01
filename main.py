import os
import pandas as pd
from typing import List, Dict, Tuple, Optional
import websockets
import asyncio
import json
import aiohttp
from datetime import datetime, timezone
from openai import OpenAI
import time
import logging

from dotenv import load_dotenv
load_dotenv()

from prompts.therapy_system_prompt import therapy_system_content
from prompts.journal_system_prompt import journal_system_content
from prompts.quickSupport_system_prompt import quickSupport_system_content
from prompts.privateConfession_system_prompt import privateConfession_system_content

session = None
user_cache = {}
ppa360_cache = {}
CACHE_DURATION = 300  

class UTCFormatter(logging.Formatter):
    def formatTime(self, record, datefmt=None):
        dt = datetime.fromtimestamp(record.created, tz=timezone.utc)
        if datefmt:
            s = dt.strftime(datefmt)
        else:
            s = dt.strftime('%Y-%m-%d %H:%M:%S')
        return s

os.makedirs('logs', exist_ok=True)

formatter = UTCFormatter(
    fmt='%(asctime)s+00:00 - %(name)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)

logger_root = logging.getLogger()
logger_root.setLevel(logging.INFO)

for handler in logger_root.handlers[:]:
    logger_root.removeHandler(handler)

file_handler = logging.FileHandler('logs/parceLogs.log')
file_handler.setFormatter(formatter)

console_handler = logging.StreamHandler()
console_handler.setFormatter(formatter)

logger_root.addHandler(file_handler)
logger_root.addHandler(console_handler)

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
async def get_user_details(db_x_api_key, clientUserId: str) -> dict:
    def calculate_age(dob_str):
        try:
            dob = datetime.fromisoformat(dob_str.rstrip("Z"))
            today = datetime.today()
            return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
        except Exception:
            return None

    if not session:
        await initialize_http_session()

    url = f"https://api.fithack.ae/v1/customers/{clientUserId}/profile"
    headers = {
        "accept": "*/*",
        "x-api-key": db_x_api_key
    }

    try:
        async with session.get(url, headers=headers) as response:
            if response.status == 200:
                user_profile = await response.json()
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
            else:
                logger.error(f"Request failed with status code {response.status}")
                return {}
    except Exception as e:
        logger.error(f"Error fetching user details: {e}")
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
                logger.error(f"Session history fetch failed: {response.status}")
                return None, ""
    except Exception as e:
        logger.error(f"Error fetching session history: {e}")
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
                logger.error(f"Session history fetch failed: {response.status}")
                return ""
    except Exception as e:
        logger.error(f"Error fetching session history: {e}")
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
        
    ppa360_form_id = "1c500ec6-3e74-44e1-9ab3-0de8020a6805"
    url = f"https://api.fithack.ae/v1/forms/customer/responses?customerId={userId}&isCompleted=true&formId={ppa360_form_id}'"
    headers = {
        "accept": "*/*",
        "x-api-key": db_x_api_key
    }

    try:
        async with session.get(url, headers=headers) as response:
            if response.status == 200:
                ppa360_data = await response.json()
                user_ppa360_df = pd.DataFrame(ppa360_data)
                user_ppa360_df = user_ppa360_df[user_ppa360_df['deletedAt'].isnull()]
                user_ppa360_df['user_ppa360_summary'] = user_ppa360_df['responses'].apply(generate_summary)
                user_ppa360_df['updatedAt'] = pd.to_datetime(user_ppa360_df['updatedAt'])
                user_ppa360_df[['updatedAt', 'user_ppa360_summary']]
                latest_row = user_ppa360_df.sort_values('updatedAt', ascending=False).iloc[0]
                return latest_row['user_ppa360_summary']
            else:
                logger.error(f"PPA 360 remarks fetch failed: {response.status}")
                return None, ""
    except Exception as e:
        logger.error(f"Error fetching PPA 360 remarks: {e}")
        return None, ""

async def initialize_conversation(parce_chatMode, user_details, user_ppa360_remark, session_history_summary: str = "", userId: str = None) -> List[Dict[str, str]]:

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
    
    if parce_chatMode == "fullTherapyTrue":
        system_content = therapy_system_content(name, age, gender, city, 
                          language_context, health_context, 
                          user_ppa360_remark,
                          session_history_summary, height, weight)
    elif parce_chatMode == "journalModeTrue":
        system_content = journal_system_content(name, age, gender, city, 
                          language_context, health_context, 
                          user_ppa360_remark,
                          session_history_summary, height, weight)
    elif parce_chatMode == "quickSupportTrue":
        system_content = quickSupport_system_content(name, age, gender, city, 
                          language_context, health_context, 
                          user_ppa360_remark,
                          session_history_summary, height, weight)
    elif parce_chatMode == "privateConfessionTrue":
        system_content = privateConfession_system_content()
    else:
        system_content = quickSupport_system_content(name, age, gender, city, 
                          language_context, health_context, 
                          user_ppa360_remark,
                          session_history_summary, height, weight)
        
    return [{"role": "system", "content": system_content}]

async def get_chatbot_response(conversation_history: List[Dict[str, str]], client: OpenAI) -> str:
    start_time = time.time()
    try:
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: client.chat.completions.create(
                model="gpt-4.1-mini-2025-04-14",
                messages=conversation_history,
                temperature=1.0,         
                top_p=0.95,              
                frequency_penalty=0.1,   
                presence_penalty=0.1,        
                max_tokens=512     
            )
        )
        end_time = time.time()
        response_time = end_time - start_time
        logger.info(f"OpenAI API response time: {response_time:.2f} seconds")
        return response.choices[0].message.content, response_time
    except Exception as e:
        end_time = time.time()
        response_time = end_time - start_time
        logger.error(f"Error occurred after {response_time:.2f} seconds: {str(e)}")
        return "I apologize, but I encountered an issue. Please try again.", response_time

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

    try:
        async for message in websocket:
            data = json.loads(message)
            clientUserId = data.get("userId", "")
            sessionId = data.get("sessionId", "")
            user_input = data.get("message", "").strip()
            parce_chatMode = data.get("parceChatMode", "")

            if not is_initialized:
                user_details =  user_ppa360_remark = session_history_summary = userId = ""
                if (
                        (clientUserId != "00000000-0000-0000-0000-000000000000" and sessionId != "00000000-0000-0000-0000-000000000000") or
                        (clientUserId != "" and sessionId != "")
                    ):
                    if clientUserId:
                        user_details = await get_user_details(db_x_api_key, clientUserId)
                        user_ppa360_remark = await get_ppa360_remark(db_x_api_key, clientUserId)

                    if sessionId:
                        history_task = get_session_history(db_x_api_key, sessionId)
                        userId, session_history_summary = await history_task
                    else:
                        history_task = get_user_chat_history(db_x_api_key, clientUserId)
                        session_history_summary = await history_task
                        userId = clientUserId

                conversation_history = await initialize_conversation(parce_chatMode, user_details, user_ppa360_remark, session_history_summary, userId)
                is_initialized = True

            if user_input.lower() in ['exit', 'quit', 'bye', 'thanks']:
                await websocket.send(json.dumps({
                    "userMessage": user_input,
                    "parceChatMode": parce_chatMode,
                    "message": "Thank you for sharing. I am here for you anytime, anywhere. Take care, See ya!",
                    "type": "farewell"
                }))
                break

            if not user_input:
                await websocket.send(json.dumps({
                    "userMessage": user_input,
                    "parceChatMode": parce_chatMode,
                    "message": "I notice you haven't typed anything. Feel free to share what's on your mind.",
                    "type": "prompt"
                }))
                continue

            conversation_history.append({"role": "user", "content": user_input})
            
            message_start_time = time.time()
            logger.info(f"Processing message from user {userId}: '{user_input[:50]}{'...' if len(user_input) > 50 else ''}'")

            chatbot_reply, model_response_time = await get_chatbot_response(conversation_history, client)
            
            message_end_time = time.time()
            total_processing_time = message_end_time - message_start_time
            logger.info(f"Total message processing time: {total_processing_time:.2f} seconds")

            await websocket.send(json.dumps({
                "userId": userId,
                "sessionId": sessionId,
                "message": chatbot_reply,
                "userMessage": user_input,
                "parceChatMode": parce_chatMode,
                "modelResponseTime": model_response_time,
                "msgResponseTime": total_processing_time,
                "type": "response"
            }))

            conversation_history.append({"role": "assistant", "content": chatbot_reply})

    except websockets.exceptions.ConnectionClosed:
        logger.info("Client disconnected")
    except Exception as e:
        logger.error(f"Error in websocket handler: {e}")
        try:
            await websocket.send(json.dumps({
                "userMessage": user_input,
                "parceChatMode": parce_chatMode,
                "error": f"An unexpected error occurred: {str(e)}",
                "message": "It turns out there seems to be an unexpected error occuring while responding to your text. Please try reloading the page and texting again! Sorry for the inconvenience from our side.",
                "type": "error"
            }))
        except:
            pass
    finally:
        logger.info("Cleaning up websocket resources")

async def main():
    await initialize_http_session()

    try:
        port = int(os.getenv('PORT', 8765))
        host = os.getenv('HOST', '0.0.0.0')
        logger.info(f"Starting WebSocket server on {host}:{port}")
        async with websockets.serve(handle_websocket, host, port):
            logger.info("WebSocket server is running...")
            await asyncio.Future()
    except KeyboardInterrupt:
        logger.info("\nShutting down server...")
    finally:
        await cleanup_http_session()
        logger.info("Server shutdown complete")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("\nApplication terminated by user")
    except Exception as e:
        logger.critical(f"Fatal error: {e}")   