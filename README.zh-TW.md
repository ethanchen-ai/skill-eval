# skill-eval

[English](./README.md) | **繁體中文**

適合用來測試自己打造的 Workflow Skill：寫好或修改後，讓 Agent 在關閉與開啟 Skill 的狀態下各執行一次相同任務，比較任務是否成功、消耗多少 Token 與耗時，作為後續讓 Agent 優化調整的依據。

![同一模型在 Skill 關閉和開啟時各執行一次相同任務，比較是否通過、Token 用量與耗時。](./assets/concept_eval.jpg)

## 請 Agent 安裝

> 請幫我安裝 <https://github.com/ethanchen-ai/skill-eval>，並告訴我怎麼用。

Agent 安裝時請選 repo 根目錄，確認環境能找到 [skill-eval 的執行規格](./SKILL.md)。評測需要 Python 3.8+。

## 使用

> 評估 `/path/to/skill`，輸入檔：`<input_file>`，任務：`<task>`。

請在要求評測時提供輸入資料與任務指令（`skill-eval` 只負責執行對照測試與計算分數）。通過條件可先省略——開跑前 Agent 會先草擬具體的驗收標準請您確認，確認後才開始執行。

預設的 Quick 模式使用同一模型進行對照。在[離線模擬範例報告](./docs/quick-start.md#範例報告)（使用預先錄製的模擬紀錄，不需呼叫模型）中，關閉 Skill 與開啟 Skill 兩次執行皆通過驗收，而開啟後 Token 用量從 1,100 降到 1,000，減少了 9.1%。若要測試 Agent 是否在適當時機觸發 Skill、比較跨任務與跨模型的表現，並產生可貼在專案首頁的 [README 評測徽章](./references/badges.zh-TW.md)（僅完成 **Full 評測** 可產生徽章），請改用 **Full 評測**。[查看跨模型實測結果](./docs/benchmark-example.zh-TW.md)

## 評測模式

| 模式 | 適用情境 | 需提供資料 | 產出 | README 徽章 |
| :--- | :--- | :--- | :--- | :---: |
| **Quick（預設）** | 新建或修改 Skill 後，用單一任務快速檢查效果 | 1 組任務指令與輸入檔（通過條件選填） | `0–2` 分 + 關閉／開啟 Skill 的 Token 與通過率比較（[離線模擬範例報告](./docs/quick-start.md#範例報告)） | 否 |
| **Full** | 測試觸發準確度、跨任務穩定性與跨模型基準評測 | 觸發測試集（`triggers.json`）、多任務輸入檔與驗收腳本 | `0–10` 分、等級與證據層級（[實測結果](./docs/benchmark-example.zh-TW.md)） | 是（[徽章產生與解讀指南](./references/badges.zh-TW.md)） |

[手動執行評測](./docs/quick-start.md#手動執行評測) · [MIT 授權](./LICENSE)
