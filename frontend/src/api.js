const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {})
    },
    ...options
  });
  if (!response.ok) {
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

export function discoverServices(goal) {
  return request("/query/discovery", { method: "POST", body: JSON.stringify({ goal }) });
}

export function resolveQuery(payload, signal, token) {
  return request("/query", { method: "POST", body: JSON.stringify(payload), signal, headers: token ? { "Content-Type": "application/json", "X-Case-Token": token } : { "Content-Type": "application/json" } });
}

export function caseMeta() { return request("/cases/meta"); }
export function createCase(payload) { return request("/cases", { method: "POST", body: JSON.stringify(payload) }); }
export function caseRequest(access, action = "", payload, method = "POST") {
  return request(`/cases/${encodeURIComponent(access.id)}${action}`, {
    method: payload === undefined ? "GET" : method,
    headers: { "Content-Type": "application/json", "X-Case-Token": access.token },
    ...(payload === undefined ? {} : { body: JSON.stringify(payload) })
  });
}
