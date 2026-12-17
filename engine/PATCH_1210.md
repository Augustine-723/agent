# Duo 12.1.0 · 空白專案自主驗收

## 使用方式

在新主題的「工作」選 **Duo Agent**，輸入目標與可查核的驗收條件。可以從空工作區開始。模型生成的程式在隔離 Docker 驗證。可用 Duo_Four_Step_Benchmark.zip 的 starter 目錄測試，讓 Duo 自行寫程式與測試，參考實作請留在工作區外。

## 這次修復

- 長指令保留全文，自動產生的專案要求標題以 180 字為上限。
- 小型工作可在同一則規劃決策提交可執行任務，省下一次模型請求。高成本或需要獨立審查的工作仍分階段。
- 待生成的前置檔由隔離副本建立，真正缺少的原始檔仍顯示阻塞。替換既有檔案時，仍查核原檔指紋。
- 模型輸出無法解析、階段不符、入口缺失或契約欄位不合法時，Duo 會帶具體錯誤重送，每階段最多修正兩次。測試失敗時帶實際執行紀錄修正，最多執行三次。
- 工作紀錄 ZIP 可查看候選程式、任務規格、現行任務的日誌和 SHA256 相符的小型產出。大型檔案保留在工作成果目錄。

## 驗證範圍

空白專案回歸使用可重現的模型回覆，覆蓋長目標、無效 JSON、待生成前置檔、程式失敗、自動修正、再跑成功和證據匯出。測試實際啟動 Python 並檢查退出碼、日誌與產出。開發環境沒有 Docker daemon，這個固定候選程式的測試採本機執行器。正式工作仍強制模型生成程式透過隔離 Docker 執行。合格驗收仍需從空白主題發出一次目標，讓正式模型生成、測試通過並保存證據。

## Ubuntu 部署

先停止舊版服務，保留原本的安裝目錄，使用原帳號執行。

    python3 -m zipfile -e "$HOME/Downloads/Duo_v12.1.0.zip" "$HOME/DuoAI-1210"
    cd "$HOME/DuoAI-1210"
    python3 migrate117.py backup
    python3 Duo.py --no-browser

## Windows 原生部署

    Expand-Archive -Path "$env:USERPROFILE\Downloads\Duo_v12.1.0.zip" -DestinationPath "$env:USERPROFILE\DuoAI-1210"
    Set-Location "$env:USERPROFILE\DuoAI-1210"
    py -3 migrate117.py backup
    py -3 Duo.py

Windows 透過 SSH 使用 Ubuntu Duo 時只要更新 Ubuntu。需要回退時，先暫停新版工作，再停止服務並從原本安裝目錄啟動 12.0.0。
