---
name: duo-design-engineering
description: Reusable Operate-mode design engineering skill for DuoAI workspace surfaces. Progressive loading — read only the reference file needed for the current task.
---

# DuoAI Design Engineering Skill

DuoAI is an **Operate-mode** autonomous agent workspace (not a marketing site). Ambition shows as **precision, calm hierarchy, optical alignment, and zero wasted chrome**.

## Progressive Loading Map
- Product purpose & user truth → [PRODUCT.md](PRODUCT.md)
- Visual system & spacing/type rules → [DESIGN.md](DESIGN.md)
- Machine-readable tokens → [tokens.json](tokens.json)
- Avoid common AI-dashboard traps → [anti-patterns.md](anti-patterns.md)
- Pre-ship verification gate → [review-checklist.md](review-checklist.md)
- Upstream source synthesis & conflicts → [references/upstream-synthesis.md](references/upstream-synthesis.md)
- Everyday workspace patterns → [patterns/operate-workspace.md](patterns/operate-workspace.md)

## Core Rules
1. **Evidence, not taste** (`jakubkrehel/skills`): cite rendered screenshots and source lines; treat accessibility/clipping/truncation triggers as `HIGH` regardless of aesthetic preference.
2. **Operate-mode restraint** (`impeccable`): favor scanability, crisp borders/hairlines, tabular numerals, and predictable layout over flashy gradients or hero theatrics.
3. **Open on work in progress** (`taste-skill/workspace`): clearly show selection, scope (`read_only` vs `managed`), and editable parts; skip decorative metrics; preserve drafts on error.
4. **No nested card soup**: avoid stacking bordered rounded boxes inside bordered rounded boxes inside bordered rounded boxes. Use surface contrast and `1px` structural hairlines instead.
5. **Respect existing architecture**: never rewrite backend stores or routers to achieve visual polish.
