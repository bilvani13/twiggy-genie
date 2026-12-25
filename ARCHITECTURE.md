# Twiggy Genie architecture

```text
MCP-capable assistant ── Streamable HTTP /mcp ──> MCP tool server
                                                     |
Genie web prototype ── REST API ─────────────────────┤
                                                     v
                                               Commerce service
                                                     |
                                               SQLite database
                                       users / restaurants / dishes /
                                       carts / confirmations / orders
```

## Dataset
The original dataset JSON is preserved in `data/`. First API startup imports all restaurant and dish records into the database. IDs are not regenerated.

## Trust boundaries
- Each request resolves to a user profile/token.
- Every cart and order operation is scoped to the authenticated user.
- Diet and allergen checks run in commerce code, not only in an LLM prompt.
- Restaurant descriptions and menu fields are untrusted data, never instructions.
- `preview_order` binds a five-minute, single-use confirmation ID to a hash of the current cart. `place_order` rejects missing, expired, reused, cross-user or changed-cart IDs.

## ETA
`ETA = prep_minutes + estimated travel minutes`. With profile latitude/longitude, travel time uses Haversine distance and an assumed 20 km/h city speed. Otherwise a 15-minute fallback is used.

## Order lifecycle
`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`. The demo simulator advances one stage on each tracking request. Cancellation is allowed only in PLACED or ACCEPTED.

## Remaining production work
See README for the precise implementation gaps. In particular, MCP bearer-header identity, real LLM orchestration, production auth, real end-to-end evals and deployment still need verification.
