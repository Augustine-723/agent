# Duo 11.8.0 Agent

在「工作」的工作方式選 **Duo Agent**。選定工作區、Gemini 模型及 Codex 模型，再輸入目標。Gemini 先整理工作區與現有證據，Fable 保存計畫及驗收命令，Codex 提交最小變更，Duo 在工作副本執行驗收，Fable 最後審查結果。

- **Grill Me**。有需要使用者決定的取捨時才提問，一次一題並附建議。回覆會留在同一筆工作。
- **Fable Planner**。Fable 保存可改檔案、實作方式與驗收命令，也審查實際證據。Duo 會核對 Codex 提交的路徑和命令。
- **Ponytail**。先重用現有檔案及測試。每筆計畫最多三次實作，每次都保留結論和證據。

Gemini 使用 Duo 原有的 Antigravity CLI（agy）。Fable 使用 Claude Code 的登入。預設採用使用者指定的 claude-fable-5。若帳號提供 Fable 別名或更新的模型，可用 DUO_FABLE_MODEL 設定。驗收使用 Duo 支援的 Python argv，模型提交的變更在 Docker 副本驗證。核准的變更在「下載完整紀錄 ZIP」中的 agent-approved 資料夾。配對任務使用 candidate_success_rate 及 baseline_success_rate 與 0 到 1 的門檻比較，candidate_success 和 baseline_success 為局數。

## Ubuntu 更新

關閉舊版後，將 ZIP 放到 Downloads，再以原本帳號執行。

    python3 -m zipfile -e "$HOME/Downloads/Duo_v11.8.0.zip" "$HOME/DuoAI-1180"
    cd "$HOME/DuoAI-1180"
    python3 migrate117.py backup
    claude auth status
    python3 Duo.py --no-browser

依 Claude Code 提示登入後，若需要改用 Fable 別名，以 DUO_FABLE_MODEL=fable python3 Duo.py --no-browser 啟動。

## Windows 原生更新

    Expand-Archive -Path "$env:USERPROFILE\Downloads\Duo_v11.8.0.zip" -DestinationPath "$env:USERPROFILE\DuoAI-1180"
    Set-Location "$env:USERPROFILE\DuoAI-1180"
    py -3 migrate117.py backup
    claude auth status
    py -3 Duo.py

SSH 連線到 Ubuntu 的 Windows 用戶只需更新 Ubuntu 主機。回退時停止 11.8.0，再從原 11.7.3 資料夾啟動。
