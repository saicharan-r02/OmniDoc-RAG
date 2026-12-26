import { useEffect, useState } from "react";
import { claim, say } from "../lib/speak.js";

// A diagram that explains the answer: pick a part, or play it step by step.
export default function Visual({ spec, tour, onDone }) {
  const { type, title, nodes } = spec;
  const [at, setAt] = useState(0);
  const [playing, setPlaying] = useState(false);
  useEffect(() => { if (tour) setAt(0); setPlaying(Boolean(tour)); }, [tour]);
  useEffect(() => {
    if (!playing) return;
    return say(`${nodes[at].label}. ${nodes[at].detail}`, () => {
      if (at + 1 < nodes.length) setAt(at + 1);
      else { setPlaying(false); onDone?.(); }
    }, 2200);
  }, [playing, at]);

  const round = type === "cycle" || type === "map";
  const spot = (i) => {
    const a = (i / nodes.length) * Math.PI * 2 - Math.PI / 2;
    return { x: 50 + 36 * Math.cos(a), y: 50 + 39 * Math.sin(a) };
  };
  const current = nodes[at] ?? nodes[0];
  const play = () => { if (!playing) { claim(() => setPlaying(false)); setAt(0); } setPlaying(!playing); };

  return (
    <figure className={`viz viz-${type}`}>
      <figcaption>
        <strong>{title}</strong>
        <button type="button" className="viz-play" onClick={play}>{playing ? "Pause" : "Play explanation"}</button>
      </figcaption>
      <div className="viz-stage">
        {round && (
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {type === "cycle" ? <ellipse cx="50" cy="50" rx="36" ry="39" /> : nodes.map((n, i) => <line key={i} x1="50" y1="50" x2={spot(i).x} y2={spot(i).y} className={i === at ? "on" : ""} />)}
          </svg>
        )}
        {(type === "map" || type === "tree") && <p className="viz-root">{title}</p>}
        <ol>
          {nodes.map((n, i) => (
            <li key={i} className={i === at ? "on" : i < at ? "seen" : ""} style={{ "--i": i, ...(round && { "--x": `${spot(i).x}%`, "--y": `${spot(i).y}%` }) }}>
              <button type="button" aria-current={i === at} onClick={() => { setPlaying(false); setAt(i); }}>{n.label}</button>
              {n.items?.length > 0 && <ul>{n.items.map((t) => <li key={t}>{t}</li>)}</ul>}
            </li>
          ))}
        </ol>
      </div>
      <p className="viz-detail" aria-live="polite"><b>{at + 1}/{nodes.length} · {current.label}.</b> {current.detail}</p>
    </figure>
  );
}
