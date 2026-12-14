# Sprint 08.2 — Redis Cache Cross-Tenant Isolation

## 1. Tenant-Scoped Cache Keys
- `backend/app/intelligence/cache.py` and `backend/app/intelligence/service.py` namespace threat-intelligence cache keys by `(indicator, indicator_type, scope)` across both Redis and the bounded in-memory LRU fallback.
- Cache lookups for one tenant never return cached verdicts stored under another tenant's scope.

## 2. Verification Evidence
- `test_sprint_08_2_redis_cache_cross_tenant_isolation` (`PASSED`): Verified `intel_service.lookup("198.51.100.42", "ip", scope=org_a)` populates `org_a`'s cache entry while `intel_service.cache.get("198.51.100.42", "ip", scope=org_b)` returns `None`.
