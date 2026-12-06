# skill-eval

**English** | [繁體中文](./README.zh-TW.md)

An **Antigravity-first** Agent Skill & zero-dependency Python CLI toolkit to **quantify the real Token ROI, wall-clock time savings, and reliability impact** of installing an Agent Skill across different model tiers.

## Core Goal: Is Installing a Skill Actually Worth the Tokens?

Every Agent Skill adds upfront context overhead (`name` + `description` at startup, plus `SKILL.md` on activation). The primary goal of `skill-eval` is to answer a practical engineering question with hard numbers:

> **Does installing a skill actually save tokens and wall-clock time — and does it raise task pass rates — compared to letting the agent work without the skill?**

To prevent misleading measurements (e.g., a model failing *quickly* with fewer tokens when the skill is off), `skill-eval` enforces a strict **Pass Rate first, then Token & Time ROI** evaluation methodology across:
- **Uncached Input Tokens**, **Cache Read Tokens**, **Output Tokens**, and **Total (Uncached + Output)**
- **Wall-clock Time (seconds)**, **Turns**, and **Tool Calls** (reported as **Median (Min–Max)** across $k \ge 3$ independent trials)
- **Reliability**: Pass Rate, $\text{pass@}k$, and production consistency $\text{pass}^k$ across **Lightweight vs. Frontier models**

---

## Real-World Benchmark Example (`figure-provenance`, 24 Independent Trials)

