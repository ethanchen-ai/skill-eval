# skill-eval

**English** | [繁體中文](./README.zh-TW.md)

Test whether your **workflow-oriented Agent Skill (`SKILL.md`)** actually **improves task success or reduces token consumption** — by running local **Off vs. On** benchmarks on your own machine.

![skill-eval concept](./assets/concept_eval.jpg)

## What It Does

Installing a skill adds context tokens to every prompt. `skill-eval` verifies whether a skill is worth installing with two evaluation modes:

1. **Quick Evaluation (Default — Low-Token Check)**
   Designed for everyday skill development ("Write a Skill. Test it immediately."):
   - Runs `validate_skill.py` static audit (0 LLM tokens).
   - Tests **1 representative task** on **1 model** across **1 Off run + 1 On run** (`2 runs total`, no subagent fan-out, no trigger-routing benchmark).
   - Scores **`0–2`** (`IMPROVED`, `NO CLEAR IMPROVEMENT`, `REGRESSION`) or **`Inconclusive`** using a **±5% noise threshold** on `Uncached Input + Output` tokens.
   - Does **not** generate Full `0–10` scores or README badges.
2. **Full Evaluation (Opt-In — Comprehensive Benchmark)**
   Run only when explicitly requested. Covers all 4 layers: Static Audit (`E0`), Neighbor-Aware Trigger Routing (`E1`), Multi-Model Cross-Task A/B Trials (`E2`, `k ≥ 3` reps), `0.0–10.0` (`A–F`) Token-ROI reporting (`ETPS`, `Quota Stretch`, `Model Downgrade Savings`), regression gates, and optional README badges.

See [references/modes.md](./references/modes.md) for the full comparison between Quick and Full modes.

## Quick vs. Full Scoring & Token Accounting

- **Quick Score (`0–2` or `Inconclusive`)**: Measures single-task effectiveness (`2` = Off→On fixed failure or ≥ 5% token reduction without quality loss or verified quality gain; `1` = both pass within ±5% token noise; `0` = On regressed or used ≥ 5% more tokens without quality gain; `Inconclusive` = both failed, unverified, invalid comparison, or incomplete token logs). Never convert Quick scores into Full `0–10` scores.
- **Full Score (`0.0–10.0`, `A–F`)**: Evidence-gated multi-task, multi-model benchmark score (`E0–E2`) used for cross-model reliability and optional README badges.
- **Token Accounting**: Primary comparison uses **`Uncached Input + Output`** (`(On - Off) / Off × 100`). `Cache Read` is recorded separately and never combined into `Uncached Input + Output`. Token changes do not directly represent equivalent financial savings, as pricing varies by model and token type.
- **Single-Task Limitation**: A Quick Evaluation demonstrates behavior on the tested task only; it does not establish cross-task reliability, trigger-routing accuracy, or cross-model generalizability.

## Which Skills Fit Best

