# main.py
import os
from typing import List, Dict
import websockets
import asyncio
import json
from openai import OpenAI

def initialize_conversation() -> List[Dict[str, str]]:
    return [{
        "role": "system",
        "content": "You are a parce skilled in Cognitive Behavioral Therapy (CBT). "
                  "Respond empathetically and provide actionable advice."
    }]

async def get_chatbot_response(conversation_history: List[Dict[str, str]], client: OpenAI) -> str:
    try:
        response = client.chat.completions.create(
            model="ft:gpt-4o-2024-08-06:fithack::ApKtuxQ1",
            messages=conversation_history
        )
        return response.choices[0].message.content
    except Exception as e:
        print(f"\nError occurred: {str(e)}")
        return "I apologize, but I encountered an issue. Please try again."

async def handle_websocket(websocket):
    try:
        api_key = os.getenv('OPENAI_API_KEY')
        if not api_key:
            raise ValueError("OPENAI_API_KEY environment variable not set")

        client = OpenAI(api_key=api_key)
    except Exception as e:
        await websocket.send(json.dumps({
            "error": f"Error initializing OpenAI client: {str(e)}"
        }))
        return

    conversation_history = initialize_conversation()

    try:
        async for message in websocket:
            data = json.loads(message)
            user_input = data.get("message", "").strip()

            if user_input.lower() in ['exit', 'quit', 'bye']:
                await websocket.send(json.dumps({
                    "message": "Thank you for sharing. Take care!",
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

            chatbot_reply = await get_chatbot_response(conversation_history, client)
            await websocket.send(json.dumps({
                "message": chatbot_reply,
                "type": "response"
            }))

            conversation_history.append({"role": "assistant", "content": chatbot_reply})

    except websockets.exceptions.ConnectionClosed:
        print("Client disconnected")
    except Exception as e:
        print(f"Error: {str(e)}")

async def start_server():
    port = int(os.getenv('PORT', '8080'))
    async with websockets.serve(handle_websocket, '0.0.0.0', port):
        print(f"WebSocket server started on port {port}")
        await asyncio.Future()

if __name__ == "__main__":
    asyncio.run(start_server())
