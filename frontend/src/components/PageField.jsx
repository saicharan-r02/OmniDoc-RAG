import { useEffect, useRef } from "react";

// Drifting note pages. The cursor pushes them aside and works as a highlighter lens.
export default function PageField() {
  const ref = useRef(null);
  useEffect(() => {
    const c = ref.current, g = c.getContext("2d");
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const m = { x: -999, y: -999 };
    let w = 0, h = 0, raf = 0;
    const pages = Array.from({ length: 16 }, (_, i) => ({ x: Math.random(), y: Math.random(), vx: 0, vy: 0, a: (Math.random() - 0.5) * 0.8, s: 46 + (i % 4) * 16, p: i }));
    const size = () => {
      const d = devicePixelRatio || 1;
      w = c.clientWidth; h = c.clientHeight; c.width = w * d; c.height = h * d; g.setTransform(d, 0, 0, d, 0, 0);
    };
    const draw = (t, lit) => {
      const css = getComputedStyle(c);
      for (const p of pages) {
        g.save();
        g.translate(p.x * w + p.vx, p.y * h + p.vy + (still ? 0 : Math.sin(t / 1400 + p.p) * 9));
        g.rotate(p.a + (still ? 0 : Math.sin(t / 2600 + p.p) * 0.08));
        g.fillStyle = css.getPropertyValue("--surface");
        g.strokeStyle = css.getPropertyValue("--line-strong");
        g.beginPath(); g.roundRect(-p.s / 2, -p.s * 0.65, p.s, p.s * 1.3, 8); g.fill(); g.stroke();
        for (let k = 0; k < 6; k++) {
          const mark = lit && (k + p.p) % 3 === 0;
          g.fillStyle = mark ? css.getPropertyValue("--accent") : css.getPropertyValue("--line-strong");
          g.fillRect(-p.s * 0.36, -p.s * 0.45 + k * p.s * 0.17, p.s * (k % 3 === 2 ? 0.45 : 0.72), mark ? 7 : 2);
        }
        g.restore();
      }
    };
    const frame = (t) => {
      g.clearRect(0, 0, w, h);
      for (const p of pages) {
        const dx = p.x * w + p.vx - m.x, dy = p.y * h + p.vy - m.y, d = Math.hypot(dx, dy) || 1;
        const push = d < 150 ? (150 - d) * 0.03 : 0;
        p.vx = (p.vx + (dx / d) * push) * 0.96; p.vy = (p.vy + (dy / d) * push) * 0.96;
      }
      draw(t, false);
      g.save(); g.beginPath(); g.arc(m.x, m.y, 130, 0, Math.PI * 2); g.clip(); draw(t, true); g.restore();
      if (!still) raf = requestAnimationFrame(frame);
    };
    const move = (e) => { const r = c.getBoundingClientRect(); m.x = e.clientX - r.left; m.y = e.clientY - r.top; };
    const ro = new ResizeObserver(() => { size(); if (still) frame(0); });
    ro.observe(c); size(); raf = requestAnimationFrame(frame);
    addEventListener("pointermove", move);
    return () => { cancelAnimationFrame(raf); ro.disconnect(); removeEventListener("pointermove", move); };
  }, []);
  return <canvas ref={ref} className="page-field" aria-hidden="true" />;
}
