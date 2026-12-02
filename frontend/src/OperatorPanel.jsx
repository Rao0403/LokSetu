import { useEffect, useState } from "react";
import { caseMeta, operatorRequest } from "./api.js";

export default function OperatorPanel({ onBusy }) {
  const [cases, setCases] = useState([]);
  const [active, setActive] = useState(null);
  const [meta, setMeta] = useState(null);
  const [code, setCode] = useState("");
  const [serviceId, setServiceId] = useState("mh-income-certificate");
  const [goal, setGoal] = useState("");
  const [citizenLabel, setCitizenLabel] = useState("");
  const [claimCode, setClaimCode] = useState("");
  const [draftFields, setDraftFields] = useState({});
  const [factField, setFactField] = useState("district");
  const [factValue, setFactValue] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const loadCases = () => operatorRequest("/cases").then((res) => setCases(res.cases || []));

  useEffect(() => {
    caseMeta().then(setMeta).catch(() => {});
    loadCases().catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    if (active?.preparation?.values) setDraftFields(active.preparation.values);
  }, [active?.id, active?.draft?.version]);

  async function run(action) {
    setBusy(true); onBusy?.(true); setError("");
    try { await action(); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); onBusy?.(false); }
  }

  return <>
    <section className="case-card">
      <h3>CSC / Seva Kendra Assisted-Operator Desk</h3>
      <p>Assist walk-in citizens or redeem a time-bound citizen assistance code. Every change is labeled as operator-assisted; citizens review and submit their own applications.</p>
      {error && <p role="alert">{error}</p>}
      <form className="case-form" onSubmit={(event) => {
        event.preventDefault();
        run(async () => {
          const result = await operatorRequest("/delegations/redeem", { code });
          setActive(result.case);
          setCode("");
          await loadCases();
        });
      }}>
        <label>Redeem citizen assistance code<input value={code} onChange={(e) => setCode(e.target.value)} placeholder="CSC-XXXX-XXXX" required disabled={busy} /></label>
        <button disabled={busy}>Open consented citizen case</button>
      </form>
      <details><summary>Start a walk-in assisted case</summary>
        <form className="case-form" onSubmit={(event) => {
          event.preventDefault();
          run(async () => {
            const result = await operatorRequest("/cases", { service_id: serviceId, goal, citizen_label: citizenLabel || "Walk-in citizen" });
            setActive(result.case);
            setClaimCode(result.claim_code);
            setGoal("");
            setCitizenLabel("");
            await loadCases();
          });
        }}>
          <label>Service<select value={serviceId} onChange={(e) => setServiceId(e.target.value)} disabled={busy}>
            {meta?.services?.map((s) => <option key={s.id} value={s.id}>{s.title}</option>)}
          </select></label>
          <label>Citizen reference label (no ID numbers)<input value={citizenLabel} onChange={(e) => setCitizenLabel(e.target.value)} maxLength={120} disabled={busy} /></label>
          <label>Goal description<input value={goal} onChange={(e) => setGoal(e.target.value)} required maxLength={400} disabled={busy} /></label>
          <button disabled={busy}>Create walk-in case &amp; claim code</button>
        </form>
      </details>
      {claimCode && <p role="status"><strong>Citizen claim code:</strong> <code>{claimCode}</code> — share this code with the citizen so they can claim ownership on their account.</p>}
      {cases.length > 0 && <div className="case-actions">
        {cases.map((item) => <button key={item.case_id} type="button" disabled={busy} onClick={() => run(async () => setActive(await operatorRequest(`/cases/${item.case_id}`)))}>
          {item.service_title} ({item.case_id.slice(-6)}){item.walk_in_label ? ` · ${item.walk_in_label}` : ""}
        </button>)}
      </div>}
    </section>
    {active && <section className="case-card">
      <div className="case-heading"><h3>Assisted Case · {active.service_title}</h3><span>Revision {active.revision}</span></div>
      <p>{active.goal}</p>
      <form className="case-form" onSubmit={(event) => {
        event.preventDefault();
        const type = meta?.fact_fields?.[factField]?.type || "text";
        const parsed = factValue === "" ? null : type === "boolean" ? factValue === "true" : type === "number" ? Number(factValue) : factValue;
        run(async () => setActive(await operatorRequest(`/cases/${active.id}/facts`, { expected_revision: active.revision, field: factField, value: parsed, confirmed: true }, "PUT")));
      }}>
        <h4>Record assisted case fact</h4>
        <label>Fact<select value={factField} onChange={(e) => { setFactField(e.target.value); setFactValue(""); }}>
          {meta?.fact_fields && Object.entries(meta.fact_fields).map(([k, spec]) => <option key={k} value={k}>{spec.label}</option>)}
        </select></label>
        <label>Value<input value={factValue} onChange={(e) => setFactValue(e.target.value)} placeholder="Enter value" /></label>
        <button disabled={busy}>Save assisted fact</button>
      </form>
      <form className="case-form" onSubmit={(event) => {
        event.preventDefault();
        run(async () => setActive(await operatorRequest(`/cases/${active.id}/draft`, { expected_revision: active.revision, fields: draftFields }, "PUT")));
      }}>
        <h4>Prepare draft fields</h4>
        {active.preparation.fields.map((spec) => <label key={spec.id}>{spec.label}
          {spec.options ? <select value={draftFields[spec.id] || ""} onChange={(e) => setDraftFields({ ...draftFields, [spec.id]: e.target.value })}>
            <option value="">Choose a step</option>
            {spec.options.map((opt) => <option key={opt} value={opt}>{opt}</option>)}
          </select> : <input value={draftFields[spec.id] || ""} onChange={(e) => setDraftFields({ ...draftFields, [spec.id]: e.target.value })} maxLength={spec.max_length} />}
        </label>)}
        <button disabled={busy}>Save assisted draft</button>
      </form>
    </section>}
  </>;
}
