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

export function resolveQuery(payload, signal) {
  return request("/query", { method: "POST", body: JSON.stringify(payload), signal });
}
