const API_BASE = import.meta.env.VITE_API_BASE_URL || `${window.location.protocol}//${window.location.hostname}:8000`;

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {})
    },
    ...options
  });
  if (!response.ok) {
    if (response.status === 401 && (path === "/query" || path.startsWith("/assist") || path.startsWith("/cases") || path.startsWith("/goals") || path.startsWith("/sandbox") || path.startsWith("/documents"))) {
      window.dispatchEvent(new Event("loksetu-session-ended"));
    }
    const text = await response.text();
    let message = text;
    try {
      const body = JSON.parse(text);
      message = typeof body.detail === "string" ? body.detail : body.detail?.message || "The request could not be completed.";
    } catch { /* Keep the server's plain-text error when it is not JSON. */ }
    throw new Error(message || `Request failed with ${response.status}`);
  }
  return response.json();
}

export function sendChat(payload) {
  return request("/chat", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function trackApplication(applicationId) {
  return request(`/applications/${encodeURIComponent(applicationId)}`);
}

export function listServices() {
  return request("/services");
}

export function queryStatus() {
  return request("/query/status");
}

export function discoverServices(goal, locale = "en") {
  return request("/query/discovery", { method: "POST", body: JSON.stringify({ goal, locale }) });
}

export function voiceStatus() { return request("/voice/status"); }
export function demoReadiness() { return request("/ready", { cache: "no-store" }); }
export function transcribeRecording(audio, locale, signal) {
  return request(`/voice/transcribe?locale=${encodeURIComponent(locale)}`, {
    method: "POST", body: audio, headers: { "Content-Type": "audio/wav" }, signal,
  });
}

export function resolveQuery(payload, signal) {
  return request("/query", { method: "POST", body: JSON.stringify(payload), signal });
}

export function assistantRequest(path, payload, signal) {
  return request(`/assist${path}`, { signal, ...(payload === undefined ? {} : { method: "POST", body: JSON.stringify(payload) }) });
}

export function accountSession() { return request("/auth/session"); }
export function authenticate(mode, payload) { return request(`/auth/${mode}`, { method: "POST", body: JSON.stringify(payload) }); }
export function signOut() { return request("/auth/logout", { method: "POST" }); }
export function adminOverview() { return request("/auth/admin/overview"); }
export function caseMeta() { return request("/cases/meta"); }
export function listCases() { return request("/cases"); }
export function goalRequest(path = "", payload) {
  return request(`/goals${path}`, payload === undefined ? {} : { method: "POST", body: JSON.stringify(payload) });
}
export function sandboxRequest(path, payload) {
  return request(`/sandbox${path}`, payload === undefined ? {} : { method: "POST", body: JSON.stringify(payload) });
}
export function documentRequest(path, payload, method = payload === undefined ? "GET" : "POST") {
  return request(`/documents${path}`, { method, body: payload === undefined ? undefined : JSON.stringify(payload) });
}
export function digilockerRequest(path, payload) {
  return request(`/integrations/digilocker${path}`, payload === undefined ? {} : { method: "POST", body: JSON.stringify(payload) });
}
export function operatorRequest(path, payload, method = payload === undefined ? "GET" : "POST") {
  return request(`/operator${path}`, { method, body: payload === undefined ? undefined : JSON.stringify(payload) });
}
export function documentDownloadUrl(id, inline = false) { return `${API_BASE}/documents/${encodeURIComponent(id)}/download${inline ? "?inline=true" : ""}`; }
export function claimCase(access) {
  return request(`/cases/${encodeURIComponent(access.id)}/claim`, {
    method: "POST", headers: { "Content-Type": "application/json", "X-Case-Token": access.token },
  });
}
export function createCase(payload) { return request("/cases", { method: "POST", body: JSON.stringify(payload) }); }
export function caseRequest(access, action = "", payload, method = "POST") {
  return request(`/cases/${encodeURIComponent(access.id)}${action}`, {
    method: payload === undefined ? "GET" : method,
    ...(payload === undefined ? {} : { body: JSON.stringify(payload) })
  });
}

export function downloadJson(value, filename) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
