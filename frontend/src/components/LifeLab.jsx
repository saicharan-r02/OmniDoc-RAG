import { useEffect, useState } from "react";
import { claim, say } from "../lib/speak.js";
import { replay } from "../lib/life.js";

const TAG = { add: "NEW", update: "CHANGED", remove: "REMOVED", find: "FOUND" };

// Before and after: how much work each way takes. Numbers are illustrative.
function Race({ c }) {
  const [step, setStep] = useState(0);
  const [on, setOn] = useState(false);
  useEffect(() => {
    if (!on) return;
    if (step >= 60) return setOn(false);
    const t = setTimeout(() => setStep(step + 1), 60);
    return () => clearTimeout(t);
  }, [on, step]);
  const side = (kind, label, done, lit) => (
    <div className={kind}>
      <b>{label}</b>
      <div className="tiles">{Array.from({ length: 60 }, (_, i) => <i key={i} className={i < lit ? "on" : ""} />)}</div>
      <output>{done.toLocaleString()} {c.unit}</output>
    </div>
  );
  return (
    <div className="race">
      {side("slow", c.without, Math.round((c.slow * step) / 60), step)}
      {side("fast", c.with, Math.min(c.fast, Math.ceil((c.fast * step) / 8)), step ? Math.min(3, step) : 0)}
      <button type="button" onClick={() => { setStep(0); setOn(true); }}>Race them</button>
      <small>Example numbers to show the difference.</small>
    </div>
  );
}

export default function LifeLab({ spec, tour, onDone }) {
  const [taps, setTaps] = useState([]);
  const [auto, setAuto] = useState(false);
  const next = spec.actions.findIndex((_, i) => !taps.includes(i));
  useEffect(() => { if (tour) setTaps([]); setAuto(Boolean(tour)); }, [tour]);
  useEffect(() => {
    if (!auto) return;
    const shown = spec.actions[taps.at(-1)];
    return say(shown ? `${shown.label}. ${shown.explain}` : spec.story, () => {
      if (next < 0) { setAuto(false); onDone?.(); }
      else setTaps((done) => [...done, next]);
    }, 1800);
  }, [auto, next]);
  const last = spec.actions[taps.at(-1)];

  return (
    <figure className="life">
      <figcaption><strong>Worked example</strong><span>{spec.story}</span></figcaption>
      <div className="life-stage">
        <div className="phone">
          <b>{spec.app}</b>
          {spec.actions.map((a, i) => (
            <button type="button" key={i} className={taps.includes(i) ? "done" : i === next ? "next" : ""} onClick={() => setTaps([...taps, i])}>
              {a.label}
            </button>
          ))}
        </div>
        <div className="behind">
          <table>
            <caption>Behind the screen: {spec.table}</caption>
            <thead><tr>{spec.columns.map((c) => <th key={c}>{c}</th>)}<th aria-label="Change" /></tr></thead>
            <tbody>
              {replay(spec, taps).map((r) => (
                <tr key={r.cells[0] + r.tag + (r.tag && taps.length)} className={r.tag}>
                  {r.cells.map((cell, i) => <td key={i}>{cell}</td>)}
                  <td><em>{TAG[r.tag]}</em></td>
                </tr>
              ))}
            </tbody>
          </table>
          <pre>{last ? last.code : "Tap a button in the phone"}</pre>
          <p aria-live="polite">{last?.explain}</p>
          <div className="life-controls">
            <button type="button" onClick={() => { claim(() => setAuto(false)); setTaps([]); setAuto(true); }}>Show me</button>
            <button type="button" onClick={() => { setTaps([]); setAuto(false); }}>Reset</button>
          </div>
        </div>
      </div>
      {spec.compare && <Race c={spec.compare} />}
    </figure>
  );
}
