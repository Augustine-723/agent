# Unified Workspace Design — DuoAI

## Goal
Consolidate the legacy workbench and Agent Runtime into **one coherent, conversation-first DuoAI Workspace** inside the existing application shell, with zero backend rewrites, zero duplicate stores, and zero internal jargon (`runtime19`, `orchestrator16`, `dispatch17`) in primary navigation labels.

## Three Primary Attention Regions
1. **Left Persistent Navigation Rail (`.dw-rail`)**:
   - **工作區**：`對話`（預設）、`討論與檔案`、`Terminal 與 Git`
   - **研究與資源**：`研究任務`、`審查與證據`、`主機與資源`、`額度與用量`
   - **專案**：既有專案切換器（`aria-pressed`）與折疊式 `建立專案`
   - 響應式：桌面（`>1100px`）常駐左側；平板（`≤1100px`）左側 + 活動面板折至下方；手機（`≤760px`）轉為頂部水平可捲動導覽列，零水平溢位。
2. **Central Workspace (`對話與任務`)**:
   - 對話優先：專案目標、自然語言輸入框、內聯角色／後端／模型／推理強度／協作模式控制列、折疊式「模型、額度與專案預設設定」、持久化對話與結果。
   - 唯讀專案（如 `final_cc_2026`）：清楚顯示 `read_only` / `antigravity` 與停用原因，並提供「建立可寫專案」／切換按鈕。
3. **Right Collapsible Activity Panel (`執行活動`, `.dw-activity`)**:
   - 頂部工具列提供 `收合活動` / `展開活動` 按鈕。
   - 精簡額度摘要（`Codex`/`Gemini`/`Claude`）、已授權工具折疊表單、任務狀態／請求模型／Session ID、核准／暫停／恢復／取消按鈕、工具收據與證據、配對評估排名與活動歷史。

## Visual Design System
- 直接重用既有 CSS custom properties（`--paper`, `--page`, `--line`, `--ink`, `--muted`, `--accent`, `--tint`, `--subtle`），自動相容淺色與深色主題。
- 避免內部術語、重複標題與過度裝飾卡片。
