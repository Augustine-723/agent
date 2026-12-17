# Duo 11.7 執行優先研究

新版沿用 v11.6 的研究主題、工作區、模型 CLI、SQLite 與前端。既有歷史保留在原資料庫。新增的任務、假設、失敗統計與正式驗收證據使用四張獨立的資料表。

| 元件 | 職責 |
|---|---|
| agent9.py | 原有主研究 Agent、額度路由、主題與背景佇列。規劃、深度審查後把結構化任務交給控制器。 |
| controller117.py | 對照專案要求，登記任務。追蹤驗證、阻塞、暫停與續跑。把驗收證據供給專案進度與 dashboard。 |
| research117.py | 驗證任務契約。建立隔離副本，記錄輸入指紋、監督實際程序、保存 checkpoint 並驗證產出。 |
| execution11.py | 沿用 Local Python 與 Docker 入口、CPU/GPU 偵測，增加 PID、指令、時間與串流觀察。 |
| project116.py | 沿用專案要求與多模型審查。第四輪門檻與執行優先策略由新版控制器接手。 |
| migrate117.py | 備份同一份 SQLite、辨識舊工作 ID、接回同一任務、準備回退。 |

## 任務如何流轉

Agent 提交要求 ID、假設描述、條件、指令 argv、資源預算、預期產出及驗收規則。後端建立唯一 Task ID。後續工作沿用上一 Task ID 作為父任務，並可引用同一主題已通過驗證的產出。

任務依序經過 PLANNING、READY、RUNNING、VALIDATING，再依結果落到 ACCEPTED、FAILED、BLOCKED 或 PAUSED。重大取捨與四輪停滯可進入研究審查。專案完成需要所有正式要求已有有效驗收。實際子程序、階段、時間、進度和結果由執行器回報。

| 進度 | 指標 |
|---|---|
| 專案 | 已驗收需求 ÷ 全部需求，配置權重時以加權方式計算。 |
| 研究 | 目前工作經過的準備、執行、驗證與任務驗收里程碑。 |
| 實驗 | 程序寫入 stdout 的實際 Steps、Epochs 或 Episodes。若只知道執行中的指令，顯示該指令而不顯示虛構百分比。 |

## 如何回報程序進度

訓練腳本可在完成一段實際運算後將一行 JSON 寫入 stdout。請依框架的實際事件填值。

    DUO_PROGRESS={"metric":"epochs","current":3,"total":12}

沒有可靠總數時可省略 total。程式執行的每個步驟獨立保存 stdout、stderr、退出碼、實際 argv、PID、時間與後端。Docker 工作另保存容器名稱。主要輸出放進工作副本的 out/。登記的產出驗證後帶 SHA256。原始模型及明確指定的保護檔案會做雜湊核對。

訓練必須提供模型產出、基準雜湊、實際步數、seeds 及候選雜湊。另執行模型載入檢驗。配對評估若指定模型路徑，兩側報告還須提供模型 SHA256。雙方的 seeds、評估設定與逐局成功事件由驗證器核對。驗證器只能根據可取得的程序與產出證據，正式驗收需要信任的固定評估器。

## 專案設定

主機使用者可以在 ~/.duo-research/execution117.json 設定門檻與專案權重。備用模型維持既有的授權與額度控制。預設已啟動的純本機運算可在 LLM 額度用完後繼續。將 allow_local_at_quota_pause 設為 false 時，查到所有已啟用模型的五小時額度用完會要求執行器暫停。有 checkpoint 契約的程序可從原輸出續跑。上限數值必須為正整數。

    {
      "diagnostic_limit": 2,
      "stagnation_limit": 4,
      "repeat_error_limit": 2,
      "max_runtime_s": 86400,
      "allow_local_at_quota_pause": true,
      "weights": { "topic-id": { "requirement-id": 2 } }
    }

正式驗收合約使用 contracts[topic_id][requirement_id]，其中 commands、conditions、criteria 必須與已審核評估步驟一致。criteria 內應列 protect 陣列，無額外保護檔案時使用空陣列。evaluator_sha256 記錄受信任檔案及完整 SHA256。正式工作類型為 independent_acceptance。適用於單元測試、資料驗證和模型獨立評估。

    {
      "contracts": {
        "topic-id": {
          "requirement-id": {
            "commands": [["python", "verify_release.py"]],
            "conditions": {"suite": "release"},
            "criteria": {
              "protect": ["verify_release.py"],
              "schema": {"artifact": "out/result.json", "required": {"passed": "integer"}},
              "metric": {"artifact": "out/result.json", "key": "passed", "op": ">=", "value": 10}
            },
            "evaluator_sha256": {"verify_release.py": "填入受信任評估程式的完整 SHA256"}
          }
        }
      }
    }

正式模型配對評估應在合約 conditions 固定 seeds 及 evaluation，並可在 criteria.pairing 固定 baseline_model、candidate_model 輸入路徑。開發與獨立 seeds 應互斥。既有 v11.6 的人工驗收文字仍保留供查閱。執行優先工作使用上述正式證據規則。

## 自主調度與目前的邊界

工作槽透過 SQLite 唯一指紋及磁碟啟動紀錄減少同一條件重複執行。重啟可重新觀察在執行的監督程序及 heartbeat。遇到主機重啟或程序失聯，保存阻塞狀態供查驗。中斷後自動續跑需要腳本落盤 checkpoint，並提供 resume_args。記憶體狀態無法作為可恢復 checkpoint。

執行介面接受 Python 腳本或 unittest／pytest Python 模組入口。需要其他工具的流程，例如 SUMO，透過工作區內的 Python 驗證入口呼叫。Agent 生成的程式使用 Docker 副本。使用者信任並明確指定的既有原生入口可使用本機 Python。GPU 必須由實際相容環境驗證，允許 CPU 的計畫要列出縮小的替代驗證。未完成證據會保留在任務日誌中。

假設以正規化描述與明確條件辨識重複。若換句話描述同一假設，仍需由主要 Agent 或審查模型辨識。重大取捨、矛盾、高成本或難解阻塞可請求獨立模型審查，連續停滯則由系統觸發。沒有可用第二模型時，由可用模型做交叉核對並記錄此限制。暫停後保留同一研究工作及任務記錄。

Intersection 的原始課程驗證器保留為相容轉接器。通用任務、狀態、進度、驗收規則及調度皆不依賴該課程、模型類別或框架。
