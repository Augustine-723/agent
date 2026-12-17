# Duo 11.7.3 研究結論

研究看板優先顯示最近一筆通過配對檢查的結果。顯示基準與候選成功數、樣本數、百分比及差異。新記錄會從逐局布林值計算救回與退步局數。舊紀錄沒有逐局證據時只顯示已保存的統計。表格下方顯示證據範圍、輪次及下一步。後續只有環境檢查或模型載入時，最近的配對結論仍會保留。未通過配對檢查的結果維持原本的缺口提示。

主題與資料庫沿用原設定。本版不自動匯入外部對話的結果。

## Ubuntu 更新

先停止舊 Duo。將 ZIP 放在 Downloads，以原本帳號執行。

    python3 -m zipfile -e "$HOME/Downloads/Duo_v11.7.3.zip" "$HOME/DuoAI-1173"
    cd "$HOME/DuoAI-1173"
    python3 migrate117.py backup
    python3 Duo.py --no-browser

## Windows 原生更新

    Expand-Archive -Path "$env:USERPROFILE\Downloads\Duo_v11.7.3.zip" -DestinationPath "$env:USERPROFILE\DuoAI-1173"
    Set-Location "$env:USERPROFILE\DuoAI-1173"
    py -3 migrate117.py backup
    py -3 Duo.py

Windows 只透過 SSH 連到 Ubuntu 時，只需更新 Ubuntu。回退時停止 11.7.3，再從原 11.7.2 資料夾啟動。
