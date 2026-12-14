# Defense Strategy Evaluation

## Purpose

`DefenseStrategyEvaluator` (`backend/app/autonomous/strategy_evaluator.py`) evaluates and ranks candidate 8-head defensive action vectors against DDPS Ω1–Ω5 and Domain A `EvaluationResult` records without executing any defense action or mutating `.pt` model checkpoints.

## Evaluation Dimensions

For each candidate strategy (`conservative_rate_limit`, `balanced_ddps_containment`, `strict_isolation_quarantine`, or custom input):

- **DDPS Validation:** Calls `DynamicDefensivePolicyStack().validate_action(proposed_action=..., current_state={"tier": 0})` and records `ddps_allowed` and `ddps_reasons`.
- **Expected Effectiveness & Residual Risk:** Informed by matching `EvaluationResult` records (`EvaluationResult.computed_at` descending) for the incident's MITRE technique, or bounded baseline heuristics when none exist (disclosed in `limitations`).
- **Operational Impact & Resource Cost:** Quantified on `[0.0, 1.0]` so analysts can compare containment strength against service disruption.
- **Human Approval Flag:** `recommended_approval_required` remains `True`.

## Endpoints

- `POST /api/v1/autonomous/strategies/evaluate` (`defense:propose`)
- `GET /api/v1/autonomous/strategies?limit=25` (`incidents:view`)
