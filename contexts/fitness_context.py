import json
import logging
from typing import Optional

from contexts.http_session import initialize_http_session, get_session
from utils.cache import cache_with_ttl

logger = logging.getLogger(__name__)

fitness_cache = {}


@cache_with_ttl(fitness_cache, 600)
async def get_fitnessAnalytics_remark(db_x_api_key: str, startDate: str, endDate: str, userId: str) -> Optional[str]:
    if not get_session():
        await initialize_http_session()

    url = (
        f"https://api.fithack.ae/v1/health-metrics/snapshot/daily"
        f"?startDate={startDate}&endDate={endDate}&userId={userId}"
    )

    headers = {
        "accept": "application/json",
        "x-api-key": db_x_api_key
    }

    try:
        async with get_session().get(url, headers=headers) as response:
            if response.status != 200:
                logger.error(f"Fitness Analytics snapshot fetch failed: {response.status}")
                return None

            snapshot = await response.json()

            if not snapshot or not isinstance(snapshot, dict):
                logger.error("Snapshot response invalid or empty")
                return None

            archetypes = snapshot.get("archetypes") or {}
            scores = snapshot.get("scores") or {}
            biomarkers = snapshot.get("biomarkers") or {}
            trends = snapshot.get("trends") or {}

            if not (archetypes or scores or biomarkers or trends):
                return ""

            snapshot.setdefault("generatedAt", None)

            snapshot_json = json.dumps(snapshot, indent=2)

            template = f"""
                ================ CLIENT HEALTH CONTEXT ================

                SNAPSHOT_GENERATED_AT: {snapshot.get("generatedAt")}

                You are provided with a structured CLIENT_HEALTH_SNAPSHOT object.

                Interpret all metrics dynamically.
                Do not assume fixed metric names.
                Reason only from provided fields.
                Do not hallucinate missing signals.

                Guidelines:
                - Scores reflect immediate system state.
                - Biomarkers explain measurable contributors.
                - Trends indicate improving, worsening, or stable direction.
                - Archetypes describe longer-term behavioral patterns.
                - If signals conflict, prioritize more recent timestamps.
                - If no metric supports the user's statement, state that data is insufficient.

                When responding:
                - Connect user-reported feelings with measurable signals.
                - Mention time relevance (e.g., "recent weekly sleep score").
                - Avoid deterministic medical claims.
                - Keep tone supportive and evidence-based.

                CLIENT_HEALTH_SNAPSHOT:
                {snapshot_json}
                """

            return template.strip()

    except Exception as e:
        logger.error(f"Error fetching fitness snapshot: {e}")
        return None