| Fit | Skill Types | Examples |
| :--- | :--- | :--- |
| **Best for** | **Verifiable workflow skills** with objective pass/fail checks | API/CLI & library references, data fetching & analysis, product verification, code scaffolding, CI/ops runbooks |
| **Not for** | **Creative or subjective skills** without objective ground truth | Article writing, slide/visual design, copywriting/polishing, tone guidelines, open-ended brainstorming (use [`darwin-skill`](https://github.com/alchaincyf/darwin-skill) instead) |

## Real Example: [`figure-provenance`](https://github.com/ethanchen-ai/figure-provenance) on Gemini (24 Local Runs)

Tested locally on **Gemini** via Antigravity (`2` models × `2` tasks × `Off/On` × `3` trials = `24` runs):

- **Models**: `flash_lite` (lightweight) vs. `pro` (frontier)
- **Tasks**: `T1` & `T2` (`figure-provenance` tasks 1 & 2)

> **Score**: **10.0 / 10.0** (Grade **A**) · **Payback**: `SKILL.md` costs `~1,011 tokens`, saving a median of **18,840 tokens/run** (**18.6x payback**)

### Off vs. On Summary

| Model | Task | Pass Rate | Tokens / Success (ETPS) | Output Tokens | Time |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `flash_lite` | T1 | 0% → 100% | Unlocked (`0` → `20,569`) | -65.7% | -52.9% |
| `flash_lite` | T2 | 33% → 100% | -70.9% (`73,952` → `21,497`) | -31.0% | -12.5% |
| `pro` | T1 | 100% → 100% | -49.5% (`88,753` → `44,811`) | -70.6% | -68.2% |
| `pro` | T2 | 100% → 100% | -23.7% (`90,150` → `68,747`) | -63.7% | -55.4% |

### Model Downgrade Savings (`Frontier Off -> Lightweight On`)

| Comparison | Pass Rate | Speedup | Tokens / Success (ETPS) | Output Tokens |
| :--- | :---: | :---: | :---: | :---: |
| `pro` Off → `flash_lite` On (T1) | 100% → 100% | **19.6x faster** | **-76.8%** | **-97.6%** |
| `pro` Off → `flash_lite` On (T2) | 100% → 100% | **22.4x faster** | **-76.2%** | **-98.4%** |

## Quick Start

Requires **Python 3.8+**.

```bash
git clone https://github.com/ethanchen-ai/skill-eval.git ~/.gemini/config/skills/skill-eval
```

```bash
# --- Quick Evaluation (Default: 1 model x 1 task x Off/On = 2 runs) ---
# 1. Static audit (0 LLM tokens)
python scripts/validate_skill.py /path/to/skill --out eval_out/layer1_lint.json

# 2. Prepare 1 Off + 1 On isolated workspace
python scripts/prepare_eval.py init-runs --mode quick --template eval_out/template \
  --skill-dir /path/to/skill --out-dir eval_out --models selected --tasks T1

# 3. Collect logs & generate concise 0-2 Quick Result
python scripts/summarize_eval.py collect --manifest eval_out/eval_manifest.json --harness auto --out eval_out/quick_results.csv
python scripts/summarize_eval.py quick-report --csv eval_out/quick_results.csv --lint-json eval_out/layer1_lint.json --out eval_out/quick_report.md
```

For **Full Evaluation (opt-in)** multi-model (`flash_lite,pro`, `k=3`) benchmarking:

```bash
python scripts/prepare_eval.py init-runs --template eval_out/template --skill-dir /path/to/skill \
  --out-dir eval_out --models flash_lite,pro --tasks T1,T2 --conditions Off,On --reps 3
python scripts/summarize_eval.py collect --manifest eval_out/eval_manifest.json --harness auto --out eval_out/results.csv
python scripts/summarize_eval.py report --csv eval_out/results.csv --lint-json eval_out/layer1_lint.json --out eval_out/report.md
```

For scoring rules, trigger testing, and optional read-only regression gates, see [references/eval-methodology.md](./references/eval-methodology.md). For dynamic README badges (`--badge-json` / `--publish`), see [references/badges.md](./references/badges.md).

## Related Work & Acknowledgments

`skill-eval` focuses on **zero-dependency local Token-ROI benchmarking for workflow skills** (multi-harness session log parsing, `ETPS`, `Quota Stretch`, and `Model Downgrade Savings`) and complements broader skill tooling:

| Project | Primary Focus | Relationship to `skill-eval` |
| :--- | :--- | :--- |
| [**NVIDIA/SkillEvaluator**](https://github.com/NVIDIA/SkillEvaluator) | Enterprise CI/CD gates, 500+ security rules, semantic deduplication & Docker sandbox eval | Inspired our zero-lift grade cap (ACES, arXiv:2608.20614) and lightweight UTF-16 harness threshold check. |
| [**alchaincyf/darwin-skill**](https://github.com/alchaincyf/darwin-skill) | Autonomous skill evolution loop & blind judging for subjective/creative skills | Inspired our `E0–E3` evidence framing, neighbor-aware trigger testing, and size-based regression guard. |
| **`ethanchen-ai/skill-eval`** | Local multi-harness log parsing, subscription Token-ROI (`ETPS`), and cross-model downgrade savings | Lightweight evaluator (pure Python stdlib, no Docker/API key) built to verify workflow skills locally without auto-editing files. |

See [references/eval-methodology.md](./references/eval-methodology.md#further-reading-references--repos-verified-as-of-2026-12-06) for the full list of academic papers and open-source references.

## License

MIT License — see [LICENSE](./LICENSE).
