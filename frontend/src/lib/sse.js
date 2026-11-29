// Minimal Server-Sent Events reader for fetch() streams (EventSource cannot send POST bodies or headers).

export function createSSEParser(onEvent) {
  let buffer = "";

  function handleBlock(block) {
    const dataLines = [];
    for (const raw of block.split(/\r?\n/)) {
      if (!raw || raw.startsWith(":")) continue; // comment / heartbeat
      if (raw.startsWith("data:")) dataLines.push(raw.slice(5).replace(/^ /, ""));
    }
    if (!dataLines.length) return;
    try {
      onEvent(JSON.parse(dataLines.join("\n")));
    } catch {
      /* ignore malformed frames */
    }
  }

  return {
    push(chunk) {
      buffer += chunk;
      for (;;) {
        const match = /\r?\n\r?\n/.exec(buffer);
        if (!match) break;
        const block = buffer.slice(0, match.index);
        buffer = buffer.slice(match.index + match[0].length);
        handleBlock(block);
      }
    },
    flush() {
      if (buffer.trim()) handleBlock(buffer);
      buffer = "";
    },
  };
}

export async function readSSE(body, onEvent) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  const parser = createSSEParser(onEvent);
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      parser.push(decoder.decode(value, { stream: true }));
    }
    parser.push(decoder.decode());
    parser.flush();
  } finally {
    try {
      reader.releaseLock();
    } catch {
      /* already released */
    }
  }
}
