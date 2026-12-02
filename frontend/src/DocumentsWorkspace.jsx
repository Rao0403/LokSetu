import { useLocale } from "./locale.jsx";
import { useEffect, useState } from "react";
import { digilockerRequest, documentDownloadUrl, documentRequest, listCases } from "./api.js";

export const documentLabels = {
  enrolment: "Synthetic college enrolment letter", original: "Original synthetic income proof",
  replacement: "Replacement synthetic income proof", issued: "Synthetic Revenue certificate",
};

const documentTypes = [
  ["", "Select type (optional)"],
  ["income_certificate", "Income certificate"],
  ["caste_certificate", "Caste certificate"],
  ["domicile_certificate", "Domicile certificate"],
  ["enrolment_letter", "College enrolment / bonafide"],
  ["ration_card", "Ration card"],
  ["identity_proof", "Identity proof"],
  ["other", "Other document"],
];

function DocumentPreview({ document }) {
  const src = documentDownloadUrl(document.id, true);
  if (document.media === "application/pdf") {
    return <div className="vault-preview"><iframe title={document.confirmed?.title || document.suggested?.title || "PDF preview"} src={src} /></div>;
  }
  return <div className="vault-preview"><img src={src} alt={document.confirmed?.title || document.suggested?.title || "Document preview"} /></div>;
}

function ConfirmFields({ document, disabled, onConfirm }) {
  const { t } = useLocale();
  const fields = document.confirmed || document.suggested;
  const attrs = fields.attributes || {};
  return <form className="case-form" onSubmit={(event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const rawIncome = String(form.get("annual_income_inr") || "").trim();
    const parsedAttrs = {};
    for (const key of ["document_type", "holder_name", "state", "district", "category", "academic_year", "issue_date", "issuing_authority"]) {
      const value = String(form.get(key) || "").trim();
      if (value) parsedAttrs[key] = value;
    }
    if (rawIncome !== "") parsedAttrs.annual_income_inr = Number(rawIncome);
    const payload = { expected_revision: document.revision, confirmed: true, title: form.get("title"), reference: form.get("reference") };
    if (Object.keys(parsedAttrs).length > 0) payload.attributes = parsedAttrs;
    onConfirm(payload);
  }}>
    <label>{t("Document title")}<input name="title" defaultValue={fields.title || ""} maxLength={100} required disabled={disabled} /></label>
    <label>{t("Document reference")}<input name="reference" defaultValue={fields.reference || ""} maxLength={80} required disabled={disabled} /></label>
    <details><summary>Structured fields for cross-case auto-fill</summary>
      <div className="vault-attr-grid">
        <label>Document type<select name="document_type" defaultValue={attrs.document_type || ""} disabled={disabled}>
          {documentTypes.map(([val, label]) => <option key={val} value={val}>{label}</option>)}
        </select></label>
        <label>Holder name<input name="holder_name" defaultValue={attrs.holder_name || ""} maxLength={120} disabled={disabled} /></label>
        <label>State<input name="state" defaultValue={attrs.state || ""} maxLength={80} disabled={disabled} /></label>
        <label>District<input name="district" defaultValue={attrs.district || ""} maxLength={80} disabled={disabled} /></label>
        <label>Annual income (INR)<input name="annual_income_inr" type="number" min="0" defaultValue={attrs.annual_income_inr ?? ""} disabled={disabled} /></label>
        <label>Category<input name="category" defaultValue={attrs.category || ""} maxLength={40} disabled={disabled} /></label>
        <label>Academic year<input name="academic_year" placeholder="2026-27" defaultValue={attrs.academic_year || ""} maxLength={7} disabled={disabled} /></label>
        <label>Issue date<input name="issue_date" placeholder="YYYY-MM-DD" defaultValue={attrs.issue_date || ""} maxLength={10} disabled={disabled} /></label>
        <label>Issuing authority<input name="issuing_authority" defaultValue={attrs.issuing_authority || ""} maxLength={160} disabled={disabled} /></label>
      </div>
    </details>
    <button disabled={disabled}>{t("Confirm document fields")}</button>
  </form>;
}

