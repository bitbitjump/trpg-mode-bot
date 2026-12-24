# trpg-mode-bot

這個專案從骰聲迴響公開介紹頁、BOOTH 作者公開作品頁與 itch.io 官方 RSS 篩選可確認的 TRPG 劇本，優先論壇已有專屬標籤的系統，以 CoC、D&D 為主，依配額與永久歷史選出每日推薦，翻譯成繁體中文，再以 Discord Bot 為每一本建立一篇獨立的論壇貼文。

手動發布已於 2026-12-03 完成五篇真實論壇貼文測試（四本免費、一本付費），已保存貼文 ID 與永久歷史。新增來源於 2026-12-04 完成五本 CoC 真實預覽驗收（骰聲迴響三本、BOOTH 兩本），85 項測試通過。已啟用每日台灣時間 08:00 的 GitHub Actions 排程；使用者電腦不需保持開機。

## 推薦偏好與 X／Twitter

優先論壇已有專屬標籤的系統：`preferred_systems: ["CoC", "D&D", "DX3", "Cyberpunk", "NC", "Warhammer 40K"]`；不足才由其他系統補位。使用者已將發布節奏調整為每日最多三本、至少兩本免費、最多一本付費；價格未確認作品以非免費名額保守計算。

`max_per_system: 2` 限制同系統每日最多兩本。有合格候選時，優先取當日尚未出現的論壇專屬系統，再取同系統第二本；CoC、D&D 是同等使用次數時的優先順序，不會先用 CoC 塞滿名單。免費配額優先於混搭，不足寧可少發，不為湊系統捏造資料。翻譯候選也採相同混搭策略並保留備援，避免其他系統在翻譯前被擠掉。多系統作品會占用每個適用系統的名額，其他系統共用「其它系統」名額。當日重跑會計入已送達的系統與付費數量，不會突破配額。

相同系統內依序取骰聲迴響、BOOTH、itch.io，再依公開清單順序；這不是 X 按讚數或跨平台人氣排名。預覽的 `systems` 欄位列出新候選、翻譯候選、翻譯成功及最終選取的系統分布，便於區分來源不足與篩選問題。

免費與付費劇本皆可推薦。每篇附「取得／購買」原始頁連結；BOOTH 與 itch.io 優先讀取原作 Product 的即時價格與幣別，查不到金額時明示以來源頁面為準，不把附件或下載連結當作免費完整劇本證據。

