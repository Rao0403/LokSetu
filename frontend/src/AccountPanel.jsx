import { useEffect, useState } from "react";
import { adminOverview, authenticate } from "./api.js";
import OfficerPanel from "./OfficerPanel.jsx";
import "./case.css";

export default function AccountPanel({ account, onAuthenticated, onBusy }) {
  const [mode, setMode] = useState("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [overview, setOverview] = useState(null);

  useEffect(() => {
    if (account?.role === "admin") {
      adminOverview().then(setOverview).catch((err) => setError(err.message));
    }
  }, [account]);

  async function submit(event) {
    event.preventDefault();
    setBusy(true); onBusy(true); setError("");
    try {
      const result = await authenticate(mode, { username, password });
      setPassword("");
      onAuthenticated(result.account);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false); onBusy(false);
    }
  }

  return <section className="case-workspace" aria-labelledby="account-title">
    <div className="case-card">
      <h2 id="account-title">{account ? "Account" : mode === "register" ? "Create a LokSetu account" : "Sign in to LokSetu"}</h2>
      {error && <p role="alert">{error}</p>}
      {account ? <>
        <p>Signed in as {account.username}.</p>
        {overview && <p>Citizen accounts: {overview.citizen_accounts}</p>}
      </> : <>
        <p>Use an account to save your cases and reopen them after signing in.</p>
        <form className="case-form" onSubmit={submit}>
          <label>Username<input autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)}
            required minLength={3} maxLength={40} disabled={busy} /></label>
          <label>Password<input type="password" autoComplete={mode === "register" ? "new-password" : "current-password"}
            value={password} onChange={(event) => setPassword(event.target.value)} required minLength={12} maxLength={128} disabled={busy} /></label>
          {mode === "register" && <p>Choose a password of at least 12 characters. Use fictional details for the pilot.</p>}
          <div className="case-actions">
            <button disabled={busy}>{mode === "register" ? "Create account" : "Sign in"}</button>
            <button type="button" disabled={busy} onClick={() => {
              setMode(mode === "login" ? "register" : "login"); setPassword(""); setError("");
            }}>{mode === "login" ? "Create a new account" : "Use an existing account"}</button>
          </div>
        </form>
      </>}
    </div>
    {account?.role === "admin" && <OfficerPanel />}
  </section>;
}
