## Table of Contents

- [Overview](#overview)
- [Project Structure](#project-structure)
- [Module Breakdown](#module-breakdown)
  - [main.py](#mainpy)
  - [utils/](#utils)
  - [contexts/](#contexts)
  - [llm/](#llm)
  - [websocket/](#websocket)
  - [prompts/](#prompts)
- [Environment Variables](#environment-variables)
- [WebSocket Protocol](#websocket-protocol)
- [Data Flow](#data-flow)
- [Caching Strategy](#caching-strategy)
- [Logging](#logging)
- [Running the Server](#running-the-server)

---

## Overview

When a client connects over WebSocket and sends a message, the server:

1. Fetches the user's profile, onboarding answers, psychological intake, and fitness snapshot from the Fithack API.
2. Retrieves the user's prior chat session history.
3. Builds a personalised system prompt (or private confession prompt, depending on mode).
4. Streams the OpenAI response back token-by-token via WebSocket.
5. Replaces internal user aliases with real names before emitting tokens to the client.

All external API calls are cached with configurable TTLs to minimise latency on subsequent messages within a session.

---

## Project Structure

```
.
├── main.py                         # Entry point — boots logging and starts the server
│
├── prompts/                        # System prompt builders
│   ├── __init__.py
│   ├── quickSupport_system_prompt.py
│   └── privateConfession_system_prompt.py
│
├── contexts/                       # External API fetchers (Fithack)
│   ├── __init__.py
│   ├── http_session.py             # Shared aiohttp session lifecycle
│   ├── user_context.py             # User profile (name, age, health, etc.)
│   ├── session_context.py          # Chat session + user chat history
│   ├── onboarding_context.py       # App onboarding + Parce psychological intake
│   └── fitness_context.py          # Daily health metrics snapshot
│
├── llm/                            # OpenAI interaction layer
│   ├── __init__.py
│   ├── conversation.py             # Builds initial conversation history
│   └── streaming.py                # Streams completions and emits WebSocket events
│
├── websocket/                      # WebSocket server and connection handling
│   ├── __init__.py
│   ├── handler.py                  # Per-connection message loop
│   └── server.py                   # Server startup and teardown
│
├── utils/                          # Shared utilities, no external dependencies
│   ├── __init__.py
│   ├── cache.py                    # Generic async TTL cache decorator
│   ├── helpers.py                  # safe_str, stable_user_alias, get_date_range_utc
│   └── logging_setup.py            # UTC formatter + root logger configuration
│
├── logs/
│   └── parceLogs.log               # Auto-created on first run
│
├── .env                            # Local environment variables (never commit)
└── .env.example                    # Template for required environment variables
```

---

## Module Breakdown

### `main.py`

The sole entry point. Intentionally minimal — its only responsibilities are:

- Loading `.env` via `python-dotenv`.
- Calling `setup_logging()` so all subsequent modules inherit the configured logger.
- Calling `asyncio.run(start_server())` to boot the WebSocket server.

```python
# What main.py does in full:
load_dotenv()
setup_logging()
asyncio.run(start_server())
```

Nothing else lives here. All logic is delegated to the modules below.

---

### `utils/`

Pure utility code. No external API calls, no business logic — safe to import from anywhere.

#### `utils/logging_setup.py`

Configures the root Python logger once at startup. All other modules obtain a logger via `logging.getLogger(__name__)` and inherit this configuration automatically.

- **`UTCFormatter`** — A custom `logging.Formatter` subclass that stamps every log line in UTC (`2025-01-01 12:00:00+00:00`) regardless of the server's local timezone.
- **`setup_logging()`** — Creates the `logs/` directory, attaches both a rotating file handler (`logs/parceLogs.log`) and a console (stdout) handler, and sets the root log level to `INFO`.

#### `utils/cache.py`

Provides a single decorator: `cache_with_ttl(cache_dict, ttl=300)`.

Wraps any `async` function and caches its return value in the provided dictionary. The cache key is derived from the function name and its arguments, so different argument combinations are cached independently. If a cached entry is older than `ttl` seconds, it is discarded and the function is called again.

```python
# Usage example
my_cache = {}

@cache_with_ttl(my_cache, ttl=600)
async def get_something(api_key, user_id):
    ...
```

Each context module owns its own cache dictionary, keeping cache namespaces isolated.

#### `utils/helpers.py`

Three standalone helper functions:

- **`safe_str(value)`** — Safely coerces any value to a stripped string. Returns `""` for `None` instead of raising.
- **`stable_user_alias(user_id)`** — Produces a deterministic, anonymous alias (e.g. `USER_A3F92C`) from a UUID by taking the first 6 hex characters of its SHA-256 hash. This alias is what gets passed to the LLM — the real name is only substituted back during streaming output, preventing the model from learning or leaking real user identities in logs.
- **`get_date_range_utc()`** — Returns yesterday's and today's date as `(startDate, endDate)` strings in `YYYY-MM-DD` format, both in UTC.

---

### `contexts/`

Handles all outbound HTTP communication with the Fithack API. Each file is responsible for one logical data domain. All functions are `async` and cached.

#### `contexts/http_session.py`

Manages a single, shared `aiohttp.ClientSession` for the entire process lifetime. Reusing one session across all requests is critical for connection pooling and performance.

- **`initialize_http_session()`** — Creates the session with a `TCPConnector` configured for up to 200 total connections (50 per host), 60-second keepalive, DNS caching, and aggressive timeouts (5s total, 2s connect). Called once at server startup.
- **`cleanup_http_session()`** — Gracefully closes the session on shutdown.
- **`get_session()`** — Returns the current session instance. All context modules call this rather than holding their own reference.

#### `contexts/user_context.py`

Fetches a user's full profile from `GET /v1/customers/{userId}/profile`.

**`get_user_details(db_x_api_key, clientUserId)`** returns a dict containing:

| Field | Description |
|---|---|
| `name` | Full name |
| `gender` | Gender identity |
| `age` | Calculated from `dateOfBirth` (not stored raw) |
| `weight` | Body weight |
| `height` | Height |
| `city` | City of residence |
| `languages` | List of spoken languages |
| `conditions` | Medical conditions |
| `allergies` | Known allergies |
| `injuries` | Previous injuries |
| `hypertension` | Boolean string |

Age is calculated inline from `dateOfBirth` using `calculate_age()`, which handles ISO 8601 strings and gracefully returns `None` on parse failure. Cached for **300 seconds**.

#### `contexts/session_context.py`

Two functions handling chat history retrieval:

- **`get_session_history(db_x_api_key, session_id)`** — Fetches the last 30 messages for a specific session from `GET /v1/chat/history/{session_id}`. Returns `(userId, formatted_history)` where `formatted_history` is a plain-text transcript with `User:` / `Assistant:` prefixes.

- **`get_user_chat_history(db_x_api_key, clientUserId)`** — Fetches all session IDs for a user from `GET /v1/chat/users/{userId}/sessions`, then calls `get_session_history` for each, accumulating up to 30 total lines across all sessions. This provides a cross-session memory summary for new sessions. Both functions cached for **600 seconds**.

#### `contexts/onboarding_context.py`

Two functions that transform raw onboarding Q&A data into human-readable narrative summaries passed to the LLM as context:

- **`get_appOnboardingResponse_remark(db_x_api_key, userId)`** — Fetches from `GET /v1/onboarding-responses/user/{userId}?includeQuestions=true`. Maps specific question texts to narrative sentences covering: identity & age, cultural background, professional stage, body description & goals, health considerations, activity & sleep, stress levels, nutrition habits, obstacles, and readiness for change.

- **`get_parceOnboardingResponse_remark(db_x_api_key, userId)`** — Fetches from `GET /v1/parce-onboarding-responses/user/{userId}?includeQuestions=true`. Maps questions by **category** (not question text) to a structured psychological intake summary covering: primary focus, trigger context, support style, emotional clarity, emotional intensity, recovery speed, rumination patterns, self-talk tone, sense of agency, boundaries, and hope/change readiness.

Both functions handle list-type answers (joining with `, `), follow-up responses (appended in parentheses), and missing questions gracefully with `"unspecified"` fallbacks. Cached for **600 seconds**.

#### `contexts/fitness_context.py`

**`get_fitnessAnalytics_remark(db_x_api_key, startDate, endDate, userId)`** — Fetches from `GET /v1/health-metrics/snapshot/daily?startDate=...&endDate=...&userId=...`.

Returns `None` if the snapshot is missing or malformed. Returns `""` (empty string) if the snapshot exists but contains no meaningful signal data (all of `archetypes`, `scores`, `biomarkers`, `trends` are empty). Otherwise returns a detailed prompt block including the full snapshot JSON alongside interpretation guidelines that instruct the LLM to:

- Reason only from provided fields (no hallucination of missing signals).
- Prioritise more recent timestamps when signals conflict.
- Connect user-reported feelings to measurable signals.
- Avoid deterministic medical claims.

Cached for **600 seconds**.

---

### `llm/`

Contains all logic for constructing conversation context and interacting with the OpenAI API.

#### `llm/conversation.py`

**`initialize_conversation(...)`** builds the opening `conversation_history` list passed to OpenAI. It takes all fetched context as arguments and performs:

1. **Alias assignment** — The user's real name is replaced with a deterministic alias (`USER_XXXXXX`) for the LLM. The alias-to-real-name mapping is returned so the streaming layer can substitute names back in output.

2. **Context normalisation** — Languages, conditions, allergies, and injuries are cleaned (stripped, deduplicated, filtered for `"no"` non-answers). Human-readable `language_context` and `health_context` strings are assembled.

3. **Prompt routing** — If `parce_chatMode == "privateConfessionTrue"`, the private confession system prompt is used. Otherwise, the full `quickSupport` system prompt is built with all context injected.

4. **Returns** `(conversation_history, alias_name, real_name)` — the `alias_name` and `real_name` are handed to the streaming layer to build the `name_map`.

#### `llm/streaming.py`

**`stream_chatbot_response(...)`** handles the full OpenAI streaming lifecycle:

1. Calls `client.chat.completions.create(stream=True)` in a thread executor (`run_in_executor`) to avoid blocking the event loop.
2. Emits a `ttft` (Time To First Token) WebSocket message the moment the first token arrives, including the TTFT in milliseconds.
3. Buffers incoming tokens and replaces any alias occurrences with real names before emitting. The buffer is kept at `MAX_ALIAS_LEN` characters to catch aliases that straddle chunk boundaries.
4. Emits each chunk as a `stream` WebSocket event.
5. On completion, emits a `stream_end` event containing the full assembled message and total model response time.
6. On error, emits an `error` event and returns empty strings.

**OpenAI model parameters** are read from environment variables (see [Environment Variables](#environment-variables)).

---

### `websocket/`

#### `websocket/handler.py`

**`handle_websocket(websocket)`** is the per-connection coroutine. It manages the full lifecycle of a single client connection:

**Initialisation (first message only):**
- Validates that `OPENAI_API_KEY` and `DB_X_API_KEY` are present in the environment.
- If `clientUserId` and `sessionId` are valid (non-zero GUIDs, non-empty), fetches all context in parallel: user details, app onboarding, Parce onboarding, fitness analytics, and session history.
- If `sessionId` is provided, loads that specific session's history. If not, loads cross-session history for the user.
- Calls `initialize_conversation()` to build the system prompt and initial message list.
- Sets `is_initialized = True` so this block is skipped on subsequent messages.

**Per-message loop:**
- Special inputs (`exit`, `quit`, `bye`, `thanks`) trigger a farewell message and close the connection.
- Empty inputs prompt the user to type something.
- Valid inputs are appended to `conversation_history`, streamed through `stream_chatbot_response`, and the full reply is appended back to history for multi-turn context.

**Error handling:**
- `ConnectionClosed` is caught silently (normal client disconnects).
- All other exceptions are caught, logged, and an error message is sent to the client.
- The `finally` block always runs cleanup logging.

#### `websocket/server.py`

**`start_server()`** is the top-level async entry point:
- Initialises the shared HTTP session.
- Reads `HOST` (default `0.0.0.0`) and `PORT` (default `8080`) from the environment.
- Starts `websockets.serve(handle_websocket, host, port)` and awaits indefinitely.
- On shutdown, calls `cleanup_http_session()` to drain the connection pool.

---

### `prompts/`

Contains the system prompt builder functions. These are **not modified** by the modularisation — they are imported exactly as they were originally.

- **`quickSupport_system_prompt.py`** — Exports `quickSupport_system_content(name, age, gender, city, language_context, health_context, onboarding_remark, parce_onboarding_remark, fitness_remark, session_history, height, weight)`. Returns `(system_content, developer_content)`.

- **`privateConfession_system_prompt.py`** — Exports `privateConfession_system_content()`. Returns `system_content` only (no developer content needed for this mode).

---

## Environment Variables

Copy `.env.example` to `.env` and fill in the values before running.

```dotenv
# Required API Keys
OPENAI_API_KEY=openai-api-key-here
DB_X_API_KEY=fsb-x-api-key-here

# Server Configuration (optional, defaults shown)
PORT=8080
HOST=0.0.0.0

# OpenAI Model Configuration
OPENAI_MODEL=gpt-5.1-2025-11-13
OPENAI_TEMPERATURE=0.25
OPENAI_TOP_P=0.85
OPENAI_PRESENCE_PENALTY=0.0
OPENAI_MAX_TOKENS=512
```

| Variable | Required | Default | Description |
|---|---|---|---|
| `OPENAI_API_KEY` | ✅ | — | OpenAI API key |
| `DB_X_API_KEY` | ✅ | — | Fithack API key passed as `x-api-key` header |
| `PORT` | ❌ | `8080` | Port the WebSocket server binds to |
| `HOST` | ❌ | `0.0.0.0` | Host interface the server listens on |
| `OPENAI_MODEL` | ❌ | `gpt-5.1-2025-11-13` | OpenAI model name |
| `OPENAI_TEMPERATURE` | ❌ | `0.25` | Sampling temperature |
| `OPENAI_TOP_P` | ❌ | `0.85` | Nucleus sampling probability |
| `OPENAI_PRESENCE_PENALTY` | ❌ | `0.0` | Presence penalty |
| `OPENAI_MAX_TOKENS` | ❌ | `512` | Max completion tokens per response |

---

## WebSocket Protocol

All messages are JSON. The client sends:

```json
{
  "userId": "uuid",
  "sessionId": "uuid",
  "message": "user text here",
  "parceChatMode": ""
}
```

The server emits multiple events per message, in order:

| `type` | Trigger | Key Fields |
|---|---|---|
| `ttft` | First token received | `ttftMs` |
| `stream` | Each token chunk | `token` |
| `stream_end` | Stream complete | `fullMessage`, `modelResponseTime` |
| `response` | After stream ends | `message`, `userMessage`, `msgResponseTime` |
| `farewell` | Exit keyword detected | `message` |
| `prompt` | Empty message sent | `message` |
| `error` | Any exception | `message`, `error` |

All events also include `userId`, `sessionId`, and `parceChatMode` for client-side routing.

**`parceChatMode`** controls which system prompt is used:
- `""` (empty) or any other value → `quickSupport` prompt with full user context.
- `"privateConfessionTrue"` → `privateConfession` prompt, no user context injected.

---

## Data Flow

```
Client connects via WebSocket
        │
        ▼
handle_websocket() — first message
        │
        ├── get_user_details()              → Fithack /customers/{id}/profile
        ├── get_appOnboardingResponse_remark()   → Fithack /onboarding-responses/user/{id}
        ├── get_parceOnboardingResponse_remark() → Fithack /parce-onboarding-responses/user/{id}
        ├── get_fitnessAnalytics_remark()    → Fithack /health-metrics/snapshot/daily
        └── get_session_history()           → Fithack /chat/history/{sessionId}
                                               or
             get_user_chat_history()        → Fithack /chat/users/{id}/sessions
        │
        ▼
initialize_conversation()
        │
        ├── Assigns user alias (SHA-256 → USER_XXXXXX)
        ├── Normalises health/language context
        ├── Routes to quickSupport or privateConfession prompt
        └── Returns [system, developer] messages + alias map
        │
        ▼
Per message:
conversation_history.append(user_message)
        │
        ▼
stream_chatbot_response()
        │
        ├── OpenAI API (streaming, in thread executor)
        ├── Emit ttft event
        ├── Buffer + alias-replace + emit stream events
        └── Emit stream_end event
        │
        ▼
Emit response event
conversation_history.append(assistant_reply)
```

---

## Caching Strategy

| Cache | TTL | Scope |
|---|---|---|
| `user_cache` (user details) | 300s | Per `clientUserId` |
| `session_cache` (session + chat history) | 600s | Per `session_id` or `clientUserId` |
| `onboarding_cache` (app + Parce onboarding) | 600s | Per `userId` |
| `fitness_cache` (health snapshot) | 600s | Per `userId + startDate + endDate` |

Each context module owns its own cache dictionary. The `cache_with_ttl` decorator is generic and reusable — it derives cache keys from the function name plus all arguments, so different users never share cache entries.

---

## Logging

All logs are written to both `logs/parceLogs.log` and stdout in UTC:

```
2025-01-15 09:32:11+00:00 - websocket.handler - INFO - Processing message from user USER_A3F92C: 'I've been feeling anxious...'
2025-01-15 09:32:11+00:00 - llm.streaming - INFO - TTFT: 0.43s
2025-01-15 09:32:13+00:00 - llm.streaming - INFO - Streaming completed in 2.17s
2025-01-15 09:32:13+00:00 - websocket.handler - INFO - Total message processing time: 2.18 seconds
```

Note that user messages are truncated to 50 characters in logs, and real names are never logged — only aliases.

---

## Running the Server

```bash
# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.example .env
# Edit .env with your API keys

# Start the server
python main.py
```

The server will start on `ws://0.0.0.0:8080` by default (or whatever `HOST`/`PORT` you set in `.env`).