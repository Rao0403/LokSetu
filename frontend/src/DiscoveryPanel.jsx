import { useState } from "react";
import { createCase, discoverServices } from "./api.js";
import { saveCaseAccess } from "./caseAccess.js";

export default function DiscoveryPanel({ onOpenCase, onAsk, onBusy }) {
  const [goal, setGoal] = useState("");
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function perform(action) {
    if (busy) return;
    setBusy(true); onBusy(true); setError("");
    try { await action(); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); onBusy(false); }
  }

  function search(event) {
    event.preventDefault();
    const text = goal.trim();
    if (text) perform(async () => { setResult(await discoverServices(text)); });
  }

  function startCase(service) {
    perform(async () => {
      const { case: item, access_token } = await createCase({ service_id: service.id, goal: goal.trim() });
      onOpenCase(item, saveCaseAccess({ id: item.id, token: access_token, title: item.service_title }));
    });
  }

  return <div className="case-workspace" aria-busy={busy}>
    <header><h2>Find a service</h2><p>Describe your goal. Discovery covers Maharashtra income certificates and the SC/Navbouddha post-matric scholarship.</p></header>
    <form className="case-card case-form" onSubmit={search}>
      <label>What do you want to achieve?<textarea value={goal} maxLength={400} required rows={3} disabled={busy}
        placeholder="For example, I need help paying for college in Maharashtra" onChange={(event) => { setGoal(event.target.value); setResult(null); setError(""); }} /></label>
      <button disabled={busy || !goal.trim()}>Find matching services</button>
    </form>
    {error && <p className="query-alert" role="alert">{error}</p>}
    <div aria-live="polite">
      {result?.message && <p>{result.message}</p>}
      {result?.candidates.length > 0 && <section aria-label="Matching services">
        {result.candidates.map((service) => <article className="case-card" key={service.id}>
          <h3>{service.title}</h3>
          <p>{service.state} · {service.department}</p>
          <p>{service.reason}</p>
          {service.evidence ? <details><summary>Reviewed guidance</summary><p>{service.evidence.text}</p>
            <p><a href={service.evidence.url} target="_blank" rel="noreferrer">{service.evidence.title} · {service.evidence.section}</a></p>
            <small>Verified {new Date(service.evidence.verified_at).toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", year: "numeric" })}</small></details>
            : <p>Reviewed guidance needs verification. You can still save a case and use the official portal.</p>}
          <details><summary>Coverage limits</summary><ul>{service.limitations.map((limit) => <li key={limit}>{limit}</li>)}</ul></details>
          <div className="case-actions">
            <button type="button" disabled={busy} onClick={() => startCase(service)}>Start case</button>
            <button type="button" disabled={busy} onClick={() => onAsk(service.id)}>Ask about this service</button>
          </div>
          {service.portal_urls.map((url) => <a className="query-handoff" key={url} href={url} target="_blank" rel="noreferrer">{new URL(url).hostname}</a>)}
        </article>)}
      </section>}
    </div>
  </div>;
}
