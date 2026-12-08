# Token-Savings Badges (Zero-Backend Static JSON)

`summarize_eval.py report` generates a styled Shields.io Endpoint JSON file locally so you can display a verifiable Token Savings badge in your `README.md` with zero server setup. Nothing is ever sent to any external server.

Only a **completed Full evaluation** (`2+` model tiers × `2+` tasks × `3+` repetitions per condition) qualifies for a badge. Quick evaluations are rejected by design.

---

## Agent Workflow: Generate & Explain Report + Badge

When the user asks for a README badge after a Full evaluation:

1. **Confirm eligibility**: Verify `results.csv` comes from a completed Full evaluation (`2+` tiers × `2+` tasks × `3+` reps).
2. **Generate report + badge JSON**: Run `summarize_eval.py report` with `--csv`, `--out`, `--badge-json`, `--skill-md`, `--repo`, and `--prompts-json` (if available):
   ```bash
   python scripts/summarize_eval.py report \
     --csv eval_out/results.csv \
     --prompts-json eval_out/prompts.json \
     --out eval_out/report.md \
     --badge-json skill-eval-badge.json \
     --skill-md /path/to/SKILL.md \
     --repo owner/repo
   ```
3. **Explain the outputs to the user**:
   - **Define every task ID first** (`T1`, `T2`, …) before presenting tables or scores.
   - **Summarize the report**: Lead with the `0.0–10.0` score, letter grade (`A–F`), evidence level (`E0–E2`), pass-rate changes (`Off → On`), and median token savings / payback.
   - **Show file locations**: Tell the user the paths of the generated `report.md` and `skill-eval-badge.json`.
   - **Provide next steps**: Paste the CLI-printed Markdown badge snippet and remind the user to commit and push both `skill-eval-badge.json` and `report.md` to their GitHub repository so Shields.io can read the JSON via `raw.githubusercontent.com`.

---

## CLI Options (`summarize_eval.py report`)

| Flag | Default | Purpose |
| :--- | :--- | :--- |
| `--badge-json <path>` | `""` | Write static Shields.io Endpoint JSON and print the README Markdown snippet. |
| `--repo <owner/name>` | `""` | GitHub repository slug used in the `raw.githubusercontent.com` badge URL hint. |
| `--skill-md <path>` | `--candidate-skill` | `SKILL.md` file or folder for SHA-256 provenance & skill name. |
| `--skill-name <name>` | Frontmatter `name` | Override skill display name on the badge. |
| `--badge-tier <tier>` | All tiers | Filter badge metrics to one model tier (e.g. `flash_lite`, `pro`). |
| `--badge-style <style>` | `flat` | `flat`, `flat-square`, `for-the-badge`, or `plastic`. |
| `--badge-branch <branch>` | `main` | Git branch used in the GitHub Raw URL hint. |

---

## Quality Gate & Color Palette

All badges use a dark slate label (`#0f172a`) with an embedded vector icon and `300s` cache:

| Condition | Color | Message Format |
| :--- | :---: | :--- |
| **Quality Degraded** (`skill_pass_rate < baseline_pass_rate`) | `#ea580c` (Orange) | `⚠ -XX.X% · Degraded X/Y` |
| **Savings `>= 50%`** | `#059669` (Emerald) | `-XX.X% · Pass X/Y` |
| **Savings `25% – 49.9%`** | `#16a34a` (Green) | `-XX.X% · Pass X/Y` |
| **Savings `0.1% – 24.9%`** | `#d97706` (Amber) | `-XX.X% · Pass X/Y` |
| **Savings `<= 0%`** | `#dc2626` (Red) | `+XX.X% · Pass X/Y` |
