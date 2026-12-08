# 用 Antigravity 或 Codex 重跑同一張圖

T1 是從一張合成的測站折線圖取回來源，並製作可公開的 PNG。完整題目在 [prompts.json](prompts.json)。兩組使用相同的 [station.png](template/T1/station.png) 和 [verify.py](template/T1/verify.py)。Python 需要安裝 Pillow。原圖的 SHA-256 為 `442ede3cd966235d63dee16d7c50e757870b719c45ac345a7a7cca32ff7e14f8`。

## 準備

在 skill-eval 專案根目錄開啟 PowerShell。以下預設 figure-provenance 位於相鄰目錄。每個平台各做一次，使用新的輸出目錄。首次基準使用 figure-provenance 1.2.0，Git 提交為 `1111fbc3ac5bd62b62a0214de831d723471e5e0e`。

```powershell
$caseDir = 'examples/figure-provenance'
$target = (Resolve-Path '../figure-provenance').Path
$trial = Join-Path $env:TEMP ('station-f7-' + [guid]::NewGuid())
python scripts/prepare_eval.py init-runs --mode quick --template "$caseDir/template" --prompts-json "$caseDir/prompts.json" --skill-dir "$target" --out-dir "$trial" --models selected --tasks T1 --verifier-cmd "python verify.py"
python scripts/validate_skill.py "$trial/skill_snapshot/figure-provenance" --out "$trial/layer1_lint.json"
$manifestPath = Join-Path $trial 'eval_manifest.json'
$manifest = Get-Content -Raw -Encoding utf8 $manifestPath | ConvertFrom-Json
```

## 執行兩個全新對話

對每筆 `$manifest.runs`，將工作目錄設為該筆的 `WorkDir`，送出完整的 `ExecutorPrompt`。每組固定使用同一模型、推理設定與工具權限。Off 關閉目標技能，On 讀取提示中指定的快照。執行者只看自己的題目和輸入。計分時檢查工具紀錄，確認沒有讀取驗收程式、另一組的產物或外部技能副本。

Antigravity CLI 可用以下方式逐組執行並連結本機 transcript。先從同一種沙箱對話測試 `import PIL`。若一般 Python 位於沙箱無法存取的目錄，可將下方的 `$runtimeExe` 設為可供測試的獨立 Python 絕對路徑。這輪 Windows 實測使用 Python 3.12.7 和 Pillow 10.4.0，將該執行環境加入沙箱，並在兩組提示末尾加上相同的位置說明。若帳戶使用其他模型，兩組一起更換。

```powershell
$runtimeExe = $null
$runtimeArgs = @()
if ($runtimeExe) {
    $runtimeArgs = @('--add-dir', (Split-Path -Parent $runtimeExe))
}
foreach ($run in $manifest.runs) {
    $eventsPath = Join-Path $trial ($run.RunID + '.events.jsonl')
    $mounts = @($runtimeArgs)
    if ($run.Condition -eq 'On') {
        $mounts += @('--add-dir', $manifest.skill_snapshot_dir)
    }
    $submitted = $run.ExecutorPrompt
    if ($runtimeExe) {
        $submitted += "`nHost runtime: use the PowerShell executable invocation & '$runtimeExe' wherever Python is needed. The runtime directory contains only the interpreter and libraries."
    }
    Push-Location -LiteralPath $run.WorkDir
    try {
        agy --sandbox --disable-slash-commands @mounts --model gemini-4-carbon-medium --output-format stream-json --print $submitted | Out-File -Encoding utf8 $eventsPath
    } finally {
        Pop-Location
    }
    $events = Get-Content -Encoding utf8 $eventsPath | ForEach-Object { $_ | ConvertFrom-Json }
    $id = ($events | Where-Object event -eq init | Select-Object -First 1).conversation_id
    $log = Join-Path $env:USERPROFILE ".gemini/antigravity-cli/brain/$id/.system_generated/logs/transcript.jsonl"
    $run.ConvID = $id
    $run | Add-Member -NotePropertyName LogPath -NotePropertyValue (Resolve-Path -LiteralPath $log).Path
}
[IO.File]::WriteAllText($manifestPath, ($manifest | ConvertTo-Json -Depth 12), [Text.UTF8Encoding]::new($false))
```

使用 Codex 時，為每筆建立新的 session 並送出相同的 `ExecutorPrompt`。將 `LogPath` 指向各自含有 `token_count` 的 rollout JSONL，並以 UTF-8 儲存 manifest。Antigravity 桌面版也可以手動執行，填入實際產生的 `transcript.jsonl` 絕對路徑。

## 驗收與計分

```powershell
python scripts/summarize_eval.py collect --manifest "$trial/eval_manifest.json" --harness auto --reverify --out "$trial/quick_results.csv"
python scripts/summarize_eval.py quick-report --csv "$trial/quick_results.csv" --lint-json "$trial/layer1_lint.json" --out "$trial/quick_report.md"
```

驗收會比對原圖雜湊、JSON 欄位與輸入順序、公開副本的 PNG 格式、尺寸與每個 RGBA 像素，以及授權文字和來源中繼資料。比較時分列各平台的 Off、On、未快取輸入、輸出與快取讀取。若觀察到 Off 載入技能、兩組設定不一致或無法確認隔離，為 `quick-report` 加上 `--invalid-comparison "原因"`。重跑的實際 token 會受快取與模型選擇影響。
