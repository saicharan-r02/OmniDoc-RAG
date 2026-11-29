// Helpers that prepare streamed model output for react-markdown.

const FENCE = /(```[\s\S]*?(?:```|$))/g;
const CITATION = /\[(S\d+(?:\s*[,;]\s*S\d+)*)\](?!\()/g;

/** Turn "[S1]" and "[S1, S2]" into links "[S1](#cite-S1) [S2](#cite-S2)" outside code blocks. */
export function linkCitations(text) {
  return text
    .split(FENCE)
    .map((part) => {
      if (part.startsWith("```")) return part;
      return part.replace(CITATION, (_, ids) =>
        ids
          .split(/[,;]/)
          .map((id) => id.trim())
          .map((id) => `[${id}](#cite-${id})`)
          .join(" "),
      );
    })
    .join("");
}

/** While streaming, close an unfinished ``` fence so the partial code block renders as code. */
export function closeOpenFence(text) {
  const fences = (text.match(/^```/gm) || []).length;
  return fences % 2 === 1 ? `${text}\n\`\`\`` : text;
}

export function prepareMarkdown(text, { streaming = false } = {}) {
  let out = text || "";
  if (streaming) out = closeOpenFence(out);
  return linkCitations(out);
}

/** Ordered, de-duplicated source ids the answer actually cites, e.g. ["S2", "S1"]. */
export function citedIds(text) {
  const ids = [];
  for (const m of (text || "").matchAll(/\[(S\d+(?:\s*[,;]\s*S\d+)*)\]/g)) {
    for (const id of m[1].split(/[,;]/)) {
      const clean = id.trim();
      if (!ids.includes(clean)) ids.push(clean);
    }
  }
  return ids;
}

const STOP = new Set(
  "what which when where who why how the and for with from about explain describe define give list write state between difference types type please tell this that are was were does".split(" "),
);

/** Words from the question worth highlighting inside a source snippet. */
export function highlightTerms(question) {
  const seen = new Set();
  return (question || "")
    .toLowerCase()
    .match(/[a-z0-9][a-z0-9+#-]*/g)
    ?.filter((w) => w.length >= 3 && !STOP.has(w) && !seen.has(w) && seen.add(w)) ?? [];
}

/** Split text into [{text, hit}] segments so React can wrap hits in <mark>. */
export function splitByTerms(text, terms) {
  if (!terms.length) return [{ text, hit: false }];
  const escaped = terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const re = new RegExp(`(\\b(?:${escaped.join("|")})\\b)`, "gi");
  return text
    .split(re)
    .filter((s) => s !== "")
    .map((s) => ({ text: s, hit: re.test(s) && ((re.lastIndex = 0), true) }));
}
