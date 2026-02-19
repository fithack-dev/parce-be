import aiohttp

session = None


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


def get_session():
    return session