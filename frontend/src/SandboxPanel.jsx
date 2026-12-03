import { useLocale } from "./locale.jsx";
import { useEffect, useState } from "react";
import { documentRequest, sandboxRequest } from "./api.js";
import { documentLabels, VaultProof } from "./DocumentsWorkspace.jsx";

const stateLabels = {
  submitted: "Awaiting officer review", correction_requested: "Replace the synthetic income proof",
  approved: "Approved in simulation", rejected: "Rejected in simulation", resubmitted: "Replacement sent for review",
};

const proofLabels = { original_fixture: "Original synthetic income proof", replacement_fixture: "Replacement synthetic income proof" };

export default function SandboxPanel({ active, visible = true }) {
  const { t } = useLocale();
  const [record, setRecord] = useState(null);
  const [certificate, setCertificate] = useState("");
  const [savedCertificate, setSavedCertificate] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const base = `/cases/${active.id}`;

  useEffect(() => {
    if (!visible) return;
    let mounted = true;
    sandboxRequest("/status").then((status) => {
      if (status.services.includes(active.service_id)) return sandboxRequest(base);
      if (mounted) setError("The simulated department is unavailable for this case.");
      return null;
    }).then((result) => {
      if (mounted && result) setRecord(result);
    }).catch((err) => { if (mounted) setError(err.message); });
    return () => { mounted = false; };
  }, [active.service_id, base, visible]);
  const hasRecord = record !== null;
  useEffect(() => {
    if (!visible || !hasRecord || busy) return;
    let mounted = true;
    const timer = window.setInterval(() => {
      sandboxRequest(base).then((result) => {
        if (mounted) setRecord(result);
      }).catch((err) => { if (mounted) setError(err.message); });
    }, 5000);
    return () => { mounted = false; window.clearInterval(timer); };
  }, [base, busy, hasRecord, visible]);

  if (!record) return visible ? <p role={error ? "alert" : "status"}>{error || t("Checking simulated application…")}</p> : null;

  async function perform(action) {
    setBusy(true); setError("");
    try { await action(); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  const latest = record.latest;
  const intent = record.intent;
  const uncertain = ["dispatching", "uncertain"].includes(intent?.state);
  const revenue = record.department === "revenue";
  const proof = latest ? "replacement_fixture" : "original_fixture";
  const canReview = (!latest || latest.status === "correction_requested") && !uncertain;
  const proofKind = latest ? "replacement" : "original";
  const required = revenue ? [proofKind] : ["enrolment", "issued"];
  const chosenGrants = required.map((kind) => record.shared_documents.find((item) => item.kind === kind)?.id);
  const missingIndex = chosenGrants.findIndex((grant) => !grant);
  const reload = async () => setRecord(await sandboxRequest(base));

  return <section id="case-simulation" tabIndex={-1} className="case-card" aria-label="Simulated department application" aria-busy={busy}>
    <h3>Simulated {revenue ? "Revenue" : "Education"} application</h3>
    <p>Fictional rules and synthetic records. Send only the sample data shown here.</p>
    {error && <p role="alert">{error}</p>}
    {latest && <div role="status">
      <p>{stateLabels[latest.status]} · {latest.application_id}</p>
      {latest.status === "rejected" && <p>The fictional review ended without approval.</p>}
      {latest.certificate && <p><strong>Synthetic certificate for sandbox use only</strong> <code>{latest.certificate}</code></p>}
    </div>}
    {latest?.certificate && record.document_vault && <button disabled={busy} onClick={() => perform(async () => {
      await documentRequest(`/issued/${active.id}`, {});
      setSavedCertificate(true);
    })}>Save synthetic certificate to My documents</button>}
    {savedCertificate && <p role="status">Saved to My documents.</p>}
    <button disabled={busy} onClick={() => perform(async () => setRecord(await sandboxRequest(base + "/refresh", {})))}>{t("Refresh simulated status")}</button>
    {canReview && record.document_vault && required.map((kind, index) => {
      const proofCard = <VaultProof caseId={active.id} kind={kind} purpose={revenue ? "income_proof" : index === 0 ? "enrolment" : "revenue_certificate"}
        busy={busy} perform={perform} onShared={reload} />;
      return chosenGrants[index] ? <details className="case-shared-proof" key={kind}>
        <summary>{t("Shared document · {document}", { document: t(documentLabels[kind]) })}</summary>{proofCard}
      </details> : index === missingIndex ? <div key={kind}>{proofCard}</div> : null;
    })}
    {canReview && (!record.document_vault || missingIndex === -1) && <form className="case-form" onSubmit={(event) => {
      event.preventDefault();
      const packet = revenue ? { income_proof: proof } : { certificate: certificate.trim() };
      perform(async () => {
        const preview = await sandboxRequest(base + "/review", {
          expected_revision: active.revision, ...(record.document_vault ? { grants: chosenGrants } : { packet }),
        });
        setRecord({ ...record, intent: preview });
      });
    }}>
      {record.document_vault ? <p>{t("Required synthetic references are shared. Review the packet before sending it.")}</p>
        : revenue ? <p>{proofLabels[proof]}</p> : <label>Synthetic Revenue certificate reference
        <input value={certificate} onChange={(event) => setCertificate(event.target.value)} pattern="SYN-[a-f0-9]{32}" required disabled={busy} />
      </label>}
      <button disabled={busy || (record.document_vault && !chosenGrants.every(Boolean))}>{t("Review fictional packet")}</button>
    </form>}
    {intent && <div className="case-rule">
      <h4>{uncertain ? "Simulated receipt pending" : "Confirm simulated submission"}</h4>
      <p>{intent.purpose} at {intent.destination} ({intent.department}).</p>
      <p className="journey-update">{t("This sends the fictional references below to the simulated department shown here.")}</p>
      <p>{intent.packet.income_proof ? proofLabels[intent.packet.income_proof] : intent.packet.certificate}</p>
      {intent.packet.enrolment && <p>College enrolment fixture included.</p>}
      {intent.application_id && <p>Application {intent.application_id}, revision {intent.application_revision}</p>}
      {uncertain && <p>LokSetu checks for a receipt before repeating the same authorized command.</p>}
      <button disabled={busy} onClick={() => perform(async () => {
        try {
          const action = `/commands/${intent.id}${uncertain ? "/reconcile" : ""}`;
          setRecord(await sandboxRequest(base + action, { expected_revision: active.revision, packet_sha256: intent.packet_sha256, confirmed: true }));
        } catch (err) {
          setRecord(await sandboxRequest(base));
          throw err;
        }
      })}>{uncertain ? "Check receipt and retry if eligible" : t("Authorize and send simulated packet")}</button>
    </div>}
    {(record.events.length > 0 || record.receipts.length > 0) && <details>
      <summary>Simulated receipts and status history</summary>
      <ul>{record.receipts.map((receipt) => <li key={receipt}>Simulated receipt {receipt}</li>)}</ul>
      <ol>{record.events.map((event) => <li key={event.seq}>{stateLabels[event.kind]} · {new Date(event.observed_at).toLocaleString()}</li>)}</ol>
    </details>}
  </section>;
}
