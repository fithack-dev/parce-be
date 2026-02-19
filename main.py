import asyncio
import logging

from dotenv import load_dotenv
load_dotenv()

from utils.logging_setup import setup_logging
setup_logging()

from websocket.server import start_server

logger = logging.getLogger(__name__)

if __name__ == "__main__":
    try:
        asyncio.run(start_server())
    except KeyboardInterrupt:
        logger.info("\nApplication terminated by user")
    except Exception as e:
        logger.critical(f"Fatal error: {e}")