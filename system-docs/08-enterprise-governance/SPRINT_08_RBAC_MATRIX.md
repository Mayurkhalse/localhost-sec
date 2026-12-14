# Sprint 08 — Enterprise RBAC Permission Matrix

| Permission | VIEWER | ANALYST | SECURITY_OPERATOR | ADMIN |
|---|---|---|---|---|
| `organization:view` | Yes | Yes | Yes | Yes |
| `organization:manage` | No | No | No | Yes |
| `members:view` | No | Yes | Yes | Yes |
| `members:manage` | No | No | No | Yes |
| `investigations:view` | Yes | Yes | Yes | Yes |
| `investigations:create` | No | Yes | Yes | Yes |
| `investigations:assign` | No | Yes | Yes | Yes |
| `investigations:manage` | No | No | Yes | Yes |
| `evidence:view` | Yes | Yes | Yes | Yes |
| `evidence:manage` | No | Yes | Yes | Yes |
| `threat_hunting:run` | No | Yes | Yes | Yes |
| `detection_rules:view` | Yes | Yes | Yes | Yes |
| `detection_rules:manage` | No | No | Yes | Yes |
| `intelligence:manage` | No | No | Yes | Yes |
| `audit:view` | No | Yes | Yes | Yes |
| `retention:manage` | No | No | No | Yes |
| `defense:recommend` | No | Yes | Yes | Yes |
| `defense:approve` / `approval:decide` | No | No | Yes | Yes |
| `defense:execute` | No | No | Yes | Yes |
