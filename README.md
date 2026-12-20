# Duo 14.0.0-rc4 · Odoo 19 / Herdr / CLI 工作台

> **v16 Additive 升級**：DuoAI 現已新增 **AI Research Operating System** 控制層（零 LLM 雙主機 Watchdog、持久化佇列、單一所有權鎖、自適應額度路由、5 種工作模式與 Attention-Layered 監控 UI），並以唯讀模式整合 `final_CC_2026`（不中斷現有 Antigravity 訓練任務）。詳見 [RESEARCH_ORCHESTRATOR.md](RESEARCH_ORCHESTRATOR.md)。

v19.2 用 DuoAI 自身完成排程維護實測，並驗證隔離備份、重啟與回退。詳見 [Dogfooding](DOGFOODING_V192_REPORT.md)及[上線準備](PRODUCTION_READINESS_V192.md)。

v19.1 將獲准工具與舊派發收據接入同一任務佇列，並驗證非 ML 工程流程。詳見 [架構收斂](ARCHITECTURE_CONSOLIDATION_V191.md)、[工具規格](TOOL_RUNTIME_SPEC.md)及[實測紀錄](V191_ACCEPTANCE.md)。

v19 提供統一任務入口、動態 Agent 路由與 Projects／Conversation／Activity 工作區。詳見 [架構審查](ARCHITECTURE_AUDIT_V19.md)、[實測紀錄](RUNTIME_V19_VALIDATION.md)及[部署與回退](RUNTIME_V19_DEPLOYMENT.md)。

v18.1 將 agy 完成事件、原有多模型討論及下一輪派發串成有界限的自動互評循環。詳見 [Auto Peer Review](PEER_REVIEW_V181.md)。

v18 加入可恢復的研究執行閉環、隔離訓練與獨立審查。操作方式與授權範圍請見 [v18 架構與部署](RESEARCH_EXECUTION_V18.md)。

v17.5 的隔離部署加入運算節點協調、Agent 指令佇列與三輪真實派發驗證。詳見 [架構與部署](RESEARCH_OS_V17.md)及[驗證紀錄](RESEARCH_OS_V17_VALIDATION.md)。

Odoo 是交辦與決策的入口。Duo 負責模型、Docker 執行、實驗與 Git 驗收。兩者在同一台主機執行，沿用原本 Duo 的 SQLite 及檔案。套件只打包程式和部署設定，未包含任何實際資料庫或帳號憑證。

## 團隊流程

1. 在 Odoo「專案」打開任務，切到「Duo」，輸入可執行的目標及驗收條件，點「交辦 Duo」。原 Odoo 的任務欄位、找誰做、專案階段與留言仍照原流程管理。首版只傳送你在 Duo 頁籤填寫的需求。首次交辦建立對應研究主題，重試使用同一個交辦識別碼。下一筆交辦沿用同一主題及上一筆 Job 的上下文。
2. Odoo 的「Duo 專案任務同步」預設每分鐘執行，回填狀態、待回答問題、結論、版本指紋及可查核的產物。引擎斷線時會留下同步說明。同步只讀取與寫回工作狀態，本身不呼叫模型。
3. Duo 提出問題或實際受阻時，Odoo 會留一筆內部活動給具有 Duo 操作權限的任務負責人。沒有適合的負責人時交給交辦人。可以從 Duo 頁籤回覆相同的待決策問題。
4. 實測通過的版本可在 Odoo 點「核准此驗收版本」，記錄核准人並把同一驗收指紋回寫到 Duo 的專案進度。Duo 會確認版本、候選程式和證明產物。交付了文字草稿的工作不會自動取得程式驗收通過。原有的獨立驗收規則依然有效。

Odoo 內部用戶僅依原專案權限存取自己的任務。拿到「Duo 工作台操作員」群組的使用者也能開啟共用的原 Duo 工作台，所以請只授權本來就信任能操作整套 Duo 的人。Duo 仍使用同一主機帳號的模型額度。同步未連接 Odoo 財務、庫存或外部通訊服務。

## 模型與恢復策略

新增的自主 Agent 工作使用以下路由（既有明確指定的 Codex 模型優先）：

| 階段 | 預設模型 | 推理設定 |
|---|---|---|
| 一般規劃、需求釐清 | gpt-6.2-sol | low（light） |
| 實作、修復與草稿 | gpt-6.2-sol | medium |
| 重大決策及獨立審查 | Fable（已授權時） | 依 CLI 與設定 |
| 一般審查或 Fable 替代 | 依可用模型 | Codex medium |

