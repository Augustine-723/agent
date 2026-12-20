# Design Decision Matrix & Recommendation

| Criterion | A. Conversation-First | B. Engineering (Linear/Cursor) | C. Research Editorial | D. Hybrid (B + A + C) |
| --- | --- | --- | --- | --- |
| Visual coherence & polish | High | **Very High** | High | **Very High** |
| Product identity (distinct from generic AI chat) | Medium | **High** | **Very High** | **High** |
| Daily task & model-control efficiency | High | **Very High** | Medium-High | **Very High** |
| Long-form reading & research comfort | **Very High** | Medium | **Very High** | **Very High** |
| Fit with Terminal / Git / Watchdog / GPU tools | Medium | **Very High** | Medium | **Very High** |
| Cognitive load (first glance) | **Lowest** | Medium | Low | Low-Medium |
| Implementation cost on existing `ui19.js` / `ui114.css` | **Low** | Low-Medium | Medium | Low-Medium |
| Performance risk (CSS only, zero new deps) | None | None | None | None |

## Interactive Design Selection Gallery
- Preview URL: `http://127.0.0.1:18768/` (`duo-design-gallery.service`, static prototypes only — clearly labeled `PROTOTYPE ONLY · 非正式後端`)
- Switch between **A**, **B**, **C**, and **D**, toggle **Light / Dark** themes, and preview **Desktop / 768px / 390px**.

## Direction D Review (`duo-design-engineering/review-checklist.md`)
**Observed Strengths**:
- Single-edge `1px` hairlines and tonal surfaces eliminate the triple-nested rounded card clutter from `1930331`.
- Three distinct attention regions: compact left rail, `720px`-measured conversation center with docked composer, and tabular right inspector (`EXECUTION`, `QUOTA SNAPSHOT`, `AUTHORITY`).
- Restraints: serif typography is limited to the project/research finding heading (`Unified Demo`).
- State labels pair status dots with text (`COMPLETED`, `Auto`, `RO`).
- Zero horizontal page overflow at `1440px`, `768px`, and `390px` (verified by Playwright).
- Clear mock-data boundary badges (`PROTOTYPE · MOCK DATA`, `PROTOTYPE ONLY · 非正式後端`).

**Honest Trade-offs & Prototype Limitations**:
- On `390px` mobile, the horizontal nav strip scrolls past the right edge (`主機與資源` partially visible without a scroll-fade indicator or overflow menu).
- Dark theme canvas is quite deep/near-black; some users may prefer a slightly softer slate surface.
- Top-bar `⌘K` search input is visual-only in the static prototype (no command palette modal wired yet).
- Static `python3 -m http.server` logs one benign `404` for `/favicon.ico`.
- Single-turn sample data leaves vertical whitespace above the docked composer on `1440×900` (fills naturally with multi-turn history).

## Recommendation: **Direction D (Hybrid: B's Engineering Structure + A's Conversation Measure + C's Research Typography)**
Adopt **Direction B's** structural hairline split-panes, crisp `1px` edge dividers, compact left rail, `⌘K` bar, and dense tabular right Execution/Quota/Authority inspector — while keeping **Direction A's** comfortable reading measure inside the conversation transcript and applying **Direction C's** serif heading treatment strictly to research findings.

**Trade-off acknowledged**: Choosing **D** is more restrained than pure **C** (less warm editorial uniqueness) and slightly denser than pure **A**, in exchange for seamless visual continuity across `Terminal / Git`, `Hosts & Resources`, `Evidence`, and `Conversation`.

> **Design-Selection Gate**: No production UI files (`18747`) or current UX preview (`18767`) were modified. Please select **A**, **B**, **C**, or **D** before implementation begins.
