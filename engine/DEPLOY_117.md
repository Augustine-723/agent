# Duo 11.7 安裝與原工作續跑

在實際保存研究資料的主機更新一次。原本由 Ubuntu 執行 Duo 且 Windows 透過 SSH 連線時，Windows 繼續開啟同一網站，就能看到同一份研究進度。Windows 本機另跑 Duo 會有自己的資料庫。

保留原程式資料夾。程式更新使用另一個資料夾，同一主機帳號依舊讀取 ~/.duo-research。若舊版正在訓練，從網頁暫停並等到 checkpoint 保存，再在舊版終端機按 Ctrl+C。若原本是 systemd 管理，針對原服務執行停止並在之後調整 ExecStart 到新版本。

## Ubuntu

下載 ZIP 到 Ubuntu 的 Downloads。若檔案先在 Windows，可從 Windows PowerShell 傳送到 Ubuntu 家目錄。

    scp "$env:USERPROFILE\Downloads\Duo_v11.7.zip" <user>@<tailscale-ip>:

直接下載到 Ubuntu 時執行以下命令。

    python3 -m zipfile -e "$HOME/Downloads/Duo_v11.7.zip" "$HOME/DuoAI-117"
    cd "$HOME/DuoAI-117"
    python3 migrate117.py backup
    python3 migrate117.py list

使用 scp 傳到家目錄時，第一條命令的 ZIP 路徑改為 "$HOME/Duo_v11.7.zip"。對照 list 的 Job ID、研究目標及狀態。續跑既有 Intersection 工作的主題只有一筆時，可用既有主題 ID 直接接回。

    python3 Duo.py --no-browser --resume-topic intersection-drqn-r2d2 --handoff-file INTERSECTION_39_HANDOFF.md

同主題有多筆紀錄時，改用 --resume-job 和上一步列出的實際 Job ID。

    python3 Duo.py --no-browser --resume-job '填入既有的 Job ID' --handoff-file INTERSECTION_39_HANDOFF.md

如果想先開頁檢查，使用 python3 Duo.py --no-browser，選原主題及那筆研究，按「繼續這筆工作」。其他研究專案也使用原主題續跑，無需套用 Intersection 交接檔案。

## Windows 原生部署

資料原本就在 Windows 時，關閉舊服務後在 PowerShell 執行。

    Expand-Archive -Path "$env:USERPROFILE\Downloads\Duo_v11.7.zip" -DestinationPath "$env:USERPROFILE\DuoAI-117"
    Set-Location "$env:USERPROFILE\DuoAI-117"
    py -3 migrate117.py backup
    py -3 migrate117.py list
    py -3 Duo.py

首次安裝沒有原資料庫時可跳過備份及列出舊工作。預設開啟 http://127.0.0.1:18747/。

## Windows 連到 Ubuntu 上的同一份網站

Windows PowerShell 保持下方 SSH 指令執行，瀏覽器開啟 http://127.0.0.1:18747/。本機 18747 已由舊 Duo 佔用時，先停止 Windows 本機 Duo。

    ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18747:127.0.0.1:18747 <user>@<tailscale-ip>

## 模型生成程式所需的執行環境

專案已存在、由使用者信任的原生 Python 腳本可選 Local Python。Agent 新寫的訓練程式會在 Docker 工作副本執行。若 Ubuntu 顯示缺少 Intersection GPU 映像，可在 v11.7 程式資料夾建置。

    docker build -f Dockerfile.intersection --build-arg 'DUO_TENSORFLOW_SPEC=tensorflow[and-cuda]==2.21.0' -t duo-intersection-gpu:11 .
    docker run --rm --gpus all duo-intersection-gpu:11 python -c 'import tensorflow as tf; print(tf.config.list_physical_devices("GPU"))'

保留 CPU 替代方案時可另建 CPU 映像。

    docker build -f Dockerfile.intersection -t duo-intersection:11 .

Docker 的應用層檢查會另外驗證相容套件與 GPU 實際運算。若 GUI 顯示 BLOCKED，先看該 Task 的缺少項目和日誌，補齊後回到同一筆工作按續跑。

## 版本回退

先讓執行中的任務暫停或完成，再停止新版服務。回退腳本保留同一份 SQLite 及新版證據，將舊版無法辨識的 scheduler 階段移回規劃。如果仍偵測到未確認結束的程序，腳本會停止等待處理。

Ubuntu

    cd "$HOME/DuoAI-117"
    python3 migrate117.py rollback
    cd "$HOME/DuoAI-116"
    python3 Duo.py --no-browser

Windows PowerShell

    Set-Location "$env:USERPROFILE\DuoAI-117"
    py -3 migrate117.py rollback
    Set-Location "$env:USERPROFILE\DuoAI-116"
    py -3 Duo.py

舊資料夾名稱請換成主機上原本的 v11.6 位置。備份檔留在主機用於必要時逐筆復原。
