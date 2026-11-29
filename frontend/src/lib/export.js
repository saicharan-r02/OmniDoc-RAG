export function conversationToMarkdown(session, subjectTitle) {
  const lines = [`# ${session.title}`, "", `Subject: ${subjectTitle || session.subject}`, ""];
  for (const m of session.messages) {
    if (m.role === "user") {
      lines.push(`## ${m.content}`, "");
    } else if (m.content) {
      lines.push(m.content.trim(), "");
      if (m.sources?.length) {
        lines.push("Sources:");
        for (const s of m.sources) lines.push(`- ${s.id}: ${s.file}${s.location ? `, ${s.location}` : ""}`);
        lines.push("");
      }
    }
  }
  return lines.join("\n");
}

export function downloadText(filename, text, type = "text/markdown") {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const safeFilename = (title) => title.replace(/[^\w\s-]/g, "").trim().replace(/\s+/g, "-").slice(0, 60) || "omnidoc-chat";
