// Replay the tapped actions over the starting rows.
export function replay(spec, taps) {
  let rows = spec.rows.map((cells) => ({ cells, tag: "" }));
  for (const i of taps) {
    const a = spec.actions[i];
    rows = rows.filter((r) => r.tag !== "remove").map((r) => ({ cells: r.cells, tag: "" }));
    if (a.op === "add" || a.op === "update") {
      const at = rows.findIndex((r) => r.cells[0] === a.row[0]);
      if (at < 0) rows.push({ cells: a.row, tag: "add" });
      else rows[at] = { cells: a.row, tag: "update" };
    } else rows = rows.map((r) => (a.keys.includes(r.cells[0]) ? { ...r, tag: a.op } : r));
  }
  return rows;
}
