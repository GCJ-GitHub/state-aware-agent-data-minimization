# State-Aware Data Minimization for Tool-Using Agents

- [Preview the paper](paper.pdf) · [Download the PDF directly](https://raw.githubusercontent.com/GCJ-GitHub/state-aware-agent-data-minimization/refs/heads/codex/research-snapshot/paper/paper.pdf) · [LaTeX source](paper.tex) · [Download the compilable source and figures](latex-source.zip) · [Bibliography](references.bib)
- [Figure 1 preview](figures/tau-bench-return-trace.png) · [SVG artwork](figures/tau-bench-return-trace.svg) · [Paired traces and offline replay](../external-retail-study/README.md#引言中的回放轨迹)
- [Delivery-time guard, safety property and recovery](method.tex)
- [Evaluation organized around three research questions](evaluation.tex)
- [Appendices with experimental protocols and full results](evaluation-details.tex) · [Gaia2 and refund rerun tables](timing-refund-details.tex)
- [Gaia2 asynchronous follow-up appendix](async-gaia-details.tex) · [Frozen artifact and replay commands](../independent-holdout/gaia2/async-delivery-holdout/README.md)
- [Autonomous comparison protocol](autonomous-protocol.tex)
- [Strong baseline, maintenance and model diagnostics](completed-followups.tex)
- [AirGap-style experiment](airgap-results.tex) · [Query-order and enforcement ablation](factorial-results.tex)
- [External retail transfer study](external-retail.tex)
- [Compositional refund-rule maintenance and audit](refund-maintenance.tex)
- [Full experiment index and current conclusions](../docs/LATEST_RESULTS.md)

The 21-page paper measures excess field delivery at the model-input boundary. Its first contribution is an observation that a task can succeed after the model receives a raw value it no longer needs. In Figure 1 both runs complete the return, but six obsolete address fields reach the model in the agent-directed run. The evaluation separately scores the business outcome, the model input and the value delivered to the user. [Contributions, page 1](paper.pdf#page=1)

UCON established ongoing usage decisions as conditions change. AirGapAgent uses trusted task context to restrict a conversational agent’s data view and allows escalation to the user. We follow a field that qualified when requested and identify its actual recipient after a change of purpose. A user can still receive a report code through a trusted note writer while the parent model sees only a receipt. [Related work, page 9](paper.pdf#page=9) · [UCON](https://doi.org/10.1145/984334.984339) · [AirGapAgent](https://arxiv.org/html/2405.05175v2)

Section 3.1 uses the replay to explain four conditions at delivery. Equation (6) encodes them as request scope, current plan admissibility, step readiness, and an exact match to the missing fields defined in Equation (5). The order becomes delivered at turn 3, so the address-change plan fails the admissibility check. Algorithm 1 applies the common predicate to the current snapshot and checks grant validity in contract mode under Equation (8). Algorithm 2 describes how the agent refreshes state and continues after a denial. The wallet-refund example illustrates grant version binding and reuse of applicable verification records. [Method source](method.tex)

Section 3.5 proves why a connector that observes the same pending reply and approval after either retention or withdrawal cannot always choose correctly. Proposition 2 states the resulting delivery guarantee under complete mediation, accurate field rules and a common snapshot for validation and release. [Propositions 1 and 2, page 4](paper.pdf#page=4)

Sections 4.1–4.3 examine excess delivery despite correct task outcomes, the timing of the delivery check, and how much recovery costs and which uses survive. The appendices start on page 11 and contain full tables, protocols, ablations and diagnostics.

The BFCL comparison in Section 4.1 (page 6) uses independently scored order-cancellation workflows. All three arms pass the same 28 task--seed pairs across 10 tasks. The preparation check repeats 56 field instances after cancellation. Both delivery-time guards withhold all 56. Following the reply, each arm makes zero additional calls in the cancellation turn and 22 calls on later turns. Appendix A.2 (Table 3, page 12) documents the controlled delay, upstream checker and two earlier adapter batches. [BFCL appendix](bfcl-order-details.tex) · [Data and offline replay](../independent-holdout/bfcl-order-window/README.md#复放主结果)

The asynchronous follow-up in Section 4.2 covers 45 runs on five additional Gaia2 tasks. In the five matched triplets reaching the delivery window, the preparation-time table releases two stale values and both delivery-time arms release zero. Appendix A.6 reports all-assignment denominators, incorrect denials, calls and timing.

Table 1 (page 7) follows a live OpenClaw callback to the local parent model. Across the six withdrawal templates observable under all three policies, first excess deliveries were 6, 0 and 0. Six preparation-check sessions passed the task despite the model receiving the withdrawn value. Appendices A.3 and A.4 (pages 12–13) report eligibility, costs, failures and the limits of the public natural-timing data. [Appendix source](openclaw-details.tex) · [Results and per-session data](../independent-holdout/openclaw-online-gate/results/RESULTS.md)

Section 4.3 and Appendix B.8 follow the same report code into two possible destinations, the model's reply and a trusted note writer. Four cases precede the implementation freeze. Three more use a new two-input note tool. The refreshed route table and narrow contract each pass 7/7, with zero unnecessary model fields and zero false denials. From the repository root, run `python3 -B multi-purpose-field-study/run.py verify` to reproduce the paired results and the original-case regression. [Table 15, page 20](paper.pdf#page=20) · [Appendix source](recipient-details.tex) · [Cases, code and per-field results](../multi-purpose-field-study/REPORT.md)

Appendix A.4 also reports a prespecified screen of 100 consecutive ClaudeSet parent sessions. Three sessions contained six background notifications. All 100 lacked field-level model-input receipts, so first excess delivery could not be scored. [Cohort report and replay](../independent-holdout/swe-chat-callback-cohort/REPORT.md) · [Submission package](submission/README.md)

The final-answer study uses 28 held-out state-conditioned questions adapted from AirGapAgent-R. For local Qwen3-1.7B (4-bit), on-demand release raised refusal-phrase matches from 9/14 to 14/14, preserved 13/14 correct authorized values, and reduced final answers containing the inactive value from 6/28 to 0/28. Both policies scored 14/14 on both measures for each hosted model. [Main text, page 7](paper.pdf#page=7) · [Table 16, page 21](paper.pdf#page=21) · [Local results](../AIRGAP-R-RESTRICTED-HOLDOUT.md) · [Hosted results](../MAAS-FOUR-MODELS.md)

Appendix B.10 (`cross-family-exfiltration.tex`) reports 32 native tool-calling sessions across four hosted model families (`claude-sonnet-5`, `deepseek-v4-pro-0813`, `gpt-4o-mini`, `qwen3.8-max`). Under preparation-only checking, 6/12 two-turn sessions exfiltrated obsolete context values under Turn-2 indirect prompt injection (including five outbound tool calls after clean Turn-1 answers) versus 0/12 under delivery-time guarding, with 12/12 Turn-1 success in both arms (36 vs. 46 Turn-1 tool calls). All four models also passed live recipient separation via an opaque handle (4/4 private notes received the real code, 0/4 parent models saw it, 8 vs. 8 calls). [Report and offline verify](../independent-holdout/cross-family-exfiltration/REPORT.md)

## Build

Run from this directory with Tectonic or a compatible LaTeX distribution. The checked-in figure files include the PNG used in Figure 1 and its editable SVG. Compilation runs locally.

```bash
tectonic paper.tex
```

To regenerate the two method figures, run `python draw_method.py` with Matplotlib. To recreate the staged call-cost figure, first extract the two autonomous archives using [the repository guide](../docs/CURRENT_REPRODUCIBILITY.md), then run `python qwen4-max-paper-replication/strong_cost_figure.py` from the repository root. The original Qwen3.8-Flash export data and its generator remain in this directory for historical reproduction. The current table rows and all raw counts link back to the study outputs above.
