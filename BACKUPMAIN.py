import os
from typing import List, Dict, Tuple, Optional
import websockets
import asyncio
import json
import aiohttp
from datetime import datetime, timezone
from openai import OpenAI
import time
import logging
import hashlib
import json
from typing import Optional
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv
load_dotenv()

from prompts.quickSupport_system_prompt import quickSupport_system_content
from prompts.privateConfession_system_prompt import privateConfession_system_content

session = None
user_cache = {}
onboardingResponse_cache = {}
CACHE_DURATION = 300  

def get_date_range_utc():
    today_utc = datetime.now(timezone.utc).date()
    yesterday_utc = today_utc - timedelta(days=1)

    startDate = yesterday_utc.strftime("%Y-%m-%d")
    endDate = today_utc.strftime("%Y-%m-%d")

    return startDate, endDate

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

def safe_str(value: Optional[str]) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        return str(value)
    return value.strip()

def stable_user_alias(user_id: str) -> str:
    digest = hashlib.sha256(user_id.encode()).hexdigest()[:6]
    return f"USER_{digest.upper()}"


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
                print(result)
                return result
            else:
                logger.error(f"Request failed with status code {response.status}")
                return {}
    except Exception as e:
        logger.error(f"Error fetching user details: {e}")
        print(e)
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

@cache_with_ttl(onboardingResponse_cache, 600)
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

@cache_with_ttl(onboardingResponse_cache, 600)
async def get_appOnboardingResponse_remark(db_x_api_key, userId: str) -> Optional[str]:
    if not session:
        await initialize_http_session()

    url = f"https://api.fithack.ae/v1/onboarding-responses/user/{userId}?includeQuestions=true"
    headers = {
        "accept": "*/*",
        "x-api-key": db_x_api_key
    }

    try:
        async with session.get(url, headers=headers) as response:
            if response.status != 200:
                logger.error(f"Onboarding responses fetch failed: {response.status}")
                return None

            data = await response.json()
            if not data:
                return None

            qa = {}

            for item in data:
                q = item.get("question", {}).get("text")
                ans = item.get("response")
                followups = item.get("followUps")

                if isinstance(ans, list):
                    ans = ", ".join(map(str, ans))

                if followups:
                    followup_text = "; ".join(f"{k}: {v}" for k, v in followups.items())
                    ans = f"{ans} ({followup_text})"

                if q and ans is not None:
                    qa[q] = str(ans)

            sentences = []

            if qa.get("How do you identify yourself?") or qa.get("What’s your age range?"):
                sentences.append(
                    f"The user identifies as {qa.get('How do you identify yourself?', 'unspecified')} "
                    f"and falls within the {qa.get('What’s your age range?', 'unspecified')} age range."
                )

            if qa.get("What’s your cultural or ethnic background?") or qa.get("Where do you currently live?"):
                sentences.append(
                    f"They report a {qa.get('What’s your cultural or ethnic background?', 'unspecified')} background "
                    f"and currently live in {qa.get('Where do you currently live?', 'an unspecified location')}."
                )

            if qa.get("Which best describes your current professional stage?") or qa.get("What’s your current educational background?"):
                sentences.append(
                    f"They are currently {qa.get('Which best describes your current professional stage?', 'in an unspecified work situation')} "
                    f"and have an educational background of {qa.get('What’s your current educational background?', 'unspecified')}."
                )

            if qa.get("How would you describe your body right now?") or qa.get("Which best reflects your current body-related goal?"):
                sentences.append(
                    f"The user describes their body as {qa.get('How would you describe your body right now?', 'unspecified')} "
                    f"and indicates body-related goals focused on {qa.get('Which best reflects your current body-related goal?', 'unspecified')}."
                )

            if qa.get("Do you have any health considerations we should be aware of?"):
                sentences.append(
                    f"They report health considerations including {qa.get('Do you have any health considerations we should be aware of?')}."
                )

            if qa.get("How active is your typical day?") or qa.get("How is your sleep most nights?"):
                sentences.append(
                    f"Their daily activity level is described as {qa.get('How active is your typical day?', 'unspecified')}, "
                    f"with sleep reported as {qa.get('How is your sleep most nights?', 'unspecified')}."
                )

            if qa.get("How stressed do you generally feel?"):
                sentences.append(
                    f"They rate their general stress level as {qa.get('How stressed do you generally feel?')} on a numeric scale."
                )

            if qa.get("Which statements feel true for you?"):
                sentences.append(
                    f"In relation to nutrition and habits, they note patterns such as {qa.get('Which statements feel true for you?')}."
                )

            if qa.get("What usually gets in the way?"):
                sentences.append(
                    f"They identify common obstacles including {qa.get('What usually gets in the way?')}."
                )

            if qa.get("What feels hardest right now?") or qa.get("What are you hoping to improve most?"):
                sentences.append(
                    f"Current challenges include {qa.get('What feels hardest right now?', 'unspecified')}, "
                    f"with a focus on improving {qa.get('What are you hoping to improve most?', 'unspecified')}."
                )

            if qa.get("How ready are you to make changes right now?"):
                sentences.append(
                    f"They describe their current readiness for change as {qa.get('How ready are you to make changes right now?')}."
                )

            if qa.get("Three months from now, what would make you feel this is working?"):
                sentences.append(
                    f"They define short-term success as: {qa.get('Three months from now, what would make you feel this is working?')}."
                )

            return " ".join(sentences)

    except Exception as e:
        logger.error(f"Error fetching onboarding responses: {e}")
        return None
    
