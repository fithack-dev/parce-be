import json
import logging
import os
import time

import websockets
from openai import OpenAI

from contexts import (
    get_user_details,
    get_session_history,
    get_user_chat_history,
    get_appOnboardingResponse_remark,
    get_parceOnboardingResponse_remark,
    get_fitnessAnalytics_remark,
)
from llm import initialize_conversation, stream_chatbot_response

logger = logging.getLogger(__name__)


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
    user_input = ""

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
                user_details = user_onboardingResponse_remark = session_history_summary = userId = ""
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
                    userId
                )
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