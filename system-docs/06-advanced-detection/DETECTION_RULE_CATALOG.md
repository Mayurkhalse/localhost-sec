# AEGIS Detection Rule Catalog

| Rule ID | Name | Technique | Severity | Version | Threshold / Condition |
| --- | --- | --- | --- | --- | --- |
| `AEGIS-RULE-T1110` | Brute Force | `T1110` | `high` | `1.0` | `auth_failure_burst` or `failed_logins >= 10` |
| `AEGIS-RULE-T1190` | Exploit Public-Facing App | `T1190` | `critical` | `1.0` | `exploit_attempt` / `sqli_probe` / `rce_payload` or `app_exploit_score >= 0.7` |
| `AEGIS-RULE-T1048` | Exfiltration Over Alt Protocol | `T1048` | `high` | `1.0` | `egress_anomaly` or `egress_mb >= 50.0` |
| `AEGIS-RULE-T1499` | Endpoint Denial of Service | `T1499` | `medium` | `1.0` | `edge_flood` or `rps >= 500.0` |
| `AEGIS-RULE-T1046` | Network Service Discovery | `T1046` | `medium` | `1.0` | `lateral_probe` or `port_scan` |
| `AEGIS-RULE-T1078` | Valid Accounts / Suspicious Login | `T1078` | `high` | `1.0` | `suspicious_login` / `impossible_travel` or `login_success && prior_failed_logins >= 5` |
| `AEGIS-RULE-T1021` | Remote Services / Lateral Conn | `T1021` | `high` | `1.0` | `unusual_internal_conn` / `lateral_movement` or `unauthorized_east_west=true` |
| `AEGIS-RULE-T1611` | Container Escape / Resource Anomaly | `T1611` | `critical` | `1.0` | `container_anomaly` / `container_escape_probe` or `cpu_pct >= 95 && pids_count >= 120` |
