# skill-eval

[English](./README.md) | **繁體中文**

寫好或改完 Skill 後，讓 Agent 在關閉和開啟 Skill 時各做一次同樣的任務。例如請它將名單排序、去重，再檢查兩份輸出是否正確、各用了多少 Token。

![同一模型在 Skill 關閉和開啟時各執行一次相同任務，比較是否通過、Token 用量與耗時。](./assets/concept_eval.jpg)

## 請 Agent 安裝

> 請幫我安裝 <https://github.com/ethanchen-ai/skill-eval>，並告訴我怎麼用。

Agent 安裝時請選 repo 根目錄，確認環境能找到 [skill-eval 的執行規格](./SKILL.md)。評測需要 Python 3.8+。

## 使用

> 請用 `skill-eval` 評估 `/path/to/skill`。

預設 Quick 使用同一模型。在[合成日誌範例報告](./docs/quick-start.md#範例報告)中，兩次都通過，開啟 Skill 後從 1,100 降到 1,000 Token，少用 9.1%。結論只限這個任務。要測試 Agent 何時選用 Skill，以及跨任務、跨模型的效果，可要求 **Full 評測**。[查看跨模型實測結果](./docs/benchmark-example.zh-TW.md)

[手動執行評測](./docs/quick-start.md#手動執行評測) · [MIT 授權](./LICENSE)
