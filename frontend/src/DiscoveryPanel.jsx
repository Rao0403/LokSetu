import { useLocale } from "./locale.jsx";
import { VoiceInput } from "./VoiceControls.jsx";
import { useState } from "react";
import { createCase, discoverServices } from "./api.js";

export default function DiscoveryPanel({ onOpenCase, onAsk, onBusy, canCreateCase, onSignIn }) {
  const { locale, t } = useLocale();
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
    if (text) perform(async () => { setResult(await discoverServices(text, locale)); });
  }

  function startCase(service) {
    if (!canCreateCase) {
      onSignIn();
      return;
    }
    perform(async () => {
      const { case: item } = await createCase({ service_id: service.id, goal: goal.trim() });
      onOpenCase(item);
    });
  }

  return <div className="case-workspace" aria-busy={busy}>
    <header><h2>{t("Find a service")}</h2></header>
    <form className="case-card case-form" onSubmit={search}>
      <label>{t("What do you want to achieve?")}<textarea value={goal} maxLength={400} required rows={3} disabled={busy}
        placeholder="For example, I need help paying for college in Maharashtra" onChange={(event) => { setGoal(event.target.value); setResult(null); setError(""); }} /></label>
      {canCreateCase && <VoiceInput key={locale} maxLength={400} disabled={busy} onUse={setGoal} />}
      <button disabled={busy || !goal.trim()}>{t("Find matching services")}</button>
    </form>
    {error && <p className="query-alert" role="alert">{error}</p>}
    <div aria-live="polite">
      {result?.message && <p>{result.message}</p>}
      {result?.candidates.length > 0 && <section aria-label={t("Matching services")}>
        {result.candidates.map((service) => <article className="case-card" key={service.id}>
          <h3>{t(service.title)}</h3>
          <p>{t(service.state)} · {t(service.department)}</p>
          <p>{t(service.reason)}</p>
          {service.evidence ? <details><summary>{t("Reviewed guidance")}</summary><p>{service.evidence.text}</p>
            <p><a href={service.evidence.url} target="_blank" rel="noreferrer">{service.evidence.title} · {service.evidence.section}</a></p>
            <small>{t("Verified")} {new Date(service.evidence.verified_at).toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", year: "numeric" })}</small></details>
            : <p>Reviewed guidance needs verification. You can still save a case and use the official portal.</p>}
          <details><summary>{t("Coverage limits")}</summary><ul>{service.limitations.map((limit) => <li key={limit}>{limit}</li>)}</ul></details>
          <div className="case-actions">
            <button type="button" disabled={busy} onClick={() => startCase(service)}>{canCreateCase ? t("Start case") : t("Sign in to start a case")}</button>
            <button type="button" disabled={busy} onClick={() => onAsk(service.id)}>{t("Ask about this service")}</button>
          </div>
          {service.portal_urls.map((url) => <a className="query-handoff" key={url} href={url} target="_blank" rel="noreferrer">{new URL(url).hostname}</a>)}
        </article>)}
      </section>}
    </div>
  </div>;
}
