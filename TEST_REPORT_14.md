# v14.0.0-rc1 開發驗證

- Python engine: 177 tests passed (173 existing + 4 v14).
- HTTP/Odoo bridge + optional LUNA adapter: 11 tests passed (8 existing + 3).
- Total: 188 tests passed.
- Existing blank workspace test exercises structured planning, invalid JSON recovery,
  failed code, corrected code, actual benign Python subprocess, artifact validation
  and evidence ZIP export. Model replies and Docker selection are fixtures.
- Herdr test uses a simulated hc executable to start a real harmless Python subprocess
  and verifies one launch. Another test verifies a pending model request is preserved
  across service restart with a mocked provider.
- Native editing test verifies actual diff collection and rejection of out-of-plan files.
- HTTP test starts the actual local server, submits one CLI job, checks Odoo discovery
  references the exact same job ID, then pauses and resumes it.
- LUNA test verifies opt-in and duplicate suppression with a fake private channel.
- Not verified here: actual Odoo module install/upgrade and cron, real Herdr Core,
  real subscription model CLI execution, GPU/Docker, Discord message delivery,
  real model independently completing the four-step blank project.
- Deployment deferred. No production data, model weights, or live research tasks modified.
