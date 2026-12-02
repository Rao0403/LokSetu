import { useLocale } from "./locale.jsx";
import { useState } from "react";
import { caseRequest, downloadJson } from "./api.js";

export default function CasePrivacyPanel({ active, access, busy, perform, onDeleted }) {
  const { t } = useLocale();
  const [confirmedRevision, setConfirmedRevision] = useState(null);
  const confirmed = confirmedRevision === active.revision;

  return <details className="case-card">
    <summary>{t("Export or delete this case")}</summary>
    <p>Download the case facts, drafts, messages and activity as JSON. Keep exported files private.</p>
    <button disabled={busy} onClick={() => perform(async () => {
      const data = await caseRequest(access, "/export");
      downloadJson(data, `LokSetu-${active.id.slice(-6)}-case.json`);
    })}>{t("Export case data")}</button>
    <h4>Delete this case</h4>
    <p>This permanently removes this case and its saved conversation and activity. Separately saved linked cases can be deleted individually.</p>
    <label className="case-document"><input type="checkbox" checked={confirmed} disabled={busy}
      onChange={(event) => setConfirmedRevision(event.target.checked ? active.revision : null)} />{t("I confirm permanent deletion of this case.")}</label>
    <button disabled={busy || !confirmed} onClick={() => perform(async () => {
      await caseRequest(access, "", { expected_revision: active.revision, confirmed: true }, "DELETE");
      await onDeleted();
    })}>{t("Delete case")}</button>
  </details>;
}
