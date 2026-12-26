import * as THREE from 'three';

export type World = (progress: number, time: number, mx: number, my: number) => void;

export const progressOf = (el: HTMLElement) => () => {
  const r = el.getBoundingClientRect();
  return Math.min(1, Math.max(0, -r.top / Math.max(1, r.height - innerHeight)));
};

export function stage(canvas: HTMLCanvasElement, progress: () => number, build: (s: THREE.Scene, c: THREE.PerspectiveCamera) => World) {
  let renderer: THREE.WebGLRenderer;
  try { renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true }); }
  catch { return () => {}; } // no WebGL: the chapter text still tells the story
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.6));
  const scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(45, 1, 0.1, 400);
  const world = build(scene, cam);
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  let raf = 0, p = progress(), mx = 0, my = 0;
  const size = () => {
    renderer.setSize(canvas.clientWidth, canvas.clientHeight, false);
    cam.aspect = canvas.clientWidth / Math.max(1, canvas.clientHeight);
    cam.updateProjectionMatrix();
  };
  const move = (e: PointerEvent) => { mx = (e.clientX / innerWidth) * 2 - 1; my = (e.clientY / innerHeight) * 2 - 1; };
  const frame = (t: number) => {
    p += (progress() - p) * (still ? 1 : 0.09);
    world(p, still ? 0 : t / 1000, still ? 0 : mx, still ? 0 : my);
    renderer.render(scene, cam);
    raf = requestAnimationFrame(frame);
  };
  const ro = new ResizeObserver(size);
  ro.observe(canvas); size(); raf = requestAnimationFrame(frame);
  addEventListener('pointermove', move);
  return () => {
    cancelAnimationFrame(raf); ro.disconnect(); removeEventListener('pointermove', move);
    scene.traverse((o) => { const m = o as THREE.Mesh; m.geometry?.dispose(); (m.material as THREE.Material | undefined)?.dispose(); });
    renderer.dispose();
  };
}
