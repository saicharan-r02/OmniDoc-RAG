import { useEffect, useState } from "react";
import { claim, say } from "../lib/speak.js";
import { frames } from "../lib/scene.js";

const CURVES = {
  valley: (x) => 1.9 * (x - 0.7) ** 2 + 0.05, line: (x) => x, square: (x) => x * x, sqrt: Math.sqrt,
  log: (x) => Math.log10(1 + 9 * x), exp: (x) => Math.expm1(4 * x) / Math.expm1(4),
  s: (x) => 1 / (1 + Math.exp(-10 * (x - 0.5))), inverse: (x) => 0.1 / (x + 0.1),
};

// Drawn line icons for places, initials for people.
const ICONS = [[/phone|mobile/i, "M8 3h8v18H8zM11 18h2"], [/router|wi-?fi/i, "M4 14h16v6H4zM8 17h.1M8 9a6 6 0 018 0"], [/server|web/i, "M5 4h14v7H5zM5 13h14v7H5zM8 7.5h.1M8 16.5h.1"], [/dns|data|disk/i, "M5 6c0-4 14-4 14 0v12c0 4-14 4-14 0zM5 6c0 4 14 4 14 0"]];
function Glyph({ name }) {
  const d = ICONS.find(([pattern]) => pattern.test(name))?.[1];
  return <span className="glyph">{d ? <svg viewBox="0 0 24 24" aria-hidden="true"><path d={d} /></svg> : name.slice(0, 1)}</span>;
}

const VIEWS = {
  journey({ spec, f }) {
    const at = (i) => ((i + 0.5) / spec.places.length) * 100;
    return (
      <div className="road">
        {spec.places.map((p, i) => <div key={i} className={i === f.to && !f.lost ? "here" : ""}><Glyph name={p.name} />{p.name}</div>)}
        <b key={f.n} className={f.lost ? "parcel lost" : "parcel"} style={{ "--a": `${at(f.from)}%`, "--b": `${f.lost ? (at(f.from) + at(f.to)) / 2 : at(f.to)}%` }}>{f.label}</b>
      </div>
    );
  },
  queue({ spec, f }) {
    const total = spec.people.reduce((sum, p) => sum + p.need, 0);
    return (
      <div className="canteen">
        <div className="counter"><Glyph key={f.n} name={f.now.name} />{f.now.name}<small>{spec.counter}</small></div>
        <div className="line">{f.waiting.map((p) => <div key={p.name}><Glyph name={p.name} />{p.name}: {p.left} min</div>)}</div>
        <div className="gantt">{f.bars.map((b, i) => <i key={i} style={{ width: `${(b.len / total) * 100}%`, "--h": b.hue }}>{b.name} {b.len}</i>)}</div>
      </div>
    );
  },
  shelf({ spec, f }) {
    const n = spec.values.length, top = Math.max(...spec.values);
    return (
      <div className="books">
        {spec.values.map((v, id) => {
          const p = f.order.indexOf(id);
          return <i key={id} className={f.hot.includes(p) ? "hot" : f.dim.includes(p) ? "dim" : ""} style={{ left: `${(p / n) * 100}%`, width: `${90 / n}%`, height: `${25 + (v / top) * 65}%` }}>{v}</i>;
        })}
      </div>
    );
  },
  graph({ spec, f, onX }) {
    const fn = CURVES[spec.shape], y = (x) => 95 - fn(x) * 90;
    const path = Array.from({ length: 61 }, (_, i) => `${i ? "L" : "M"}${(i / 60) * 100} ${y(i / 60)}`).join("");
    return (
      <div className="plot">
        <span>{spec.yLabel}</span>
        <div><svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path d={path} /></svg><b style={{ left: `${f.x * 100}%`, top: `${y(f.x)}%` }} /></div>
        <input type="range" min="0" max="1" step="0.01" value={f.x} aria-label={spec.xLabel} onChange={(e) => onX(Number(e.target.value))} />
        <span>{spec.xLabel}: drag to try it</span>
      </div>
    );
  },
  chat({ spec, list }) {
    return (
      <div className="talk" ref={(el) => el && (el.scrollTop = el.scrollHeight)}>
        {list.map((l, i) => <div key={i} className={l.who ? "right" : "left"}><Glyph name={spec.cast[l.who].name} /><p><b>{spec.cast[l.who].name}</b>{l.text}</p></div>)}
      </div>
    );
  },
};

export default function Scene({ spec, tour, onDone }) {
  const list = frames(spec);
  const [k, setK] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [x, setX] = useState(null);
  const last = list.length - 1;
  useEffect(() => { if (tour) { setK(0); setX(null); } setPlaying(Boolean(tour)); }, [tour]);
  useEffect(() => {
    if (!playing) return;
    const step = list[k];
    return say(step.text ? `${spec.cast[step.who].name} says: ${step.text}. ${step.say}` : step.say, () => {
      if (k < last) setK(k + 1);
      else { setPlaying(false); onDone?.(); }
    });
  }, [playing, k]);
  const View = VIEWS[spec.type];
  const f = x === null ? list[k] : { ...list[k], x };
  return (
    <figure className="scene">
      <figcaption><strong>{spec.title}</strong><span>{spec.story}</span></figcaption>
      <View spec={spec} f={f} list={list.slice(0, k + 1)} onX={setX} />
      <div className="controls">
        <button type="button" onClick={() => { if (!playing) claim(() => setPlaying(false)); if (!playing && k >= last) setK(0); setX(null); setPlaying(!playing); }}>{playing ? "Pause" : "Play"}</button>
        <button type="button" disabled={k >= last} onClick={() => { setX(null); setK(k + 1); }}>Step</button>
        <small>{k + 1} of {list.length}</small>
      </div>
      <p aria-live="polite">{f.say}</p>
    </figure>
  );
}
