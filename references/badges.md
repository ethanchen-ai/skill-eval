# Token-Savings Badges (Zero-Backend or Self-Hosted)

`summarize_eval.py report` supports two privacy-preserving ways to display a Shields.io Token Savings badge in your `README.md`. Nothing is sent to any external server unless you explicitly pass `--publish`.

## Choose a Mode

| Mode | Flag | Server Needed? | Best For |
| :--- | :--- | :---: | :--- |
| **Option A: Static JSON** | `--badge-json` | **No** (GitHub Raw) | Zero-setup README badges hosted in your own repo. |
| **Option B: Self-Hosted Worker** | `--publish` | **Your own** Cloudflare Free Plan | Immutable, third-party-verifiable report page + `SKILL.md` SHA-256 provenance. |

---

## Option A: Zero-Backend Static Badge (`--badge-json`)

Generates a styled Shields.io Endpoint JSON file and prints ready-to-paste Markdown pointing to `raw.githubusercontent.com`:

```bash
python scripts/summarize_eval.py report \
  --csv eval_out/results.csv --out eval_out/report.md \
  --badge-json skill-eval-badge.json \
  --skill-md /path/to/SKILL.md \
  --repo owner/repo
```

Commit `skill-eval-badge.json` (and `eval_out/report.md`) to your repo, then paste the printed Markdown into `README.md`.

---

## Option B: Immutable Self-Hosted Worker (`--publish`)

Deploy a Cloudflare Workers + D1 service to **your own** Cloudflare Free Plan account, set your credentials locally, and publish immutable reports:

```bash
export SKILL_EVAL_PUBLISH_URL="https://your-worker.your-subdomain.workers.dev"
export SKILL_EVAL_PUBLISH_SECRET="your-secret"

python scripts/summarize_eval.py report \
  --csv eval_out/results.csv --out eval_out/report.md \
  --publish --skill-md /path/to/SKILL.md --repo owner/repo
```

- **Traceable Provenance**: Computes `SKILL.md` SHA-256 locally so readers can verify the exact skill version tested.
- **Privacy Guarantee**: Aggregates only token counts, pass rates, and per-task summaries — local file paths and `ConvID`s are never uploaded.

---

## CLI Options (`summarize_eval.py report`)

| Flag | Default | Purpose |
| :--- | :--- | :--- |
| `--badge-json <path>` | `""` | Write static Shields.io Endpoint JSON (Option A). |
| `--publish` | `false` | POST immutable report to `SKILL_EVAL_PUBLISH_URL` (Option B). |
| `--publish-url <url>` | `$SKILL_EVAL_PUBLISH_URL` | Override Worker base URL. |
| `--repo <owner/name>` | `""` | GitHub repository slug (required for `--publish`). |
| `--skill-md <path>` | `--candidate-skill` | `SKILL.md` file or folder for SHA-256 & skill name. |
| `--skill-name <name>` | Frontmatter `name` | Override skill display name. |
| `--badge-tier <tier>` | All tiers | Filter badge metrics to one tier (e.g. `flash_lite`, `pro`). |
| `--badge-style <style>` | `flat` | `flat`, `flat-square`, `for-the-badge`, or `plastic`. |
| `--badge-branch <branch>` | `main` | Git branch used in Option A Raw URL hints. |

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
