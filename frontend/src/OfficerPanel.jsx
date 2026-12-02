import { useState } from "react";
import { sandboxRequest } from "./api.js";

export default function OfficerPanel() {
  const [queue, setQueue] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function refresh(item, action) {
    setBusy(true); setError("");
    try {
      if (item) await sandboxRequest(`/officer/${item.application_id}`, { action, expected_revision: item.revision });
      setQueue((await sandboxRequest("/officer")).applications);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return <section className="case-card" aria-label="Simulated officer review" aria-busy={busy}>
    <h3>Simulated officer review</h3>
    <p>Revenue and Education review fictional applications in the local sandbox.</p>
    <button disabled={busy} onClick={() => refresh()}>Refresh officer queue</button>
    {error && <p role="alert">{error}</p>}
    {queue?.length === 0 && <p>No simulated applications await review.</p>}
    {queue?.map((item) => {
      const needsReplacement = item.packet.income_proof === "original_fixture";
      return <article className="case-rule" key={item.application_id}>
        <h4>{item.department === "revenue" ? "Revenue" : "Education"} · {item.application_id}</h4>
        <p>{needsReplacement ? "Original synthetic income proof" : item.packet.certificate || "Replacement synthetic income proof"}</p>
        <div className="case-actions">
          {needsReplacement ? <button disabled={busy} onClick={() => refresh(item, "request_correction")}>Request replacement proof</button>
            : <button disabled={busy} onClick={() => refresh(item, "approve")}>Approve in simulation</button>}
          <button disabled={busy} onClick={() => refresh(item, "reject")}>Reject in simulation</button>
        </div>
      </article>;
    })}
  </section>;
}
