import asyncio
import logging
import os

import websockets

from contexts.http_session import initialize_http_session, cleanup_http_session
from websocket.handler import handle_websocket

logger = logging.getLogger(__name__)


async def start_server():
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