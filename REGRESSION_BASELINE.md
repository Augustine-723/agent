# Regression baseline and acceptance map

At baseline `e6cef59`, the v18.1 release recorded 319 passing engine tests with one environment-dependent skip, 35 passing repository integration tests, and an isolated Chrome navigation smoke. Its live Sandbox completed three peer-feedback cycles, four fresh agy Sessions and fifteen GPT/Gemini discussion turns. The original receipts are still available in `acceptance/duo181_real_peer_loop.json`.

The v19 development harness uses temporary HOME directories for tests, separate SQLite state for real Sandbox work, and loopback port 18761 for Workspace. No production state, provider credential file or existing training is copied or altered by the harness.

| Regression area | Evidence |
| --- | --- |
| Agent and scheduler | Existing v17, v18, v18.1 tests plus `test_runtime19.py` |
| Schema compatibility | Old peer project remains readable without re-enrollment. Canonical runtime tasks are in `dispatch17`. |
| Failure and restart | Dispatch fencing, queue deduplication and quota stop/resume. Existing peer tests cover malformed replies and persisted review turns. |
| Resource ownership | v17 atomic GPU lock coverage. Logical Host B offline rehearsal is separate from real CPU training. |
| Browser | Existing UI compatibility tests and isolated v19 Workspace browser smoke |
| Published outcomes | [Real runtime evidence](RUNTIME_V19_VALIDATION.md) |
