import test from "node:test";
import assert from "node:assert/strict";

import { createSSEParser, readSSE } from "../src/lib/sse.js";
import { prepareMarkdown, linkCitations, closeOpenFence, citedIds, highlightTerms, splitByTerms } from "../src/lib/markdown.js";
import { subjectCode, categoryHue, indexSubjects } from "../src/lib/subjects.js";
import { groupLabel, formatDuration } from "../src/lib/time.js";
import { groupSessions, titleFrom, newSession, loadSettings } from "../src/lib/storage.js";
import { conversationToMarkdown } from "../src/lib/export.js";
import { streamChat } from "../src/lib/api.js";

test("SSE parser handles frames split across chunks, comments and CRLF", () => {
  const events = [];
  const p = createSSEParser((e) => events.push(e));
  p.push(': connected\n\ndata: {"type":"tok');
  p.push('en","content":"Hi"}\n\n: ping\n\n');
  p.push('data: {"type":"done"}\r\n\r\n');
  assert.deepEqual(events, [{ type: "token", content: "Hi" }, { type: "done" }]);
});

test("SSE parser ignores malformed JSON and flushes a trailing frame", () => {
  const events = [];
  const p = createSSEParser((e) => events.push(e));
  p.push("data: {not json}\n\n");
  p.push('data: {"type":"done"}');
  p.flush();
  assert.deepEqual(events, [{ type: "done" }]);
});

test("readSSE decodes multi-byte characters split across chunks", async () => {
  const text = "\u0928\u092e\u0938\u094d\u0924\u0947 \u2713 \u{1F4D8}"; // Devanagari, check mark, emoji
  const bytes = new TextEncoder().encode(`data: ${JSON.stringify({ type: "token", content: text })}\n\n`);
  const stream = new ReadableStream({
    start(c) {
      c.enqueue(bytes.slice(0, 33)); // lands inside a multi-byte sequence
      c.enqueue(bytes.slice(33));
      c.close();
    },
  });
  const events = [];
  await readSSE(stream, (e) => events.push(e));
  assert.equal(events[0].content, text);
});

test("linkCitations converts [S1] and [S1, S2] but leaves code and real links alone", () => {
  assert.equal(linkCitations("TCP is reliable [S1]."), "TCP is reliable [S1](#cite-S1).");
  assert.equal(linkCitations("See [S1, S3]"), "See [S1](#cite-S1) [S3](#cite-S3)");
  assert.equal(linkCitations("[S2](https://x.dev)"), "[S2](https://x.dev)");
  const code = "```js\nconst a = [S1];\n```\nafter [S2]";
  assert.equal(linkCitations(code), "```js\nconst a = [S1];\n```\nafter [S2](#cite-S2)");
});

test("closeOpenFence closes a dangling code fence only while streaming", () => {
  assert.equal(closeOpenFence("```py\nprint(1)"), "```py\nprint(1)\n```");
  assert.equal(closeOpenFence("```py\nx\n```"), "```py\nx\n```");
  assert.equal(prepareMarkdown("```py\nx", { streaming: false }), "```py\nx");
  assert.ok(prepareMarkdown("```py\nx", { streaming: true }).endsWith("```"));
});

test("citedIds returns unique ids in order of first appearance", () => {
  assert.deepEqual(citedIds("a [S2] b [S1, S2] c [S3]"), ["S2", "S1", "S3"]);
  assert.deepEqual(citedIds(""), []);
});

test("highlightTerms drops filler words and splitByTerms marks whole words only", () => {
  assert.deepEqual(highlightTerms("Explain the OSI model layers"), ["osi", "model", "layers"]);
  const parts = splitByTerms("The OSI model has position data", ["osi"]);
  assert.deepEqual(parts.filter((p) => p.hit).map((p) => p.text), ["OSI"]);
  assert.equal(parts.map((p) => p.text).join(""), "The OSI model has position data");
});

test("subjectCode gives short, stable badges", () => {
  assert.equal(subjectCode("CN Notes"), "CN");
  assert.equal(subjectCode("ML notes"), "ML");
  assert.equal(subjectCode("DBMS Lab"), "DBMS");
  assert.equal(subjectCode("Neural network and deep learning"), "NN");
  assert.equal(subjectCode("Total Quality Management"), "TQM");
  assert.equal(subjectCode("Some New Course"), "SNC");
});

