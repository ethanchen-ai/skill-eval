# Evaluation Modes: Quick vs. Full

`skill-eval` supports two evaluation modes within a single skill: **Quick Evaluation** (default) and **Full Evaluation** (opt-in).

## Mode Comparison

| Aspect | Quick Evaluation (Default) | Full Evaluation (Opt-in) |
| :--- | :--- | :--- |
| **Trigger** | Default when user asks to evaluate a skill | Explicit user request (e.g., "run a full evaluation") |
| **Models** | 1 model | Multiple tiers (e.g., `flash_lite` vs. `pro`) |
| **Tasks** | 1 representative task | ≥ 2–3 tasks |
| **Runs** | 2 runs (`1 Off + 1 On`, 1 rep) | Multi-cell (`models × tasks × Off/On × k≥3 reps`) |
| **Trigger Routing** | Skipped | Layer 2 neighbor-aware routing (`k=3`) |
| **Scoring** | `0–2` (`IMPROVED` / `NO CLEAR IMPROVEMENT` / `REGRESSION`) or `Inconclusive` | `0.0–10.0` (`A–F`, Evidence `E0–E2`) |
| **Badges** | Not generated | Optional (`--badge-json` / `--publish`) |
| **Output** | Concise `# skill-eval Quick Result` (`quick_report.md`) | Full `# Skill Evaluation Summary Report` (`report.md`) |

Never convert Quick `0–2` scores into Full `0–10` scores, and never overwrite Full reports or badges with Quick results.

Newly collected CSVs record their mode. Quick reports require exactly one matching Off/On pair. Full reports and badges require at least two model tiers, two tasks, and three distinct repetitions in every Off/On cell. Legacy CSVs remain readable when they contain this full evidence matrix; a legacy two-run Quick CSV cannot be promoted to a Full report or badge.

## Quick Scoring Rules (`0–2` or `Inconclusive`)

- **Inconclusive** (assigned instead of a numerical score when):
  - Both Off and On fail.
  - Task outcome or quality cannot be verified (`PassFail` is `Unknown` / `--quality-verdict unverified`).
  - A valid Off/On comparison cannot be performed (`--invalid-comparison`, or missing Off/On run).
  - Token records (`Uncached Input + Output`) are missing or zero for either run.
- **Score 2 — Improved**:
  - Skill Off fails and Skill On succeeds; OR
  - Both succeed and Skill On reduces `Uncached Input + Output` by ≥ 5% without a verified quality regression; OR
  - Both succeed with a verified quality improvement (`--quality-verdict improved`), explaining any token trade-off.
- **Score 1 — No Clear Improvement**:
  - Both succeed, no verified quality change, and `Uncached Input + Output` differs by less than ±5% (configurable `--noise-threshold`).
- **Score 0 — Regression**:
  - Skill On fails while Skill Off succeeds; OR
  - Skill On produces a verified quality regression (`--quality-verdict regressed`); OR
  - Both succeed and Skill On consumes ≥ 5% more `Uncached Input + Output` without a verified quality improvement.

## Token Accounting

Primary comparison metric: `Uncached Input + Output`.

```text
Token Change (%) = (On Tokens - Off Tokens) / Off Tokens × 100
```

- `Cache Read` is recorded separately and never combined into `Uncached Input + Output`.
- The target Skill's context overhead is included in the `On` condition; never double-count it.
- Token savings do not directly represent equivalent financial savings, as API/subscription pricing varies by model and token type.
- Single-task Quick results demonstrate behavior on the tested task only and do not establish cross-task or cross-model generalizability.
