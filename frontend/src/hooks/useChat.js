import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { streamChat } from "../lib/api.js";
import { loadSessions, newSession, saveSessions, uid } from "../lib/storage.js";

const HISTORY_TURNS = 8;

const blankAnswer = (subject) => ({
  id: uid(),
  role: "assistant",
  content: "",
  sources: [],
  followups: [],
  status: "Looking through your notes",
  state: "streaming", // streaming | done | error | stopped
  error: null,
  subject,
  ts: Date.now(),
});

const toHistory = (messages) =>
  messages
    .filter((m) => m.content && m.state !== "error")
    .slice(-HISTORY_TURNS)
    .map((m) => ({ role: m.role, content: m.content }));

export function useChat() {
  const [sessions, setSessions] = useState(loadSessions);
  const [activeId, setActiveId] = useState(null); // null = fresh start (welcome screen)
  const [streamingId, setStreamingId] = useState(null);

  const sessionsRef = useRef(sessions);
  const activeRef = useRef(activeId);
  const abortRef = useRef(null);
  sessionsRef.current = sessions;
  activeRef.current = activeId;

  // debounced so it does not save on every streamed token
  useEffect(() => {
    const t = setTimeout(() => saveSessions(sessions), 700);
    return () => clearTimeout(t);
  }, [sessions]);
  useEffect(() => {
    const flush = () => saveSessions(sessionsRef.current);
    window.addEventListener("beforeunload", flush);
    return () => window.removeEventListener("beforeunload", flush);
  }, []);

  const activeSession = useMemo(() => sessions.find((s) => s.id === activeId) ?? null, [sessions, activeId]);

  const patchSession = useCallback((sid, fn) => setSessions((list) => list.map((s) => (s.id === sid ? fn(s) : s))), []);
  const patchMessage = useCallback(
    (sid, mid, fn) => patchSession(sid, (s) => ({ ...s, updatedAt: Date.now(), messages: s.messages.map((m) => (m.id === mid ? fn(m) : m)) })),
    [patchSession],
  );

  const stop = useCallback(() => abortRef.current?.abort(), []);

  const run = useCallback(
    async (sid, question, subject, history, answer) => {
      const controller = new AbortController();
      abortRef.current = controller;
      setStreamingId(answer.id);

      const buf = { token: "" };
      let frame = 0;
      const patch = (fn) => patchMessage(sid, answer.id, fn);

      const flush = () => {
        frame = 0;
        if (!buf.token) return;
        const token = buf.token;
        buf.token = "";
        patch((m) => ({ ...m, content: m.content + token, status: null }));
      };
      const schedule = () => {
        if (!frame) frame = requestAnimationFrame(flush);
      };

      const onEvent = (e) => {
        switch (e.type) {
          case "status":
            patch((m) => (m.content ? m : { ...m, status: e.message }));
            break;
          case "sources":
            patch((m) => ({ ...m, sources: e.items }));
            break;
          case "reset":
            buf.token = "";
            patch((m) => ({ ...m, content: "" }));
            break;
          case "token":
            buf.token += e.content;
            schedule();
            break;
          case "visual_pending":
            patch((m) => ({ ...m, drawing: true }));
            break;
          case "visual":
            patch((m) => ({ ...m, visual: e.spec, drawing: false }));
            break;
          case "followups":
            patch((m) => ({ ...m, followups: e.items }));
            break;
          case "error":
            flush();
            patch((m) => ({ ...m, error: { code: e.code, message: e.message } }));
            break;
          case "done":
            flush();
            patch((m) => ({ ...m, state: m.error ? "error" : "done", status: null, answered: e.answered, reason: e.reason }));
            break;
          default:
        }
      };

      try {
        await streamChat({ question, subject, history }, { signal: controller.signal, onEvent });
      } catch (err) {
        flush();
        if (err?.name === "AbortError") {
          patch((m) => ({ ...m, state: "stopped", status: null }));
        } else {
          patch((m) => ({ ...m, state: "error", status: null, error: { code: err?.kind || "network", message: err?.message || "Something went wrong. Please try again." } }));
        }
      } finally {
        if (frame) cancelAnimationFrame(frame);
        flush();
        // stream closed without a "done" frame
        patch((m) =>
          m.state === "streaming"
            ? { ...m, state: m.content ? "done" : "error", status: null, error: m.content ? m.error : m.error || { code: "empty", message: "OmniDoc closed the connection before answering. Please try again." } }
            : m,
        );
        if (abortRef.current === controller) abortRef.current = null;
        setStreamingId(null);
      }
    },
    [patchMessage],
  );

  const send = useCallback(
    (text, subject) => {
      const question = text.trim();
      if (!question || abortRef.current) return false;

      const existing = sessionsRef.current.find((s) => s.id === activeRef.current);
      const history = toHistory(existing?.messages ?? []);
      const user = { id: uid(), role: "user", content: question, ts: Date.now() };
      const answer = blankAnswer(subject);

      let sid;
      if (existing) {
        sid = existing.id;
        patchSession(sid, (s) => ({ ...s, subject, updatedAt: Date.now(), messages: [...s.messages, user, answer] }));
      } else {
        const created = { ...newSession(subject, question), messages: [user, answer] };
        sid = created.id;
        setSessions((list) => [created, ...list]);
        setActiveId(sid);
      }
      run(sid, question, subject, history, answer);
      return true;
    },
    [patchSession, run],
  );

  const regenerate = useCallback(() => {
    if (abortRef.current) return;
    const session = sessionsRef.current.find((s) => s.id === activeRef.current);
    if (!session) return;
    const lastUserIdx = session.messages.map((m) => m.role).lastIndexOf("user");
    if (lastUserIdx < 0) return;
    const question = session.messages[lastUserIdx].content;
    const before = session.messages.slice(0, lastUserIdx);
    const answer = blankAnswer(session.subject);
    patchSession(session.id, (s) => ({ ...s, updatedAt: Date.now(), messages: [...before, s.messages[lastUserIdx], answer] }));
    run(session.id, question, session.subject, toHistory(before), answer);
  }, [patchSession, run]);

  const select = useCallback((id) => {
    abortRef.current?.abort();
    setActiveId(id);
  }, []);

  const newChat = useCallback(() => {
    abortRef.current?.abort();
    setActiveId(null);
  }, []);

  const remove = useCallback((id) => {
    if (activeRef.current === id) abortRef.current?.abort();
    setSessions((list) => list.filter((s) => s.id !== id));
    setActiveId((cur) => (cur === id ? null : cur));
  }, []);

  const clearAll = useCallback(() => {
    abortRef.current?.abort();
    setSessions([]);
    setActiveId(null);
  }, []);

  const setSubject = useCallback(
    (subject) => {
      if (activeRef.current) patchSession(activeRef.current, (s) => ({ ...s, subject }));
    },
    [patchSession],
  );

  return { sessions, activeSession, activeId, streaming: Boolean(streamingId), send, stop, regenerate, select, newChat, remove, clearAll, setSubject };
}
