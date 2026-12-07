# skill-eval

[English](./README.md) | **繁體中文**

在自己電腦上實際跑 **關 Skill（Off）vs. 開 Skill（On）** 對照測試，確認你寫的 **Workflow 型 `SKILL.md`** 裝上去後，是不是真的能**減少任務執行失敗、省下 Token、讓輕量模型取代大模型**。

![skill-eval 概念圖](./assets/concept_eval.jpg)

## 它幫你做什麼？

每個 Skill 都會先多佔一筆上下文 Token。`skill-eval` 用三個步驟幫你驗證這份 Skill 值不值得裝：

1. **快速體檢（`validate_skill.py`）**
   不用花 Token，1 秒內先檢查 `SKILL.md` 是否符合各家 AI 工具（Antigravity、Claude Code、Codex、Copilot CLI、Gemini CLI）的載入規格，並抓出失效連結、多餘檔案與高風險指令；加上 `--scan-all` 可一次檢查整個資料夾裡的所有 Skill。
2. **本機開／關對照測試（`prepare_eval.py`）**
   建立乾淨隔離的測試資料夾，讓小模型與大模型分別在**沒裝 Skill（Off）**與**有裝 Skill（On）**的狀態下跑同一組任務。
3. **自動讀紀錄與 0–10 評分（`summarize_eval.py`）**
   自動讀取 Antigravity、Claude Code、Codex CLI、Gemini CLI 的本機執行紀錄，算出通過率、每次成功消耗的 Token（`ETPS`）、速度變化，以及「輕量模型替代效果（小模型＋Skill 取代大模型）」。

## 適用與不適用的 Skill 類型

