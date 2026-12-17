# Duo 12.0.0

## 交辦

選主題後，從「工作方式」選 **Duo Agent**，直接描述要交付的結果。一般工作由主責模型規劃與處理，遇到高成本、重大取捨或矛盾證據時才加上深度規劃與獨立審查。程式工作使用本機測試證據。文字工作可交付已核對的草稿。選 **讓 Duo 跑實驗** 可沿用持續研究流程，依專案要求驗收，連續四輪無進展時啟動研究審查。

## 交付與授權

- 在 **任務設定 → 執行環境與偏好** 填入「驗收後交付的本機 Git 分支」。程式變更在隔離 Docker 內取得驗收證據後，Duo 可在已簽出指定分支的本機工作區建立提交。Git 專案須乾淨並已設定提交者。工作區有未提交變更、指定分支已移動或測試改寫了候選檔案時，Duo 保留已驗證成果並停止套用。留空可從 Duo 下載成果。Git 歷史保留原版。
- 同處可設定「主題模型授權」。一般主題可由已啟用的模型換手。指定單一模型時，本主題的 Duo Agent 與背景討論只走該路線，研究執行也遵循目前授權。需要獨立審查而只有實作者可用時會停下。切換前已提交到模型的請求仍可能完成。
- 到期通知可以準備一份待辦草稿，等使用者送出。背景任務的狀態、證據與交付結果留在原本的工作。

## 部署

先停止舊版 Duo，使用同一帳號和資料庫。

### Ubuntu

```bash
python3 -m zipfile -e "$HOME/Downloads/Duo_v12.0.0.zip" "$HOME/DuoAI-1200"
cd "$HOME/DuoAI-1200"
python3 migrate117.py backup
python3 Duo.py --no-browser
```

### Windows 原生

```powershell
Expand-Archive -Path "$env:USERPROFILE\Downloads\Duo_v12.0.0.zip" -DestinationPath "$env:USERPROFILE\DuoAI-1200"
Set-Location "$env:USERPROFILE\DuoAI-1200"
py -3 migrate117.py backup
py -3 Duo.py
```

Windows 若透過 SSH 使用 Ubuntu 的 Duo，只需更新 Ubuntu。

需要暫時回到舊版時，先完成或暫停 12.0.0 新開的工作，停止服務，再從原目錄啟動舊版。新流程中的待續工作回到 12.0.0 接續。已交付的 Git 提交獨立於 Duo 版本，從 Git 歷史查找該次 Duo 提交，必要時用 `git revert <提交 ID>` 建立回退提交。
