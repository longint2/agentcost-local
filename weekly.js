'use strict';

// Rows already use local or UTC calendar dates. Work on those labels directly,
// so browser timezone and daylight-saving changes cannot move the boundary.
function compareWeeks(rows, lastDay, dimension, usd = false) {
  const round = typeof module === 'undefined' ? costCents : require('./budget.js').costCents;
  const at = offset => new Date(Date.parse(lastDay) + offset * 86400000)
    .toISOString().slice(0, 10);
  const makeWindow = (start, end) => ({start, end, dates:new Set(), total:0, uncertain:0});
  const recent = makeWindow(at(-6), lastDay);
  const prior = makeWindow(at(-13), at(-7));
  const byName = new Map();

  for (const row of rows) {
    if (row.day < prior.start || row.day > lastDay) continue;
    const period = row.day >= recent.start ? recent : prior;
    const count = row.input + row.read + row.write + row.output;
    // Unknown rates invalidate that whole USD window, even when it falls
    // outside the visible chart. Never subtract a partial priced subtotal.
    const value = !usd ? count : Number.isFinite(row.cost) && row.cost >= 0 ? row.cost : NaN;
    period.total += value;
    period.dates.add(row.day);
    if (row.project === 'Uncertain origin') period.uncertain += count;
    const name = row[dimension];
    if (!byName.has(name)) byName.set(name, {name, recent:null, prior:null});
    const bucket = byName.get(name);
    const key = period === recent ? 'recent' : 'prior';
    bucket[key] = (bucket[key] ?? 0) + value;
  }

  // Round once per period (and independently per source), then compare
  // displayed amounts in integer cents. Free usage and missing data differ.
  function amount(value) {
    if (value === null || !usd) return value;
    const cents = round(value);
    return Number.isSafeInteger(cents) ? cents : null;
  }
  const unit = usd ? 'cents' : 'tokens';
  function summarize(period) {
    const days = period.dates.size;
    return {start:period.start, end:period.end, days, uncertain:period.uncertain,
      [unit]:days ? amount(period.total) : null};
  }
  const a = summarize(recent), b = summarize(prior);
  const both = a[unit] !== null && b[unit] !== null;
  const delta = both ? a[unit] - b[unit] : null;
  const percent = both && a.days === 7 && b.days === 7 && b[unit] > 0
    ? 100 * delta / b[unit] : null;
  const shifts = [];
  if (both) {
    for (const {name, recent, prior} of byName.values()) {
      const after = amount(recent), before = amount(prior);
      const change = (after ?? 0) - (before ?? 0);
      if (change) shifts.push({name, recent:after, prior:before, change});
    }
    shifts.sort((a, b) => Math.abs(b.change) - Math.abs(a.change)
      || a.name.localeCompare(b.name, 'en'));
  }
  return {recent:a, prior:b, delta, percent, shifts};
}

if (typeof module !== 'undefined') module.exports = {compareWeeks};
