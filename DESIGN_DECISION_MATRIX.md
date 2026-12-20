# Design Decision Matrix & Recommendation

| Criterion | A. Conversation-First | B. Engineering (Linear/Cursor) | C. Research Editorial |
| --- | --- | --- | --- |
| Visual coherence & polish | High | **Very High** | High |
| Product identity (distinct from generic AI chat) | Medium | **High** | **Very High** |
| Daily task & model-control efficiency | High | **Very High** | Medium-High |
| Long-form reading & research comfort | **Very High** | Medium | **Very High** |
| Fit with Terminal / Git / Watchdog / GPU tools | Medium | **Very High** | Medium |
| Cognitive load (first glance) | **Lowest** | Medium | Low |
| Implementation cost on existing `ui19.js` / `ui114.css` | **Low** | Low-Medium | Medium |
| Performance risk (CSS only, zero new deps) | None | None | None |

## Recommendation: **Direction B (Engineering) with Direction A's Calm Reading Measure**
Adopt **Direction B's** structural hairline split-panes, crisp `1px` edge dividers, compact left rail, sharp `4–6px` radii, and dense tabular right Execution/Quota/Authority inspector — while keeping **Direction A's** comfortable `72ch` prose reading measure inside the conversation transcript so both engineering/monitoring tasks and long research discussions feel effortless.

**Trade-off acknowledged**: Choosing B+A sacrifices Direction C's warm editorial uniqueness in exchange for seamless visual continuity across `Terminal / Git`, `Hosts & Resources`, `Evidence`, and `Conversation`.

> **Design-Selection Gate**: No production UI files (`18747`) or current preview (`18767`) were modified. Please select **A**, **B**, **C**, or **B+A hybrid** before implementation begins.
