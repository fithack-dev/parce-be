import asyncio
import json
import logging
import time
from typing import List, Dict, Tuple

from openai import OpenAI

import os
from dotenv import load_dotenv

load_dotenv()

OPENAI_MODEL = os.getenv("OPENAI_MODEL")
OPENAI_TEMPERATURE = float(os.getenv("OPENAI_TEMPERATURE"))
OPENAI_TOP_P = float(os.getenv("OPENAI_TOP_P"))
OPENAI_PRESENCE_PENALTY = float(os.getenv("OPENAI_PRESENCE_PENALTY"))
OPENAI_MAX_TOKENS = int(os.getenv("OPENAI_MAX_TOKENS"))

logger = logging.getLogger(__name__)


async def stream_chatbot_response(
        conversation_history: List[Dict[str, str]],
        websocket,
        client: OpenAI,
        userId: str,
        sessionId: str,
        parce_chatMode: str,
        name_map: Dict[str, str]
) -> Tuple[str, float]:
    start_time = time.time()
    full_response = []
    buffer = ""

    MAX_ALIAS_LEN = max(len(alias) for alias in name_map.keys())

    try:
        loop = asyncio.get_event_loop()

        stream = await loop.run_in_executor(
            None,
            lambda: client.chat.completions.create(
                model=OPENAI_MODEL,
                messages=conversation_history,
                temperature=OPENAI_TEMPERATURE,
                top_p=OPENAI_TOP_P,
                presence_penalty=OPENAI_PRESENCE_PENALTY,
                max_completion_tokens=OPENAI_MAX_TOKENS,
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