| 適用性 | 類型 | 常見例子 |
| :--- | :--- | :--- |
| **適合** | **有客觀對錯標準的 Workflow 型 Skill** | 函式庫／CLI／API 參考、資料抓取與分析、產品驗證、程式碼骨架、CI／維運 SOP |
| **不適合** | **缺乏客觀標準的主觀／創作型 Skill** | 寫文章、簡報與視覺美化、摘要潤稿、語氣規範、開放式創意發想（建議改用 [`darwin-skill`](https://github.com/alchaincyf/darwin-skill)） |

## 實測案例：[`figure-provenance`](https://github.com/ethanchen-ai/figure-provenance)（Gemini 本機 24 次測試）

以下為透過 Antigravity 在 **Gemini** 上實際執行的結果（`2` 模型 × `2` 任務 × 開/關 × 各 `3` 次 = `24` 次）：

- **模型（Model）**：`flash_lite`（輕量模型）vs. `pro`（旗艦模型）
- **任務（Task）**：`T1`、`T2`（`figure-provenance` 任務 1 與 2）

> **總分**：**10.0 / 10.0**（**A** 級）· **回本倍數**：`SKILL.md` 佔 `~1,011 tokens`，每次執行中位數淨省 **18,840 tokens**（**18.6 倍回本**）

### 關 Skill（Off）vs. 開 Skill（On）結果

| 模型 | 任務 | 通過率 | 每次成功 Token（ETPS） | 輸出 Token | 耗時 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `flash_lite` | T1 | 0% → 100% | 解鎖成功（`0` → `20,569`） | -65.7% | -52.9% |
| `flash_lite` | T2 | 33% → 100% | -70.9%（`73,952` → `21,497`） | -31.0% | -12.5% |
| `pro` | T1 | 100% → 100% | -49.5%（`88,753` → `44,811`） | -70.6% | -68.2% |
| `pro` | T2 | 100% → 100% | -23.7%（`90,150` → `68,747`） | -63.7% | -55.4% |

### 輕量模型替代效果（小模型＋Skill 取代大模型）

| 對照組合 | 通過率 | 加速倍數 | 每次成功 Token（ETPS） | 輸出 Token |
| :--- | :---: | :---: | :---: | :---: |
| `pro` 關 → `flash_lite` 開（T1） | 100% → 100% | **快 19.6 倍** | **-76.8%** | **-97.6%** |
| `pro` 關 → `flash_lite` 開（T2） | 100% → 100% | **快 22.4 倍** | **-76.2%** | **-98.4%** |

## 快速開始

需要 **Python 3.8+**。

```bash
git clone https://github.com/ethanchen-ai/skill-eval.git ~/.gemini/config/skills/skill-eval
```

```bash
# 1. 對單一 Skill 做靜態體檢（或加 --scan-all 掃描整個 skills 資料夾）
python scripts/validate_skill.py /path/to/skill --out-md eval_out/audit.md

# 2. 建立隔離的 Off vs. On 對照測試環境
python scripts/prepare_eval.py init-runs --template eval_out/template --skill-dir /path/to/skill \
  --out-dir eval_out --models flash_lite,pro --tasks T1,T2 --conditions Off,On --reps 3

# 3. 自動讀取本機紀錄並產出 0-10 Token-ROI 報告
python scripts/summarize_eval.py collect --manifest eval_out/eval_manifest.json --harness auto --out eval_out/results.csv
python scripts/summarize_eval.py report --csv eval_out/results.csv --lint-json eval_out/layer1_lint.json --out eval_out/report.md
```

詳細評分規則、觸發率測試與選用改版回歸關卡，請見 [references/eval-methodology.zh-TW.md](./references/eval-methodology.zh-TW.md)。

## 動態 Token 節省徽章（免架站或自架皆可）

`summarize_eval.py report` 提供兩種不共用他人伺服器、完全保護隱私的 Shields.io 徽章產生方式（除非明確加上 `--publish`，否則不會連往任何外部服務）：

### 方案 A：免架站靜態徽章（`--badge-json`）
完全不需伺服器或 Cloudflare 帳號。直接產出同款樣式的 Shields.io Endpoint JSON，連同報告放進你自己的 GitHub Repo，再用 `raw.githubusercontent.com` 網址即可顯示：

```bash
python scripts/summarize_eval.py report --csv eval_out/results.csv --out eval_out/report.md \
  --badge-json skill-eval-badge.json --skill-md /path/to/SKILL.md --repo owner/repo
```

### 方案 B：可溯源不可竄改報告頁（`--publish`）
若希望對外提供**無法事後竄改**的唯讀報告頁與 `SKILL.md` SHA-256 雜湊比對，可將 Cloudflare Workers + D1 服務部署到**你自己的** Cloudflare 免費帳號，並在本地設定環境變數：

```bash
export SKILL_EVAL_PUBLISH_URL="https://your-worker.your-subdomain.workers.dev"
export SKILL_EVAL_PUBLISH_SECRET="your-secret"

python scripts/summarize_eval.py report --csv eval_out/results.csv --out eval_out/report.md \
  --publish --skill-md /path/to/SKILL.md --repo owner/repo
```

- **內建品質閘門（防灌水）**：只要 `skill_pass_rate < baseline_pass_rate`，徽章就會自動鎖定成**橘色**並顯示 `⚠ -XX.X% · Degraded X/Y`，避免以犧牲正確率換取虛高省 Token 數字。
- **隱私隔離**：上傳內容僅含彙總數據與逐題 Token／通過率摘要，絕不會夾帶本機路徑或 `ConvID`。

## 相關專案與致謝

`skill-eval` 專注於**零外部依賴的 Workflow 型 Skill 本機 Token-ROI 實測**（多工具本機日誌自動解析、`ETPS`、額度放大倍數與輕量模型替代效果），與社群中其他優秀工具形成互補：

| 專案 | 核心定位 | 與 `skill-eval` 的關聯與靈感來源 |
| :--- | :--- | :--- |
| [**NVIDIA/SkillEvaluator**](https://github.com/NVIDIA/SkillEvaluator) | 企業級 CI/CD 閘門、500+ 安全規則、重複內容檢查與 Docker 沙盒評測 | 啟發了實測無提升時限制最高等第（C 級）的設計（ACES，arXiv:2608.20614）與輕量級 UTF-16 跨工具描述長度檢查。 |
| [**alchaincyf/darwin-skill**](https://github.com/alchaincyf/darwin-skill) | 自動迭代優化 Skill 與主觀創作類任務盲評 | 啟發了 `E0–E3` 證據分級、多 Skill 混測觸發準確率與防止檔案越改越肥的把關概念。 |
| **`ethanchen-ai/skill-eval`** | 多工具本機日誌解析、訂閱制 Token-ROI（`ETPS`）與用輕量模型取代大模型實測 | 純 Python 標準函式庫輕量評測套件（免 Docker／API Key），只負責量測與驗收把關，不自動改寫檔案。 |

完整參考論文與開源專案列表請見 [references/eval-methodology.zh-TW.md](./references/eval-methodology.zh-TW.md)。

## 授權

MIT License — 詳見 [LICENSE](./LICENSE)。