export function VaultProof({ caseId, kind, purpose, busy, perform, onShared }) {
  const [documents, setDocuments] = useState([]);
  const [selected, setSelected] = useState(null);
  useEffect(() => {
    let current = true;
    documentRequest("").then((result) => { if (current) setDocuments(result.documents.filter((item) => item.kind === kind)); }).catch(() => {});
    return () => { current = false; };
  }, [kind]);
  const document = documents.find((item) => item.id === selected);
  return <div className="case-rule">
    <h4>{documentLabels[kind]}</h4>
    {documents.length > 0 && <label>Saved proof<select value={selected || ""} onChange={(event) => setSelected(event.target.value)} disabled={busy}>
      <option value="">Select a document</option>
      {documents.map((item, index) => <option key={item.id} value={item.id}>{item.suggested.reference || item.id} ({index + 1})</option>)}
    </select></label>}
    {kind !== "issued" && <button disabled={busy} onClick={() => perform(async () => {
      const sample = await documentRequest(`/samples/${kind}`, {});
      setDocuments([...documents, sample]); setSelected(sample.id);
    })}>Add {documentLabels[kind].toLowerCase()}</button>}
    {kind === "issued" && !documents.length && <p>Save the issued synthetic certificate from the Revenue case first.</p>}
    {document && !document.confirmed && <ConfirmFields key={document.id} document={document} disabled={busy} onConfirm={(payload) => perform(async () => {
      const confirmed = await documentRequest(`/${document.id}/confirm`, payload);
      setDocuments(documents.map((item) => item.id === confirmed.id ? confirmed : item));
    })} />}
    {document?.confirmed && <button disabled={busy} onClick={() => perform(async () => {
      await documentRequest(`/${document.id}/consents`, { case_id: caseId, purpose, expected_revision: document.revision, confirmed: true });
      await onShared();
    })}>Share {documentLabels[kind].toLowerCase()} with this case</button>}
  </div>;
}

