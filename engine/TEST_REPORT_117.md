# Duo 11.7 測試與回歸

本次從 Duo 11.6 原始碼和既有測試升級。用乾淨資料庫及本機程式實測，也使用隔離的既有研究紀錄測試升級與回退。

| 驗證 | 結果 |
|---|---|
| Python 全套回歸 | 142 個測試通過，包含 130 個既有測試與 12 個新版測試。 |
| 網站與 API | 實際啟動 Duo 11.7。GET / 與 POST /agent9 成功回應，首頁與研究看板路由可載入。 |
| 前端語法 | 抽出實際頁面的內嵌 JavaScript，通過 Node 語法檢查。 |
| 通用程式工作 | 實際執行 Python 單元測試。記下 PID、argv、開始與結束時間、退出碼、stdout、stderr 和 SHA256。 |
| 失敗與阻塞 | 實際程序回傳 exit 7，保留失敗紀錄。缺少資料時使用同一 Task ID 標記 BLOCKED，補齊後實際執行成功。 |
| CPU 訓練與配對 | 以小型數值學習案例實際產出並載入候選，原始權重雜湊一致。另一組執行以相同 seeds 做配對，拒絕評估條件不一致與重用開發 seeds 的獨立驗收。 |
| 恢復 | 服務初始化後接回同一監督 PID。暫停測試保存實際 checkpoint 雜湊與中斷程序，從同一 Task ID 啟動第二次嘗試並完成。 |
| 四輪停滯 | 第四輪真實執行結束後觸發深度審查。用審查回覆測試直接排入新任務。此測試不呼叫真實的模型帳號。 |
| 五小時額度 | 以正式額度回覆形狀測試切換與暫停。設定本機也須暫停時，保留 READY，確認沒有啟動程序。 |
| SUMO | 以 .sumocfg 走真正的環境前置檢查，確認測試主機缺 sumo binary 時顯示 BLOCKED。此環境未安裝 SUMO 模擬器。 |
| Intersection 第 39 輪回歸 | 依使用者提供的狀態建立測試紀錄。3/4 要求已驗收，原版開發左轉 7/16，保留 offscreen 非零紀錄，沒有候選。系統辨識重複診斷，登記 Sampling 比較訓練任務，因測試工作區缺 train_sampling.py 和原始 .keras 而 BLOCKED。兩筆較早的診斷紀錄保留。 |
| 備份與回退 | 實際建立 SQLite 備份，以同一 Job ID 續跑並模擬回退。歷史與模型停用設定皆保留。 |

## Ubuntu 實機狀態

目前執行環境無法連線到使用者 Ubuntu 的 Tailscale IP，SSH 回報 Network is unreachable。這裡沒有 Ubuntu 的第 39 輪 SQLite、final_CC 或 NVIDIA GPU。因此尚未在使用者主機重新部署，也沒有實際訓練 Intersection 候選、試跑 Docker GPU、執行真實 SUMO 模擬或完成 Intersection 的獨立驗收。部署後可由原資料庫與同一筆工作接續，操作見 DEPLOY_117.md。
