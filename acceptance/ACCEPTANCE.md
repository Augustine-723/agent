# Duo 14 rc4 實機發布閘門

以舊版仍運行的 Ubuntu 主機、相同非 root 使用者操作。所有驗收輸出放新目錄。
先檢查實際帳號的模型 ID、額度、Docker 權限。不需停止正式服務。
空白基準會消耗真實模型額度，請在有餘額時明確執行 --live。

```bash
cd ~/Duo_Odoo_14_RC4
docker info
docker pull python:3.12-slim
codex --version
codex login status
python3 -m unittest discover -s tests -v
(cd engine && python3 -m unittest discover -q)
env -u DUO_NATIVE_EDIT DUO_RUNTIME=local python3 acceptance/live_benchmark.py \
  --live --provider o --model gpt-6.2-sol \
  --output "$HOME/duo-acceptance/blank-$(date +%s)"
```

通過標準：真實 CLI 產生 run.py、正式隔離執行通過、三組獨立測資全 matched、
輸入及候選原始碼 SHA 不變。report.json 含模型呼叫數。BLOCKED/FAIL 皆不算通過。
這是小型空白程式驗收，不代表已證明所有類型的自主專案。

## 真實資料收集（獨立資料庫，0 次模型呼叫）

recipe.example.json 僅提供範例 fixture，不是實際 TWSE 回傳資料。請先確認
端點使用授權、更新頻率及內容適合研究。下列命令會送出兩次真實唯讀 HTTPS GET。
也可把 recipe 改成自己的公開 JSON 陣列來源，再重新 review。
 
```bash
python3 engine/duoctl.py recipe-review acceptance/recipe.example.json
```

確認網址與輸出，將 review 回傳的 SHA256 貼入下一行：
 
```bash
python3 acceptance/live_collection.py --live \
  --recipe acceptance/recipe.example.json --sha256 SHA256_FROM_REVIEW \
  --output "$HOME/duo-acceptance/collection-$(date +%s)"
```

通過標準：兩個時段各有一個實際任務、同時段去重、真實 HTTP 資料收據有效、
兩次出現/消失/變更比較正確、0 次模型呼叫。網路受限則不能視為通過。
此測試不會對 Discord 實際發文。

## 發布前其餘必測

- Odoo：在測試資料庫安裝/升級 duo_workbench，建立新任務交辦、確認同 Job ID、
  cron 回寫完成/阻塞、人工回覆及核准。確認普通使用者無法跨專案操作。
- Herdr（選配）：運行已安裝的真實 Core 及模型 CLI，測試同一任務不中複派發、
  重啟恢復與暫停。未通過先使用 local runtime。
- LUNA（選配）：指定已驗證的私人頻道，由既有 Bot 呼叫 integrations/luna_duo.py；
  測試重要事件送達與 ack、無變化/重複事件不再發送。
- RTX 2060 SUPER：在獨立工作區，用既有 GPU 檢測與正式訓練環境執行，
  記錄使用裝置、實際退出碼與檔案指紋；不要覆蓋 Intersection 模型。
- 由同一 Windows 客戶端經 Tailscale/SSH 查看 Ubuntu 既有主題及任務。
  Ubuntu 是唯一執行與資料來源；Windows 不另跑一份資料庫。
- 完整空白四步專案仍需真實模型建立並整合收集、儲存、排程、LUNA、資料檢索，
  包括重啟後恢復；本版兩個基準只是其中的獨立驗證。

## 正式升級（通過發布閘門後）

保留舊安裝目錄，先暫停正式工作、等待本機程序結束，停止舊服務。
若有 Odoo，先以現行備份流程保存資料庫及 filestore；沿用相同 Compose 專案
與資料 volume，不要使用 down -v。

```bash
cd ~/Duo_Odoo_14_RC4
python3 engine/migrate117.py backup
python3 engine/Duo.py --no-browser
```

Odoo 依 README 的既有模組升級流程，使用原有部署目錄及資料庫。
不重新建立研究主題。若需撤回，先暫停新版任務並停止服務，
再啟動保留的 rc1；若資料格式不相容，由備份恢復，恢復前另存新版紀錄，
避免失去升級後新增成果。不使用 11.6 的 rollback 子命令。

Windows PowerShell（遠端使用，不需部署第二份網站）：

```powershell
ssh -N -L 18747:127.0.0.1:18747 -L 8069:127.0.0.1:8069 augustine@100.80.35.7
```

保持視窗運行，瀏覽 http://127.0.0.1:18747 或 http://127.0.0.1:8069。
若本地埠已占用，調整第一個埠號。SSH 主機指紋以 Ubuntu 實機核對為準。

