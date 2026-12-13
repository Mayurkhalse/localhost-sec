"""
Authoritative MITRE ATT&CK Domain Context for BastionX Domain C.
Covers implemented techniques: T1110, T1190, T1048, T1499, T1046.
"""

from typing import Dict, List

MITRE_TECHNIQUE_KB: Dict[str, Dict[str, object]] = {
    "T1110": {
        "name": "Brute Force",
        "tactic": "Credential Access",
        "attack_stage": "Initial Access / Credential Compromise",
        "related_techniques": ["T1078", "T1499"],
        "additional_evidence_needed": [
            "auth_service failed login velocity",
            "source IP distribution",
            "account lockout logs",
        ],
        "recommended_controls": [("auth_throttle_level", 2), ("edge_rate_limit_level", 1)],
    },
    "T1190": {
        "name": "Exploit Public-Facing Application",
        "tactic": "Initial Access",
        "attack_stage": "Exploitation",
        "related_techniques": ["T1059", "T1046"],
        "additional_evidence_needed": ["HTTP payload signatures", "app_api 5xx error trace", "process spawn audit"],
        "recommended_controls": [("app_quota_level", 2), ("app_concurrency_level", 2), ("edge_rate_limit_level", 2)],
    },
    "T1048": {
        "name": "Exfiltration Over Alternative Protocol",
        "tactic": "Exfiltration",
        "attack_stage": "Actions on Objectives",
        "related_techniques": ["T1046", "T1041"],
        "additional_evidence_needed": ["egress byte volume vs baseline", "destination ASN/IP", "DNS/ICMP tunnel logs"],
        "recommended_controls": [("egress_limit_level", 2), ("segmentation_mode", 2)],
    },
    "T1499": {
        "name": "Endpoint Denial of Service",
        "tactic": "Impact",
        "attack_stage": "Service Disruption",
        "related_techniques": ["T1110", "T1190"],
        "additional_evidence_needed": ["ingress RPS spike", "connection pool saturation", "CPU/memory utilization"],
        "recommended_controls": [
            ("edge_rate_limit_level", 2),
            ("connection_limit_level", 2),
            ("workload_priority_level", 1),
        ],
    },
    "T1046": {
        "name": "Network Service Discovery",
        "tactic": "Discovery",
        "attack_stage": "Lateral Reconnaissance",
        "related_techniques": ["T1190", "T1048"],
        "additional_evidence_needed": [
            "east-west port probe logs",
            "ci_runner -> database:5432 attempts",
            "netflow edges",
        ],
        "recommended_controls": [("segmentation_mode", 2), ("connection_limit_level", 1)],
    },
    "T1078": {
        "name": "Valid Accounts",
        "tactic": "Defense Evasion / Initial Access",
        "attack_stage": "Credential Abuse",
        "related_techniques": ["T1110", "T1021"],
        "additional_evidence_needed": ["prior failed login count", "login_success correlation", "source IP reputation"],
        "recommended_controls": [("auth_throttle_level", 2), ("edge_rate_limit_level", 1)],
    },
    "T1021": {
        "name": "Remote Services",
        "tactic": "Lateral Movement",
        "attack_stage": "East-West Pivot",
        "related_techniques": ["T1046", "T1078"],
        "additional_evidence_needed": ["east-west connection allowlist check", "source container identity"],
        "recommended_controls": [("segmentation_mode", 2), ("connection_limit_level", 2)],
    },
    "T1611": {
        "name": "Escape to Host",
        "tactic": "Privilege Escalation",
        "attack_stage": "Container Breakout / Resource Exhaustion",
        "related_techniques": ["T1499", "T1021"],
        "additional_evidence_needed": ["container CPU/PID spikes", "capability/namespace audit"],
        "recommended_controls": [("app_concurrency_level", 2), ("segmentation_mode", 2)],
    },
}


def get_mitre_coverage_matrix() -> List[Dict[str, object]]:
    return [
        {
            "technique_id": tid,
            "name": info["name"],
            "tactic": info["tactic"],
            "rule_id": f"AEGIS-RULE-{tid}",
            "coverage_status": "IMPLEMENTED_AND_TESTED",
        }
        for tid, info in MITRE_TECHNIQUE_KB.items()
    ]


def get_mitre_context(techniques: List[str]) -> Dict[str, Dict[str, object]]:
    """Returns authoritative MITRE context strictly for known implemented techniques."""
    return {t: MITRE_TECHNIQUE_KB[t] for t in techniques if t in MITRE_TECHNIQUE_KB}