Duo 以 CLI 的 `-c model_reasoning_effort="low"` 或 `"medium"` 傳送推理設定。可在連線進階設定指定其他 Codex 模型，或在主機設定環境變數 DUO_CODEX_MODEL 更改留空時的模型。實際帳號允許的模型仍以官方 CLI 為準。新規劃階段只產出規格；實作階段才產生候選程式。現有自主 Agent 接續時會補上分工設定。選擇單一供應商的私有工作區及手動停用 GPT 的設定繼續生效。

新版已排隊的自主 Agent 工作可以在服務重啟後接續。已手動暫停、執行不確定及舊版未明確排隊的工作保留原恢復規則。本機程序仍由原監督器追蹤。

ChatGPT 匯入會利用對話標題唯一匹配既有專案名稱，並自動連結相符的新增文字對話。模糊或無匹配的對話保留在匯入清單，等待手動分類；已取消連結的對話不會在重複匯入時重新連結。尚未導入完整語意分類、附件還原或自動增量同步。

## 本機持續整合

對已授權的本機 Git 工作區和分支，Duo 會依完成驗收後排隊的順序交付。另一個工作先進入同一分支造成基準移動時，後面的候選改動會沿用原規則重新測試，碰到衝突就保存成果，等待人處理。下載 Duo 的完整紀錄可得到 DRAFT_PR.md、驗收版本和日誌。PR 草稿保存在本機供複核，這版尚未串接遠端 GitHub Actions、自動開 PR 或合併。

Odoo 首次交辦建立 Duo 主題，後續交辦沿用原主題。優先使用主機的 Codex CLI，額度不足時依可用模型及主題權限切換。若需掛載指定工作區或授權 Git 分支，請在 Duo 的對應主題設定。Odoo 任務交辦不會自動挑選或寫入任何 Git 分支。

## 升級已安裝的 Odoo

1. 把 addons/duo_workbench 替換到原 Odoo 已使用的自訂 addons 目錄。保留原 Odoo 資料庫、Compose 專案及 volumes。
2. 以原 Odoo 服務環境升級模組 duo_workbench。可在 Odoo Apps 開啟應用更新，或對既有 Odoo 資料庫執行升級。使用前一版 Docker Compose 時，在**既有 Compose 專案目錄**先停止 Odoo，確認資料庫仍運作，再執行：
   
       docker compose stop odoo
       docker compose run --rm odoo odoo -d YOUR_DATABASE -u duo_workbench --stop-after-init
       docker compose up -d odoo

3. 停止舊版 Duo。用相同使用者從本套件目錄備份並啟動新版：

       python3 engine/migrate117.py backup
       python3 engine/Duo.py --no-browser

## 首次安裝

已有 Odoo 19 時，將 addons 加到現有 addons_path，安裝「Duo 研究工作台」。如需全新測試，附上的 compose.yaml 適用 Linux Docker，從本套件目錄執行：

    (umask 077; set -o noclobber; python3 -c 'import secrets; print("DUO_ODOO_DB_PASSWORD=" + secrets.token_hex(24))' > .env)
    docker compose up -d

開啟 http://127.0.0.1:8069 建立本機 Odoo 資料庫，更新 Apps 清單並安裝。設定原有內部用戶的「Duo 工作台操作員」權限，便可在「專案 → 任務 → Duo」使用。新版引擎仍只在 127.0.0.1:18747 執行，Odoo 須能在同一網路命名空間連到它。

## 隔離的 Odoo 開發驗收（Ubuntu）

開發用 Duo 必須獨立啟動在 127.0.0.1:18748，並使用既有的隔離
`--dev-state` 目錄。使用個別 Compose 專案名稱 `duo-v14-dev`、
專屬環境檔和 volumes，設定：

    DUO_ODOO_DB_PORT=55433
    DUO_ODOO_HTTP_PORT=8070
    DUO_UPSTREAM_PORT=18748

環境檔另須包含隨機、保密的 DUO_ODOO_DB_PASSWORD。三個埠均須
確認未被其他服務占用（18748 應為開發版 Duo）。Compose 指令皆須
使用相同的 `-p duo-v14-dev --env-file /path/to/dev.env`。這不是正式
資料遷移；不用停止原本的容器，亦不要用 production 的 Compose
project name。Odoo 和 PostgreSQL 都只開放本機連線。
未指定埠時，原始 8069、55432、18747 設定維持相容。

## 驗證與保留界線

