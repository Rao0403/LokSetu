# Stage 5.7 R9 department sandbox checks

The checks use fictional Maharashtra Revenue and Education applications and two separate temporary SQLite databases. The API fixtures use the actual sandbox HTTP contract through FastAPI test clients and inject transport errors before or after a provider commit. The browser smoke starts separate loopback processes and uses separate citizen and officer sessions. No model calls or paid API usage were involved.

| Scenario | Observed behavior |
| --- | --- |
| Authorization and ownership | A citizen could review and approve only their case. Another citizen could neither read it nor submit its reviewed command. A citizen could not use officer controls. A review without explicit confirmation, an altered packet fingerprint, and a changed case revision each failed before provider submission. |
| Revenue correction and Education handoff | The officer requested replacement proof. A paused goal preserved its state and showed the correction when resumed. Fresh approval sent the replacement with a new receipt under the same Revenue application reference. Education rejected reuse by a different demo citizen and accepted the synthetic reference from its owner. |
| Lost response after commit and restart | Reopening both persisted stores recovered the original receipt. Reconciliation and repeated approval kept one receipt and one application for the initial command. Repeated event reads did not duplicate observations. |
| Outage before commit and expired approval | Reconciliation queried the receipt before an explicit retry. Background polling made no submit call. The expired command was closed at the provider, which rejected late delivery. A fresh approval could proceed. |
| Officer rejection and citizen data controls | A rejected application stayed terminal. Case export included the simulated observation, and deleting the citizen case removed local sandbox commands and observations. |

These are development checks of transaction and recovery behavior. The fixture requires manual transfer of a synthetic reference into the Education case. Stage 5.8 covers private document storage, consent-based reuse and automatic replanning after a correction.

Reproduce with `python -m pytest -q backend/tests/test_department_sandbox.py` and `python scripts/smoke_connected_journey.py`.