Below is a real On-vs-Off A/B benchmark measured with `skill-eval` on [`figure-provenance`](https://github.com/ethanchen-ai/figure-provenance) (2 model tiers × 2 tasks × 2 conditions × $k=3$ isolated subagent runs):

| Model Tier | Task | Condition | Pass Rate | Total Tokens (Median) | Output Tokens (Median) | Wall Time (Median) | Tool Calls |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Flash-Lite** | T1 Stamp (PNG+JPG) | Off → **On** | 0/3 (0%) → **3/3 (100%)** | 39,401 → **21,408 (-46%)** | 1,699 → **583 (-66%)** | 17.0s → **8.0s (-53%)** | 10 → **5** |
| **Flash-Lite** | T4 Strip (Lossless) | Off → **On** | 1/3 (33%) → **3/3 (100%)** | 18,241* → **22,357** | 699* → **482 (-31%)** | 8.0s* → **7.0s** | 4* → **5** |
| **Pro** | T1 Stamp (PNG+JPG) | Off → **On** | 3/3 (100%) → **3/3 (100%)** | 85,802 → **44,957 (-48%)** | 24,060 → **7,067 (-71%)** | 157.0s → **50.0s (3.1× faster)** | 17 → **10** |
| **Pro** | T4 Strip (Lossless) | Off → **On** | 3/3 (100%) → **3/3 (100%)** | 87,745 → **68,058 (-22%)** | 29,271 → **10,640 (-64%)** | 157.0s → **70.0s (2.2× faster)** | 12 → **13** |

*\*In Flash-Lite T4 Off, 2 of 3 runs failed quickly via lossy JPEG re-compression; the single passing Off run took **20.0s** and **37,526 tokens** (3,713 output tokens), confirming why Pass Rate must always be evaluated before token cost.*

---

## Platform Compatibility (Why Antigravity-First?)

Different AI coding platforms implement subagent orchestration and transcript logging very differently (e.g., Antigravity's `invoke_subagent` + `~/.gemini/antigravity/brain/<conv_id>/...transcript.jsonl` vs. Claude Code's `Agent` tool / `claude -p --output-format json`, Gemini CLI headless sessions, or Cursor/Codex runners).

Therefore, **`skill-eval` is intentionally positioned as Antigravity-first for end-to-end automation**, while keeping its core validators, data splitters, and report scorers **platform-agnostic**:

| Layer / Script | Antigravity | Other Platforms (Claude Code, Gemini CLI, Codex, Cursor) |
| :--- | :---: | :--- |
| **Layer 1: `validate_skill.py`** (Spec, links, security lint) | Native | **Fully compatible** (follows open Agent Skills `SKILL.md` spec) |
| **Layer 2: `prepare_eval.py split-triggers` & `summarize_eval.py score-triggers`** | Native | **Fully compatible** (standard JSON input/output) |
| **Layer 3: `prepare_eval.py init-runs`** (Isolated `runs/` + manifest) | Native | **Fully compatible** |
| **Layer 3: Subagent Execution & `summarize_eval.py collect`** | **Native** (parses Antigravity `transcript.jsonl`) | Platform-specific runner required; populate standard `results.csv` manually or via custom adapter |
| **Layer 4: `summarize_eval.py report`** (0–10 score, ROI tables, Ratchet Gate) | Native | **Fully compatible** (reads standard `results.csv` + optional JSONs) |

---

## Origin & Idea Sources

`skill-eval` was born while empirically testing whether adding a domain skill (`figure-provenance`) truly improved agent efficiency or merely bloated the context window. Its 4-layer architecture and scoring formulas synthesize best practices from the following references:

1. **Anthropic — [Skill Authoring Best Practices](https://platform.claude.com/docs/zh-TW/agents-and-tools/agent-skills/best-practices) & *Demystifying evals for AI agents***
   - Progressive disclosure token budgeting, negative/boundary trigger testing, cross-model evaluation, verification loops, and $\text{pass@}k$ vs. $\text{pass}^k$ reliability metrics.
2. **Gemini CLI — [Agent Skills Best Practices](https://geminicli.com/docs/cli/skills-best-practices/)**
   - *Degrees of Freedom* alignment (encapsulating fragile operations in deterministic scripts vs. open-ended text instructions), anti-pattern checks, and isolated edge-case testing.
3. **Qiita (Syoitu) — [そのスキル、本当に効いてる？ Agent Skills を「評価」する3つのツールを比べてみた](https://qiita.com/Syoitu/items/78d45bee1160d059c972)**
   - Unifying three complementary paradigms into one workflow: `skill-creator` (On-vs-Off behavioral A/B testing), `darwin-skill` (9-dimension document quality rubric + Git ratchet), and Microsoft `SkillOpt` (validation-gated regression control).
4. **Verb.tw — [Agent Skills Starter 04: Validate and Publish](https://verb.tw/tech/agent-skills-starter/agent-skills-04-validate-and-publish/)**
   - Pre-publish static schema validation (`name`/`description` limits), relative link verification, and secret/personal-path hygiene scans.

---

## Installation

Requires **Python 3.8+** (standard library only — **zero external dependencies**).

### As an Antigravity Global Skill
```bash
git clone https://github.com/ethanchen-ai/skill-eval.git ~/.gemini/config/skills/skill-eval
```

---

## Quick Start (4-Layer Workflow)

### Layer 1: Static Spec, Link Integrity & Security Lint
```bash
python scripts/validate_skill.py /path/to/target-skill \
  --out eval_out/layer1_lint.json \
  --out-md eval_out/audit_report.md
```

### Layer 2: Trigger Routing Precision / Recall (60/40 Split)
```bash
python scripts/prepare_eval.py split-triggers triggers.json --out-dir eval_out/triggers
python scripts/summarize_eval.py score-triggers \
  --truth eval_out/triggers/test.json \
  --predictions eval_out/triggers/predictions.json \
  --skill-name target-skill \
  --out eval_out/layer2_trigger.json
```

### Layer 3: Cross-Model On-vs-Off A/B Benchmark
```bash
# 1. Create isolated run folders & manifest (e.g., 2 models x 2 tasks x 2 conditions x 3 reps)
python scripts/prepare_eval.py init-runs \
  --template eval_out/template \
  --out-dir eval_out \
  --models flash_lite,pro \
  --tasks T1,T2 \
  --conditions Off,On \
  --reps 3
```
Run one fresh subagent per row in `eval_manifest.json` inside its isolated `runs/<run_id>/`, record `ConvID`, and verify each run deterministically.

### Layer 4: Collect Antigravity Transcripts, 0–10 Report & Ratchet Gate
```bash
python scripts/summarize_eval.py collect \
  --manifest eval_out/eval_manifest.json \
  --out eval_out/results.csv

python scripts/summarize_eval.py report \
  --csv eval_out/results.csv \
  --lint-json eval_out/layer1_lint.json \
  --trigger-json eval_out/layer2_trigger.json \
  --baseline eval_out/baseline_results.csv \
  --max-token-regression 0.20 \
  --out eval_out/report.md
```

Full methodology (`pass@k` vs. `pass^k`, 10-point scoring formula, and 9-dimension rubric) is documented in [references/eval-methodology.md](./references/eval-methodology.md).

## License

MIT License — see [LICENSE](./LICENSE).
