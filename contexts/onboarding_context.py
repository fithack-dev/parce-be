import logging
from typing import Optional

from contexts.http_session import initialize_http_session, get_session
from utils.cache import cache_with_ttl

logger = logging.getLogger(__name__)

onboarding_cache = {}


@cache_with_ttl(onboarding_cache, 600)
async def get_appOnboardingResponse_remark(db_x_api_key: str, userId: str) -> Optional[str]:
    if not get_session():
        await initialize_http_session()

    url = f"https://api.fithack.ae/v1/onboarding-responses/user/{userId}?includeQuestions=true"
    headers = {
        "accept": "*/*",
        "x-api-key": db_x_api_key
    }

    try:
        async with get_session().get(url, headers=headers) as response:
            if response.status != 200:
                logger.error(f"Onboarding responses fetch failed: {response.status}")
                return None

            data = await response.json()
            if not data:
                return None

            qa = {}

            for item in data:
                q = item.get("question", {}).get("text")
                ans = item.get("response")
                followups = item.get("followUps")

                if isinstance(ans, list):
                    ans = ", ".join(map(str, ans))

                if followups:
                    followup_text = "; ".join(f"{k}: {v}" for k, v in followups.items())
                    ans = f"{ans} ({followup_text})"

                if q and ans is not None:
                    qa[q] = str(ans)

            sentences = []

            if qa.get("How do you identify yourself?") or qa.get("What's your age range?"):
                sentences.append(
                    f"The user identifies as {qa.get('How do you identify yourself?', 'unspecified')} "
                    f"and falls within the {qa.get('What is your age range?', 'unspecified')} age range."
                )

            if qa.get("What's your cultural or ethnic background?") or qa.get("Where do you currently live?"):
                sentences.append(
                    f"They report a {qa.get('What is your cultural or ethnic background?', 'unspecified')} background "
                    f"and currently live in {qa.get('Where do you currently live?', 'an unspecified location')}."
                )

            if qa.get("Which best describes your current professional stage?") or qa.get("What's your current educational background?"):
                sentences.append(
                    f"They are currently {qa.get('Which best describes your current professional stage?', 'in an unspecified work situation')} "
                    f"and have an educational background of {qa.get('What is your current educational background?', 'unspecified')}."
                )

            if qa.get("How would you describe your body right now?") or qa.get("Which best reflects your current body-related goal?"):
                sentences.append(
                    f"The user describes their body as {qa.get('How would you describe your body right now?', 'unspecified')} "
                    f"and indicates body-related goals focused on {qa.get('Which best reflects your current body-related goal?', 'unspecified')}."
                )

            if qa.get("Do you have any health considerations we should be aware of?"):
                sentences.append(
                    f"They report health considerations including {qa.get('Do you have any health considerations we should be aware of?')}."
                )

            if qa.get("How active is your typical day?") or qa.get("How is your sleep most nights?"):
                sentences.append(
                    f"Their daily activity level is described as {qa.get('How active is your typical day?', 'unspecified')}, "
                    f"with sleep reported as {qa.get('How is your sleep most nights?', 'unspecified')}."
                )

            if qa.get("How stressed do you generally feel?"):
                sentences.append(
                    f"They rate their general stress level as {qa.get('How stressed do you generally feel?')} on a numeric scale."
                )

            if qa.get("Which statements feel true for you?"):
                sentences.append(
                    f"In relation to nutrition and habits, they note patterns such as {qa.get('Which statements feel true for you?')}."
                )

            if qa.get("What usually gets in the way?"):
                sentences.append(
                    f"They identify common obstacles including {qa.get('What usually gets in the way?')}."
                )

            if qa.get("What feels hardest right now?") or qa.get("What are you hoping to improve most?"):
                sentences.append(
                    f"Current challenges include {qa.get('What feels hardest right now?', 'unspecified')}, "
                    f"with a focus on improving {qa.get('What are you hoping to improve most?', 'unspecified')}."
                )

            if qa.get("How ready are you to make changes right now?"):
                sentences.append(
                    f"They describe their current readiness for change as {qa.get('How ready are you to make changes right now?')}."
                )

            if qa.get("Three months from now, what would make you feel this is working?"):
                sentences.append(
                    f"They define short-term success as: {qa.get('Three months from now, what would make you feel this is working?')}."
                )

            return " ".join(sentences)

    except Exception as e:
        logger.error(f"Error fetching onboarding responses: {e}")
        return None


@cache_with_ttl(onboarding_cache, 600)
async def get_parceOnboardingResponse_remark(db_x_api_key: str, userId: str) -> Optional[str]:
    if not get_session():
        await initialize_http_session()

    url = f"https://api.fithack.ae/v1/parce-onboarding-responses/user/{userId}?includeQuestions=true"
    headers = {
        "accept": "*/*",
        "x-api-key": db_x_api_key
    }

    try:
        async with get_session().get(url, headers=headers) as response:
            if response.status != 200:
                logger.error(f"Onboarding responses fetch failed: {response.status}")
                return None

            data = await response.json()
            if not data:
                return None

            structured_context = {}

            for item in data:
                question_obj = item.get("question", {})
                category = question_obj.get("category")
                question_text = question_obj.get("text")
                answer = item.get("response")

                if isinstance(answer, list):
                    answer = ", ".join(map(str, answer))

                if category and answer:
                    structured_context[category] = {
                        "question": question_text,
                        "answer": str(answer)
                    }

            template = f"""
                User Psychological Intake Summary:

                Primary Focus:
                The user is currently seeking help primarily with {structured_context.get("Goal", {}).get("answer", "unspecified areas")}.

                Trigger Context:
                These challenges most strongly surface in contexts related to {structured_context.get("Trigger context", {}).get("answer", "unspecified situations")}.

                Support Preference:
                When distressed, they find relief primarily through {structured_context.get("Support style", {}).get("answer", "unspecified coping methods")}.

                Emotional Awareness:
                They report emotional clarity as {structured_context.get("Emotional clarity", {}).get("answer", "unspecified")} and describe emotional intensity as {structured_context.get("Emotional Intensity", {}).get("answer", "unspecified")}.

                Emotional Regulation Pattern:
                After stressful events, recovery typically takes {structured_context.get("Recovery speed", {}).get("answer", "unspecified")}. They replay events {structured_context.get("Rumination / replaying", {}).get("answer", "unspecified")} and describe their inner self-talk as {structured_context.get("Self-talk tone", {}).get("answer", "unspecified")}.

                Sense of Agency:
                In emotionally charged moments, response control feels {structured_context.get("Agency / response control", {}).get("answer", "unspecified")}.

                Boundaries:
                Regarding conversational boundaries, they indicate {structured_context.get("Boundaries", {}).get("answer", "unspecified")}.

                Hope & Change Orientation:
                They currently believe improvement is {structured_context.get("Hope / change readiness", {}).get("answer", "unspecified")}.

                Overall Interpretation:
                This information represents self-reported patterns, preferences, and experiences and should be interpreted contextually when generating insights, support strategies, or conversational responses.
                """
            return " ".join(template.split())

    except Exception as e:
        logger.error(f"Error fetching onboarding responses: {e}")
        return None