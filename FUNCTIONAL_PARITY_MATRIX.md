# Functional Parity Matrix — Unified Workspace vs Legacy + Runtime19

| Capability | Legacy / v19.3 | Unified Shell (`feat/unified-workspace-ui`) | Status |
| --- | --- | --- | --- |
| Conversation & natural-language submit | Separate Runtime19 screen | Default central workspace | PASS |
| Project switcher & create | Inside Runtime19 left column | Integrated in persistent left rail | PASS |
| Read-only project notice & server block | Runtime19 notice | Topbar badges + central notice + CTA | PASS |
| Model, effort, mode & provider settings | Runtime19 composer | Same controls inside unified center | PASS |
| Files / Talk / Terminal / Git | Hidden inside Activity `<details>` | First-class left rail links | PASS |
| Research / Evidence / Resources / Usage | Separate legacy tabs | First-class left rail links | PASS |
| Collapsible right activity panel | Always shown | Toggleable (`收合活動` / `展開活動`) | PASS |
| Tool submit, receipts & controls | Runtime19 Activity | Same controls inside `.dw-activity` | PASS |
| Light / Dark theme support | CSS vars on legacy | Inherited via `--paper`/`--page`/`--line` | PASS |
| Backward-compatible `?runtime19=1` | Opens Runtime19 | Opens unified shell on Conversation | PASS |
| Persistent left rail while inside legacy views | Legacy has own drawer | **Known limitation**: switching to legacy views exits `.dw-shell` and uses legacy top bar `工作區` button to return | PARTIAL (non-blocking) |
