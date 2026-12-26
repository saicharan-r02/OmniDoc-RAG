import test from "node:test";
import assert from "node:assert/strict";
import { replay } from "../src/lib/life.js";

test("replay adds, updates and removes rows", () => {
  const spec = { rows: [["1", "Tea"]], actions: [{ op: "add", row: ["2", "Coffee"] }, { op: "update", row: ["1", "Chai"] }, { op: "remove", keys: ["2"] }] };
  assert.deepEqual(replay(spec, [0, 1]).map((r) => r.tag), ["update", ""]);
  assert.equal(replay(spec, [0, 1, 2])[1].tag, "remove");
});
