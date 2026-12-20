# Visual Parity Report — Direction D vs Prototype (`41dd240`)

## Comparison Summary
| Area | Prototype (`direction_d_hybrid.html`) | Implementation (`18769`) | Status |
| --- | --- | --- | --- |
| 3-region hairline shell | `1px` single-edge dividers | Exact `1px` dividers, zero nested card boxes | Match |
| Left rail | Grouped nav + `Projects` with `Auto`/`RO` tags | Grouped 9 views + real `Projects` + collapsible `建立專案` | Match |
| Center `conversation` | `720px` measure + docked bottom composer | `720px` measure + docked composer with real model/effort/mode controls | Match |
| Wide views (8 legacy) | Not modeled | Full available width inside `.dw-legacy-outlet` | Intentional improvement |
| Right inspector | Tabular `EXECUTION`, `QUOTA SNAPSHOT`, `AUTHORITY` | Real `runtime19` values + task controls + tool receipts + history | Match |
| Dark theme | Near-black (`#0f1114`) | Refined slate (`#12161d` / `#171c25` / `#1c222d`) | Intentional improvement |
| `⌘K` Command Palette | Visual-only mock input | Working `<dialog>` (`⌘K`/`Ctrl+K`) with keyboard nav & `Esc` | Intentional improvement |
| Mobile (`390px`) | Horizontal clipped nav strip | Collapsible vertical `選單` drawer (`0` overflow) | Intentional improvement |
| Favicon | None (`404` on `http.server`) | Inline SVG `D` icon (`0` console errors) | Intentional improvement |
| Serif typography | Project heading & finding headings | Applied selectively to `.dw-view-title h1` & `.dw-msg-agent h2` | Match |

## Honest Remaining Minor Deviations
- Legacy internal widget strings inside `orchestrator16` still render compact `O — · G 72%` inside its own JS card (kept untouched to avoid unnecessary legacy JS churn).
- On `1440px`, `.dw-topbar` slightly centers its `topLeft`/`topRight` group inside the `main` container alignment in Chromium due to inherited `flex` spacing rules; it remains single-row, crisp, and legible.
- On `390px`, the mobile topbar wraps cleanly onto 2 rows (`選單 / D DuoAI` and `深淺 / 重整 / 活動`) with zero horizontal overflow.

## Screenshots (`design_acceptance_screenshots/`)
- Light & Dark at `1440×900` for all 9 views: `conversation`, `talk`, `agent8`, `studio`, `evidence`, `library`, `experiment`, `orchestrator16`, `usage`
- Responsive: `conversation_light_1280.png`, `conversation_light_768.png`, `conversation_light_390.png`, `conversation_light_390_menu.png`