HTTP 整合測試使用真正的 Duo 服務與隔離資料庫。測試涵蓋重複交辦只產生一筆工作、Odoo 欄位回寫映射、決策送回同一任務、證據版本核准和舊主題讀取。核心回歸涵蓋本機 Git 交付排隊與基準變動後重測。開發環境沒有 Odoo、PostgreSQL 或 Docker，Odoo 的模組安裝、排程與使用者畫面仍需在部署主機實測。測試用模型回覆不會消耗模型額度。

    python3 -m unittest discover -s tests -v
    cd engine
    python3 -m unittest discover -q

## Roadmap 驗收狀態

以下為 12.5 歷史基線，14.0 新功能請見下方。

12.5.0 為第一個增量版本。已完成模型分階段路由、同一 Odoo 任務接續研究主題、新版排隊恢復及初步歷史對話自動連結。既有版本化驗收與本機 Git 同分支佇列繼續可用。

仍待：實機 Odoo 安裝、資料庫遷移與 cron 驗收；Duo 建立專案後自動建立 Odoo 專案；完整 ChatGPT 記憶分類、通用 Tool Registry、資源並行控制及 LUNA；使用真正授權的模型從空白產出定時收集、資料庫、分析與通知程式的完整端到端驗收。本次測試的模型回覆以固定測資提供，不能當成真實模型已獨立完成的證據。

## Ubuntu 更新方式

先在前版服務終端按 Ctrl+C 停止服務。若已下載本 ZIP，從 Ubuntu 執行：

    mkdir -p "$HOME/DuoAI-140"
    python3 -m zipfile -e "$HOME/Downloads/Duo_Odoo_14.zip" "$HOME/DuoAI-140"
    cd "$HOME/DuoAI-140"
    python3 engine/migrate117.py backup --output "$HOME/.duo-research/studio-before-14.0-$(date +%Y%m%d-%H%M%S).sqlite"
    python3 engine/Duo.py --no-browser

已有 Odoo 者依上方模組升級流程，先備份 Odoo PostgreSQL 資料庫並更新既有 addons_path。Windows 以原本的 Tailscale／SSH 連線方式存取 Ubuntu；無需另裝 Duo 引擎。若要回退 Duo 引擎，可停止新版服務並從保留的舊版目錄啟動原 Duo.py。Odoo 資料庫若已升級，應搭配原模組及升級前的 Odoo 備份回復；回退前另備份當前資料。


## v14 候選版：整合責任與 CLI-Anything 概念

| 元件 | 唯一責任 |
|---|---|
| Odoo | 專案、任務、人類決策與優先度 |
| Duo | 模型路由、工作 ID、執行證據、專案驗收 |
| Herdr / Orca（擇一選配） | 顯示與承載本機模型終端，不另建任務或自動重跑 |
| CLI | 同一個 Duo HTTP API 的命令式入口，不另建資料庫 |
| LUNA | 只接收重要事件並回寫送達狀態 |

預設仍是既有 local 執行器，沒有新增硬性依賴。Herdr 適配器必須在已
安裝並運作的 Herdr Core/CLI（hc）主機驗證後才開啟。它以固定 argv
與工作識別碼啟動既有執行器，未確認啟動結果時保留紀錄並阻塞，不另起副本。

    DUO_RUNTIME=herdr python3 engine/Duo.py --no-browser

Orca 開發轉接與四階段空白專案驗收請見 [開發紀錄](ORCA_HANDOFF_ROADMAP.md)。
正式主機整合尚未驗收，不應切換正式服務。

選配 Codex 原生編輯模式（Herdr 已通過驗收後）：

    DUO_RUNTIME=herdr DUO_NATIVE_EDIT=1 python3 engine/Duo.py --no-browser

其程式修改只匯入計畫列出的目標檔，正式驗收仍遵循原有執行設定與 Git
交付權限。既有程式、模型及資料不直接覆蓋。Codex CLI 的沙箱及帳號權限
須在部署主機實測。原生編輯選項目前僅支援 Codex。

Duo 既有自主工作可經 Odoo cron 匯入同一主題專案，保留原 Job ID。
Odoo 優先度會回寫 Duo。預設同時最多 2 個 CPU、1 個可能使用 GPU 的任務、
2 個模型終端工作；以研究目錄下 execution117.json 的 max_cpu_jobs、
max_gpu_jobs、max_model_jobs 設定。這些是工作槽，不代表 GPU/記憶體
硬體配額。同步到 Odoo 的任務預設指派 admin，請設定實際操作者。

