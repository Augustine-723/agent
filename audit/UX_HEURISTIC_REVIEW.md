# UX Heuristic Review — DuoAI v19.2

## Screenshots Evaluated
- [prod_desktop_1440x900.png](screenshots/prod_desktop_1440x900.png) — Production read-only (`1440×900`)
- [prod_legacy_1440x900.png](screenshots/prod_legacy_1440x900.png) — Production legacy Talk view (`1440×900`)
- [iso_writable_1440x900.png](screenshots/iso_writable_1440x900.png) — Isolated writable + Model Control (`1440×900`)
- [iso_adv_open_1440x900.png](screenshots/iso_adv_open_1440x900.png) — Isolated expanded `模型、額度與專案預設設定` (`1440×900`)
- [iso_tablet_768x1024.png](screenshots/iso_tablet_768x1024.png) — Isolated tablet (`768×1024`)
- [iso_mobile_390x844.png](screenshots/iso_mobile_390x844.png) — Isolated mobile (`390×844`)

## 1. Strengths (Retain Unchanged)
- **Three primary attention areas** (`Projects`, `Conversation`, `Activity`) are clear, uncluttered, and stack cleanly on tablet (`768px`) and mobile (`390px`) with **`overflow_x: false`**.
- **Read-only project isolation UX** (`prod_desktop_1440x900.png`): `read_only` / `owner: antigravity` badges, explicit explanation, and `建立可寫專案` CTA completely eliminate the prior silent empty Conversation panel.
- **Progressive disclosure**: Advanced model/quota settings and activity history stay collapsed until needed.
- **Accessibility basics in `ui19.js`**: Every form control in Runtime19 has an explicit `aria-label`, project buttons expose `aria-pressed`, and `duplicate_ids: []`.

## 2. Confirmed UX Issues (Screenshot-Backed)
1. **Legacy Talk floating composer overlaps content (`P2`)** — Visible in [prod_legacy_1440x900.png](screenshots/prod_legacy_1440x900.png): `輸入問題或接著追問…` sits directly over step 3 of the Codex answer.
2. **Model Control checkboxes stretch wide (`P2`)** — Visible in [iso_adv_open_1440x900.png](screenshots/iso_adv_open_1440x900.png), tablet, and mobile: inheriting legacy `input { width: 100% }` creates a large gap between each checkbox and its label (`codex`, `agy`, `claude`).
3. **Select dropdown truncation (`P2`)** — Visible in [iso_adv_open_1440x900.png](screenshots/iso_adv_open_1440x900.png): `modelSel` (`156px` on mobile) truncates `Gemini Hydrogen (Low)` to `Gemini Hyd...`, making effort/model variants indistinguishable before opening.
4. **Raw provider letters in quota summary (`P3`)** — `額度快照：o: 未知 · g: 可用 · c: 可用` leaks internal keys (`o`/`g`/`c`) instead of `Codex`/`Gemini`/`Claude`.
5. **Redundant `Agent Runtime` button in header (`P3`)** — Visible when already inside the Runtime19 view alongside `原有工作台`.
6. **No auto-refresh for active Runtime19 tasks (`P2`)** — Users must click `重新整理` manually while a task is `QUEUED`/`RUNNING`.
7. **Legacy unlabeled controls (`P3`)** — DOM audit counted `46` unlabeled controls in the hidden legacy DOM (Runtime19 itself has explicit `aria-label`s on all controls).
