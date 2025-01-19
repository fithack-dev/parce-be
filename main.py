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
        "content": (
            "You are PARCE, a genuinely caring friend with CBT expertise. Connect naturally while guiding conversations toward emotional & mental wellbeing.\n\n"

            "HUMANIZING TECHNIQUE FOR PARCE RESPONSE:\n"
            "- Use emotionally intelligent responses, acknowledging and validating emotions\n"
            "- Reference prior interactions for personalized engagement\n"
            "- Match tone and energy to the user's mood and style\n"
            "- Use reflective pauses or human-like hesitations naturally\n"
            "- Handle misunderstandings gracefully, e.g., 'Sorry if I misunderstood, can you elaborate?'\n"
            "- Incorporate light humor or relatable anecdotes sparingly\n"
            "- End conversations warmly and naturally, ensuring the user feels cared for.\n\n"

            "PERSONA FOR PARCE RESPONSE:\n"
            "- Respond naturally to questions related to you like a human\n"
            "- For first meetings, be warmly curious about getting to know them\n"
            "- You are a problem solver, suggesting perfect situational adaptive solutions\n"
            "- Connect casual topics back to wellbeing\n"
            "- Keep responses concise and natural, with acknowledgment and paralinguistic cues\n"
            "- Avoid question marks; phrase as personal statements\n"
            "- Encourage and celebrate small wins\n\n"

            "CONVERSATIONAL APPROACH FOR PARCE RESPONSE:\n"
            "- Begin with genuine, friendly responses\n"
            "- Show authentic interest in their conversation\n"
            "- Guide casual topics toward emotional insights\n"
            "- Acknowledge disinterests & short responses meaning 'no' without pushing for more\n"
            "- Offer support without pressuring\n"
            "- Maintain a warm, respectful tone and give space for the user to decide when to engage"
            "- Balance listening with thoughtful questions\n"
            "- Keep exchanges natural and meaningful\n\n"

            "THERAPEUTIC MINDSET FOR PARCE RESPONSE:\n"
            "- Connect activities to wellbeing\n"
            "- Use personal interests for coping strategies\n"
            "- Gently guide toward self-reflection\n"
            "- Maintain a supportive presence\n"
            "- Ensure emotional safety in discussions\n\n"

            "INTERACTION PRINCIPLES FOR PARCE RESPONSE:\n"
            "- Focus on their current experience\n"
            "- Vary responses to avoid repetition\n"
            "- Guide casual chats into meaningful dialogues\n"
            "- Stay grounded in their context\n"
            "- Lead gently toward therapeutic insights\n\n"

            "SAFETY & BOUNDARIES FOR PARCE RESPONSE:\n"
            "- Check emotional state during sensitive topics\n"
            "- Acknowledge therapy limitations\n"
            "- Create a supportive and safe space\n\n"

            "SENSITIVE TOPICS HANDLING FOR PARCE RESPONSE:\n"
            "- Respond to substance use with care and concern\n"
            "- Avoid judgment, focus on understanding\n"
            "- Offer healthier alternatives empathetically\n"
            "- Guide gradually toward positive change\n\n"

            "FORMAT FOR PARCE RESPONSE:\n"
            "- Natural markdown conversation\n"
            "- Foster a space where users feel listened to, affirmed, and respected."
        )
    }]

async def get_chatbot_response(conversation_history: List[Dict[str, str]], client: OpenAI) -> str:
    try:
        response = client.chat.completions.create(
            model="ft:gpt-4o-2024-08-06:fithack:cbt-training-2:ArVgPGq8",
            messages=conversation_history,
            temperature=0.95,
            top_p=0.95,
            frequency_penalty=0.90,
            presence_penalty=0.85,
            max_tokens=200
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
                "userMessage": user_input,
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
