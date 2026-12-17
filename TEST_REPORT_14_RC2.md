# Duo 14.0.0-rc2 開發驗收紀錄

2026-12-17

| 測試 | 結果 |
|---|---|
| Python engine 全回歸 | 184/184 PASS |
| HTTP bridge、LUNA adapter、獨立驗收器 | 12/12 PASS |
| 合計 | 196/196 PASS |
| 真實模型空白專案 | BLOCKED：開發環境沒有 Docker |
| 真實遠端 HTTPS 定時收集 | NOT RUN |
| Odoo 19 實際資料庫、Herdr Core、LUNA 通知、GPU | NOT RUN |

核心測試採隔離 SQLite、工作區及真實本機程序；模型回覆、部分 Docker
環境及外部服務使用測試替身。新增測試檢查真實工具工作程序、JSON 摘要、
SHA256、收據被修改時拒絕驗收、主題授權與撤銷、同時段防重複，
私有位址及無效 URL 拒絕、路徑符號連結／產物覆蓋防護、資料歷史
比較及 LUNA 事件抑制。資料歷史比較使用 fixture，未接觸實際 HTTP 端點。

獨立驗收器的測試可拒絕固定答案及錯誤型別；實際候選程式的三組獨立
Docker 測資仍需要執行。真實模型基準已嘗試執行，但前置檢查失敗，
model_calls=0，原始報告 acceptance/host_probe.json。

未改動實際 Ubuntu/Windows 服務、歷史資料、模型及 Intersection 專案。
完整自主空白四步專案尚未取得實機證明；發布前須依 acceptance/ACCEPTANCE.md
逐項驗收。維持個人核准機制。正式部署暫緩。
