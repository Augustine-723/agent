# Duo 11.8.1 工作流程與畫面層次

每一個畫面優先顯示不超過三個主要焦點。把使用者現在要做的事放在主區，讓日誌、設定和次要操作在需要時展開。每個狀態維持一個主要操作。

| 視圖 | 主要內容 |
|---|---|
| 討論 | 目前對話、輸入、送出 |
| 工作 | 目前任務、狀態、當下能做的事 |
| 紀錄 | 結果、專案驗收、假設與產出 |

Duo Agent 問問題時，工作頁聚焦單一問題及建議。等待回覆或執行時會摺起新任務輸入。暫停或阻塞時先顯示原因與續跑。要補工作區或執行設定，展開「調整工作設定」。模型、研究工具及專案管理分組收在側欄。這次沿用既有的執行功能與工作資料格式。

## Ubuntu 更新

停止舊版 Duo。將 ZIP 放在 Downloads，使用原本的帳號執行。

    python3 -m zipfile -e "$HOME/Downloads/Duo_v11.8.1.zip" "$HOME/DuoAI-1181"
    cd "$HOME/DuoAI-1181"
    python3 migrate117.py backup
    python3 Duo.py --no-browser

## Windows 原生更新

    Expand-Archive -Path "$env:USERPROFILE\Downloads\Duo_v11.8.1.zip" -DestinationPath "$env:USERPROFILE\DuoAI-1181"
    Set-Location "$env:USERPROFILE\DuoAI-1181"
    py -3 migrate117.py backup
    py -3 Duo.py

Windows 從 SSH 連到 Ubuntu 時只需更新 Ubuntu。回退時停止新版程式，從原 11.8.0 目錄啟動。
