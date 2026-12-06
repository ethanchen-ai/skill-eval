# skill-eval

**English** | [繁體中文](./README.zh-TW.md)

An **Antigravity-first** Agent Skill & zero-dependency Python CLI to **measure whether installing an Agent Skill actually saves tokens, time, and task failures** across model tiers.

![skill-eval concept](./assets/concept_eval.jpg)

## Why?

Every Agent Skill adds upfront context cost (`SKILL.md`). `skill-eval` runs isolated **Skill OFF vs. Skill ON** trials ($k \ge 3$) across lightweight and frontier models to answer one question with hard numbers: **is this skill worth the tokens?**

- **Pass Rate First**: Checks deterministic correctness ($\text{pass@}k$, $\text{pass}^k$) before comparing cost, so fast failures don't look "cheap".
- **Token & Time ROI**: Breaks down Uncached Input, Cache Read, Output Tokens, Wall-clock Time, and Tool Calls (Median + Min–Max).
- **4-Layer Pipeline**: Static lint (`validate_skill.py`), Trigger routing F1, Cross-model A/B trials, and a 0–10 score + Ratchet regression gate.

## Example Result ([`figure-provenance`](https://github.com/ethanchen-ai/figure-provenance), 24 Trials)

| Model | Task | Pass Rate (Off → On) | Total Tokens | Output Tokens | Wall Time |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Flash-Lite** | T1 Stamp | 0% → **100%** | 39,401 → **21,408 (-46%)** | 1,699 → **583 (-66%)** | 17.0s → **8.0s (-53%)** |
| **Flash-Lite** | T4 Strip | 33% → **100%** | 18,241* → **22,357** | 699* → **482 (-31%)** | 8.0s* → **7.0s** |
| **Pro** | T1 Stamp | 100% → **100%** | 85,802 → **44,957 (-48%)** | 24,060 → **7,067 (-71%)** | 157.0s → **50.0s (3.1×)** |
| **Pro** | T4 Strip | 100% → **100%** | 87,745 → **68,058 (-22%)** | 29,271 → **10,640 (-64%)** | 157.0s → **70.0s (2.2×)** |

*\*In Flash-Lite T4 Off, 2/3 runs failed quickly via lossy JPEG re-save; the 1 passing Off run took **20.0s** and **37,526 tokens**.*

## Platform Support

Because each platform handles subagents and logs differently, `skill-eval` is **Antigravity-first**:
- **Antigravity (Full Automation)**: Native subagent execution + automatic parsing of `transcript.jsonl` via `summarize_eval.py collect`.
- **Other Platforms (Claude Code / Gemini CLI / Codex / Cursor)**: `validate_skill.py`, `prepare_eval.py`, `score-triggers`, and `report` are 100% portable — just feed your own `results.csv`.

## Installation & Quick Usage

Requires **Python 3.8+** (standard library only).

```bash
git clone https://github.com/ethanchen-ai/skill-eval.git ~/.gemini/config/skills/skill-eval
```

```bash
# 1. Static spec, links & security lint (0-10 score)
python scripts/validate_skill.py /path/to/skill --out-md eval_out/audit.md

# 2. Prepare isolated A/B runs (2 models x 2 tasks x Off/On x 3 reps)
python scripts/prepare_eval.py init-runs --template eval_out/template --out-dir eval_out \
  --models flash_lite,pro --tasks T1,T2 --conditions Off,On --reps 3

# 3. Collect Antigravity transcripts & generate 0-10 ROI report
python scripts/summarize_eval.py collect --manifest eval_out/eval_manifest.json --out eval_out/results.csv
python scripts/summarize_eval.py report --csv eval_out/results.csv --out eval_out/report.md
```

Methodology details (`pass@k` vs. `pass^k`, 10-point formula, 9-dimension rubric): [references/eval-methodology.md](./references/eval-methodology.md).

## Origin & References

Built while benchmarking [`figure-provenance`](https://github.com/ethanchen-ai/figure-provenance) to verify whether skill context overhead pays for itself, combining ideas from:
- **[Anthropic `skill-creator`](https://github.com/anthropics/skills/tree/main/skills/skill-creator)** — On-vs-Off behavioral A/B testing
- **[`darwin-skill`](https://github.com/alchaincyf/darwin-skill)** — 9-dimension document rubric & Git ratchet iteration
- **[Microsoft `SkillOpt`](https://github.com/microsoft/SkillOpt)** — Validation-gated optimization & regression control
- **[Anthropic Skill Authoring Best Practices](https://platform.claude.com/docs/zh-TW/agents-and-tools/agent-skills/best-practices)** — Progressive disclosure, negative triggers & cross-model eval
- **[Gemini CLI Agent Skills Best Practices](https://geminicli.com/docs/cli/skills-best-practices/)** — Degrees of freedom & isolated edge-case testing
- **[Qiita: Agent Skills 評価ツール3種比較](https://qiita.com/Syoitu/items/78d45bee1160d059c972)** & **[Verb.tw: Validate and Publish](https://verb.tw/tech/agent-skills-starter/agent-skills-04-validate-and-publish/)** — Tool comparison & pre-publish security lint

## License

MIT License — see [LICENSE](./LICENSE).