CLI-Anything 的參考來源 https://github.com/HKUDS/CLI-Anything 。
借鏡自我描述命令、JSON 結果、技能文件與實測驗收的設計。首個 harness
是 Duo 自身（skills/duo/SKILL.md），可由本機其他 Agent 使用。
外部軟體 harness 不自動安裝，逐一核對官方工具、許可、輸出與驗收後再接入。

    python3 engine/duoctl.py tools
    python3 engine/duoctl.py topics
    python3 engine/duoctl.py jobs TOPIC_ID
    python3 engine/duoctl.py status JOB_ID
    python3 engine/duoctl.py dashboard TOPIC_ID
    python3 engine/duoctl.py submit TOPIC_ID "研究目標"
    python3 engine/duoctl.py pause JOB_ID
    python3 engine/duoctl.py resume JOB_ID
    python3 engine/duoctl.py export JOB_ID evidence.zip

CLI 固定連線本機 127.0.0.1:18747；Windows 可經 SSH 進入 Ubuntu
操作。重要決策與驗收核准仍使用已存在的人類操作界面。一般進度保留在
網頁。LUNA 可輪詢 `duoctl.py notices`，成功送達指定私人頻道後執行
`duoctl.py ack-notice EVENT_ID`。事件僅有 ID、主題 ID、工作 ID、狀態及時間；
不包含對話、路徑或研究內容。未設定 LUNA 頻道或 Bot，本版不會對外推播。
可將 integrations/luna_duo.py 保留原套件路徑後，由既有 LUNA 單一背景迴圈呼叫 await poll(bot)。
設定 DUO_LUNA_ENABLED=1 與 DUO_LUNA_CHANNEL_ID，頻道須禁止 @everyone 檢視。
開發驗收可另外指定 DUO_LUNA_PORT=18748，僅連線至同機 loopback 開發服務；正式預設仍為 18747。
適配器使用事件 ID 核對最近 100 筆訊息；Discord 送出後未確認便中斷且紀錄不在查核範圍時可能重送。

ChatGPT 記憶新增限定同一主題的詞彙相關度排序，保留使用者未結案的
衝突決策。仍非完整向量 RAG、任意歷史自動語意分類或即時 ChatGPT 同步。

本候選版開發測試未使用已登入的真實模型，沒有實際 Herdr Core、Odoo
資料庫、Docker 或 LUNA；因此尚未驗收真實模型從空白完成專案。依使用者
要求暫不部署。以上部署指令只供實機驗收通過後採用，保留舊版運作。

## v14.0.0-rc4 工具能力與實機驗收

本版延續既有 SQLite、Odoo 同步及執行監督器，不建立另一套任務系統。
內建 tool 指令支援 SHA256、JSON 摘要、候選資料來源規格驗證。固定 HTTPS JSON
陣列來源須由主機操作者核准精確版本指紋；候選驗證不代表已成功連線。
工具只能讀取研究快照、建立新的 JSON 產物，拒絕路徑穿越、覆蓋、私有位址、
重新導向及帶憑證/查詢參數的網址。既有 Python 執行和沙盒規則保持不變。

    python3 engine/duoctl.py capabilities TOPIC_ID
    python3 engine/duoctl.py recipe-review recipe.json
    python3 engine/duoctl.py recipe-approve TOPIC_ID recipe.json SHA256_FROM_REVIEW
    python3 engine/duoctl.py collect TOPIC_ID fetch.your-source 20261217T19
    python3 engine/duoctl.py recipe-revoke TOPIC_ID fetch.your-source SHA256_FROM_REVIEW

撤銷阻止後續尚未開始的工具呼叫；不保證中止已送出的 HTTPS 請求。
定時收集使用相同 slot ID 去重並與上次成功資料比較，不消耗 LLM。
系統排程尚未自動安裝，請依驗收手冊設定。工具套件尚非任意 CLI 自動生成器，
目前僅支援上述受控協定；不自動安裝外部工具、MCP 或網頁瀏覽器。

正式部署前先完成 acceptance/ACCEPTANCE.md 的實機驗收。
本次試跑真實模型基準時 Docker 不可用，未呼叫真實模型，
實測報告見 acceptance/host_probe.json。未改動既有專案或伺服器。

## RC3：記憶檢索與決策持久化

- 前端「長期記憶」分成個人全域與目前專案。可新增、編輯或移除明確保存的資料；
  編輯與刪除以版本確認防止不同電腦的舊畫面覆蓋新資料。記憶隨既有 SQLite 保存，
  專案刪除只清除該專案記憶。全域記憶可在已授權的模型請求中使用，勿保存憑證。