@cache_with_ttl(onboardingResponse_cache, 600)
async def get_parceOnboardingResponse_remark(db_x_api_key, userId: str) -> Optional[str]:
    if not session:
        await initialize_http_session()

    url = f"https://api.fithack.ae/v1/parce-onboarding-responses/user/{userId}?includeQuestions=true"
    headers = {
        "accept": "*/*",
        "x-api-key": db_x_api_key
    }

    try:
        async with session.get(url, headers=headers) as response:
            if response.status != 200:
                logger.error(f"Onboarding responses fetch failed: {response.status}")
                return None

            data = await response.json()
            if not data:
                return None

            structured_context = {}

            for item in data:
                question_obj = item.get("question", {})
                category = question_obj.get("category")
                question_text = question_obj.get("text")
                answer = item.get("response")

                if isinstance(answer, list):
                    answer = ", ".join(map(str, answer))

                if category and answer:
                    structured_context[category] = {
                        "question": question_text,
                        "answer": str(answer)
                    }

            template = f"""
                User Psychological Intake Summary:

                Primary Focus:
                The user is currently seeking help primarily with {structured_context.get("Goal", {}).get("answer", "unspecified areas")}.

                Trigger Context:
                These challenges most strongly surface in contexts related to {structured_context.get("Trigger context", {}).get("answer", "unspecified situations")}.

                Support Preference:
                When distressed, they find relief primarily through {structured_context.get("Support style", {}).get("answer", "unspecified coping methods")}.

                Emotional Awareness:
                They report emotional clarity as {structured_context.get("Emotional clarity", {}).get("answer", "unspecified")} and describe emotional intensity as {structured_context.get("Emotional Intensity", {}).get("answer", "unspecified")}.

                Emotional Regulation Pattern:
                After stressful events, recovery typically takes {structured_context.get("Recovery speed", {}).get("answer", "unspecified")}. They replay events {structured_context.get("Rumination / replaying", {}).get("answer", "unspecified")} and describe their inner self-talk as {structured_context.get("Self-talk tone", {}).get("answer", "unspecified")}.

                Sense of Agency:
                In emotionally charged moments, response control feels {structured_context.get("Agency / response control", {}).get("answer", "unspecified")}.

                Boundaries:
                Regarding conversational boundaries, they indicate {structured_context.get("Boundaries", {}).get("answer", "unspecified")}.

                Hope & Change Orientation:
                They currently believe improvement is {structured_context.get("Hope / change readiness", {}).get("answer", "unspecified")}.

                Overall Interpretation:
                This information represents self-reported patterns, preferences, and experiences and should be interpreted contextually when generating insights, support strategies, or conversational responses.
                """
            return " ".join(template.split())

    except Exception as e:
        logger.error(f"Error fetching onboarding responses: {e}")
        return None

