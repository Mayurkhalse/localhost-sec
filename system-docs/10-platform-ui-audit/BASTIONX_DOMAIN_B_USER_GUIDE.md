# BastionX — Domain B: Real Cyber-Range User Guide

## 1. UI Location
- Sidebar -> **Cyber-range** (`CyberRangeView`).
- Requires authentication (`Sign in` form accepts username and password and stores the JWT + user context in `localStorage`).

## 2. User Workflow
1. **Sign In:** Authenticate with a `SECURITY_OPERATOR` or `ADMIN` account (`ANALYST` and `VIEWER` cannot create/start/stop/delete ranges).
2. **Create Range:** Enter a range name (e.g., `ui-audit-range`), select a scenario template (`black_sky` or `held_out_evaluation`), and click **Create Cyber-Range** (`POST /api/v1/cyber-range/create`).
3. **Inspect Topology & Containers:** Expand or view the created range card to inspect its isolated Docker network name (`bastionx-range-<id>`), state (`RUNNING`), container health, and resource limits.
4. **Stop & Cleanup:** Click **Stop** (`POST /api/v1/cyber-range/{id}/stop`) and **Delete** (`DELETE /api/v1/cyber-range/{id}`) to tear down containers and remove the isolated Docker network.

## 3. Isolation & Tenant Ownership
- Each cyber-range runs inside its own internal Docker bridge network with CPU, memory, and PID limits and no external network escape.
- `CyberRange.created_by` records the creator's `user_id`. Multi-tenant routes (`routes_cyber_range.py`) verify active `OrganizationMembership` in `user.tenant_id` before allowing inspect, topology, container, start, stop, or delete operations (`403` on cross-tenant access).
- Verified live in Chromium: `ui-audit-range` created (`200`), observed `RUNNING`, stopped (`200`), and deleted (`200`).
