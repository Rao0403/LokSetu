# Stage 7 local demo operational verification

The check used temporary citizen and department databases, fictional accounts, and real loopback processes. Hosted model calls were disabled. The recorded replay was captured from the browser flagship smoke on its disposable database.

| Scenario | Result |
| --- | --- |
| Simulated department outage | The readiness endpoint reported degraded service. The citizen could still open the saved case. Submission became uncertain and status refresh reported provider unavailability. |
| Receipt recovery | After restarting the simulator, explicit reconciliation recovered or retried the original command. Repeating reconciliation left one receipt and one application. |
| Mid-journey restart | A correction recorded while the citizen API was down survived the simulator restart. The restarted worker imported it and the saved goal showed the correction. |
| Reset | A new generation started without the earlier citizen account. The prior fictional generation remained available to the operator. |
| Backup and restore | Both SQLite databases passed integrity checks. Restore preserved the case, document, receipt and correction. The prior browser session could not authenticate and a fresh sign-in worked. |
| Ownership and deletion | A second account could not download the document or export the case. Document and case deletion removed active vault, consent and sandbox references from the citizen database. |
| Recorded replay | The separate browser view traversed captured flagship checkpoints without an API request and stayed usable at a mobile viewport. |
| Launcher recovery | Stopping the launched sandbox triggered a restart on the same data. The original API and frontend processes stayed running. |

These are operational checks of the local candidate. Backups represent their capture point. Optional hosted providers and the held-out quality evaluation remain separate from this run.

Reproduce with `python scripts/check_demo_recovery.py` and `python scripts/smoke_connected_journey.py`. Paid calls **0**.