骰聲迴響使用已通過真實驗收的 [繁中入口](https://www.dicecho.com/zh-Hant) 發現候選，再從劇本頁公開的 Game 結構化資料讀取名稱、規則、介紹、作者與封面；遵守 5 秒抓取間隔。不下載全文、不使用登入後介面，網站預設佔位圖不當成劇本封面。只在介紹明示「本模組免費」時標記免費，否則明示價格未確認並附資訊／取得來源。BOOTH 原作 ID 會加入跨來源去重，避免同本劇本分開推薦。

BOOTH 透過公開搜尋頁發現 CoC、DX3 與 NC 候選，從作品明示的規則名稱辨識系統，逐本讀取 Product 結構化資料、價格、販售狀態與下載版本；目前只接受單一完整數位下載版本，混合版本、試閱、購買者贈品與素材頁會保守排除。itch.io 另涵蓋 D&D 一般榜單、Cyberpunk 冒險與 Warhammer 候選；搜尋標籤只用於發現，仍須從作品頁確認適用規則，不能把題材當成系統。只翻譯作品頁公開簡介，不下載劇本或圖片。發布者／店鋪名稱不冒充執筆作者。

作品頁明列的作者 X／Twitter 連結會附在 Discord 貼文中，但不當成額外作品 URL 去重，也不冒稱已讀取作者推文。X 官方讀取 API 採付費計量，因此為維持零費用，**未啟用 X 自動搜尋或付費 API**。目前替代來源為作者的 BOOTH 公開作品頁；[X 官方定價](https://docs.x.com/x-api/getting-started/pricing)。

## 已實作

- itch.io 官方公開 RSS adapter，涵蓋免費 module／one-shot／scenario 清單與一般榜單，使用原始順位而非主觀人氣分數；商店標籤不能單獨證明作品是劇本。
- 排除規則書、素材包、角色卡與工具包；作品頁仍須有劇本語意及公開封面。
- 每日最多 3 本、至少 2 本免費、最多 1 本付費、同系統最多 2 本；免費不足時不以付費補滿。
- 以來源 ID、正規化 URL、作者＋作品名永久去重。
- Gemini API 結構化翻譯：名稱與簡介一起翻譯，限制為臺灣繁中、忠於原文且不得補寫。
- API key 只由 GitHub Secret 注入；不在使用者電腦或 Git repository 儲存、下載模型。
- 固定 Discord 論壇；預覽使用 `thread_name`，Bot API 使用 `name`，最多 5 個 `applied_tags`，禁止 mentions。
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

本機不需要安裝或下載翻譯模型。若只做離線測試，執行 `python -m pytest` 即可；真實翻譯由 GitHub Actions 以 `GEMINI_API_KEY` 呼叫 Gemini API。

目前預設穩定版 `gemini-3.5-flash-lite`，並對 429/503 等暫時錯誤採有限次數的指數退避重試。依 Google 現行定價頁，它提供免費 tier，但額度與政策可能變動；免費 tier 送出的內容可能用於改善 Google 產品。程式遇到額度用盡、API key 錯誤或無效結構化回應會停止，不會改用付費服務或貼出未翻譯內容。

dry-run 不發 Discord，也不修改正式歷史。預覽會寫到 `artifacts/preview.json`，內容包含最多三篇論壇貼文的標題、embed、標籤 ID、封面 URL、配額與系統統計。未達 3 本或 2 本免費時程式回傳狀態碼 2，這是刻意的 degraded 結果；符合免費配額的較少篇數仍可正式發布。

## Discord 論壇設定

1. 沿用 Discord Bot Application，將 Bot 邀請到伺服器；不需要建立 Webhook 或 Cloudflare Worker。
2. 在目標「論壇」頻道授予 Bot **View Channel、Send Messages、Embed Links** 權限。Discord 的論壇發文 API 只檢查 `SEND_MESSAGES`，但 Bot 仍需能看到頻道與顯示 embed。
3. 開啟 Discord 開發者模式，對目標論壇頻道按右鍵複製頻道 ID。
4. 在 GitHub repository 的 Settings → Secrets and variables → Actions 新增 `DISCORD_BOT_TOKEN`。論壇 ID 固定在 `config.yaml` 的 `discord.forum_channel_id`；可選的 `DISCORD_FORUM_CHANNEL_ID` secret 若不同則會停止，避免誤發。
5. 不要把 Token 貼進聊天、`config.yaml`、Git commit 或命令歷史。

翻譯另需在 [Google AI Studio API Keys](https://aistudio.google.com/apikey) 建立免費 tier API key，並在相同 GitHub Secrets 頁面新增 `GEMINI_API_KEY`。不要把任何 key 貼進聊天、程式碼、設定檔或命令歷史；也不要啟用 Cloud Billing，除非你日後明確決定使用付費 tier。

目前固定發布至 [劇本論壇](https://discord.com/channels/1576853504570691615/1577004992768901200)。每次連線會確認頻道類型、頻道 ID 及伺服器 ID，並讀取該論壇最新的 `available_tags` 與強制標籤規則。

`auto_tags: true` 會依已確認的價格匹配「免費／付費／自由定價／限時免費」等既有名稱，再以遊戲系統名稱做完整比對（忽略大小寫、全半形及分隔符號）。不會用描述猜標籤，也不會建立新標籤。不同名稱可透過下方 ID 對應表明確指定；不自動使用管理員專屬標籤。論壇強制標籤卻無匹配時，整批在發送前停止。

已讀取「劇本分享」論壇的七個現有系統標籤並設定 ID 對應：dnd、coc、dx3、cyberpunk、nc、戰錘40k、其它系統。系統僅由來源的明確系統標籤，或「for／compatible with／using 某系統」等文字辨識；賽博龐克題材不會被當成 Cyberpunk 規則系統。已確認的 Mothership、Cairn、Mörk Borg、Challengers of Vanth、Crackbrain 等其他系統及明確標示 system-neutral 的劇本使用「其它系統」；多系統會保留並去除重複標籤，不明的系統不猜填。

以下命令只讀取頻道與標籤，不發布、不呼叫翻譯；也可在 Actions 選擇 `inspect-discord`：

```powershell
python -m trpg_bot inspect-discord
```

GitHub Actions dry-run 也會檢查真實論壇，將實際標籤 ID 寫入預覽；本機沒有 Bot Token 時僅做離線預覽。

設定範例：

```yaml
discord:
  forum_channel_id: "1577004992768901200"
  guild_id: "1576853504570691615"
  auto_tags: true
  required_tags: false
  default_tag_ids: []
```

自動比對無法涵蓋論壇自訂名稱時，可把 `inspect-discord` 查到的既有 ID 填入明確對應表。發送前會驗證 ID 屬於固定論壇且非管理員專屬標籤：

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
gh repo create trpg-mode-bot --private --source=. --remote=origin --push
gh workflow run daily.yml -f mode=dry-run
gh run list --workflow daily.yml
```

不要建立公開 repository；也不要 force push。CI 只讀內容，daily workflow 的寫入權限只供正式發布時保存狀態。

dry-run 成功後，下載 `trpg-preview` artifact，人工檢查：

- 是否真的都是可遊玩的劇本，而非規則或素材。
- 每本皆有合法來源連結、公開作者或發布者、封面及可確認的價格／取得來源。
- 至少兩本完整劇本能免費取得。
- 日文、英文與其他來源的繁中翻譯可讀且沒有補寫資訊。
- Discord 標題與標籤 ID 正確。

接著在測試論壇做一次明確的 publish 測試：

```powershell
# 先把 config.yaml 的 publishing.enabled 改為 true、提交並推送
gh workflow run daily.yml -f mode=publish
```

再次執行 publish 應顯示當日已完成，不能重複建立貼文或突破當日配額。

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

已確認送達的紀錄不能被改回未送達或換成另一組貼文 ID；重複確認同一組 ID 不會增加歷史筆數。未送達作品重新規劃時會更新價格、免費狀態及系統，已送達作品的資料保持原樣。正式發送前再次以永久歷史及同批作品的 ID、URL、別名去重，並優先送出免費作品。當日已達上限會在呼叫 Discord、抓取來源與翻譯前結束。`--dry-run` 與 `--publish` 不可同時使用。

狀態推送失敗時，程式會先讀回遠端 commit，確認 GitHub 是否其實已接受，再有限次重試（最多三次推送）。若遠端已有分歧則停止，不自動合併或覆寫去重狀態。這些重試只保存狀態，不會重送 Discord 請求。

HTTP 4xx 明確拒絕的貼文記為 `failed`；逾時、5xx 或成功回應缺少貼文 ID 則保留 `uncertain`，必須核對後才能繼續。正式發布遇到未解決項目，會在抓取來源及翻譯前停止，並在 Actions 摘要列出日期與劇本 ID。失敗執行另外保存 `trpg-state-recovery` artifact（30 天），供核對尚未推送的狀態與貼文 ID；不可直接以 artifact 覆蓋較新的永久紀錄。

2026-12-17 修復紀錄：12/6 的 GitHub 推送回報失敗，但遠端已保存 pending commit `a32005b`，造成後續每日排程被安全鎖擋住。[該次執行日誌](https://github.com/bitbitjump/trpg-mode-bot/actions/runs/47609482901)確認程式在 Discord POST 前退出，因此將該筆待發項目標記為未送達；既有 17 篇成功貼文與永久去重紀錄保留。

## 每日 08:00（已啟用）

`.github/workflows/daily.yml` 已設定以下雲端排程，並保留手動 dry-run／publish／inspect-discord：

```yaml
  schedule:
    - cron: "0 8 * * *"
      timezone: "Asia/Taipei"
```

GitHub 排程可能延遲。若 GitHub 帳號或 repository 不支援 timezone 欄位，可改用 UTC `0 0 * * *`。正式排程的 job 要以 publish 模式執行；啟用前也請在 GitHub Billing 確認不允許超額付費。

## 已知限制

- itch.io 的 TTRPG 標籤同時包含完整遊戲、工具與劇本，關鍵字篩選故意保守，因此不保證單一來源每天都有足量合格劇本。
- RSS 榜單順序可作平台內人氣依據，但不是跨平台的絕對全球人氣。
- itch.io 使用官方 RSS；BOOTH 使用公開搜尋頁與 Product 結構化資料，頁面結構改變或存取失敗時會回報來源錯誤。TALTO 尚未啟用。
- 外部 embed 圖片不保證成為 Discord 論壇列表封面。要用附件封面，必須先確認圖片再散布授權，再新增 multipart 上傳。
- 真實來源、繁中預覽與 Discord 發送已驗收。未完成翻譯、價格／來源無法確認或圖片不合格的候選會被排除；額度或服務錯誤不會觸發付費升級。中文來源直接轉為臺灣繁中，外文未完成翻譯時只重試一次。
- `pyproject.toml` 仍保留 NLLB 作為可選開發備援，但 daily workflow 不會安裝或下載它。

## 資料與安全

`data/history.json` 永久保存成功發布紀錄；`data/daily_state.json` 保存當日發送狀態。狀態檔損壞會直接停止，不會重建空檔後冒險重發。圖片只使用來源允許的遠端公開 URL，不存進 Git；Bot Token 只從環境變數讀取，日誌不輸出秘密。

官方技術依據：

- [itch.io RSS 文件](https://itch.io/docs/api/overview)
- [Discord Channel 與 Forum Tag API](https://docs.discord.com/developers/resources/channel)
- [GitHub Actions workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax)
