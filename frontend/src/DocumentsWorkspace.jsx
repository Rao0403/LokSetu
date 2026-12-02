import { useLocale } from "./locale.jsx";
import { useEffect, useState } from "react";
import { documentDownloadUrl, documentRequest, listCases } from "./api.js";

export const documentLabels = {
  enrolment: "Synthetic college enrolment letter", original: "Original synthetic income proof",
  replacement: "Replacement synthetic income proof", issued: "Synthetic Revenue certificate",
};

const documentFields = {
  unknown: [], income: ["name", "income_amount", "applicable_period", "document_date", "issuing_authority", "jurisdiction"],
  enrolment: ["name", "institution", "course", "academic_year"],
  certificate: ["document_date", "issuing_authority", "jurisdiction"],
};

export function ConfirmFields({ document, disabled, onConfirm }) {
  const { t } = useLocale();
  const fields = document.confirmed || document.suggested;
  const extracted = document.analysis?.fields || {};
  const structured = document.confirmed_fields || {};
  const [type, setType] = useState(structured.document_type || document.analysis?.type || "unknown");
  const keys = [...new Set([...documentFields[type], ...Object.keys(extracted), ...Object.keys(structured), ...(document.analysis?.missing || []),
    ...(document.analysis?.ambiguous || []), ...(document.analysis?.unreadable || [])])].filter((key) => !["reference", "document_type"].includes(key));
  return <form className="case-form" onSubmit={(event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    onConfirm({ expected_revision: document.revision, confirmed: true, title: form.get("title"), reference: form.get("reference"),
      ...(document.kind ? {} : { document_type: type }),
      fields: Object.fromEntries(keys.map((key) => [key, form.get(key)])) });
  }}>
    <label>{t("Document title")}<input name="title" defaultValue={fields.title || ""} maxLength={100} required disabled={disabled} /></label>
    {!document.kind && <label>Document type<select value={type} onChange={(event) => setType(event.target.value)} disabled={disabled}>
      <option value="unknown">Other or unknown</option><option value="enrolment">College enrolment letter</option>
      <option value="income">Income proof</option><option value="certificate">Issued certificate</option>
    </select></label>}
    <label>{t("Document reference")}<input name="reference" defaultValue={fields.reference || ""} maxLength={80} required={Boolean(document.kind)} disabled={disabled} /></label>
    {keys.map((key) => <label key={key}>{key.replaceAll("_", " ")}
      <input name={key} defaultValue={structured[key] ?? extracted[key]?.value ?? ""} maxLength={150} disabled={disabled} />
      {extracted[key] && <small>{extracted[key].method === "ocr" ? "Image OCR" : "PDF text"} · page {extracted[key].page} · {extracted[key].original}</small>}
    </label>)}
    <button disabled={disabled}>{t("Confirm document fields")}</button>
  </form>;
}

export function DocumentUpload({ busy, perform, onUploaded }) {
  const { t } = useLocale();
  const [uploading, setUploading] = useState(false);
  return <form className="case-form" onSubmit={(event) => {
    event.preventDefault();
    if (uploading) return;
    const form = event.currentTarget;
    const file = new FormData(form).get("file");
    setUploading(true);
    Promise.resolve(perform(async () => {
      if (!file?.size || file.size > 2_000_000) throw new Error(t("Choose a fictional file up to 2 MB."));
      const content = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result.split(",", 2)[1]);
        reader.onerror = () => reject(new Error(t("The file could not be read.")));
        reader.readAsDataURL(file);
      });
      const document = await documentRequest("", { media: file.type, content });
      form.reset();
      onUploaded?.(document);
    })).finally(() => setUploading(false));
  }}>
    <label>{t("Upload a fictional PDF or image")}<input name="file" type="file" required accept="application/pdf,image/png,image/jpeg" disabled={busy || uploading} /></label>
    <button disabled={busy || uploading}>{t("Store document")}</button>
    {uploading && <p role="status">{t("Reading the document. Scans can take a few seconds.")}</p>}
  </form>;
}

