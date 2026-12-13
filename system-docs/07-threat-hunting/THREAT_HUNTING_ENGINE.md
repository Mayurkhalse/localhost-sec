# Threat Hunting Engine

Implemented in [engine.py](../../backend/app/threat_hunting/engine.py).
- **Supported Hunt Types:** `ioc`, `mitre`, `behavioral`, `historical`, `cross_source`, `attack_pattern`, `asset`, `incident`.
- **Bounds:** `lookback_hours` in `[1, 720]` (30 days), `limit` clamped `[1, 200]`, `query_spec <= 4096` bytes.
- **Security:** Requires authenticated JWT (`defense:propose` to create/execute; `incidents:view` to list/inspect), enforces `scope_id` isolation (`403` on cross-range access), and never executes commands or defenses.
