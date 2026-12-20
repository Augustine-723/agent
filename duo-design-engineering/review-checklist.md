# Design Review Checklist (Derived from `jakubkrehel/skills`, `impeccable`, `taste-skill`)

## Escalation Triggers (HIGH on Sight)
- [ ] Every interactive control has an accessible name (`aria-label` or visible label).
- [ ] Every keyboard-reachable control has a visible `:focus-visible` indicator.
- [ ] Zero clipped, overlapped, or unreachable content at `390px` width and desktop zoom.
- [ ] Body and control text meets WCAG AA contrast (`>= 4.5:1` normal, `>= 3:1` large) in both light and dark themes.
- [ ] State is never communicated by color alone (pair dot with text label).
- [ ] Destructive/irreversible controls are visually distinct.
- [ ] Truncated text (long project names, model IDs) has a reachable full value.
- [ ] Error states preserve user drafts and name a recovery action.
- [ ] Respects `prefers-reduced-motion: reduce`.

## Visual Craft & Hierarchy
- [ ] Regions separated primarily by tonal surfaces and single-edge `1px` hairlines (no triple-nested boxes).
- [ ] Distinct visual weight between primary action, secondary controls, navigation links, and muted metadata.
- [ ] Comfortable reading measure (`<= 76ch`) for prose/conversation; compact `tabular-nums` for metrics/IDs/timestamps.
- [ ] Verified in rendered browser screenshots (both light & dark, desktop & mobile).
