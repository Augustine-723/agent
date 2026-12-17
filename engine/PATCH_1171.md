# Duo 11.7.1 決策驗證修正

第 39 輪後續工作的匯出紀錄顯示，Duo 索引了 394 個檔案，但候選任務在驗收 schema 檢查失敗。匯出檔未包含模型的原始回覆，無法判定它送出的欄位值。新版在提示提供完整範例，並接受基本的 JSON Schema required 陣列加 properties 型別。所有必要欄位仍須通過實際產出驗證。

看板會顯示 JSON 解析或任務驗證的具體失敗位置。舊工作有保存具體診斷時，也能在看板讀到。更新沿用既有 SQLite，無須資料庫遷移。

## Ubuntu 更新

停止舊服務。在原本執行 Duo 的 Ubuntu 帳號下執行。

    python3 -m zipfile -e "$HOME/Downloads/Duo_v11.7.1.zip" "$HOME/DuoAI-1171"
    cd "$HOME/DuoAI-1171"
    python3 migrate117.py backup
    python3 Duo.py --no-browser

網頁選原主題及原工作，按「繼續」。Windows 若透過 SSH 連 Ubuntu，沿用原連線與網址。

## Windows 原生更新

    Expand-Archive -Path "$env:USERPROFILE\Downloads\Duo_v11.7.1.zip" -DestinationPath "$env:USERPROFILE\DuoAI-1171"
    Set-Location "$env:USERPROFILE\DuoAI-1171"
    py -3 migrate117.py backup
    py -3 Duo.py

回到 v11.7 時，停止 11.7.1 服務，再從原 11.7 資料夾啟動。兩版共用既有的工作資料與任務表。原本的 Ubuntu 與 Windows 舊版回退情境見 DEPLOY_117.md。

## 測試

以傳入缺少 properties 的 schema 模擬驗證失敗，確認看板收到欄位錯誤。再回傳補齊 properties 的 schema，確認同一工作建立 Task ID，執行本機 Python，取得實際產出並驗證成功。另測試缺型別、型別欄位形狀錯誤及未支援的限制皆會拒絕。
