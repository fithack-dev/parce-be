import logging
from datetime import datetime
from typing import Optional

from contexts.http_session import initialize_http_session, get_session
from utils.cache import cache_with_ttl

logger = logging.getLogger(__name__)

user_cache = {}


def calculate_age(dob_str: str) -> Optional[int]:
    try:
        dob = datetime.fromisoformat(dob_str.rstrip("Z"))
        today = datetime.today()
        return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    except Exception:
        return None


@cache_with_ttl(user_cache, 300)
async def get_user_details(db_x_api_key: str, clientUserId: str) -> dict:
    if not get_session():
        await initialize_http_session()

    url = f"https://api.fithack.ae/v1/customers/{clientUserId}/profile"
    headers = {
        "accept": "*/*",
        "x-api-key": db_x_api_key
    }

    try:
        async with get_session().get(url, headers=headers) as response:
            if response.status == 200:
                user_profile = await response.json()
                result = {
                    "name": user_profile.get("name"),
                    "gender": user_profile.get("gender"),
                    "weight": user_profile.get("weight"),
                    "height": user_profile.get("height"),
                    "city": user_profile.get("city"),
                    "languages": user_profile.get("languages"),
                    "conditions": user_profile.get("conditions"),
                    "hypertension": user_profile.get("hypertension"),
                    "allergies": user_profile.get("allergies"),
                    "injuries": user_profile.get("injuries"),
                }
                dob = user_profile.get("dateOfBirth")
                result["age"] = calculate_age(dob) if dob else None
                print(result)
                return result
            else:
                logger.error(f"Request failed with status code {response.status}")
                return {}
    except Exception as e:
        logger.error(f"Error fetching user details: {e}")
        print(e)
        return {}