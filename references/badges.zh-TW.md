# 動態 Token 節省徽章（免架站或自架皆可）

`summarize_eval.py report` 提供兩種不共用他人伺服器、完整保護隱私的 Shields.io 徽章產生方式。除非明確加上 `--publish`，否則不會連往任何外部服務。

## 方案比較

| 方案 | 參數 | 需要伺服器？ | 適用情境 |
| :--- | :--- | :---: | :--- |
| **方案 A：靜態 JSON** | `--badge-json` | **不需要**（GitHub Raw） | 零門檻，把徽章 JSON 放在自己 Repo 即可顯示。 |
| **方案 B：自架不可竄改後端** | `--publish` | **你自己的** Cloudflare 免費版 | 需要不可事後修改的唯讀報告頁與 `SKILL.md` SHA-256 溯源驗證。 |

---

## 方案 A：免架站靜態徽章（`--badge-json`）

直接在本地產出同款視覺的 Shields.io Endpoint JSON，並印出指向 `raw.githubusercontent.com` 的 README Markdown 語法：

```bash
python scripts/summarize_eval.py report \
  --csv eval_out/results.csv --out eval_out/report.md \
  --badge-json skill-eval-badge.json \
  --skill-md /path/to/SKILL.md \
  --repo owner/repo
```

將產出的 `skill-eval-badge.json`（與 `eval_out/report.md`）提交到你的 GitHub Repo，再把終端機印出的 Markdown 貼進 `README.md` 即可。

---

## 方案 B：不可竄改自架報告頁（`--publish`）

將 Cloudflare Workers + D1 服務部署到**你自己的** Cloudflare Free Plan 帳號，並在本地設定環境變數後上傳報告：

```bash
export SKILL_EVAL_PUBLISH_URL="https://your-worker.your-subdomain.workers.dev"
export SKILL_EVAL_PUBLISH_SECRET="your-secret"

python scripts/summarize_eval.py report \
  --csv eval_out/results.csv --out eval_out/report.md \
  --publish --skill-md /path/to/SKILL.md --repo owner/repo
```

- **可溯源驗證**：自動在本機計算 `SKILL.md` 的 SHA-256 雜湊值，方便訪客比對測試當時的檔案版本。
- **隱私隔離**：只會彙總並上傳 Token 數據、通過率與逐題摘要，**絕不會**上傳本機路徑或 `ConvID`。

---

## CLI 參數總覽（`summarize_eval.py report`）

| 參數 | 預設值 | 說明 |
| :--- | :--- | :--- |
| `--badge-json <path>` | `""` | 輸出靜態 Shields.io Endpoint JSON（方案 A）。 |
| `--publish` | `false` | 上傳不可變報告至 `SKILL_EVAL_PUBLISH_URL`（方案 B）。 |
| `--publish-url <url>` | `$SKILL_EVAL_PUBLISH_URL` | 覆寫 Worker 服務網址。 |
| `--repo <owner/name>` | `""` | GitHub 專案名稱（`--publish` 必填）。 |
| `--skill-md <path>` | `--candidate-skill` | `SKILL.md` 檔案或目錄（計算 SHA-256 與讀取名稱）。 |
| `--skill-name <name>` | Frontmatter `name` | 覆寫徽章與報告顯示的 Skill 名稱。 |
| `--badge-tier <tier>` | 全部層級 | 僅彙總單一模型層級（如 `flash_lite`、`pro`）。 |
| `--badge-style <style>` | `flat` | 支援 `flat`、`flat-square`、`for-the-badge`、`plastic`。 |
| `--badge-branch <branch>` | `main` | 方案 A 產出 GitHub Raw URL 時使用的分支名稱。 |

---

## 品質閘門與配色規則

所有徽章統一採深岩灰左側標籤（`#0f172a`）搭配向量圖示與 `300` 秒快取：

| 狀態條件 | 右側色票 | 顯示文案格式 |
| :--- | :---: | :--- |
| **品質下降**（`skill_pass_rate < baseline_pass_rate`） | `#ea580c`（警示橘） | `⚠ -XX.X% · Degraded X/Y` |
| **節省 `>= 50%`** | `#059669`（翡翠綠） | `-XX.X% · Pass X/Y` |
| **節省 `25% – 49.9%`** | `#16a34a`（質感綠） | `-XX.X% · Pass X/Y` |
| **節省 `0.1% – 24.9%`** | `#d97706`（暖琥珀） | `-XX.X% · Pass X/Y` |
| **節省 `<= 0%`** | `#dc2626`（警示紅） | `+XX.X% · Pass X/Y` |
