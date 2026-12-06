# Skill Evaluation Methodology & Literature Reference

This reference summarizes the evaluation standards compiled from:
- Anthropic, *Demystifying evals for AI agents* & *Agent Skills Best Practices*
- Anthropic `skill-creator` (`anthropics/skills`)
- Gemini CLI *Agent Skill Best Practices*
- Community frameworks: `skills-ref`, `skill-validator`, `darwin-skill`, and Microsoft `SkillOpt`

---

## 1. Cross-Model Selection Matrix

Skills act as contextual supplements; instructions that work on a frontier model often fail on lightweight models, while rigid over-instruction can slow down frontier models.

| Tier | Typical Role | Antigravity `invoke_subagent` Alias | Primary Diagnostic Question |
| :--- | :--- | :--- | :--- |
| **Lightweight / Fast** | Economical execution | `flash_lite` | Are procedures, scripts, and guardrails explicit enough to prevent silent failures? (Largest **pass-rate** lift.) |
| **Balanced Default** | Daily workhorse | `flash` | Is the skill concise, efficient, and token-positive for routine workloads? |
| **Frontier / Reasoning** | Complex synthesis | `pro` | Does the skill avoid over-constraining reasoning while reducing **wall-clock time** and **output tokens**? |
| **Specific UI Model** | Exact model comparison | `inherit` (after switching UI model) | Exact regression check across model families or thinking levels. |

### Degrees of Freedom Rule
- **Low Freedom (Deterministic Scripts)**: Mandatory for fragile, high-precision operations (binary format editing, migrations, secret stripping).
- **High Freedom (Concise Guidance)**: Appropriate for open-ended design, review, or synthesis tasks.

---

## 2. Number of Trials ($k$) & Reliability Metrics

Single-trial runs ($k = 1$) cannot distinguish genuine skill value from LLM stochasticity or transient API latency.

### Recommended Trial Counts
| Evaluation Stage | Tasks | Trials per Cell ($k$) | Notes |
| :--- | :--- | :--- | :--- |
| **Trigger Routing (`description`)** | ≥ 10 queries (Pos + Neg) | $k = 3$ | Split **60% train / 40% held-out test**; max 5 optimization iterations; select winner strictly on test score. |
| **Routine A/B Iteration** | 2–4 representative tasks | $k = 3$ | Good balance of speed and variance visibility; report Median (Min–Max). |
| **Release / Production Gate** | 3–5 tasks + edge cases | $k = 5\text{--}10$ | Required to verify high-reliability $\text{pass}^k$ stability before wide rollout. |

### $\text{pass@}k$ vs. $\text{pass}^k$
Given $c$ passing trials out of $k$ independent runs (empirical rate $\hat{p} = c / k$):
- **$\text{pass@}k$** (at least 1 success in $k$ trials): Measures capability ceiling (whether the agent *can* solve the task).
- **$\text{pass}^k$** (all $k$ trials succeed, theoretical $\hat{p}^k$): Measures production reliability (whether the agent solves it *consistently* without flakiness).

---

## 3. A/B Interpretation Matrix (Baseline Off vs. Skill On)

| Baseline (Off) | With Skill (On) | Diagnosis |
| :--- | :--- | :--- |
| Low Pass | High Pass | **High Value (Sweet Spot)**: Skill directly prevents model failure modes. |
| High Pass | High Pass + Lower Time/Tokens | **Efficiency Win**: Model can solve it blind, but skill eliminates trial-and-error / boilerplate coding. |
| High Pass | High Pass + Higher Cost | **Over-Engineered / Redundant**: Trim `SKILL.md` or question whether the skill is needed. |
| Low Pass | Low Pass | **Ambiguous Skill**: Instructions lack concrete scripts, schemas, or verification loops. |

---

## 4. Evidence-Based 10-Point Skill Scoring Formula

`summarize_eval.py report` leads with a deterministic **0.0–10.0 Overall Score** and Grade (`A`–`F`). When only a subset of layers is evaluated, earned points are normalized to `10.0` and untested layers are marked `N/A`.

| Dimension | Max Points | Deterministic Formula |
| :--- | :---: | :--- |
| **Layer 1: Static & Security** | **2.0** | `max(0.0, 2.0 - 0.7 * fails - 0.2 * warns)`. Any hardcoded secret caps Grade at `D`. |
| **Layer 2: Trigger Routing** | **2.0** | `F1 * 2.0` (from held-out test split when available). |
| **Layer 3a: Cross-Model Reliability (On)** | **3.5** | `avg(On Pass Rate) * 2.0 + avg(On pass^k) * 1.5`. |
| **Layer 3b: On-vs-Off Impact Gain** | **2.5** | Average across `(Tier, Task)` A/B cells (`0` if `On` Pass Rate regresses; otherwise max of reliability-lift credit and mean time/total-token/output-token reduction credit). |

- **Grade Thresholds**: `A` (9.0–10.0), `B` (8.0–8.9), `C` (7.0–7.9), `D` (6.0–6.9), `F` (< 6.0).

---

## 5. 9-Dimension Document Quality Rubric (Audit Checklist)

Before running expensive A/B benchmarks, audit `SKILL.md` against these dimensions:
1. **Trigger Clarity**: Does `description` state exact *when to use* and *do not use* boundaries?
2. **Conciseness / Progressive Disclosure**: Is `SKILL.md` under 500 lines (ideally < 150) with heavy docs offloaded to `references/` (max 1 hop deep)?
3. **Actionability**: Are steps concrete, ordered commands rather than vague advice?
4. **Degree-of-Freedom Alignment**: Are fragile operations encapsulated in tested scripts under `scripts/`?
5. **Verification Loop**: Does the workflow instruct the agent how to verify its own output?
6. **Failure & Edge-Case Branching**: Does it address missing dependencies, empty inputs, or unsupported formats?
7. **Security & Secret Hygiene**: Are untrusted inputs, destructive actions, and secrets explicitly guarded?
8. **Cross-Platform / Path Clarity**: Are paths relative or clearly parameterized without hardcoded personal directories?
9. **Regression Gate (Ratchet)**: After any edit, re-run Layer 1–3; reject edits that degrade Pass Rate, Trigger F1, or regress token cost beyond tolerance.
