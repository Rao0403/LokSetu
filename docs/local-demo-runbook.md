# LokSetu local demo runbook

The local demo starts the frontend on port 5173, the LokSetu API on 8000, and the separate Revenue and Education sandbox on 8011. All three listen on loopback. The default mode uses bundled reviewed evidence and fictional transactions, with hosted search and voice disabled.

## Start

From the repository root, use a Python 3.11 environment with the backend requirements installed and Node with npm. On Windows, use `npm.cmd` if PowerShell blocks `npm.ps1`.

```powershell
python -m pip install -r backend/requirements.txt
npm.cmd ci --prefix frontend
python scripts/local_demo.py start
```

Open `http://127.0.0.1:5173` and register a fictional citizen. In a second terminal, run `python scripts/local_demo.py officer` to display the generated local officer credentials. Sign in as the officer in a separate browser profile. Keep the credentials and demo state private. Use the same loopback hostname for both sessions.

The demo stores its two SQLite databases, private documents, and operator credentials under `backend/.data/local-demo`. Its data is separate from the normal development databases. The first start makes a fresh generation. Later starts resume the current generation. Press Ctrl+C in the launcher terminal to stop its processes before maintenance.

Live public search and microphone transcription require an OpenAI key and an explicit `python scripts/local_demo.py start --live`. That mode can incur API charges. The status check reports hosted configuration and index state without calling the model.

Document extraction runs locally. On Windows, image and scanned-PDF OCR requires the Microsoft Visual C++ v14 Redistributable for the architecture of the backend Python installation. Searchable PDFs use their text layer and manual document review is available. [ONNX Runtime prerequisites](https://onnxruntime.ai/docs/install/) · [Microsoft runtime downloads](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/)

## Run the flagship

1. Save a college funding goal in Maharashtra. Add the simulated department journey and open the Revenue case.
2. Add, confirm, and share the original synthetic proof. Review and authorize the packet.
3. In the officer queue, request a replacement. Return to the citizen case or goal and check the correction notice.
4. Confirm and share the replacement, review it, and authorize the corrected simulated submission. The officer then approves it.
5. LokSetu saves the watermarked certificate to **My documents** when it observes Revenue approval. In the Education case, confirm and share the certificate and the enrolment letter. LokSetu prepares the simulated packet. Review and authorize it, then approve it in the officer view.
6. Reopen the saved goal to inspect the recorded approvals and completed simulated journey.

[Detailed citizen walkthrough](connected-journey.md)

## Try the refined features

- Open a saved case in **My cases**. The page shows the recommended action first. Use **Case details** to open a different section, **Back to next step** to resume guidance, or **Switch case** to open another case. In the simulated journey, share the requested proof and look for the packet review before authorizing submission.
- To try saved-detail reuse, confirm Tumakuru as the application district in a Karnataka Income Certificate case. Open a Karnataka Caste Certificate case and choose **Use this detail**, or choose **Enter a different answer**. The saved value shows its source service and confirmation date.
- In **My documents**, upload a fictional enrolment letter, income statement, or certificate as a PDF, PNG, or JPEG. Review the suggested fields. Use **Compare this document with a case** to see conflicts and approve the fields you want to share. In the case’s **Application preparation** section, check the shared fields and fill empty draft fields.
- In conversation, describe what you want to achieve. With live official search enabled, options can include named schemes outside the reviewed catalog and their cited requirements. A supported case checks reviewed rules locally after you confirm the relevant facts.
- After approving a simulated plan, open **Review the simulated application here** to share documents, review a prepared packet and authorize it from the conversation. If you already have a confirmed synthetic Revenue certificate, the proposal can offer to reuse its completed case.
- Download a private PDF from **Application preparation**. It includes the current case information, outstanding requirements, cited evidence and handoff routes. It carries a working-draft label until the current preparation is reviewed.
- Review a voice transcript before putting it into the composer. LokSetu shows interpreted amounts, dates and years it could identify. If the value is unclear, type it before continuing.

[Refinement validation results](../experiments/results/product-refinements-1/report.md)

## Check status or show the recording

```powershell
python scripts/local_demo.py status
```

The status reports local storage, simulated departments, index state, and worker health. The launcher prints the path to `servers.log` and makes up to two restart attempts for a failed backend process while keeping the frontend available. If the simulator is unavailable, the case keeps its last confirmed observation. After it returns, use **Check receipt and retry if eligible** on an uncertain submission. LokSetu looks for the existing receipt before an eligible retry.

In `servers.log`, look for `http` lines to see route-pattern latency and status, `worker` lines to see periodic job duration and outcome, and `provider` lines for hosted text, search and embedding usage. `/ready` reports local storage, index, worker and simulated department state. Hosted configuration in readiness reflects local configuration only. Request body contents and citizen identifiers are excluded from these timing logs.

Use **Recorded replay** or open `http://127.0.0.1:5173/#recorded-replay` to show the seven captured checkpoints. This view has no sign-in requirement, calls no API, and makes no writes. When only the recording is needed, stop the launcher and run the frontend alone.

```powershell
python scripts/local_demo.py start --replay-only
```

## Back up, reset, or restore

Stop the launcher first.

```powershell
python scripts/local_demo.py backup
python scripts/local_demo.py reset
python scripts/local_demo.py restore <backup-id>
python scripts/local_demo.py start
```

Run the commands individually according to what you need. Backup prints an ID and preserves both databases, the loopback sandbox pairing, and any local source snapshots. Restore selects a new generation from that backup and requires fresh sign-in. If using live mode, the derived search index rebuilds from the restored evidence.

Reset selects a new generation and generates fresh officer credentials. It keeps earlier generations and backups on disk so an operator can recover them. Citizens can delete active cases and documents through their own workspace. Older snapshots still contain whatever existed when they were taken. Keep demo data fictional and restrict access to the demo directory and any copied backup.

## Reproduce the operational checks

```powershell
python scripts/check_demo_recovery.py
python scripts/smoke_connected_journey.py
```

The recovery check uses disposable loopback processes and verifies outage, receipt recovery, restart, reset, backup/restore, ownership, and deletion. The browser smoke also opens the replay with API requests blocked. Set `LOKSETU_BROWSER_CHANNEL=msedge` if using an installed Edge instead of Playwright’s Chromium. [Stage 7 results](../experiments/results/stage7-local-demo-1/report.md)