function CaseDocumentReview({ document, cases, busy, perform }) {
  const [caseId, setCaseId] = useState("");
  const [review, setReview] = useState(null);
  const [fields, setFields] = useState([]);
  const [saved, setSaved] = useState(false);
  if (!cases.length) return null;
  return <details className="case-rule">
    <summary>Compare this document with a case</summary>
    <label>Case<select value={caseId} onChange={(event) => {
      setCaseId(event.target.value); setReview(null); setFields([]); setSaved(false);
    }}><option value="">Select a case</option>{cases.map((item) =>
      <option key={item.id} value={item.id}>{item.title} · {item.id.slice(-6)}</option>)}</select></label>
    <button type="button" disabled={busy || !caseId} onClick={() => perform(async () => {
      setReview(await documentRequest(`/${document.id}/case-review/${caseId}`));
    })}>Check applicability and conflicts</button>
    {review?.conflicts.map((item) => <p key={item.field} role="alert">{item.field.replaceAll("_", " ")}: document {item.document_value},
      case {item.case_value ?? "not recorded"}. {item.reason}</p>)}
    {review?.purposes.length === 0 && <p>LokSetu has no matching case use for this document type.</p>}
    {review?.purposes.length > 0 && <p>Potential use: {review.purposes[0].replace("case_", "").replaceAll("_", " ")}. Check the official checklist for acceptance.</p>}
    {review?.purposes.length > 0 && Object.entries(review.confirmed).map(([key, value]) =>
      <label className="case-check" key={key}><input type="checkbox" checked={fields.includes(key)}
        disabled={busy || review.conflicts.some((item) => item.field === key)}
        onChange={(event) => setFields(event.target.checked ? [...fields, key] : fields.filter((field) => field !== key))} />
        Share {key.replaceAll("_", " ")}: {value}
      </label>)}
    {review?.purposes.length > 0 && <button type="button" disabled={busy || !fields.length} onClick={() => perform(async () => {
      await documentRequest(`/${document.id}/consents`, { case_id: caseId, purpose: review.purposes[0], fields,
        confirmed: true, expected_revision: document.revision });
      setSaved(true);
    })}>Approve sharing selected fields</button>}
    {saved && <p role="status">Selected fields shared with this case.</p>}
  </details>;
}

export function VaultProof({ caseId, kind, purpose, busy, perform, onShared }) {
  const [documents, setDocuments] = useState([]);
  const [cases, setCases] = useState([]);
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
  const load = () => documentRequest("").then((result) => setDocuments(result.documents));
  useEffect(() => { Promise.all([load(), listCases().then((result) => setCases(result.cases))]).catch((err) => setError(err.message)); }, []);
  async function perform(action) {
    setBusy(true); onBusy(true); setError("");
    try { await action(); await load(); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); onBusy(false); }
  }

  return <div className="case-workspace" aria-busy={busy}>
    <header><h2>{t("My documents")}</h2><p>Store only fictional demo documents. You can review each reference and choose when a case can use it.</p></header>
    {error && <p role="alert">{error}</p>}
    <section className="case-card">
      <h3>Add synthetic documents</h3>
      <div className="case-actions">{Object.entries(documentLabels).filter(([kind]) => kind !== "issued").map(([kind, label]) =>
        <button key={kind} disabled={busy} onClick={() => perform(() => documentRequest(`/samples/${kind}`, {}))}>Add {label.toLowerCase()}</button>)}</div>
      <DocumentUpload busy={busy} perform={perform} />
    </section>
    {documents.map((item) => <section className="case-card" key={item.id}>
      <h3>{item.confirmed?.title || item.suggested.title || "Uploaded demo file"}</h3>
      <p>{item.provenance === "simulated_provider" ? "Issued by simulated Revenue" : item.provenance === "synthetic_template" ? "Fictional sample" : "Uploaded document · official verification required"}</p>
      {item.analysis?.status === "unreadable" && <p>LokSetu could not read fields reliably. Use a clearer file or enter the values manually.</p>}
      {["missing", "ambiguous", "unreadable"].map((key) => item.analysis?.[key]?.length > 0 &&
        <p key={key}>{key}: {item.analysis[key].map((field) => field.replaceAll("_", " ")).join(", ")}</p>)}
      {item.confirmed && <p>Citizen-confirmed reference {item.confirmed.reference}</p>}
      <ConfirmFields key={item.revision} document={item} disabled={busy} onConfirm={(payload) => perform(() => documentRequest(`/${item.id}/confirm`, payload))} />
      <CaseDocumentReview key={`review-${item.revision}`} document={item} cases={cases} busy={busy} perform={perform} />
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