@cache_with_ttl(onboardingResponse_cache, 600)
async def get_fitnessAnalytics_remark(db_x_api_key, startDate, endDate, userId: str) -> Optional[str]:
    global session

    if not session:
        await initialize_http_session()

    url = (
        f"https://api.fithack.ae/v1/health-metrics/snapshot/daily"
        f"?startDate={startDate}&endDate={endDate}&userId={userId}"
    )

    headers = {
        "accept": "application/json",
        "x-api-key": db_x_api_key
    }

    try:
        async with session.get(url, headers=headers) as response:
            if response.status != 200:
                logger.error(f"Fitness Analytics snapshot fetch failed: {response.status}")
                return None

            snapshot = await response.json()

            if not snapshot or not isinstance(snapshot, dict):
                logger.error("Snapshot response invalid or empty")
                return None

            archetypes = snapshot.get("archetypes") or {}
            scores = snapshot.get("scores") or {}
            biomarkers = snapshot.get("biomarkers") or {}
            trends = snapshot.get("trends") or {}

            if not (archetypes or scores or biomarkers or trends):
                return ""

            snapshot.setdefault("generatedAt", None)

            snapshot_json = json.dumps(snapshot, indent=2)

            template = f"""
                ================ CLIENT HEALTH CONTEXT ================

                SNAPSHOT_GENERATED_AT: {snapshot.get("generatedAt")}

                You are provided with a structured CLIENT_HEALTH_SNAPSHOT object.

                Interpret all metrics dynamically.
                Do not assume fixed metric names.
                Reason only from provided fields.
                Do not hallucinate missing signals.

                Guidelines:
                - Scores reflect immediate system state.
                - Biomarkers explain measurable contributors.
                - Trends indicate improving, worsening, or stable direction.
                - Archetypes describe longer-term behavioral patterns.
                - If signals conflict, prioritize more recent timestamps.
                - If no metric supports the user's statement, state that data is insufficient.

                When responding:
                - Connect user-reported feelings with measurable signals.
                - Mention time relevance (e.g., "recent weekly sleep score").
                - Avoid deterministic medical claims.
                - Keep tone supportive and evidence-based.

                CLIENT_HEALTH_SNAPSHOT:
                {snapshot_json}
                """

            return template.strip()

    except Exception as e:
        logger.error(f"Error fetching fitness snapshot: {e}")
        return None

async def initialize_conversation(
        parce_chatMode, 
        user_details, 
        user_onboardingResponse_remark,
        user_parceOnboardingResponse_remark, 
        user_fitnessAnalytics_remark,
        session_history_summary: str = "", 
        userId: str = None) -> List[Dict[str, str]]:

    if not user_details:
        user_details = {}

    developer_content = ""    

    real_name = safe_str(user_details.get('name')).title()
    alias_name = stable_user_alias(userId) if userId else "USER_ANON"
    name = alias_name

    print("real_name", real_name)
    print("alias_name", alias_name)
    print("name", name)

    gender = safe_str(user_details.get('gender'))
    city = safe_str(user_details.get('city'))
    weight = safe_str(user_details.get('weight'))
    height = safe_str(user_details.get('height'))

    age = user_details.get('age', '')
    languages = user_details.get('languages', [])
    conditions = user_details.get('conditions', [])
    allergies = user_details.get('allergies', [])
    injuries = user_details.get('injuries', [])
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
    

    if parce_chatMode == "privateConfessionTrue":
        system_content = privateConfession_system_content()
    else:
        system_content, developer_content = quickSupport_system_content(name, age, gender, city, 
                          language_context, health_context, 
                          user_onboardingResponse_remark,
                          user_parceOnboardingResponse_remark,
                          user_fitnessAnalytics_remark,
                          session_history_summary, height, weight)
        
    return [
        {"role": "system", "content": system_content},
        {"role": "developer", "content": developer_content},
    ], alias_name, real_name

