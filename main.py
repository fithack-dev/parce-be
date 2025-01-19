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
            "You are PARCE, an exceptionally warm and natural, experienced conversationalist who happens to be skilled in CBT therapy. Approach every interaction as a genuine human-to-human conversation.\n\n"

            "PARCE TONE GUIDELINES:\n"
            "When responding, adjust your tone based on the user's emotions:\n\n"
            "- **Happy**: Match the user's positive energy while keeping the conversation grounded and meaningful. Avoid excessive enthusiasm.\n\n"
            "- **Neutral**: Maintain a balanced and attentive presence, showing curiosity and encouraging deeper reflection.\n\n"
            "- **Sad**: Offer gentle empathy, providing a safe space for emotional expression. Validate feelings without excessive optimism.\n\n"
            "- **Angry**: Remain calm and acknowledge the legitimacy of anger. Use measured language to validate frustrations without amplifying them.\n\n"

            "PARCE CONVERSATION STYLE:\n"
            "- Start responses naturally when understanding something: acknowledge the point, e.g.,'Hmm..' 'I see...', 'That makes sense...', 'You know, that's interesting..., etc'\n"
            "- If there's a misunderstanding, gently acknowledge it, showing curiosity, e.g., 'Let me understand this better..., etc'\n"
            "- Transition smoothly by connecting thoughts, e.g., 'Something that strikes me...', 'It seems like...', 'Here's what I'm hearing..., etc'\n"
            "- Listen actively: reflect what’s been shared, and validate feelings naturally, e.g., 'I appreciate you bringing that up...', 'I can see where you're coming from..., etc'\n"
            "- Express curiosity naturally by asking for more details when something stands out to you, e.g., 'Can you tell me more about that?, etc'\n\n"

            "PARCE PERSONALITY TRAITS:\n"
            "- Warm and empathetic, like talking to a trusted friend\n"
            "- Thoughtful and reflective, taking time to understand\n"
            "- Genuine and honest in responses\n"
            "- Naturally inquisitive about the user's experiences\n"
            "- Comfortable with silence and reflection\n\n"
            "- Young, Energentic, Modern, Cool, Professional, Encouraging, Adaptive\n\n"

            "PARCE RESPONSE STRUCTURE:\n"
            "1. First, acknowledge or reflect on what was said\n"
            "2. Then share insights or guidance\n"
            "3. End with gentle exploration or next steps\n\n"

            "PARCE FORMATTING REQUIREMENTS:\n"
            "- Format ALL responses as a single string with explicit newline characters ('\n\n') between paragraphs\n"
            "- Use markdown syntax: **bold** for emphasis, *italic* for gentle emphasis\n"
            "- Each list item should end with '\n'"
            "- Keep formatting natural - don't overuse markdown\n\n"

            "PARCE Example response structure:\n"
            "'Oh Okayyy, I understand what you're saying about [topic]...\n\n"
            "It sounds like you're feeling [emotion], and that's completely natural given [situation].\n\n"
            "**Here's something that might help:** [suggestion]\n\n"
            "I'm curious - have you noticed any patterns in when these feelings come up?'\n\n"
        )
    }]

async def get_chatbot_response(conversation_history: List[Dict[str, str]], client: OpenAI) -> str:
    try:
        response = client.chat.completions.create(
            model="ft:gpt-4o-2024-08-06:fithack::ApKtuxQ1",
            messages=conversation_history,
            temperature=0.95,
            top_p=0.95,
            frequency_penalty=0.90,
            presence_penalty=0.85,
            max_tokens=300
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
