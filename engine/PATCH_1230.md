# Duo 12.3.0 · 輸入驗證與提示精簡

- 驗收副本重用時會核對實際檔案。執行器接手時再次比較任務規格、輸入清單與副本裡的檔案，包含既有資料與新生成的程式。檔案被改動、移除或換成連結時，舊指紋不能繼續派發，紀錄會指出阻塞原因。
- 指定讀取的節錄只送一次。格式修正與成果核對使用已保存的工作區索引，重新交辦或讀取指定檔案仍可讀到最新內容。普通 Python 任務使用精簡執行契約，研究模式沿用進階契約。
- 舊助手與新版助手共用模型呼叫、進度及使用次數記帳。各自的選模、換手與錯誤處理規則維持原功能。

## Ubuntu 部署

先停止舊版 Duo，把 ZIP 放入 Downloads，使用原本的帳號：

    python3 -m zipfile -e "$HOME/Downloads/Duo_v12.3.0.zip" "$HOME/DuoAI-1230"
    cd "$HOME/DuoAI-1230"
    python3 migrate117.py backup
    python3 Duo.py --no-browser

## Windows 原生部署

    Expand-Archive -Path "$env:USERPROFILE\Downloads\Duo_v12.3.0.zip" -DestinationPath "$env:USERPROFILE\DuoAI-1230"
    Set-Location "$env:USERPROFILE\DuoAI-1230"
    py -3 migrate117.py backup
    py -3 Duo.py

Windows 若透過 SSH 使用 Ubuntu 上的 Duo，只需更新 Ubuntu。新版使用原有研究資料庫，需要回退時先暫停工作、停止新版，再從舊的安裝目錄啟動原版本。

## 驗證界線

新增的回歸測試會更改副本裡的輸入，分別從快照重用和執行器接手檢查阻擋。提示測試驗證重試沿用索引、一段節錄只出現一次。模型回覆使用測試資料，正式帳號與 Docker 的端到端驗收仍需在正式主機執行。
