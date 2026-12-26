// Page transition: a slanted sheet covers the screen, the view changes, the sheet leaves.
export function pageTurn(change: () => void, label = '') {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return change();
  const el = document.createElement('div');
  el.className = 'turn';
  el.textContent = label;
  document.body.append(el);
  const o: KeyframeAnimationOptions = { duration: 520, easing: 'cubic-bezier(.76,0,.24,1)', fill: 'forwards' };
  const full = 'polygon(0 -15%,100% 0,100% 130%,0 115%)';
  el.animate([{ clipPath: 'polygon(0 100%,100% 115%,100% 130%,0 115%)' }, { clipPath: full }], o).onfinish = () => {
    change();
    el.animate([{ clipPath: full }, { clipPath: 'polygon(0 -15%,100% 0,100% -15%,0 -30%)' }], o).onfinish = () => el.remove();
  };
}