export default function DocumentsWorkspace({ onBusy }) {
  const { t } = useLocale();
  const [documents, setDocuments] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [remove, setRemove] = useState(null);
  const [previewId, setPreviewId] = useState(null);
  const [dlStatus, setDlStatus] = useState(null);
  const [dlSelected, setDlSelected] = useState([]);
  const [dlConsent, setDlConsent] = useState(null);
  const [cases, setCases] = useState([]);
  const [shareTarget, setShareTarget] = useState({});
  const load = () => documentRequest("").then((result) => setDocuments(result.documents));
  useEffect(() => {
    load().catch((err) => setError(err.message));
    digilockerRequest("/status").then(setDlStatus).catch(() => setDlStatus(null));
    listCases().then((result) => setCases(result.cases || [])).catch(() => setCases([]));
  }, []);
  async function perform(action) {
    setBusy(true); onBusy(true); setError("");
    try { await action(); await load(); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); onBusy(false); }
  }

  return <div className="case-workspace" aria-busy={busy}>
    <header><h2>{t("My documents")}</h2><p>Store only fictional demo documents. You can review each reference and choose when a case can use it.</p></header>
    {error && <p role="alert">{error}</p>}
    {dlStatus && <section className="case-card">
      <h3>Fetch from DigiLocker ({dlStatus.mode === "demo_sandbox" ? "Demo Sandbox" : dlStatus.provider_name})</h3>
      {!dlStatus.available ? <p>{dlStatus.provider_name}. Manual upload remains available below.</p> : <>
        <p>Select verified sandbox certificates to import once into your vault with explicit consent, then reuse across cases.</p>
        {dlStatus.catalog.map((item) => <label className="case-document" key={item.uri}>
          <input type="checkbox" disabled={busy} checked={dlSelected.includes(item.uri)} onChange={(event) => {
            const next = event.target.checked ? [...dlSelected, item.uri] : dlSelected.filter((u) => u !== item.uri);
            setDlSelected(next);
            setDlConsent(null);
          }} />
          <span><strong>{item.title}</strong> · {item.issuer} ({item.reference})</span>
        </label>)}
        {!dlConsent && <div className="case-actions">
          <button type="button" disabled={busy || !dlSelected.length} onClick={() => perform(async () => {
            const doctypes = [...new Set(dlStatus.catalog.filter((i) => dlSelected.includes(i.uri)).map((i) => i.doctype))];
            setDlConsent(await digilockerRequest("/consents", { doctypes, confirmed: true }));
          })}>Review DigiLocker consent</button>
        </div>}
        {dlConsent && <div className="case-rule">
          <p><strong>Consent scope:</strong> {dlConsent.destination} · {dlConsent.purpose} · Types: {dlConsent.scope.join(", ")}</p>
          <div className="case-actions">
            <button type="button" disabled={busy} onClick={() => perform(async () => {
              await digilockerRequest("/pull", { consent_id: dlConsent.consent_id, uris: dlSelected, confirmed: true });
              setDlConsent(null);
              setDlSelected([]);
            })}>Approve consent &amp; import to vault</button>
            <button type="button" disabled={busy} onClick={() => setDlConsent(null)}>Cancel</button>
          </div>
        </div>}
      </>}
    </section>}
    <section className="case-card">
      <h3>Add synthetic documents</h3>
      <div className="case-actions">{Object.entries(documentLabels).filter(([kind]) => kind !== "issued").map(([kind, label]) =>
        <button key={kind} disabled={busy} onClick={() => perform(() => documentRequest(`/samples/${kind}`, {}))}>Add {label.toLowerCase()}</button>)}</div>
      <form className="case-form" onSubmit={(event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const file = new FormData(form).get("file");
        if (!file?.size || file.size > 2_000_000) { setError("Choose a fictional file up to 2 MB."); return; }
        perform(async () => {
          const reader = new FileReader();
          const content = await new Promise((resolve, reject) => {
            reader.onload = () => resolve(reader.result.split(",", 2)[1]);
            reader.onerror = () => reject(new Error("The file could not be read."));
            reader.readAsDataURL(file);
          });
          await documentRequest("", { media: file.type, content });
          form.reset();
        });
      }}><label>{t("Upload a fictional PDF or image")}<input name="file" type="file" required accept="application/pdf,image/png,image/jpeg" disabled={busy} /></label>
        <button disabled={busy}>{t("Store document")}</button></form>
    </section>
    {documents.map((item) => <section className="case-card" key={item.id}>
      <h3>{item.confirmed?.title || item.suggested.title || "Uploaded demo file"}</h3>
      <p>{item.provenance === "simulated_provider" ? "Issued by simulated Revenue" : item.provenance === "digilocker_sandbox_verified" ? "Imported via DigiLocker Demo Sandbox (Synthetic)" : item.provenance === "synthetic_template" ? "Extracted from a synthetic template" : "Uploaded file · manual review required"}</p>
      {item.confirmed && <p>Citizen-confirmed reference {item.confirmed.reference}</p>}
      {item.confirmed && cases.length > 0 && <div className="case-actions">
        <select aria-label="Target case for auto-fill" disabled={busy} value={shareTarget[item.id] || ""} onChange={(event) => setShareTarget({ ...shareTarget, [item.id]: event.target.value })}>
          <option value="">Share &amp; auto-fill a saved case...</option>
          {cases.map((c) => <option key={c.id} value={c.id}>{c.title} ({c.id.slice(-6)})</option>)}
        </select>
        <button type="button" disabled={busy || !shareTarget[item.id]} onClick={() => perform(() => documentRequest(`/${item.id}/consents`, {
          case_id: shareTarget[item.id], purpose: "case_autofill", expected_revision: item.revision, confirmed: true,
        }))}>Share &amp; auto-fill case</button>
      </div>}
      <div className="vault-split">
        {previewId === item.id ? <DocumentPreview document={item} /> : <div className="case-actions">
          <button type="button" disabled={busy} onClick={() => setPreviewId(item.id)}>Preview side-by-side</button>
        </div>}
        <ConfirmFields key={`${item.id}-${item.revision}`} document={item} disabled={busy} onConfirm={(payload) => perform(() => documentRequest(`/${item.id}/confirm`, payload))} />
      </div>
      {item.consents.filter((grant) => !grant.revoked && grant.revision === item.revision).map((grant) =>
        <p key={grant.id}>{grant.purpose.replaceAll("_", " ")} shared with case {grant.case_id.slice(-8)}{" "}
          <button disabled={busy} onClick={() => perform(() => documentRequest(`/${item.id}/consents/${grant.id}`, undefined, "DELETE"))}>{t("Revoke sharing")}</button></p>)}
      <div className="case-actions">
        <a href={documentDownloadUrl(item.id)}>{t("Download")}</a>
        <button disabled={busy} onClick={() => {
          if (remove === item.id) perform(() => documentRequest(`/${item.id}`, undefined, "DELETE"));
          else setRemove(item.id);
        }}>{remove === item.id ? "Confirm document deletion" : t("Delete document")}</button>
      </div>
    </section>)}
  </div>;
}
