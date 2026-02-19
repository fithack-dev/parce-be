import logging
from typing import Optional, Tuple

from contexts.http_session import initialize_http_session, get_session
from utils.cache import cache_with_ttl

logger = logging.getLogger(__name__)

session_cache = {}


@cache_with_ttl(session_cache, 600)
async def get_session_history(db_x_api_key: str, session_id: str) -> Tuple[Optional[str], str]:
    if not get_session():
        await initialize_http_session()

    url = f"https://api.fithack.ae/v1/chat/history/{session_id}"
    headers = {
        "accept": "*/*",
        "x-api-key": db_x_api_key
    }

    try:
        async with get_session().get(url, headers=headers) as response:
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


@cache_with_ttl(session_cache, 600)
async def get_user_chat_history(db_x_api_key: str, clientUserId: str) -> str:
    if not get_session():
        await initialize_http_session()

    url = f"https://api.fithack.ae/v1/chat/users/{clientUserId}/sessions"
    headers = {
        "accept": "*/*",
        "x-api-key": db_x_api_key
    }

    try:
        async with get_session().get(url, headers=headers) as response:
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