## 定時收集（正式升級後）

在指定主題核准固定來源後，可於 Ubuntu crontab 設定，例如伺服器時區
為 Asia/Taipei 且你希望每日 19:45 收集時：

```cron
45 19 * * * /usr/bin/python3 /home/augustine/Duo_Odoo_14_RC4/engine/duoctl.py collect TOPIC_ID fetch.twse-announcements $(TZ=Asia/Taipei date +\%Y\%m\%d)
```

以實際主題 ID、安裝路徑及 Python 路徑替換。先手動執行同一命令驗證。
相同時段不建立第二筆任務；執行失敗則保存阻塞原因，無自動無限重試。

## RC4 工具工廠獨立驗收（0 次模型呼叫）

以相同非 root 使用者，確認 Docker 正常與映像已存在。先不要在正式主題核准工具。

```bash
cd ~/Duo_Odoo_14_RC4
python3 engine/duoctl.py discover
docker image inspect python:3.12-slim
python3 acceptance/live_factory.py --live \
  --output "$HOME/duo-acceptance/factory-$(date +%s)"
```

若本機沒有映像，操作者確認後可手動 docker pull python:3.12-slim。
驗收測試在獨立 registry/state 裡執行 3 組候選 fixture 及 1 組未包含於候選 fixture 的
資料，驗證實際 stdout、結果、主題限定工具與 execution receipt。
只有 report.json status=PASS 算通過。BLOCKED 或 FAIL 不作為正式升級的依據。
這是標準函式庫樣本驗收，不證明任意第三方套件或軟體可被自主安裝或操作。

## v14 generated Tool Factory lifecycle (real model + Docker)

This gate differs from the prewritten factory fixture. A real model creates
`factory.json` from a blank workspace. Its registered acceptance must use
the syntax gate only, then the separate test registry runs Docker review,
independent inputs, approved supervisor execution and revocation. A queued
binding must be rejected after revocation without launching the tool again.
`--live` authorizes real model usage and approval in the disposable test
registry only; no production tool is installed.

```bash
cd ~/DuoAI-dev
env -u DUO_MEMORY_ROOT -u DUO_MEMORY_AUTOSYNC -u DUO_ARENA_ROUTING \
  DUO_RUNTIME=local DUO_NATIVE_EDIT=0 \
  .venv/bin/python acceptance/live_generated_factory.py --live \
  --provider o --model gpt-6.2-sol --timeout 900 \
  --output "$HOME/DuoAI-acceptance/generated-factory-$(date +%Y%m%d-%H%M%S)"
```

PASS requires actual candidate evidence and all 11 lifecycle checks; no
additional model calls occur during independent verification. Docker must
already be installed and have `python:3.12-slim`. No auto-install, network
access for generated code, production registry writes or deployment.

## v14 Codebase Memory MCP planner hints

Optional local integration. An operator explicitly indexes a bound workspace
via `codebase-index TOPIC`; a successful structured receipt binds the graph
project to the exact workspace path. Legacy indexes need one re-index before
automatic hints can be used. The planner only queries when the goal contains an
explicit identifier (e.g. calculate_total, Handler.foo). At most one identifier,
one search and one depth-1 trace, timeout 8 seconds per call. Text is bounded
and treated as untrusted, potentially stale context, not execution evidence.
Failures fall back to the existing file index. No new model calls, indexing on
task start, arbitrary graph queries or installation. No demonstrated token
savings claim until a paired benchmark. Existing worker and verifier still
use the normal source/verification workflow.

## Orca transport (actual installed CLI)

Use the Ubuntu central host, with the dedicated Orca folder registered locally.
Orca IDE 1.4.313 uses `terminal create --environment local` (not `--host`).
Run its server separately, on loopback with pairing disabled. Keep the default
profile for this test; the adapter deliberately strips inherited ORCA_* selectors.
Then run:

```bash
env -u DUO_MEMORY_ROOT -u DUO_MEMORY_AUTOSYNC -u DUO_ARENA_ROUTING \
  DUO_RUNTIME=orca DUO_NATIVE_EDIT=0 \
  DUO_ORCA_WORKSPACE="$HOME/DuoAI-acceptance/orca-workspace" \
  .venv/bin/python acceptance/live_orca.py \
  --output "$HOME/DuoAI-acceptance/orca-$(date +%Y%m%d-%H%M%S)"
```

The report requires a real terminal handle, exact SHA256 of the fixture,
validated supervisor evidence, a single attempt/claim, untouched original
workspace and zero model calls. The test does not prove live model transport,
Orca-server restart persistence or a remote desktop UI. No deployment.
