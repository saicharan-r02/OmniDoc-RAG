export function runIntro(name: string) {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  try { if (sessionStorage.getItem('intro')) return; sessionStorage.setItem('intro', '1'); } catch { /* Storage is unavailable. */ }
  const el = document.createElement('div');
  el.className = 'intro';
  el.setAttribute('aria-hidden', 'true');
  el.innerHTML = `<b>${[...name].map((c, i) => `<i style="--i:${i}">${c}</i>`).join('')}</b><span>0</span>`;
  document.body.append(el);
  const n = el.querySelector('span')!, t0 = performance.now();
  const tick = (t: number) => {
    const p = Math.min(Math.max((t - t0) / 1300, 0), 1);
    n.textContent = String(Math.round((1 - (1 - p) ** 3) * 100));
    if (p < 1) return void requestAnimationFrame(tick);
    el.classList.add('out');
    setTimeout(() => el.remove(), 900);
  };
  requestAnimationFrame(tick);
}
