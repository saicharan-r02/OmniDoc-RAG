import { useEffect, useRef } from "react";
import * as THREE from "three";
import { progressOf, stage } from "../lib/stage.ts";

// 640 pages of notes: loose pile -> subject stacks -> searchable sphere -> one cited answer.
function build(scene, cam) {
  const N = 640, SHADES = [0.42, 0.54, 0.64, 0.74];
  const mesh = new THREE.InstancedMesh(new THREE.BoxGeometry(0.7, 0.95, 0.04), new THREE.MeshLambertMaterial(), N);
  const sun = new THREE.DirectionalLight(0xffffff, 1.4);
  sun.position.set(4, 8, 10);
  scene.add(mesh, sun, new THREE.HemisphereLight(0xffffff, 0x9a9a90, 1.8));
  let seed = 7;
  const r = () => ((seed = (seed * 16807) % 2147483647) / 2147483647) - 0.5;
  const pages = Array.from({ length: N }, (_, i) => {
    const g = i % 4, hit = i % 64 === 0, h = i / 64; // exactly 10 hits, matching top_k
    const y = 1 - (2 * (i + 0.5)) / N, a = i * 2.39996, q = Math.sqrt(1 - y * y);
    const ball = [Math.cos(a) * q * 5.6, y * 5.6, Math.sin(a) * q * 5.6, 0, Math.atan2(Math.cos(a), Math.sin(a)), 0, 0.7, 0.7];
    const keys = [
      [r() * 34, r() * 22, r() * 18, r() * 5, r() * 5, r() * 5, 1, 1],
      [(g - 1.5) * 2.7 + r() * 0.3, -5 + Math.floor(i / 4) * 0.06, r() * 0.3, -Math.PI / 2, 0, r() * 0.4, 2, 1.6],
      hit ? [((h % 5) - 2) * 1.5, h < 5 ? 0.9 : -0.9, 8, 0, 0, 0, 1.6, 1.6] : ball,
      hit ? [0, (4.5 - h) * 0.5, 8, 0, 0, 0, h % 4 === 3 ? 3.4 : 5, 0.38] : [ball[0] * 2.6, ball[1] * 2.6, ball[2] - 8, 0, 0, 0, 0.5, 0.5],
    ];
    return { keys, hit, delay: (i % 40) / 130, color: new THREE.Color().setHSL(0.58, 0.22, SHADES[g]) };
  });
  const d = new THREE.Object3D(), c = new THREE.Color(), mark = new THREE.Color("#f2c200"), dim = new THREE.Color("#dcdcd6");
  return (p, t, mx, my) => {
    const s = p * 3, k = Math.min(2, Math.floor(s)), found = THREE.MathUtils.clamp((s - 1.3) * 2, 0, 1);
    const wide = cam.aspect > 1;
    mesh.position.set(wide ? 4.2 : 0, wide ? 0 : 3, 0);
    pages.forEach((pg, i) => {
      const e = THREE.MathUtils.smoothstep((s - k - pg.delay) / 0.68, 0, 1);
      const v = pg.keys[k].map((from, n) => from + (pg.keys[k + 1][n] - from) * e);
      d.position.set(v[0], v[1] + Math.sin(t + i) * 0.25 * Math.max(0, 1 - s), v[2]);
      d.rotation.set(v[3], v[4], v[5]);
      d.scale.set(v[6], v[7], 1);
      d.updateMatrix();
      mesh.setMatrixAt(i, d.matrix);
      mesh.setColorAt(i, c.copy(pg.color).lerp(pg.hit ? mark : dim, found));
    });
    mesh.instanceMatrix.needsUpdate = true;
    mesh.instanceColor.needsUpdate = true;
    cam.position.set(mx * 2, -my * 1.6 + (s < 1.5 ? 2 * Math.min(s, 1) : 0), wide ? 22 : 34);
    cam.lookAt(0, 0, 0);
  };
}

export default function Story({ subjects, onDone }) {
  const root = useRef(null), canvas = useRef(null);
  useEffect(() => stage(canvas.current, progressOf(root.current), build), []);
  useEffect(() => {
    const key = (e) => e.key === "Escape" && onDone();
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, [onDone]);
  return (
    <div className="story-layer" role="dialog" aria-modal="true" aria-label="How OmniDoc works">
      <button type="button" className="go skip" onClick={onDone} autoFocus>Skip to studying</button>
      <section className="story" ref={root}>
        <canvas ref={canvas} aria-hidden="true" />
        <div className="chapters">
          <article><h2>Your course is a lot of pages</h2><p>Notes and slides from {subjects || "all your"} subjects. Scroll to see what OmniDoc does with them.</p></article>
          <article><h2>They are sorted by subject</h2><p>Pick one subject, or search all of them at once.</p></article>
          <article><h2>Your question picks out 10 passages</h2><p>OmniDoc searches the notes and keeps the closest matches. If your notes don&rsquo;t cover a topic, it tells you.</p></article>
          <article><h2>You get one answer, with its sources</h2><p>Each citation opens the passage, with its file and page.</p><button type="button" className="go" onClick={onDone}>Start studying</button></article>
        </div>
      </section>
    </div>
  );
}
