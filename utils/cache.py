import time
import logging

logger = logging.getLogger(__name__)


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