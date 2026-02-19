import hashlib
from datetime import datetime, timedelta, timezone
from typing import Optional


def safe_str(value: Optional[str]) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        return str(value)
    return value.strip()


def stable_user_alias(user_id: str) -> str:
    digest = hashlib.sha256(user_id.encode()).hexdigest()[:6]
    return f"USER_{digest.upper()}"


def get_date_range_utc():
    today_utc = datetime.now(timezone.utc).date()
    yesterday_utc = today_utc - timedelta(days=1)

    startDate = yesterday_utc.strftime("%Y-%m-%d")
    endDate = today_utc.strftime("%Y-%m-%d")

    return startDate, endDate