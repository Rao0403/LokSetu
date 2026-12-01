import { useState } from "react";
import { caseRequest } from "./api.js";

const statuses = ["submitted", "under_review", "correction_required", "approved", "rejected", "delivered", "unknown"];
const names = { user_reported: "Status reported by you", simulated: "Local simulation · not a government result", approved_api: "Approved provider observations" };

export default function TrackingPanel({ active, access, busy, perform, onUpdate }) {
  const [reference, setReference] = useState("");
  const [status, setStatus] = useState("under_review");
  const [note, setNote] = useState("");
  const [observed, setObserved] = useState("");
  const [simulationConsent, setSimulationConsent] = useState(false);
  const [providerConsent, setProviderConsent] = useState(false);
  const tracking = active.tracking_view;

  return <section className="case-card" id="case-tracking" tabIndex={-1}><h3>Application status and corrections</h3><p>{tracking.scope}</p><p>{tracking.provider}.</p>
    <form className="case-form" onSubmit={(event) => { event.preventDefault(); perform(async () => {
      onUpdate(await caseRequest(access, "/tracking/report", { expected_revision: active.revision, reference, status, note, observed_at: new Date(observed).toISOString() }));
      setNote("");
    }); }}>
      <h4>Record a status you saw on an official portal or receipt</h4>
      <label>Application reference<input required maxLength={100} value={reference} onChange={(event) => setReference(event.target.value)} placeholder="Application reference, not an identity number or password" /></label>
      <label>Status<select aria-label="Status" value={status} onChange={(event) => setStatus(event.target.value)}>{statuses.map((item) => <option key={item} value={item}>{item.replaceAll("_", " ")}</option>)}</select></label>
      <label>When did you observe this?<input required type="datetime-local" value={observed} onChange={(event) => setObserved(event.target.value)} /></label>
      <label>Correction request or note<textarea value={note} maxLength={600} onChange={(event) => setNote(event.target.value)} placeholder="Describe the notice without passwords or identity numbers" /></label>
      <button disabled={busy}>Save as my reported status</button>
    </form>
    {tracking.approved_api_available && <><label className="case-document"><input type="checkbox" checked={providerConsent} onChange={(event) => setProviderConsent(event.target.checked)} />Allow this read-only provider request using the application reference</label><button disabled={busy || !providerConsent || !reference.trim()} onClick={() => perform(async () => onUpdate(await caseRequest(access, "/tracking/refresh", { expected_revision: active.revision, mode: "approved_api", reference, confirmed: true })))}>Fetch approved provider status</button></>}
    <details><summary>Try the local tracking simulation</summary><p>This creates no government application. Advance the scenario manually to see review, correction and delivery states.</p><label className="case-document"><input type="checkbox" checked={simulationConsent} onChange={(event) => setSimulationConsent(event.target.checked)} />I understand these are simulated results</label>
      <button disabled={busy || !simulationConsent || (!tracking.lanes.simulated.latest && !active.preparation.review_valid) || tracking.lanes.simulated.latest?.status === "delivered"} onClick={() => perform(async () => onUpdate(await caseRequest(access, "/tracking/refresh", { expected_revision: active.revision, mode: "simulated", confirmed: true })))}>{tracking.lanes.simulated.latest ? "Advance simulation" : "Start simulation after reviewing preparation"}</button>
    </details>
    {Object.entries(tracking.lanes).map(([origin, lane]) => lane.latest && <div className="case-rule" key={origin}><h4>{names[origin]}</h4><strong>{lane.latest.status.replaceAll("_", " ")}</strong><p>Reference: {lane.latest.reference} · Observed {new Date(lane.latest.observed_at).toLocaleString()}</p><p>{lane.latest.note}</p><details><summary>Observation history ({lane.observations.length})</summary><ol>{lane.observations.map((item) => <li key={item.id}>{item.status.replaceAll("_", " ")} · {new Date(item.observed_at).toLocaleString()}<p>{item.note}</p></li>)}</ol></details></div>)}
  </section>;
}
