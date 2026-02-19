import logging
from typing import List, Dict, Optional

from utils.helpers import safe_str, stable_user_alias
from prompts.quickSupport_system_prompt import quickSupport_system_content
from prompts.privateConfession_system_prompt import privateConfession_system_content

logger = logging.getLogger(__name__)


async def initialize_conversation(
        parce_chatMode: str,
        user_details: dict,
        user_onboardingResponse_remark: Optional[str],
        user_parceOnboardingResponse_remark: Optional[str],
        user_fitnessAnalytics_remark: Optional[str],
        session_history_summary: str = "",
        userId: str = None
) -> tuple:

    if not user_details:
        user_details = {}

    developer_content = ""

    real_name = safe_str(user_details.get('name')).title()
    alias_name = stable_user_alias(userId) if userId else "USER_ANON"
    name = alias_name

    print("real_name", real_name)
    print("alias_name", alias_name)
    print("name", name)

    gender = safe_str(user_details.get('gender'))
    city = safe_str(user_details.get('city'))
    weight = safe_str(user_details.get('weight'))
    height = safe_str(user_details.get('height'))

    age = user_details.get('age', '')
    languages = user_details.get('languages', [])
    conditions = user_details.get('conditions', [])
    allergies = user_details.get('allergies', [])
    injuries = user_details.get('injuries', [])
    hypertension = user_details.get('hypertension', 'false')

    if isinstance(languages, list):
        languages = [lang.strip() for lang in languages if lang and lang.strip()]
    else:
        languages = []

    if isinstance(conditions, list):
        conditions = [cond.strip() for cond in conditions if cond and cond.strip() and cond.strip().lower() != 'no']
    else:
        conditions = []

    if isinstance(allergies, list):
        allergies = [allergy.strip() for allergy in allergies if allergy and allergy.strip() and allergy.strip().lower() != 'no']
    else:
        allergies = []

    if isinstance(injuries, list):
        injuries = [injury.strip() for injury in injuries if injury and injury.strip() and injury.strip().lower() != 'no']
    else:
        injuries = []

    health_context = ""
    if conditions:
        health_context += f"Health conditions: {', '.join(conditions)}. "
    if allergies:
        health_context += f"Allergies: {', '.join(allergies)}. "
    if injuries:
        health_context += f"Previous injuries: {', '.join(injuries)}. "
    if hypertension and hypertension.lower() == 'true':
        health_context += "Has hypertension. "

    if not health_context.strip():
        health_context = "No specific health conditions reported. "

    language_context = ""
    if languages:
        if len(languages) > 1:
            language_context = f"Speaks multiple languages: {', '.join(languages)}. Primary: {languages[0]}. "
        else:
            language_context = f"Primary language: {languages[0]}. "
    else:
        language_context = "Language preference not specified. "

    if parce_chatMode == "privateConfessionTrue":
        system_content = privateConfession_system_content()
    else:
        system_content, developer_content = quickSupport_system_content(
            name, age, gender, city,
            language_context, health_context,
            user_onboardingResponse_remark,
            user_parceOnboardingResponse_remark,
            user_fitnessAnalytics_remark,
            session_history_summary, height, weight
        )

    return [
        {"role": "system", "content": system_content},
        {"role": "developer", "content": developer_content},
    ], alias_name, real_name