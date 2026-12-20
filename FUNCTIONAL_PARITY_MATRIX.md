# Functional Parity Matrix — Complete Persistent Application Shell

| View / Capability | User-Facing Label | Mounted Inside `.dw-shell` | Left Rail & Right Activity Visible | Hash & Back/Forward | Duplicate IDs | Overflow X | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Conversation & Composer | 對話 | YES | YES | `#view=conversation` | `[]` | `false` | **PASS** |
| Discussion & Files | 討論與檔案 | YES (real `.workspace`) | YES | `#view=talk` | `[]` | `false` | **PASS** |
| Terminal & Git / Engineering | Terminal 與 Git | YES (real `.workspace`) | YES | `#view=agent8` | `[]` | `false` | **PASS** |
| Research Tasks | 研究任務 | YES (real `.workspace`) | YES | `#view=studio` | `[]` | `false` | **PASS** |
| Evidence & Review | 審查與證據 | YES (real `.workspace`) | YES | `#view=evidence` | `[]` | `false` | **PASS** |
| Memory & Library | 記憶與資料 | YES (real `.workspace`) | YES | `#view=library` | `[]` | `false` | **PASS** |
| Paired Experiments | 配對實驗 | YES (real `.workspace`) | YES | `#view=experiment` | `[]` | `false` | **PASS** |
| Hosts & Resources | 主機與資源 | YES (`#orchestrator16View` in `.dw-legacy-outlet`) | YES | `#view=orchestrator16` | `[]` | `false` | **PASS** |
| Model Quotas & Usage | 額度與用量 | YES (real `.workspace`) | YES | `#view=usage` | `[]` | `false` | **PASS** |
| Reload preserves active view | Any `#view=<id>` | YES | YES | Preserved | `[]` | `false` | **PASS** |
| Responsive (`1440`/`1280`/`768`/`390`) | All viewports | YES | YES | — | `[]` | `false` (all 4) | **PASS** |
| Console errors across all 9 views | — | — | — | — | — | `0` | **PASS** |
