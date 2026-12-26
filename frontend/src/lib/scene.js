// Turns a scene spec into steps. Queue and shelf steps are computed here, so the sums are always right.
export function frames(s) {
  const out = [];
  if (s.type === "queue") {
    const all = s.people.map((p) => ({ ...p, left: p.need }));
    const line = [...all], bars = [], end = {};
    let time = 0;
    if (s.policy === "sjf") line.sort((a, b) => a.need - b.need);
    while (line.length) {
      const p = line.shift(), len = s.policy === "rr" ? Math.min(s.quantum, p.left) : p.left;
      p.left -= len;
      if (p.left) line.push(p);
      end[p.name] = time += len;
      bars.push({ name: p.name, len, hue: all.indexOf(p) * 67 });
      out.push({ now: { ...p }, bars: [...bars], waiting: line.map((w) => ({ ...w })), say: `${p.name} is served for ${len} min${p.left ? ", then rejoins the line" : " and leaves"}.` });
    }
    const wait = s.people.reduce((sum, p) => sum + end[p.name] - p.need, 0) / s.people.length;
    out[out.length - 1].say += ` Average wait: ${wait.toFixed(1)} min.`;
  } else if (s.type === "shelf") {
    const order = s.values.map((_, i) => i), at = (p) => s.values[order[p]];
    const add = (say, hot = [], dim = []) => out.push({ order: [...order], hot, dim, say });
    if (s.task === "find") {
      order.sort((a, b) => s.values[a] - s.values[b]);
      let low = 0, high = order.length - 1, found = false;
      add(`The books are in order. Find number ${s.target}.`);
      while (!found && low <= high) {
        const mid = (low + high) >> 1, value = at(mid), dim = order.map((_, p) => p).filter((p) => p < low || p > high);
        found = value === s.target;
        add(found ? `The middle book is ${value}. Found it.` : `The middle book is ${value}: too ${value < s.target ? "small" : "big"}, so drop that half.`, [mid], dim);
        if (value < s.target) low = mid + 1; else high = mid - 1;
      }
      if (!found) add("It is not on the shelf.");
    } else {
      add("Compare two neighbours. Swap them if the left one is bigger.");
      for (let end = order.length - 1; end > 0; end--) for (let j = 0; j < end; j++) {
        const a = at(j), b = at(j + 1);
        if (a > b) [order[j], order[j + 1]] = [order[j + 1], order[j]];
        add(a > b ? `${a} is bigger than ${b}: swap.` : `${a} and ${b} are already in order.`, [j, j + 1]);
      }
      add("Every book is in its place.");
    }
  } else out.push(...s.steps);
  return out.map((f, n) => ({ ...f, n }));
}
