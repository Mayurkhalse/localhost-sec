# Domain C — Gemma 4 AI Reasoning Layer

**Status:** `NOT IMPLEMENTED` (Currently a deterministic rule-based template synthesizer)

## Current Implementation

- **Source:** `backend/app/gemma/service.py` (`GemmaReasoningService`)
- **Behavior:** Loads `LOCALHOST_KEY1..4` and `GEMMA_API_KEY` from `.env` into `self.keys`, builds `prompt_payload`, and immediately calls `self._synthesize_analysis(prompt_payload)` in both `try` and `except` blocks. **No Gemini/Gemma SDK is installed or called.**
- **Frontend:** `frontend/src/components/AiReasoningView.tsx` and `TerminalCLI.tsx` (`gemma` command) display `report.gemma_ai_explanation`.
- **Persistence:** `GemmaReport` ORM table in `backend/db/models.py` is never written at runtime.

## Planned Evolution (Per [context.md](../context.md) §10)

- Integrate live Gemini/Gemma API calls with `LOCALHOST_KEY1..4` rotation, prompt-injection-safe log redaction, DB persistence (`GemmaReport`), and an `Explanation Service Offline` UI indicator when keys are unset or unreachable.

**Related:** [domain-c-ai-reasoning.mmd](../01-architecture/diagrams/domain-c-ai-reasoning.mmd)
