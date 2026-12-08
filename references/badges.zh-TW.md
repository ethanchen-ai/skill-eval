# 動態 Token 節省徽章（免架站靜態 JSON 方案）

`summarize_eval.py report` 可直接在本機產生 Shields.io Endpoint JSON 檔案，讓你在自己的 `README.md` 顯示可驗證的 Token 節省徽章。整個流程**完全不需要架設伺服器**，也不會將本機路徑或對話紀錄傳送給任何外部服務。

只有**完整的 Full 評測**（至少 `2` 種模型層級 × `2` 項任務 × 各 `3` 次重複測試）才能產生徽章；Quick 模式依設計無法產出徽章。

---

## Agent 產出報告與徽章的標準流程

當使用者在完成 Full 評測後要求產生 README 徽章時，Agent 應依序執行並向使用者說明：

1. **確認資格**：確認 `results.csv` 來自完整的 Full 評測（至少 `2` 模型 × `2` 任務 × 各 `3` 次重複）。
2. **執行命令產出報告與徽章 JSON**：執行 `summarize_eval.py report`，傳入 `--csv`、`--out`、`--badge-json`、`--skill-md`、`--repo`，若有任務提示詞檔也一併傳入 `--prompts-json`：
   ```bash
   python scripts/summarize_eval.py report \
     --csv eval_out/results.csv \
     --prompts-json eval_out/prompts.json \
     --out eval_out/report.md \
     --badge-json skill-eval-badge.json \
     --skill-md /path/to/SKILL.md \
     --repo owner/repo
   ```
3. **向使用者解讀與回報結果**：
   - **先定義每個任務代號**：在列出數據表格或分數前，先清楚說明 `T1`、`T2` 等代號各自代表什麼任務與輸入。
   - **摘要報告核心結論**：先講 `0.0–10.0` 總分、等級（`A–F`）與證據層級（`E0–E2`），再說明關閉／開啟 Skill 的通過率變化與中位數 Token 節省／回本倍數。
   - **告知檔案輸出位置**：明確列出產出的 `report.md` 與 `skill-eval-badge.json` 檔案路徑。
   - **提供後續貼上步驟**：貼出終端機印出的 Markdown 徽章語法，並提醒使用者將 `skill-eval-badge.json`（與 `report.md`）提交並推送到自己的 GitHub Repo，Shields.io 才會透過 `raw.githubusercontent.com` 讀取並顯示徽章。

---

## CLI 參數總覽（`summarize_eval.py report`）

| 參數 | 預設值 | 說明 |
| :--- | :--- | :--- |
| `--badge-json <path>` | `""` | 在本機輸出靜態 Shields.io Endpoint JSON，並於終端機印出可貼進 README 的 Markdown 語法。 |
| `--repo <owner/name>` | `""` | GitHub 專案名稱（`owner/repo`），用來組成 `raw.githubusercontent.com` 的徽章提示網址。 |
| `--skill-md <path>` | `--candidate-skill` | 目標 `SKILL.md` 檔案或目錄（用來計算 SHA-256 雜湊值與讀取 Skill 名稱）。 |
| `--skill-name <name>` | Frontmatter `name` | 覆寫徽章上顯示的 Skill 名稱。 |
| `--badge-tier <tier>` | 全部層級 | 只彙總單一模型層級的數據（例如 `flash_lite` 或 `pro`）。 |
| `--badge-style <style>` | `flat` | 徽章樣式，支援 `flat`、`flat-square`、`for-the-badge`、`plastic`。 |
| `--badge-branch <branch>` | `main` | 產生 GitHub Raw 網址時使用的分支名稱。 |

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
