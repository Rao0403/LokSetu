import { useLocale } from "./locale.jsx";
import { useState } from "react";
import { caseRequest } from "./api.js";

const statuses = ["submitted", "under_review", "correction_required", "approved", "rejected", "delivered", "unknown"];
const names = { user_reported: "Status reported by you", simulated: "Local simulation · not a government result", approved_api: "Approved provider observations" };

export default function TrackingPanel({ active, access, busy, perform, onUpdate }) {
  const { t } = useLocale();
  const [reference, setReference] = useState("");
  const [status, setStatus] = useState("under_review");
  const [note, setNote] = useState("");
  const [observed, setObserved] = useState("");
  const [simulationConsent, setSimulationConsent] = useState(false);
  const tracking = active.tracking_view;

  return <section className="case-card" id="case-tracking" tabIndex={-1}><h3>{t("Application status and corrections")}</h3><p>{tracking.scope}</p><p>{tracking.provider}.</p>
    <form className="case-form" onSubmit={(event) => { event.preventDefault(); perform(async () => {
      onUpdate(await caseRequest(access, "/tracking/report", { expected_revision: active.revision, reference, status, note, observed_at: new Date(observed).toISOString() }));
      setNote("");
    }); }}>
      <h4>Record a status you saw on an official portal or receipt</h4>
      <label>{t("Application reference")}<input required maxLength={100} value={reference} onChange={(event) => setReference(event.target.value)} placeholder="Application reference, not an identity number or password" /></label>
      <label>{t("Status")}<select aria-label={t("Status")} value={status} onChange={(event) => setStatus(event.target.value)}>{statuses.map((item) => <option key={item} value={item}>{item.replaceAll("_", " ")}</option>)}</select></label>
      <label>{t("When did you observe this?")}<input required type="datetime-local" value={observed} onChange={(event) => setObserved(event.target.value)} /></label>
      <label>{t("Correction request or note")}<textarea value={note} maxLength={600} onChange={(event) => setNote(event.target.value)} placeholder="Describe the notice without passwords or identity numbers" /></label>
      <button disabled={busy}>{t("Save as my reported status")}</button>
    </form>
    {tracking.approved_api_available && <TrackingAccess key={reference} active={active} access={access} reference={reference.trim()}
      destination={tracking.approved_request} busy={busy} perform={perform} onUpdate={onUpdate} />}
    {tracking.data_access?.length > 0 && <details><summary>Tracking consent history</summary>
      {tracking.data_access.map((consent) => <p key={consent.id}>
        {consent.provider} · {consent.revoked_at ? "Revoked" : consent.expires_at * 1000 <= Date.now() ? "Expired" : "Active"} · {new Date(consent.created_at * 1000).toLocaleString()}
        {!consent.revoked_at && consent.expires_at * 1000 > Date.now() && <button disabled={busy} onClick={() => perform(async () =>
          onUpdate(await caseRequest(access, `/tracking/consents/${consent.id}`, {}, "DELETE")))}>Revoke consent</button>}
      </p>)}
    </details>}
    <details><summary>Try the local tracking simulation</summary><p>This creates no government application. Advance the scenario manually to see review, correction and delivery states.</p><label className="case-document"><input type="checkbox" checked={simulationConsent} onChange={(event) => setSimulationConsent(event.target.checked)} />I understand these are simulated results</label>
      <button disabled={busy || !simulationConsent || (!tracking.lanes.simulated.latest && !active.preparation.review_valid) || tracking.lanes.simulated.latest?.status === "delivered"} onClick={() => perform(async () => onUpdate(await caseRequest(access, "/tracking/refresh", { expected_revision: active.revision, mode: "simulated", confirmed: true })))}>{tracking.lanes.simulated.latest ? "Advance simulation" : "Start simulation after reviewing preparation"}</button>
    </details>
    {Object.entries(tracking.lanes).map(([origin, lane]) => lane.latest && <div className="case-rule" key={origin}><h4>{names[origin]}</h4><strong>{lane.latest.status.replaceAll("_", " ")}</strong><p>Reference: {lane.latest.reference} · Observed {new Date(lane.latest.observed_at).toLocaleString()}</p><p>{lane.latest.note}</p><details><summary>Observation history ({lane.observations.length})</summary><ol>{lane.observations.map((item) => <li key={item.id}>{item.status.replaceAll("_", " ")} · {new Date(item.observed_at).toLocaleString()}<p>{item.note}</p></li>)}</ol></details></div>)}
  </section>;
}

function TrackingAccess({ active, access, reference, destination, busy, perform, onUpdate }) {
  const { t } = useLocale();
  const [consentReviewed, setConsentReviewed] = useState(false);
  const [consent, setConsent] = useState(null);
  const [authorizedRevision, setAuthorizedRevision] = useState(null);
  const granted = consent && active.tracking_view.data_access?.some((item) => item.id === consent.id && !item.revoked_at)
    && consent.expires_at * 1000 > Date.now();

  const payload = { expected_revision: active.revision, reference, confirmed: true };
  return <section className="case-rule">
    <h4>Check with the approved provider</h4>
    <dl className="case-facts">
      <div><dt>Destination</dt><dd>{destination.destination}</dd></div>
      <div><dt>{t("Purpose")}</dt><dd>{destination.purpose}</dd></div>
      <div><dt>Scope</dt><dd>Read application status</dd></div>
      <div><dt>Data shared</dt><dd>{active.service_title} · {reference || "Enter the application reference above"}</dd></div>
    </dl>
    {granted ? <>
      <p>Consent expires at {new Date(consent.expires_at * 1000).toLocaleTimeString()}.</p>
      <label className="case-document"><input type="checkbox" checked={authorizedRevision === active.revision} disabled={busy}
        onChange={(event) => setAuthorizedRevision(event.target.checked ? active.revision : null)} />Authorize one status check with the details shown above.</label>
      <button disabled={busy || authorizedRevision !== active.revision} onClick={() => perform(async () => {
        setAuthorizedRevision(null);
        const authorization = await caseRequest(access, "/tracking/authorizations", { ...payload, consent_id: consent.id });
        onUpdate(await caseRequest(access, "/tracking/refresh", { ...payload, mode: "approved_api", authorization_id: authorization.id }));
      })}>Fetch approved provider status</button>
    </> : <>
      <label className="case-document"><input type="checkbox" checked={consentReviewed} disabled={busy || !reference}
        onChange={(event) => setConsentReviewed(event.target.checked)} />Allow the displayed data to be used for status checks for 30 minutes.</label>
      <button disabled={busy || !reference || !consentReviewed} onClick={() => perform(async () => {
        const result = await caseRequest(access, "/tracking/consents", payload);
        setConsent(result.consent); setConsentReviewed(false); setAuthorizedRevision(null);
        onUpdate(result.case);
      })}>Grant tracking consent</button>
    </>}
  </section>;
}
