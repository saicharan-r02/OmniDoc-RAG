import { GROUP_ORDER, groupLabel } from "./time.js";

const SETTINGS_KEY = "omnidoc.settings.v2";
const SESSIONS_KEY = "omnidoc.sessions.v2";
const MAX_SESSIONS = 80;

export const DEFAULT_SETTINGS = {
  theme: "system",
  lastSubject: "All Subjects",
  recentSubjects: [],
};

export const uid = () => Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);

function read(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch {
    return fallback;
  }
}

function write(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
    return true;
  } catch {
    return false; // private mode or quota exceeded: the app still works for this tab
  }
}

export function loadSettings() {
  const stored = read(SETTINGS_KEY, {});
  // Earlier builds kept an API key and model choice in the browser. Remove them for good.
  if ("apiKey" in stored || "engine" in stored || "strict" in stored) {
    const { apiKey, engine, strict, ...clean } = stored;
    write(SETTINGS_KEY, clean);
    return { ...DEFAULT_SETTINGS, ...clean };
  }
  return { ...DEFAULT_SETTINGS, ...stored };
}
export const saveSettings = (settings) => write(SETTINGS_KEY, settings);

export function loadSessions() {
  const list = read(SESSIONS_KEY, []);
  return Array.isArray(list)
    ? list.map((s) => ({
        ...s,
        messages: (s.messages || []).map((m) =>
          m.state === "streaming" ? { ...m, state: "stopped", status: null } : m,
        ),
      }))
    : [];
}

export function saveSessions(sessions) {
  const slim = sessions.slice(0, MAX_SESSIONS).map((s) => ({
    ...s,
    messages: s.messages.map(({ status, ...rest }) => rest),
  }));
  return write(SESSIONS_KEY, slim);
}

export function titleFrom(question) {
  const clean = question.replace(/\s+/g, " ").trim();
  return clean.length > 52 ? `${clean.slice(0, 50).trimEnd()}...` : clean;
}

export function newSession(subject, firstQuestion) {
  const now = Date.now();
  return { id: uid(), title: titleFrom(firstQuestion), subject, createdAt: now, updatedAt: now, messages: [] };
}

export function groupSessions(sessions, query = "", now = Date.now()) {
  const q = query.trim().toLowerCase();
  const filtered = q
    ? sessions.filter((s) => s.title.toLowerCase().includes(q) || s.subject.toLowerCase().includes(q))
    : sessions;
  const groups = new Map();
  for (const s of [...filtered].sort((a, b) => b.updatedAt - a.updatedAt)) {
    const label = groupLabel(s.updatedAt, now);
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label).push(s);
  }
  return GROUP_ORDER.filter((l) => groups.has(l)).map((label) => ({ label, items: groups.get(label) }));
}
