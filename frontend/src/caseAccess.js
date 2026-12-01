const STORAGE = "loksetu-case-access-v1";

export function readCaseAccess() {
  let saved = [];
  try {
    saved = JSON.parse(localStorage.getItem(STORAGE) || "[]").filter((item) =>
      item && /^case-[a-f0-9]{32}$/.test(item.id) && typeof item.token === "string");
  } catch {
    // Cases can still be opened during the current browser session.
  }
  return saved;
}

export function forgetCaseAccess(id) {
  try {
    localStorage.setItem(STORAGE, JSON.stringify(readCaseAccess().filter((item) => item.id !== id)));
  } catch { /* The server already consumed the key. */ }
}
