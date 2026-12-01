const STORAGE = "loksetu-case-access-v1";
const temporary = new Map();

export function readCaseAccess() {
  let saved = [];
  try {
    saved = JSON.parse(localStorage.getItem(STORAGE) || "[]").filter((item) =>
      item && /^case-[a-f0-9]{32}$/.test(item.id) && typeof item.token === "string");
  } catch {
    // Cases can still be opened during the current browser session.
  }
  return [...new Map([...saved.map((item) => [item.id, item]), ...temporary]).values()];
}

export function saveCaseAccess(item) {
  const { temporary: _, ...record } = item;
  const cases = new Map(readCaseAccess().map((access) => [access.id, access]));
  cases.set(record.id, record);
  try {
    const saved = [...cases.values()].map(({ temporary: _, ...entry }) => entry);
    localStorage.setItem(STORAGE, JSON.stringify(saved));
    temporary.clear();
    return record;
  } catch {
    const sessionAccess = { ...record, temporary: true };
    temporary.set(record.id, sessionAccess);
    return sessionAccess;
  }
}
