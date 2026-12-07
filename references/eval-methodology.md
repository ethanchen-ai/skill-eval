# Skill Evaluation Methodology & Literature Reference (v2.1)

> 📍 **Overview**
>
> **This guide** walks through the complete evaluation pipeline—from static linting and trigger testing to isolated A/B benchmarks and regression gates—and explains every core metric and formula in plain language.

---

## 1. The 4-Stage Evaluation Map: From Static Lint to Live Verification

**E0 Static Lint → E1 Trigger Testing → E2 Isolated A/B Benchmark → E3 Production Verification**

A longer or better-formatted `SKILL.md` does not automatically make an AI agent perform better. NVIDIA's ACES study found that static document scores have near-zero correlation with actual runtime Skill Lift (`r ≈ -0.02`).

Just like a polished resume cannot prove someone can ship production code, `skill-eval` separates validation into four progressive stages called the **Evidence Ladder (`E0–E3`)**, where each stage provides stronger causal proof:

| Stage | Command | What It Verifies |
| :---: | :--- | :--- |
| **E0** | `validate_skill.py` (zero tokens) | **Static Check**: Valid YAML frontmatter, no dead links or risky commands, CJK-aware `est_tokens`, `SkillReducer`-inspired Core-Rule Density `[HINT]`, optional `--manifest` preflight, and lightweight description-length/UTF-16 harness checks (aligned with the Agent Skills spec and [NVIDIA SkillEvaluator](https://github.com/NVIDIA/SkillEvaluator) thresholds). |
| **E1** | `score-triggers` | **Trigger Routing Test**: Uses stopword-filtered **TF-IDF cosine** neighbor sampling (`build-triggers`) to test whether the agent invokes the skill when appropriate—and avoids false triggers—among installed neighbor skills (`F1` score). |
| **E2** | Isolated A/B Benchmark | **Live Task Benchmark**: Runs identical verifiable workflow tasks **without the skill (Off)** vs. **with the skill (On)** across models to measure pass rate, speed, and token usage. |
| **E3** | Live Production Run | **Real-World Sign-Off**: Manual verification of safety and external side effects in a real environment. |

> [!NOTE]
> **📖 Term | Evidence Ladder (`E0–E3`)**
>
> - **Definition**: Inspired by the Evidence Pyramid in medicine, systematized for LLM evaluation by [`polarisxb/evidence-ladder`](https://github.com/polarisxb/evidence-ladder) and adapted to Agent Skill evaluation (`E0–E3`) by [`darwin-skill` 3.0](https://github.com/alchaincyf/darwin-skill/blob/master/SKILL.md#L31-L42)—the higher you climb, the stronger the proof that a skill works in practice.
> - **Simple Example**: Passing `E0` is like having a clean resume; passing `E2` is passing the live coding interview. If only `E0` or `E1` was run, the report explicitly labels the grade `E0/E1 Only: runtime unverified`.

---

## 2. Cross-Model Testing & Model Downgrade Savings

In daily AI usage, token quotas are drained fastest by three things: **verbose thinking/output**, **retrying failed attempts**, and **using a frontier model for routine tasks**.

In **Stage E2**, `skill-eval` tests the same skill across model tiers. In Antigravity's `invoke_subagent`, you can select the `Model` parameter as follows:

| Model Tier | Role | `Model` (Subagent Option) | What You Are Testing |
| :--- | :--- | :--- | :--- |
| **Lightweight / Fast** | Quota saver | `flash_lite` | Are the skill's steps and scripts clear enough for a small model to succeed reliably? |
| **Balanced Default** | Daily workhorse | `flash` | Does enabling the skill save net tokens on routine tasks? |
| **Frontier / Reasoning** | Complex synthesis | `pro` | Does the skill cut wall time and output bloat without over-constraining reasoning? |
| **Pinned UI Model** | Exact comparison | `inherit` | Reuses the currently selected UI model for exact before/after regression checks. |

The highest-leverage cross-model metric in E2 is **Model Downgrade Savings (`Higher-Tier Off -> Lower-Tier On`)**:

> [!TIP]
> **🔧 Know-how | What Is Model Downgrade Savings (`Higher-Tier Off -> Lower-Tier On`)?**
>
> - **Scenario**: Routine tasks currently require a slow, expensive frontier model (`pro`, `opus`, `gpt-5`) or mid-tier model (`sonnet`, `flash`) to pass.
> - **How It Works**: In **Stage E2**, `summarize_eval.py report` uses a 3-tier ordinal hierarchy (`Lightweight < Balanced < Frontier`, overridable via `--tier-order`). Whenever any lower-tier model (`On`) matches or beats a higher-tier model (`Off`) in pass rate, it pairs them directly and reports **Speedup**, **ETPS Token Delta**, and **Output Token Savings**.
> - **Why**: Like a senior engineer writing a crisp SOP for a junior teammate—with clear instructions and scripts, a lightweight model doesn't need heavy reasoning to get it right.
> - **Without It**: You keep burning frontier quota on predictable tasks that a fast model + skill can finish 15–20x faster.

---

## 3. Core Evaluation Metrics: Reliability & Token-ROI

In **Stage E2**, all metrics are produced through the following pipeline:

```text
E2 Isolated Benchmark Pipeline (Off vs. On Across Models)
├── 1. Prepare Isolated Workspaces (prepare_eval.py init-runs)
│   ├── Group by: Model Tier (flash_lite / flash / pro / inherit) × Task × Condition (Off / On)
│   └── Create isolated runs/rXX dirs & fresh subagents per trial (enforces i.i.d. independence)
├── 2. Collect Local Session Logs (summarize_eval.py collect)
│   ├── Record Pass / Fail per run (via verifier_cmd or manual check)
│   └── Extract UncachedInput, Output Tokens, Wall Time, Tool Calls
└── 3. Compute Core Metrics (summarize_eval.py report)
    ├── Reliability Metrics
    │   ├── ① pass@k vs. pass^k (peak capability vs. consistency -> pass^k feeds Layer 3a)
    │   └── ② Hake's Normalized Gain g (fraction of the failure gap closed by the skill)
    └── Token-ROI Metrics
        ├── ③ Pass-Only Tokens (medians over Pass runs only; avoids fast-failure bias)
        ├── ④ ETPS (Expected Tokens Per Success, including retry waste)
        └── ⑤ Quota Stretch & Skill Context Payback
```

### ① `pass@k` vs. `pass^k`: Lucky Once, or Reliable Every Time?

Used in **Stage E2** when repeating a task `k` times (e.g., `k = 3`). To satisfy the i.i.d. independence assumption behind `p̂^k`, `prepare_eval.py init-runs` isolates every trial in its own `runs/rXX` directory with a fresh subagent.

In scoring, **`pass^k` feeds directly into Layer 3a**, while `pass@k` shows whether a lightweight model unlocked a task it previously could not solve.

> [!NOTE]
> **📖 Term | `pass@k` vs. `pass^k` ("pass power k")**
>
> - **Definition**: **`pass@k`** originated in code generation benchmarks ([Chen et al., 2021](https://arxiv.org/abs/2107.03374))—the chance that at least 1 of `k` attempts passes (capability ceiling; empirically `100%` if `>= 1` passes). **`pass^k`** was introduced by [*τ-bench*](https://arxiv.org/abs/2406.12045) for tool-using agents—the probability that **all `k` consecutive attempts succeed** (production consistency). Note that `skill-eval` reports the plug-in estimator **`p̂^k = (c/k)^k`** (e.g., 2/3 passes yields `30%`), rather than τ-bench's combinatorial `C(c,k)/C(n,k)`.
> - **Simple Example**: At a `50%` single-run pass rate over 3 trials, theoretical `pass@3` is `87.5%`, while `pass^3` drops to `12.5%`. For unattended automation, trust `pass^k`, not `pass@k`.

### ② Hake's Normalized Gain (`g`)

$$
g = \frac{\text{Pass}_{\text{On}} - \text{Pass}_{\text{Off}}}{1 - \text{Pass}_{\text{Off}}}
$$

Used in **Stage E2** to measure how much of the remaining failure gap the skill closed.

> [!NOTE]
> **📖 Term | Hake's Normalized Gain (`g`)**
>
> - **Definition**: Introduced by physics education researcher [Richard Hake (1998)](https://www.per-central.org/items/detail.cfm?ID=2662) to measure actual gain divided by maximum possible gain, avoiding ceiling-effect bias on high-baseline tasks.
> - **Simple Example**: On a 100 cm dusty windowsill where 20 cm is already clean (80 cm dirty left), cleaning up to 60 cm (+40 cm) removes half the remaining dirt: `g = 40 / 80 = +50%`. If `Off` is already `100%` and stays `100%`, the report shows `N/A`.

### ③ Pass-Conditioned / Pass-Only Tokens

Computes token medians strictly over `Pass` runs so `Off` vs. `On` cost comparisons measure the true cost of completing the task.

> [!TIP]
> **🔧 Know-how | Why Not Compare Raw Token Averages Across All Runs?**
>
> - **Scenario**: Without the skill (`Off`), the agent errors out early and spends only 5,000 tokens; with the skill (`On`), it completes all steps and passes using 20,000 tokens.
> - **How It Works**: Compute **Pass-Only Medians** using only successful trials.
> - **Why**: Turning in a blank exam uses almost no ink—fast failures always look artificially cheap.
> - **Without It**: A skill that rescues a failing task from `0%` to `100%` would be unfairly penalized for "using more tokens."

### ④ Expected Tokens Per Success (`ETPS`)

$$
\text{ETPS} = \frac{\sum_{i=1}^{k} \text{TotalTokens}_i}{\text{Passes}} \quad (\text{Passes} > 0)
$$

Sums all `UncachedInput + Output` tokens across all `k` trials (including failed runs) and divides by the number of passes.

> [!NOTE]
> **📖 Term | `ETPS` (Expected Tokens Per Success)**
>
> - **Definition**: The true token cost required to obtain one successful completion after accounting for failed retries.
> - **Simple Example**: Running 3 trials at 20,000 tokens each with only 1 pass gives `ETPS = 60,000`; passing all 3 drops `ETPS` to `20,000` (`-66.7%`). If all `k` trials fail (`Passes = 0`), the report prints `Inf (0 pass)`.

### ⑤ Quota Stretch & Skill Context Payback

- **Quota Stretch**: `ETPS_Off / ETPS_On` (e.g., `2.0x` means the same token budget completes twice as many successful tasks). When `Off` fails completely (`0%`) and `On` succeeds, the report prints **`Unlocked (0->Pass)`**.
- **Skill Context Payback**: Median per-run token savings divided by upfront `SKILL.md` load tokens (`est_tokens`, estimated using mixed CJK `~1.5 tok/char` and ASCII `~0.25 tok/char` heuristics).
- **Paired Difference 95% CI ([Miller, 2024](https://arxiv.org/abs/2411.00640)) & Validity Alert Dichotomy**: Across `>= 2` A/B cells, Section 2 reports per-cell paired difference means (`On - Off`) with 95% Student-t confidence intervals, and separates **`0% -> 0%`** cells as `[WARN] Task Validity Alert` (check task/verifier/environment) from **`100% -> 100%`** **`Regression-Only Cell`**s.

> [!NOTE]
> **📖 Term | `Unlocked (0->Pass)` & `Payback`**
>
> - **Definition**: `Unlocked (0->Pass)` marks tasks that went from `0%` pass rate (`Off`) to passing (`On`); `Payback` measures how many times over a skill repays its own prompt-token load cost per run.
> - **Simple Example**: If `SKILL.md` adds `1,000` tokens upfront and saves a median of `18,000` tokens per run, payback is **`18.0x`**. A bloated 5,000-token skill that only saves 500 tokens has `< 1.0x` payback (net negative).

---

## 4. Evidence-Based 10-Point Scoring & Anti-Bloat Rules

`summarize_eval.py` computes the `0–10` score deterministically from measured results (normalizing to 10 points with an explicit evidence label if only a subset of layers was run):

| Dimension | Stage | Max Points | Formula |
| :--- | :---: | :---: | :--- |
| **Layer 1: Static & Security** | **E0** | **2.0** | `max(0.0, 2.0 - 0.7 × fails - 0.2 × warns)`. Any hardcoded secret caps Grade at `D`. |
| **Layer 2: Trigger Routing** | **E1** | **2.0** | `F1 × 2.0` from held-out trigger tests with neighbor distractors. |
| **Layer 3a: Cross-Model Reliability (On)** | **E2** | **3.5** | `avg(On Pass Rate) × 2.0 + avg(On pass^k) × 1.5`. |
| **Layer 3b: On-vs-Off Impact Gain** | **E2** | **2.5** | Average cell score `r ∈ [0, 1]` across all `(Tier, Task)` A/B pairs multiplied by `2.5` (details below). |

<details>
<summary>Expand Layer 3b (2.5 pts) exact formula</summary>

For each `(Tier, Task)` pair with both `Off` and `On` trials, compute `r ∈ [0, 1]`:

1. **Pass Rate Regression or Zero On Passes**: If `Pass_On < Pass_Off` or `Passes_On == 0`, then `r = 0` (faster failures never earn efficiency points).
2. **Reliability Lift (`rel_ratio`)**: `rel_lift = max(0, Pass_On - Pass_Off)`; if `rel_lift > 0`, `rel_ratio = min(1.0, 0.5 + rel_lift)`, else `0`.
3. **Efficiency Gain (`eff_ratio`)**:
   - Uses **Pass-Only Medians** when both `Off` and `On` have passing trials; otherwise falls back to all-run medians.
   - Computes clamped savings for **Wall Time**, **Total Tokens (Uncached + Output)**, and **Output Tokens**: `gain(old, new) = clamp((old - new) / old, -0.5, 1.0)`.
   - Averages the three into `eff_avg` and applies a continuous 5% noise deadzone curve:
     - If `eff_avg < 0.05`: `eff_ratio = 0.0` (filters out trial-to-trial noise).
     - If `0.05 <= eff_avg < 0.40`: `eff_ratio = (eff_avg - 0.05) / 0.35`.
     - If `eff_avg >= 0.40`: `eff_ratio = 1.0`.
4. **Combine**: If `rel_lift > 0`, `r = max(rel_ratio, eff_ratio)`; else `r = eff_ratio`. Multiply the mean `r` across all pairs by `2.5`.

</details>

### Grade Thresholds (`A–F`)

| Grade | Score | Meaning & Recommendation |
| :---: | :---: | :--- |
| **A** | `9.0 – 10.0` | **Production-ready**: high reliability and clear measurable gain over baseline. |
| **B** | `8.0 – 8.9` | **Solid**: ready to use with minor polish opportunities (review warnings or lower-gain cells). |
| **C** | `7.0 – 7.9` | **Usable but inconsistent**: tighten scripts, guardrails, or triggers; also the hard cap when E2 shows zero runtime lift. |
| **D** | `6.0 – 6.9` | **Needs major revision**: do not ship as-is; also the hard cap when a hardcoded secret is detected. |
| **F** | `< 6.0` | **Failing**: spec errors, frequent task failures, or negative A/B impact. |

To prevent static-lint inflation and silent regressions, `skill-eval` caps overall Grade at **`C`** whenever E2 shows negligible runtime lift (`avg_ab_ratio < 0.10` with zero reliability lift) or net pass-rate regression (`any cell regressed` with `net_pass_lift <= 0`):

> [!TIP]
> **🔧 Know-how | Why Cap Grade at `C` When Runtime Lift Is Zero or Pass Rate Regresses?**
>
> - **Scenario**: A `SKILL.md` scores perfectly on linting (`E0`) and triggers (`E1`), but **Stage E2** A/B trials show zero/negligible runtime lift (`avg_ab_ratio < 0.10` and zero reliability lift) or a pass-rate drop with no net lift.
> - **How It Works**: Overall Grade is hard-capped at **`C`** (`capped: zero/negligible runtime lift` or `capped: pass-rate regression`), regardless of high static scores.
> - **Why**: A well-formatted manual that doesn't actually help in practice should never receive an `A` or `B`.
> - **Without It**: Bloated, zero-impact skills would look "high quality" while silently wasting context tokens on every prompt.

---

## 5. Optional Read-Only Regression & Size Gate (`report --baseline`)

`skill-eval` is strictly an **evaluator and read-only gate**—it never auto-edits or auto-reverts your `SKILL.md`. For everyday Token-ROI benchmarking (Off vs. On), you do not need this gate.

When you manually revise a workflow `SKILL.md` (e.g., `v1` → `v2`), pass `--baseline`, `--baseline-skill`, and `--candidate-skill` to `summarize_eval.py report` to guard against regressions and context bloat (inspired by [*Ratchet*](https://arxiv.org/abs/2605.22148) and CI/CD one-way gates):

> [!TIP]
> **🔧 Know-how | What Does the Read-Only Size-based Ratchet Gate Check?**
>
> - **Scenario**: After editing `SKILL.md`, you want to confirm the new version did not grow longer without measurable improvement.
> - **How It Works**: Comparing against `--baseline` fails the gate (`RATCHET GATE: FAIL`, exit code `1`) if any `(Tier, Task)` Pass Rate drops, **`ETPS` (Expected Tokens Per Success)** increases beyond `--max-token-regression` (default `20%`; unlocking `0->Pass` automatically passes), `SKILL.md` grows beyond `--max-skill-growth` (default `10%`) without pass-rate lift, or `SKILL.md` grows without either pass-rate lift or at least `5%` `ETPS` savings. It also records **Protocol Provenance** (`actual_models`, `harness`, `skill_sha256`) in `--history-tsv` and emits `[WARN] Provenance Drift` whenever the underlying `ActualModel` or `Harness` changed vs. `--baseline`. You decide whether to keep or revert the edit.
> - **Why**: Locks in your best baseline so every iteration must be more accurate, more token-efficient, or more concise.
> - **Without It**: Repeated ad-hoc patches steadily bloat `SKILL.md`, diluting key instructions and burning more context tokens on every run.

---

## Key Takeaways

1. **Static Lint ≠ Runtime Value (`E0 ≠ E2`)**: `E0` verifies spec and safety; real reliability and token savings require **Stage E2** isolated trials.
2. **Check `pass^k` for Consistency, `ETPS` & `Pass-Only` for Tokens**: Avoid being fooled by lucky one-off passes or cheap early failures.
3. **Model Downgrade Savings**: Pairing a lightweight model with a crisp skill is the strongest lever for preserving frontier model quota.
4. **Guard Against Bloat**: Capping zero-lift skills at Grade `C` and enforcing `Size-based Ratchet` automatically block edits that add length without measurable gain.

---

## Further Reading (References & Repos, Verified as of `2026-12-07`)

- Evan Miller: [*Adding Error Bars to Evals: A Statistical Approach to Language Model Evaluations*](https://arxiv.org/abs/2411.00640) (paper `2024-11-01`, Paired Difference 95% CI methodology)

- Microsoft Research: [*SkillOpt: Executive Strategy for Self-Evolving Agent Skills*](https://arxiv.org/abs/2605.23904) (paper `2026-05-25`; [GitHub](https://github.com/microsoft/SkillOpt) `2026-12-02`)
- Microsoft Research: [*SkillLens*](https://arxiv.org/abs/2605.23899) (paper `2026-05-22`; [GitHub](https://github.com/microsoft/SkillLens) `2026-12-02`)
- NVIDIA: [*ACES: Evaluating Skills, Not Just Agents*](https://arxiv.org/abs/2608.20614) (paper `2026-08-20`; [SkillEvaluator](https://github.com/NVIDIA/SkillEvaluator) `2026-12-06`)
- [*SkillsBench: Benchmarking How Well Agent Skills Work Across Diverse Tasks*](https://arxiv.org/abs/2602.12670) (paper v4 `2026-06-14`; [GitHub](https://github.com/benchflow-ai/skillsbench) `2026-12-05`)
- [*Ratchet: How Reliable Must an LLM Judge Be to Retire a Skill?*](https://arxiv.org/abs/2605.22148) (paper v3 `2026-08-07`, origin of skill ratcheting)
- JetBrains Research: [*Skill Issue: Lessons from Optimizing Repository SKILLs*](https://arxiv.org/abs/2609.12742) (paper `2026-09-11`)
- Zhang et al.: [*Evidence from 138K SKILL.md Files*](https://arxiv.org/abs/2608.08453) (paper `2026-08-09`)
- Anthropic [`skill-creator`](https://github.com/anthropics/skills/tree/main/skills/skill-creator) (GitHub `2026-12-04`), [`darwin-skill` 3.0](https://github.com/alchaincyf/darwin-skill) (GitHub `2026-12-05`), and Gemini CLI *Agent Skill Best Practices*
- [`polarisxb/evidence-ladder`](https://github.com/polarisxb/evidence-ladder) (GitHub `2026-11-26`, multi-source evidence stratification)
- Chen et al.: [*Evaluating Large Language Models Trained on Code*](https://arxiv.org/abs/2107.03374) (paper `2021-07-14`, origin of `pass@k`)
- Yao et al.: [*τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains*](https://arxiv.org/abs/2406.12045) (paper `2024-06-17`, origin of `pass^k`)
- Richard R. Hake: [*Interactive-engagement versus traditional methods*](https://www.per-central.org/items/detail.cfm?ID=2662) (1998, origin of Hake's normalized gain)

## Related Work & Acknowledgments

`skill-eval` focuses on **zero-dependency local Token-ROI benchmarking for workflow skills** (multi-harness session log parsing, `ETPS`, `Quota Stretch`, and `Model Downgrade Savings`) and complements broader skill tooling:

| Project | Primary Focus | Relationship to `skill-eval` |
| :--- | :--- | :--- |
| [**NVIDIA/SkillEvaluator**](https://github.com/NVIDIA/SkillEvaluator) | Enterprise CI/CD gates, 500+ security rules, semantic deduplication & Docker sandbox eval | Inspired our zero-lift grade cap (ACES, arXiv:2608.20614) and lightweight UTF-16 harness threshold check. |
| [**alchaincyf/darwin-skill**](https://github.com/alchaincyf/darwin-skill) | Autonomous skill evolution loop & blind judging for subjective/creative skills | Inspired our `E0–E3` evidence framing, neighbor-aware trigger testing, and size-based regression guard. |
| **`ethanchen-ai/skill-eval`** | Local multi-harness log parsing, subscription Token-ROI (`ETPS`), and cross-model downgrade savings | Lightweight evaluator (pure Python stdlib, no Docker/API key) built to verify workflow skills locally without auto-editing files. |