- 對話及匯入資料先從整個連結主題範圍用詞彙相關度挑選來源，再以局部段落匹配，
  不再只讀最近 20 則對話或最近 3 份來源。節錄附來源 ID、訊息位置及文字偏移，
  保留既有的長度限制。一般聊天、規劃及舊研究流程均繼續使用同一套記憶。
- 已完成工作的摘要也可從較早紀錄被找回。只在底層 Task 記錄為 ACCEPTED 且
  驗證有效時附上該 Task ID，不能當成本次重新執行的證據。
- 同主題可保存多個未結案衝突；已明確結案的同一問題不會被模型重複登記為未結案。
  舊版單一衝突資料保留並自動遷移。未結案的問題會依序再次詢問。
- 無新增向量模型或 RAG 外部服務。這是本機詞彙檢索，不保證跨語種同義語意命中；
  仍保留原有標題分類與手動連結，沒有自動登入或同步 ChatGPT。
- 全域／專案記憶由本人確認後保存；原先的重複回答偏好自動學習繼續保留。
  UI 移除記憶會清空內容、保留空的名稱與版本標記供同步，不會清除歷史對話中的原文。
  每個範圍最多 100 個名稱（包含已移除的名稱）。尚未提供獨立記憶匯出；
  使用既有完整 SQLite 備份保存資料。

舊版不必刪除 SQLite 或重新匯入研究資料。依驗收手冊先備份，再升版。
RC3 未修改模型配置、Odoo ORM 或任務分派架構，未上線至正式 Ubuntu。

## RC4：受控 Tool Factory

新增的 factory.* 工具支援 JSON 物件/陣列輸入輸出，候選程式為 Python 標準函式庫
單檔程式，從 argv[1] 讀取 JSON 並向 stdout 寫一份 JSON。Agent 可透過現有
研究工作產生 factory.json 及 2–6 組測資，再用 factory.validate 檢查語法與規格。
這一步不會執行候選內容，亦不會自動核准。

主機端 CLI：
 
    python3 engine/duoctl.py discover
    python3 engine/duoctl.py factory-check acceptance/factory.example.json
    python3 engine/duoctl.py factory-review acceptance/factory.example.json
    python3 engine/duoctl.py factory-approve TOPIC_ID acceptance/factory.example.json SHA256_FROM_REVIEW
    python3 engine/duoctl.py capabilities TOPIC_ID
    python3 engine/duoctl.py recipe-revoke TOPIC_ID factory.latest-value SHA256_FROM_REVIEW

discover 僅使用 PATH 偵測程式名稱，不啟動程序、不安裝、不登入，也未確認程式
版本、Conda 中其他環境、GUI 權限或 GPU。一般工作會取得可用名稱，不會載入所有工具程式。

factory-review 需已由操作者取得本機 python:3.12-slim 映像，使用本機不可變 image ID；
不自動 pull。候選程式在唯讀資料副本中啟動 Docker，無網路、無原主題或憑證掛載，
CPU 1、RAM 256 MiB、PID 32、每筆最長 30 秒及受限 tmpfs。輸出最多 2 MiB JSON，
由監督器另行驗證、寫入工作區 out 並保存執行指紋。Docker 仍須正常配置，
隔離不是絕對安全保證。驗收失敗或 Docker 不存在則不得建立通過收據。

核准只使用已通過真實測資的指紋，並鎖定程式、runner 版本及 image ID。
核准後在 Agent 計畫可使用 ["tool","factory.latest-value","data.json","out/result.json"]。
新工具不需新增背景服務，閒置不執行。撤銷後不再派發；回復可用同一已驗收候選
重新核准，若 runner 更新則須重新測試。程式存放於既有主題工具註冊資料，
使用既有 scheduler、Odoo 任務和 evidence validator。舊版的 fetch 工具仍支援。

本階段以受控 JSON 工具擴充為主，不包含任意主機 CLI adapter、MCP、
自動安裝套件、第三方依賴或自動網頁瀏覽器操作；使用者仍需在主機執行 review/approve。
開發環境缺少 Docker，實機試跑 BLOCKED（acceptance/factory_host_probe.json）。
單元測試中的 Docker 為明確替身，不代表真實容器已驗收。

## Shared Memory checkpoint (development branch)
See [SHARED_MEMORY_ROADMAP.md](SHARED_MEMORY_ROADMAP.md) for confirmed decisions,
implemented MCP/Markdown components and integration/acceptance gaps. This is not
a release; it builds on recovered RC4, with existing SQLite retained.
