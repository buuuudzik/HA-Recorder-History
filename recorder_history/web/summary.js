"use strict";

function summarySlices(entities, field) {
  const sorted = [...entities].sort((a, b) => b[field] - a[field] || a.entity.localeCompare(b.entity));
  const total = sorted.reduce((sum, row) => sum + row[field], 0);
  if (!total) return [];
  const slices = sorted.filter((row) => row[field] / total > 0.01)
    .map((row) => ({ entity: row.entity, value: row[field] }));
  const other = sorted.filter((row) => row[field] / total <= 0.01)
    .reduce((sum, row) => sum + row[field], 0);
  if (other > 0) slices.push({ entity: null, value: other });
  return slices;
}

if (typeof module !== "undefined") module.exports = { summarySlices };
