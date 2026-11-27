"use strict";

const assert = require("node:assert/strict");
const { summarySlices } = require("../recorder_history/web/summary.js");

assert.deepEqual(summarySlices([], "logical_bytes"), []);
assert.deepEqual(summarySlices([{ entity: "sensor.zero", logical_bytes: 0 }], "logical_bytes"), []);
const entities = [
  { entity: "sensor.large", logical_bytes: 98, stored_bytes: 1 },
  { entity: "sensor.exact", logical_bytes: 1, stored_bytes: 98 },
  { entity: "sensor.small", logical_bytes: 1, stored_bytes: 1 },
];
assert.deepEqual(summarySlices(entities, "logical_bytes"), [
  { entity: "sensor.large", value: 98 }, { entity: null, value: 2 },
]);
assert.deepEqual(summarySlices(entities, "stored_bytes"), [
  { entity: "sensor.exact", value: 98 }, { entity: null, value: 2 },
]);
assert.deepEqual(summarySlices([
  { entity: "sensor.a", logical_bytes: 98.99 },
  { entity: "sensor.b", logical_bytes: 1.01 },
], "logical_bytes").map((row) => row.entity), ["sensor.a", "sensor.b"]);
