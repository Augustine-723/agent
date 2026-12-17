# Duo 11.7.2 研究結果與停滯審查

看板讀取已保存的 execution-evidence.json，因此既有任務可直接顯示程序驗證、配對成功數、實測指標與失敗項目。缺少配對證據時，摘要會說明下一個應核對的條件。任務通過與專案正式驗收仍分別計算。

新版執行會額外保存比對缺口，包含配對設定、模型雜湊、訓練種子、候選來源以及實際訓練進度。歷史任務只有粗項目時，維持原本的證據粒度。

深度審查的診斷和交叉審查階段只要求研究判讀。在判定階段才要求可執行任務。答覆可以是一段摘要文字或包含摘要的 JSON。摘要無效時先重試一次。若審查仍暫停，頁面保留證據所指向的核對步驟。

## Ubuntu 更新

先停止舊版 Duo，再使用原本的帳號執行。

    python3 -m zipfile -e "$HOME/Downloads/Duo_v11.7.2.zip" "$HOME/DuoAI-1172"
    cd "$HOME/DuoAI-1172"
    python3 migrate117.py backup
    python3 Duo.py --no-browser

開啟原本的工作，即可看到既有執行摘要。先閱讀結果，再決定是否續跑。

## Windows 原生更新

    Expand-Archive -Path "$env:USERPROFILE\Downloads\Duo_v11.7.2.zip" -DestinationPath "$env:USERPROFILE\DuoAI-1172"
    Set-Location "$env:USERPROFILE\DuoAI-1172"
    py -3 migrate117.py backup
    py -3 Duo.py

Windows 透過 SSH 開啟 Ubuntu 網頁時只需更新 Ubuntu。回退至 11.7.1 時，停掉 11.7.2，再從原 11.7.1 目錄啟動。此次沿用原本的 SQLite 結構。