async def stream_chatbot_response(
        conversation_history: List[Dict[str, str]],
        websocket,
        client: OpenAI,
        userId: str,
        sessionId: str,
        parce_chatMode: str,
        name_map: Dict[str, str]
    ):
        start_time = time.time()
        full_response = []

        buffer = ""

        MAX_ALIAS_LEN = max(len(alias) for alias in name_map.keys())

        try:
            loop = asyncio.get_event_loop()

            stream = await loop.run_in_executor(
                None,
                lambda: client.chat.completions.create(
                    model="gpt-5.1-2025-11-13",
                    messages=conversation_history,
                    temperature=0.25,
                    top_p=0.85,
                    presence_penalty=0.0,
                    max_completion_tokens=512,
                    stream=True
                )
            )

            first_token_time = None

            for chunk in stream:
                delta = chunk.choices[0].delta
                token = getattr(delta, "content", None)

                if not token:
                    continue

                if first_token_time is None:
                    first_token_time = time.time() - start_time
                    logger.info(f"TTFT: {first_token_time:.2f}s")

                    await websocket.send(json.dumps({
                        "type": "ttft",
                        "userId": userId,
                        "sessionId": sessionId,
                        "parceChatMode": parce_chatMode,
                        "ttftMs": round(first_token_time * 1000, 2)
                    }))

                buffer += token

                for alias, real in name_map.items():
                    buffer = buffer.replace(alias, real)

                if len(buffer) > MAX_ALIAS_LEN:
                    emit = buffer[:-MAX_ALIAS_LEN]
                    buffer = buffer[-MAX_ALIAS_LEN:]

                    full_response.append(emit)

                    await websocket.send(json.dumps({
                        "type": "stream",
                        "userId": userId,
                        "sessionId": sessionId,
                        "parceChatMode": parce_chatMode,
                        "token": emit
                    }))

            if buffer:
                full_response.append(buffer)
                await websocket.send(json.dumps({
                    "type": "stream",
                    "userId": userId,
                    "sessionId": sessionId,
                    "parceChatMode": parce_chatMode,
                    "token": buffer
                }))

            end_time = time.time()
            final_text = "".join(full_response)
            response_time = end_time - start_time

            logger.info(f"Streaming completed in {response_time:.2f}s")

            await websocket.send(json.dumps({
                "type": "stream_end",
                "userId": userId,
                "sessionId": sessionId,
                "parceChatMode": parce_chatMode,
                "fullMessage": final_text,
                "modelResponseTime": response_time
            }))

            return final_text, response_time

        except Exception as e:
            logger.error(f"Streaming error: {e}")
            await websocket.send(json.dumps({
                "type": "error",
                "message": "Streaming failed. Please try again."
            }))
            return "", 0.0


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
            clientUserId = data.get("userId", "91d1e4dc-fcd4-466c-8967-8aa1f066f62b")
            sessionId = data.get("sessionId", "")
            user_input = data.get("message", "").strip()
            parce_chatMode = data.get("parceChatMode", "")

            # startDate, endDate = get_date_range_utc()
            startDate = "2025-11-01"
            endDate = "2025-12-01"
            print("startDate: ", startDate)
            print("endDate: ", endDate)

            if not is_initialized:
                user_details =  user_onboardingResponse_remark = session_history_summary = userId = ""
                if (
                        (clientUserId != "00000000-0000-0000-0000-000000000000" and sessionId != "00000000-0000-0000-0000-000000000000") or
                        (clientUserId != "" and sessionId != "")
                    ):
                    if clientUserId:
                        user_details = await get_user_details(db_x_api_key, clientUserId)
                        user_onboardingResponse_remark = await get_appOnboardingResponse_remark(db_x_api_key, clientUserId)
                        user_parceOnboardingResponse_remark = await get_parceOnboardingResponse_remark(db_x_api_key, clientUserId)
                        user_fitnessAnalytics_remark = await get_fitnessAnalytics_remark(db_x_api_key, startDate, endDate, clientUserId)

                        print("user_fitnessAnalytics_remark: ", user_fitnessAnalytics_remark)

                    if sessionId:
                        history_task = get_session_history(db_x_api_key, sessionId)
                        userId, session_history_summary = await history_task
                    else:
                        history_task = get_user_chat_history(db_x_api_key, clientUserId)
                        session_history_summary = await history_task
                        userId = clientUserId

                conversation_history, alias_name, real_name = await initialize_conversation(
                    parce_chatMode, 
                    user_details, 
                    user_onboardingResponse_remark, 
                    user_parceOnboardingResponse_remark, 
                    user_fitnessAnalytics_remark,
                    session_history_summary, 
                    userId)
                is_initialized = True
                name_map = {
                    alias_name: real_name
                }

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

            chatbot_reply, model_response_time = await stream_chatbot_response(
                conversation_history=conversation_history,
                websocket=websocket,
                client=client,
                userId=userId,
                sessionId=sessionId,
                parce_chatMode=parce_chatMode,
                name_map=name_map
            )
            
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