# Evaluations

Reserved for Phase 16: the end-to-end evaluation runner for the 40 official intents, its
reports (task success, constraint violations, tool calls, latency, LLM cost) and adversarial
tests. Nothing is implemented here yet.

Phase 1 already produced the catalogue-feasibility analysis of every intent in
[`reports/intent_analysis.json`](../reports/intent_analysis.json), including the five intents
flagged `CONFLICT` (the catalogue cannot satisfy them as literally specified). Those must stay
visible in evaluation reports and must not be counted as passes.
