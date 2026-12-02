# TRPG 每日劇本推薦 Bot

這個專案從 itch.io 的公開官方 RSS 候選中篩選可確認的 TRPG 劇本，依榜單順位、免費配額與永久歷史選出每日推薦，翻譯成繁體中文，再以 Discord Webhook 為每一本建立一篇獨立的論壇貼文。

目前是「可做 dry-run、尚未開啟正式排程」的安全初版。正式發布被 `publishing.enabled: false` 擋住，必須先在 GitHub Actions 完成來源、CPU 翻譯與測試論壇驗收。

## 已實作

- itch.io 官方公開 RSS adapter，使用榜單原始順位而非主觀人氣分數。
- 排除規則書、素材包、角色卡與工具包；作品頁仍須有劇本語意及公開封面。
- 每日最多 5 本、至少 2 本免費、最多 3 本付費；免費不足時不以付費補滿。
- 以來源 ID、正規化 URL、作者＋作品名永久去重。
- NLLB-200 CPU 翻譯（延遲載入），簡體中文則以 OpenCC 轉臺灣繁中。
- Discord 論壇 `thread_name`、最多 5 個 `applied_tags`、`wait=true`、禁止 mentions。
- 保存首則 Message ID 與 Forum Thread ID。
- 原子 JSON 狀態；送出前標記 `pending` 並推送，逾時改成 `uncertain`，禁止自動重送。
- pytest 離線測試、CI，以及手動 dry-run / publish GitHub Actions。

## 本機開發

需要 Python 3.12。Windows 可從 [Python 官方下載頁](https://www.python.org/downloads/windows/) 安裝；安裝時勾選 `Add python.exe to PATH`。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install '.[test]'
python -m pytest
```

需要實際翻譯時另外安裝 CPU 模型相依套件：

```powershell
python -m pip install '.[translate]'
python -m trpg_bot --dry-run
```

首次執行會從 Hugging Face 下載固定在 commit `f8d333a` 的 NLLB 模型；它的授權是 CC-BY-NC-4.0，且模型卡不建議直接視為正式生產級服務。本專案只按「私人、非商業分享」假設配置；若用途不同，請先重新檢查授權。模型不支援或無法可靠翻譯的候選會被跳過，不會貼原文假裝已翻譯。

dry-run 不發 Discord，也不修改正式歷史。預覽會寫到 `artifacts/preview.json`，內容包含五篇論壇貼文的標題、embed、標籤 ID、封面 URL 與配額統計。未達 5 本或 2 本免費時程式回傳狀態碼 2，這是刻意的 degraded 結果。

## Discord 論壇設定

1. 在 Discord 伺服器建立「論壇」頻道，不是一般文字頻道。
2. 開啟「編輯頻道 → 整合 → Webhooks」，建立 Webhook 並複製 URL。
3. 不要把 URL 貼進聊天、`config.yaml`、Git commit 或命令歷史。
4. 在 GitHub repository 的 Settings → Secrets and variables → Actions 新增 `DISCORD_WEBHOOK_URL`。

如果論壇沒有強制標籤，保留以下設定即可：

```yaml
discord:
  required_tags: false
  default_tag_ids: []
```

如果論壇要求標籤，`applied_tags` 必須填「既有標籤的 snowflake ID」，不是顯示名稱。可由伺服器管理員使用 Discord API `GET /channels/{forum_channel_id}` 查看回應中的 `available_tags`；只在設定階段使用具備 View Channel 權限的 Bot token，且不要把 token 放進本專案。把取得的 ID 填入：

```yaml
discord:
  required_tags: true
  default_tag_ids: ["預設標籤ID"]
  price_tag_ids:
    free: "免費標籤ID"
    paid: "付費標籤ID"
  system_tag_ids:
    "CoC 7th": "CoC標籤ID"
```

程式只套用既有標籤，不會自行改動 Discord 伺服器。最多套用 5 個標籤。

## GitHub 部署

這台開發環境若沒有 GitHub CLI，可先從 [GitHub CLI 官方安裝說明](https://cli.github.com/)安裝，再執行：

```powershell
gh auth login
git add .
git commit -m "feat: implement TRPG Discord forum bot"
gh repo create trpg-discord-bot --private --source=. --remote=origin --push
gh workflow run daily.yml -f mode=dry-run
gh run list --workflow daily.yml
```

不要建立公開 repository；也不要 force push。CI 只讀內容，daily workflow 的寫入權限只供正式發布時保存狀態。

dry-run 成功後，下載 `trpg-preview` artifact，人工檢查：

- 是否真的都是可遊玩的劇本，而非規則或素材。
- 五本皆有合法來源連結、作者、封面及可信價格。
- 至少兩本完整劇本能免費取得。
- 日文、英文與其他來源的繁中翻譯可讀且沒有補寫資訊。
- Discord 標題與標籤 ID 正確。

接著在測試論壇做一次明確的 publish 測試：

```powershell
# 先把 config.yaml 的 publishing.enabled 改為 true、提交並推送
gh workflow run daily.yml -f mode=publish
```

再次執行 publish 應顯示當日已完成，不能重複建立五篇。

## 異常送達與 reconcile

網路逾時或 Discord 5xx 代表「可能已送達」。程式會把項目標記為 `uncertain` 並停止，不會重送。先到 Discord 人工核對：

```powershell
# 確認已送達
python -m trpg_bot reconcile --date 2026-12-02 --stable-id itch:ID `
  --delivered --message-id MESSAGE_ID --thread-id THREAD_ID

# 確認未送達
python -m trpg_bot reconcile --date 2026-12-02 --stable-id itch:ID --not-delivered
```

檢查 JSON 後提交並推送狀態。已送達的 reconcile 會同步加入永久歷史。

## 啟用每日 08:00

目前 `.github/workflows/daily.yml` 故意只有 `workflow_dispatch`。通過真實 dry-run 與測試論壇驗收後，再在 `on:` 下加入：

```yaml
  schedule:
    - cron: "0 8 * * *"
      timezone: "Asia/Taipei"
```

GitHub 排程可能延遲。若 GitHub 帳號或 repository 不支援 timezone 欄位，可改用 UTC `0 0 * * *`。正式排程的 job 要以 publish 模式執行；啟用前也請在 GitHub Billing 確認不允許超額付費。

## 已知限制

- itch.io 的 TTRPG 標籤同時包含完整遊戲、工具與劇本，關鍵字篩選故意保守，因此不保證單一來源每天都有足量合格劇本。
- RSS 榜單順序可作平台內人氣依據，但不是跨平台的絕對全球人氣。
- 目前只有 itch.io 經官方 RSS 文件確認；BOOTH、TALTO 等來源尚未啟用。
- 外部 embed 圖片不保證成為 Discord 論壇列表封面。要用附件封面，必須先確認圖片再散布授權，再新增 multipart 上傳。
- 尚未在標準 GitHub runner 實測 NLLB 的 20 分鐘限制、記憶體與翻譯品質；未通過前不可宣稱已正式完成。

## 資料與安全

`data/history.json` 永久保存成功發布紀錄；`data/daily_state.json` 保存當日發送狀態。狀態檔損壞會直接停止，不會重建空檔後冒險重發。圖片只使用來源允許的遠端公開 URL，不存進 Git；Webhook URL 只從環境變數讀取，日誌不輸出秘密。

官方技術依據：

- [itch.io RSS 文件](https://itch.io/docs/api/overview)
- [Discord Execute Webhook](https://docs.discord.com/developers/resources/webhook#execute-webhook)
- [GitHub Actions workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax)