test("indexSubjects attaches category hue", () => {
  const idx = indexSubjects([{ id: "networks-security", label: "Networks & Security", subjects: [{ key: "CN Notes", title: "Computer Networks" }] }]);
  assert.equal(idx["CN Notes"].hue, categoryHue("networks-security"));
});

test("time grouping and duration formatting", () => {
  const now = new Date(2026, 10, 28, 15, 0).getTime();
  assert.equal(groupLabel(now - 3600e3, now), "Today");
  assert.equal(groupLabel(new Date(2026, 10, 27, 23, 0).getTime(), now), "Yesterday");
  assert.equal(groupLabel(new Date(2026, 10, 24, 9, 0).getTime(), now), "Previous 7 days");
  assert.equal(groupLabel(new Date(2026, 9, 1).getTime(), now), "Older");
  assert.equal(formatDuration(850), "850 ms");
  assert.equal(formatDuration(2400), "2.4 s");
  assert.equal(formatDuration(14000), "14 s");
});

test("session grouping, search and titles", () => {
  const now = new Date(2026, 10, 28, 12, 0).getTime();
  const a = { ...newSession("CN Notes", "Explain the OSI model"), updatedAt: now };
  const b = { ...newSession("Java", "What is inheritance?"), updatedAt: new Date(2026, 9, 1).getTime() };
  const groups = groupSessions([b, a], "", now);
  assert.deepEqual(groups.map((g) => g.label), ["Today", "Older"]);
  assert.equal(groupSessions([a, b], "java", now)[0].items[0].id, b.id);
  assert.equal(titleFrom("x".repeat(80)).length, 53);
});

test("conversationToMarkdown includes answers and sources", () => {
  const md = conversationToMarkdown({
    title: "OSI", subject: "CN Notes",
    messages: [
      { role: "user", content: "What is OSI?" },
      { role: "assistant", content: "Seven layers [S1].", sources: [{ id: "S1", file: "unit2.pptx", location: "slide 14" }] },
    ],
  }, "Computer Networks");
  assert.match(md, /^# OSI/);
  assert.match(md, /## What is OSI\?/);
  assert.match(md, /- S1: unit2\.pptx, slide 14/);
});

test("streamChat sends no credentials, streams events and maps HTTP errors", async () => {
  const seen = {};
  globalThis.fetch = async (url, init) => {
    seen.url = url;
    seen.headers = init.headers;
    seen.body = JSON.parse(init.body);
    const body = new ReadableStream({
      start(c) {
        c.enqueue(new TextEncoder().encode('data: {"type":"token","content":"ok"}\n\ndata: {"type":"done"}\n\n'));
        c.close();
      },
    });
    return new Response(body, { status: 200 });
  };
  const events = [];
  await streamChat({ question: "q" }, { onEvent: (e) => events.push(e) });
  assert.equal(seen.url, "/api/chat");
  assert.deepEqual(Object.keys(seen.headers), ["Content-Type"]);
  assert.equal(seen.body.question, "q");
  assert.deepEqual(events.map((e) => e.type), ["token", "done"]);

  globalThis.fetch = async () => new Response(JSON.stringify({ detail: "Too many questions" }), { status: 429 });
  await assert.rejects(() => streamChat({ question: "q" }, { onEvent() {} }), { kind: "http", status: 429, message: "Too many questions" });

  // server details are never shown for other failures
  globalThis.fetch = async () => new Response(JSON.stringify({ detail: "NVIDIA key rejected" }), { status: 500 });
  await assert.rejects(() => streamChat({ question: "q" }, { onEvent() {} }), { kind: "http", status: 500, message: "Something went wrong. Please try again." });

  globalThis.fetch = async () => { throw new TypeError("fetch failed"); };
  await assert.rejects(() => streamChat({ question: "q" }, { onEvent() {} }), { kind: "network" });
});

test("old browser settings lose any saved API key and model choice", () => {
  const store = { "omnidoc.settings.v2": JSON.stringify({ apiKey: "nvapi-secret", engine: "deep", strict: false, theme: "dark" }) };
  globalThis.localStorage = {
    getItem: (k) => store[k] ?? null,
    setItem: (k, v) => { store[k] = v; },
  };
  const settings = loadSettings();
  assert.equal(settings.theme, "dark");
  assert.equal("apiKey" in settings, false);
  assert.equal(store["omnidoc.settings.v2"].includes("nvapi-secret"), false);
  assert.equal(store["omnidoc.settings.v2"].includes("engine"), false);
  delete globalThis.localStorage;
});
