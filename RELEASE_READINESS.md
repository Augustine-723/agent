# DuoAI — Release Readiness & Deployment Runbook

**Candidate branch:** `refactor/ia-semantic-workspace`  
**Production baseline:** `release/v19.2-rc @ 9ef1e89` (`duo-engine.service` on `127.0.0.1:18747`)  
**Isolated preview:** `http://127.0.0.1:18772/?runtime19=1` (`HOME=/home/augustine`, `--dev-state /home/augustine/.duo-ia-workspace-preview`)  
**Status:** **READY FOR USER-AUTHORIZED DEPLOYMENT** (do NOT deploy automatically)

## 1. Verified Capabilities
- **Safe Markdown rendering** (`engine/ui19.js`, reusing `Duo.py`'s `format()`): headings, lists, bold, tables, inline code, code blocks; zero `innerHTML`, KaTeX `trust: false`, verified XSS-safe in Chrome Playwright.
- **Generalized streaming artifact delivery** (`engine/runtime19.py`, `engine/Duo.py` `GET /artifact`):
  - Separates inline text preview limit (`64 KiB`) from bounded streaming download limit (`10 MiB`, `64 KiB` chunks).
  - Supports text/source/script/patch/config/archive/PDF/image binary artifacts across all managed projects.
  - Enforces `dispatch17.scope()`, SHA-256 verification (`X-Artifact-SHA256`), `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, symlink rejection, path traversal protection, and secret exclusion (`_*`, `.*`, `.env`, `token`, `secret`, `credential`, `key`, `pem`, `pfx`, `id_rsa*`).
- **Conversation-first single mutable progress UX**:
  - One passive read-only `[data-dw-progress]` node updated in place per active task; hidden on completion.
  - Internal multi-agent discussions remain backend-only and lazy-load inside the top-right `◫` inspector.
  - Preserves scroll position and composer draft across polling ticks.
- **Real agent & tool execution routing**:
  - Scoped `cli.git-inspect` authorized tool in `tool_runtime191.py`.
  - Routing guard in `ui19.js` refuses silent downgrade of engineering requests on read-only/unauthorized projects to discussion-only `chat114`.
- **Goal-oriented Tasks view**: groups records by parent project objective, distinguishes `已恢復` failures from unresolved failures, keeps manual tool controls collapsed by default.
- **Independent static `/ui19.js` asset**: gzip + ETag (`200` / `304`), keeping HTML strictly under `test_ui15`'s `110,000`-byte gzip budget.
- **Host standby & incident-to-agent recovery**: Host B `wsl_standby` classification, bounded retries with backoff, expected host state classification, deduplicated incident-to-agent dispatch.

## 2. Production Backup (Run Before Any Deployment)
```bash
TS=$(date +%Y%m%d-%H%M%S)
mkdir -p ~/duo-backups/$TS
cp -a ~/.duo/studio.sqlite ~/duo-backups/$TS/studio.sqlite
git -C /home/augustine/DuoAI-dev rev-parse HEAD > ~/duo-backups/$TS/prod-commit.txt
systemctl --user status duo-engine.service --no-pager > ~/duo-backups/$TS/service-status.txt
```

## 3. Deployment Steps (Requires Explicit User Authorization)
1. Confirm no active `final_CC_2026` training lock or external job is interrupted.
2. Fast-forward/checkout the approved commit from `refactor/ia-semantic-workspace` into the production checkout.
3. Restart `duo-engine.service`:
   ```bash
   systemctl --user restart duo-engine.service
   ```
4. Keep preview `18772` separate; do NOT copy `~/.duo-ia-workspace-preview/studio.sqlite` over production `~/.duo/studio.sqlite`.

## 4. Post-Deploy Smoke Tests
1. `curl -sf http://127.0.0.1:18747/?runtime19=1 | wc -c`
2. `curl -sf -o /dev/null -w "%{http_code}\n" http://127.0.0.1:18747/ui19.js` (expect `200`)
3. Confirm `final_CC_2026` remains `read_only` / `owner: antigravity`.
4. Confirm live quotas return valid availability and no console/page errors appear in Chrome.

## 5. Rollback Procedure
```bash
PREV=$(cat ~/duo-backups/<TS>/prod-commit.txt)
git -C /home/augustine/DuoAI-dev checkout "$PREV"
cp -a ~/duo-backups/<TS>/studio.sqlite ~/.duo/studio.sqlite
systemctl --user restart duo-engine.service
```

## 6. Remaining Limitations / Blockers
- **`codex exec` Linux sandbox**: `bubblewrap` cannot create user namespaces in this host environment, so source-inspection tasks pass verified verbatim excerpts from `cli.git-inspect` instead of letting `codex exec` invoke shell commands directly inside the sandbox.
- **`wuwa-mainquest-assist` MVP gate**: intentionally paused at the 3 Grill Me decision questions; Windows Host B live input validation requires explicit user authorization and online WSL/Windows access.
- **No automatic production deployment**: awaiting explicit user approval.
