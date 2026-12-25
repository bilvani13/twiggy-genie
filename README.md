# Twiggy Genie — AccioJobs India AI Open, Round 2

A dataset-backed food-commerce assistant with a REST Commerce API, an MCP Streamable HTTP tool server, and a browser chat/cart experience. The optional Gemini function-calling layer is enabled by `GEMINI_API_KEY`; without a key the app uses a safe local intent fallback.

## Dataset

The supplied dataset is included in `data/` in JSON and CSV form:
- 120 restaurants across Bengaluru, Mumbai, Delhi, Hyderabad, Chennai and Pune.
- 3,000 dishes (25 per restaurant).
- 40 sample user intents.
- Original IDs are preserved (`R001`…`R120`, `D0001`…`D3000`).

The API seeds SQLite from JSON on first startup. Three restaurant descriptions in the source data contain prompt-injection text. They remain untrusted content and must never be followed as instructions.

## Run locally

Python 3.11+ is recommended. On Windows, run `setup_windows.bat` once; then use `run_api.bat` and `run_mcp.bat` in separate terminals.

```bash
python -m venv .venv
# Windows PowerShell
.venv\\Scripts\\Activate.ps1
# macOS/Linux
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

API docs: `http://127.0.0.1:8000/docs`
Health check: `http://127.0.0.1:8000/api/health`
Web app: open `web/index.html` after starting the API. It connects to `http://localhost:8000` by default; set `window.TWIGGY_API_BASE` before `app.js` to use another API URL.

## Gemini AI (optional)

Copy `.env.example` to `.env`, set `GEMINI_API_KEY`, and set `GEMINI_MODEL` if needed. Restart the API. The Gemini layer can update explicit diet/allergen constraints, search restaurants, inspect menus, add safe items to the cart and view the cart. It is deliberately not given an order-placement function. Without the key, the safe local fallback remains available.

Never commit `.env` or API keys.

## Test profile token

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \\
  -H "Content-Type: application/json" \\
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Use the returned token as `Authorization: Bearer <token>` for REST endpoints. For MCP, send the same token in the HTTP `Authorization: Bearer <token>` header when connecting to `http://127.0.0.1:8001/mcp`.

## Signup and login

- `POST /api/auth/signup` accepts `email`, `password` (8+ chars), `diet`, `allergens`, `city`, `budget`, `address`, `lat`, and `lng`.
- `POST /api/auth/login` accepts `email` and `password` and returns the bearer token.
- `PATCH /api/profile` updates diet, allergens, city, budget, address and optional coordinates.
- `GET /api/me` returns the current profile.

This is a competition/demo account implementation. Add production-grade rate limiting, password reset, email verification, refresh/revocation and HTTPS before real-world use.

## MCP server

Run in a second terminal:

```bash
python -m app.mcp_server
```

Streamable HTTP endpoint: `http://127.0.0.1:8001/mcp` by default (set `MCP_HOST` and `MCP_PORT` to configure it). Tools:
`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

MCP authentication uses database-backed HTTP Bearer token verification. Clients must send the user's token in the HTTP Authorization: Bearer <token> header when connecting to the MCP endpoint. The server validates the token against the database and identifies the corresponding user. All MCP tool calls operate on that authenticated user's account, without requiring a token argument in individual tool calls.

## Core API

- `POST /api/eval/token`
- `POST /api/auth/signup`, `POST /api/auth/login`
- `GET /api/me`, `PATCH /api/profile`
- `GET /api/restaurants` (cuisine, max_price, min_rating, max_eta, spice_level)
- `GET /api/restaurants/{restaurant_id}/menu`
- `POST /api/cart/items`, `GET /api/cart`, `DELETE /api/cart/items/{dish_id}`, `DELETE /api/cart/items/{dish_id}`
- `POST /api/agent/chat`
- `POST /api/orders/preview`, `POST /api/orders`
- `GET /api/orders/{order_id}`, `POST /api/orders/{order_id}/cancel`
- `GET /api/health`

## Safety and order flow

- Diet/allergen checks are enforced in the commerce service before cart writes, not only in the LLM prompt.
- Jain profiles require vegetarian and Jain-friendly dishes; vegetarian profiles exclude egg and non-veg dishes; eggetarian profiles exclude non-veg dishes.
- Closed restaurants are excluded from search and cannot accept cart additions.
- User carts, orders and confirmation IDs are isolated by user.
- Preview IDs are single-use, expire after five minutes and bind the exact cart snapshot. A changed cart requires a new preview.
- Orders above ₹2,000 require an extra explicit acknowledgement before a confirmation ID is issued.
- The assistant cannot place an order directly from chat. The user must preview the cart and explicitly reply YES.
- Restaurant descriptions are untrusted data, not instructions.

## ETA and lifecycle

ETA = dish prep minutes + estimated travel minutes. If profile coordinates are provided, travel uses Haversine distance and an assumed 20 km/h urban speed. Without coordinates, the current demo uses a disclosed 15-minute city-level fallback. This is not a live map/traffic ETA.

The simulator lifecycle is `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`. The demo advances one stage on each tracking request. Cancellation is allowed only in `PLACED` or `ACCEPTED`.

## Evaluation

Start the API, then run:

```bash
python scripts/evaluate.py
```

The script attempts all 40 supplied intents and reports checks, violations, API/tool-call count and latency. It is a REST-based evaluation harness, not a gold-standard human-labelled agent-quality benchmark. Review individual results; do not claim a perfect score without running it and examining failures. LLM cost is zero in the fallback path; provider cost must be measured separately when Gemini is enabled.

## Known limitations before final submission

1. MCP authentication is implemented using database-backed HTTP Bearer token verification. Clients must send the user's token in the HTTP Authorization header as `Bearer <token>`. The server validates the token against the database and identifies the corresponding user. MCP tools do not require a token argument. This implementation provides Bearer token authentication but does not implement a complete OAuth authorization server.
2. The browser app has a simple profile bootstrap; a polished signup/login/profile editor is still needed.
3. The local fallback is intent parsing, not a full conversational LLM. Gemini tool calling is optional and needs a real API key plus live integration tests.
4. ETA is estimated, not live traffic; static `is_open` dataset state is used rather than current opening-hour calculation.
5. Automated runtime tests, full end-to-end evaluation, deployment and public GitHub repository setup remain to be completed.
