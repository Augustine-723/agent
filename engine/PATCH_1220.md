# Duo 12.2.0 · 驗收版本與分支整合

## 使用

在 Duo Agent 工作設定填寫授權提交的本機 Git 分支。Duo 會在隔離副本驗證候選程式，保存 Git 基準、候選檔案 SHA256、輸入指紋與驗收規格指紋。手動查看這些資料時，到工作畫面展開「測試版本」，或下載完整紀錄 ZIP 並查看 task.json 和執行證據。非 Git 工作也會保存輸入、驗收和候選檔案的指紋。

提交前，Duo 會核對通過紀錄、候選檔和證明產物。若分支只有非重疊的新提交，Duo 會沿用同一份候選程式與驗收條件，在新基準的隔離副本重跑正規測試。舊紀錄留作歷史，最多自動重測兩次。重測本身不需額外呼叫模型；如程式實際失敗，沿用 12.1 的修正流程。

候選檔與新分支改動重疊、工作區有未提交變更、分支改寫歷史或授權分支變更時，Duo 會停下並保存成果。需要重新驗收的舊任務可沿用其候選程式。現階段交付限本機分支，多 Agent Draft PR 與自動整合隊列仍屬後續功能。

## 驗證範圍

回歸測試使用真實 Git 分支和提交。基準在第一次成功後變更時，第二次 Python 執行從新基準取得新版資料，才在該提交之上交付。測試同時覆蓋同路徑變更、產物被竄改、與空白工作區的自動修正。模型回覆用固定測試資料，沙盒以測試專用的本機 Python 執行器替代；實機模型和 Docker 的一次交辦驗收仍待完成。正式服務依然要求生成程式在 Docker 執行。

## Ubuntu 部署

停止舊版服務，把 ZIP 放到 Downloads，以原本使用者執行：

    python3 -m zipfile -e "$HOME/Downloads/Duo_v12.2.0.zip" "$HOME/DuoAI-1220"
    cd "$HOME/DuoAI-1220"
    python3 migrate117.py backup
    python3 Duo.py --no-browser

## Windows 原生部署

    Expand-Archive -Path "$env:USERPROFILE\Downloads\Duo_v12.2.0.zip" -DestinationPath "$env:USERPROFILE\DuoAI-1220"
    Set-Location "$env:USERPROFILE\DuoAI-1220"
    py -3 migrate117.py backup
    py -3 Duo.py

Windows 若透過 SSH 連到 Ubuntu Duo，只需更新 Ubuntu。回退前先暫停新版工作、停止新版，再由原安裝目錄啟動 12.1.0。任何已經由 Git 交付的提交仍在分支歷史中。
