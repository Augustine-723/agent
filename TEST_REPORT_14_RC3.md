# Duo v14 RC3 回歸驗收

日期：2026-12-17

- Engine: 190 tests, PASS (RC2 184 + 6).
- Bridge/acceptance adapters: 13 tests, PASS (RC2 12 + 1).
- Total: 203/203 PASS.
- Python compileall: PASS.
- Embedded browser JavaScript syntax (node --check): PASS.
- Real model / Docker / Odoo runtime / Herdr / Discord: NOT RUN in this iteration.
  RC2 host_probe.json is historical and reports Docker preflight BLOCKED, not RC3 PASS.

新增測試：
1. 記憶範圍隔離、全域共享、版本確認、撤銷後防止舊請求覆寫。
2. 從超過 20 則歷史且長訊息後段找出正確片段，解除連結後不回傳。
3. 在超過 3 份資料後搜尋早期資料，其他主題不可取得。
4. 刪除主題時清除該主題記憶、保留全域記憶。
5. 保存多個衝突、結案後保持決定。
6. 找回較早的研究摘要，不能當作本輪重新驗證。
7. 實際 HTTP bridge 寫入記憶及 direct HTTP 讀回同一 SQLite，
   並確認不同主題無法取得其內容。

測試採用隔離資料庫；沒有實際讀取使用者私人紀錄或模型帳號，
沒有改動正式 Ubuntu、Windows 或 Odoo。前端新增記憶面板，僅做 JS
語法與 HTTP 測試，尚未執行使用者主機實際瀏覽器操作。
詞彙檢索並非向量語意檢索；ChatGPT 匯入仍需要使用者提供匯出檔。
