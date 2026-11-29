import { useMemo, useState } from "react";
import { highlightTerms, splitByTerms } from "../lib/markdown.js";
import Icon from "./Icon.jsx";

export default function Sources({ sources, cited, activeId, onToggle, question, hue }) {
  const [showAll, setShowAll] = useState(false);
  const terms = useMemo(() => highlightTerms(question), [question]);

  const citedSet = new Set(cited);
  const primary = citedSet.size ? sources.filter((s) => citedSet.has(s.id)) : sources.slice(0, 6);
  const visible = showAll ? sources : primary;
  const hidden = sources.length - primary.length;
  const active = sources.find((s) => s.id === activeId);

  if (!sources.length) return null;

  return (
    <section className="sources" style={{ "--hue": hue }} aria-label="Sources from your notes">
      <h4 className="sources-title">
        <Icon name="book" size={15} />
        From your notes
        <span className="count">{citedSet.size || sources.length}</span>
      </h4>

      <div className="tabs" role="tablist">
        {visible.map((s) => (
          <button
            key={s.id}
            type="button"
            role="tab"
            aria-selected={s.id === activeId}
            className={`tab${s.id === activeId ? " active" : ""}${citedSet.has(s.id) ? " cited" : ""}`}
            onClick={() => onToggle(s.id === activeId ? null : s.id)}
            title={`${s.file}${s.location ? `, ${s.location}` : ""}`}
          >
            <span className="tab-n">{s.id.slice(1)}</span>
            <span className="tab-file">{s.file}</span>
            {s.location && <span className="tab-loc">{s.location}</span>}
          </button>
        ))}
        {hidden > 0 && (
          <button type="button" className="tab more" onClick={() => setShowAll((v) => !v)}>
            {showAll ? "Show fewer" : `${hidden} more retrieved`}
          </button>
        )}
      </div>

      {active && (
        <div className="source-panel" role="tabpanel">
          <div className="source-meta">
            <strong>{active.file}</strong>
            {active.location && <span>{active.location}</span>}
            {active.subject && <span>{active.subject}</span>}
          </div>
          <p className="source-snippet">
            {splitByTerms(active.snippet, terms).map((part, i) =>
              part.hit ? (
                <mark key={i}>{part.text}</mark>
              ) : (
                <span key={i}>{part.text}</span>
              ),
            )}
          </p>
        </div>
      )}
    </section>
  );
}
