# Duo v14 RC4 開發驗收
2026-12-17

- Engine 全回歸：198/198 PASS（RC3 190 + 8）。
- HTTP/Odoo bridge 等測試：13/13 PASS。
- 合計：211/211 PASS。
- Python compileall：PASS。
- 真實 Docker Tool Factory 獨立基準：BLOCKED（找不到 Docker，0 筆真正容器測資、0 次模型呼叫）。
- 真實模型從空白自主開發、正式 Odoo/Herdr/LUNA/GPU：本輪未驗收。

新增測試：PATH discovery 不啟動程序；生成工具語法檢查不執行程式；
測資錯誤不能核准；精確版本/主題隔離/撤銷；既有 supervisor 整合與獨立收據
被移除時拒絕驗收；Docker 資源限制及唯讀 mount 命令建構；複驗失敗清除舊收據。
Docker boundary 在自動化測試使用替身（不執行候選程式），因此不得宣稱真實容器成功。
已嘗試真正 acceptance/live_factory.py，前置檢查 BLOCKED，完整原因見
acceptance/factory_host_probe.json。樣本工具的 3 組 fixture 及 1 組獨立測資
待 Ubuntu 實機通過。

Duo 可生成新的 JSON 處理程式規格，但須由操作者明確 review/approve。
任意第三方 CLI/MCP、相依套件自動安裝與模型自行修復未完成。
無新增背景服務、無正式部署、無使用者專案或模型修改。
