# skill-eval

**English** | [繁體中文](./README.zh-TW.md)

Test whether your **workflow-oriented Agent Skill (`SKILL.md`)** actually **reduces task failures, saves tokens, and lets smaller models replace larger ones** — by running local **Off vs. On** benchmarks on your own machine.

![skill-eval concept](./assets/concept_eval.jpg)

## What It Does

Installing a skill adds context tokens to every prompt. `skill-eval` verifies whether a skill is worth installing in three steps:

1. **Quick Check (`validate_skill.py`)**
   Audits `SKILL.md` in under a second before spending any tokens — checks format spec compatibility across AI tools (Antigravity, Claude Code, Codex, Copilot CLI, Gemini CLI), catches broken links, unused files, and risky shell commands. Use `--scan-all` to audit an entire skills folder at once.
2. **Local Off vs. On Test (`prepare_eval.py`)**
   Sets up isolated workspaces to run the same tasks **without the skill (Off)** vs. **with the skill (On)** across small and large models.
3. **Auto Log Parsing & 0–10 Report (`summarize_eval.py`)**
   Automatically reads local session logs from Antigravity, Claude Code, Codex CLI, or Gemini CLI, and scores the skill (`0–10`) on pass rate, token savings per successful run (`ETPS`), speed, and **Model Downgrade Savings** (whether a smaller model with the skill can replace a larger model).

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
# 1. Quick check on a skill (or --scan-all on a skills folder)
python scripts/validate_skill.py /path/to/skill --out-md eval_out/audit.md

# 2. Prepare isolated Off vs. On benchmark workspaces
python scripts/prepare_eval.py init-runs --template eval_out/template --skill-dir /path/to/skill \
  --out-dir eval_out --models flash_lite,pro --tasks T1,T2 --conditions Off,On --reps 3

# 3. Parse local logs & generate the 0-10 Token-ROI report
python scripts/summarize_eval.py collect --manifest eval_out/eval_manifest.json --harness auto --out eval_out/results.csv
python scripts/summarize_eval.py report --csv eval_out/results.csv --lint-json eval_out/layer1_lint.json --out eval_out/report.md
```

For scoring rules, trigger testing, and optional read-only regression gates, see [references/eval-methodology.md](./references/eval-methodology.md).

## Token-Savings Badges (Zero-Backend or Self-Hosted)

`summarize_eval.py report` supports two privacy-preserving ways to display a Shields.io Token Savings badge in your `README.md` (nothing is sent anywhere unless you explicitly pass `--publish`):

### Option A: Zero-Backend Static Badge (`--badge-json`)
No server or Cloudflare account needed. Generate a styled Shields.io Endpoint JSON file, commit it to your own GitHub repository, and point Shields.io to its `raw.githubusercontent.com` URL:

```bash
python scripts/summarize_eval.py report --csv eval_out/results.csv --out eval_out/report.md \
  --badge-json skill-eval-badge.json --skill-md /path/to/SKILL.md --repo owner/repo
```

### Option B: Immutable Self-Hosted Report (`--publish`)
For tamper-evident, third-party-hosted verification (with `SKILL.md` SHA-256 provenance and a read-only HTML report page), deploy the Cloudflare Workers + D1 badge service to **your own** Cloudflare Free Plan account and set your credentials locally:

```bash
export SKILL_EVAL_PUBLISH_URL="https://your-worker.your-subdomain.workers.dev"
export SKILL_EVAL_PUBLISH_SECRET="your-secret"

python scripts/summarize_eval.py report --csv eval_out/results.csv --out eval_out/report.md \
  --publish --skill-md /path/to/SKILL.md --repo owner/repo
```

- **Built-in Quality Gate**: If `skill_pass_rate < baseline_pass_rate`, the badge automatically locks to **orange** (`⚠ -XX.X% · Degraded X/Y`) so token savings are never advertised when task accuracy drops.
- **Privacy**: `--publish` aggregates only token/pass metrics and per-task summaries; local file paths and `ConvID`s are never uploaded.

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
