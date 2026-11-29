import { readSSE } from "./sse.js";

const BASE = (import.meta.env?.VITE_API_URL || "").replace(/\/$/, "");

async function getJson(path) {
  const res = await fetch(`${BASE}${path}`);
  if (!res.ok) throw new Error(`${path} returned ${res.status}`);
  return res.json();
}

export const getHealth = () => getJson("/api/health");
export const getSubjects = () => getJson("/api/subjects");

/**
 * POST /api/chat and call onEvent for every server-sent event.
 * Rejects with {kind: "http" | "network", status?, message}. Abort via the signal.
 */
export async function streamChat(payload, { signal, onEvent }) {
  let res;
  try {
    res = await fetch(`${BASE}/api/chat`, {
      method: "POST",
      signal,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } catch (err) {
    if (err?.name === "AbortError") throw err;
    throw { kind: "network", message: "Cannot reach OmniDoc right now. Check your connection and try again." };
  }
  if (!res.ok) {
    let message = "Something went wrong. Please try again.";
    try {
      const body = await res.json();
      if (res.status === 429 && typeof body?.detail === "string") message = body.detail;
    } catch {
      /* keep default */
    }
    throw { kind: "http", status: res.status, message };
  }
  try {
    await readSSE(res.body, onEvent);
  } catch (err) {
    if (err?.name === "AbortError") throw err;
    throw { kind: "network", message: "The connection dropped while your answer was being prepared. Please try again." };
  }
}
