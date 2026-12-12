'use strict';

// Rows already use local or UTC calendar dates. Work on those labels directly,
// so browser timezone and daylight-saving changes cannot move the boundary.
function compareWeeks(rows, lastDay, dimension) {
  const at = offset => new Date(Date.parse(lastDay) + offset * 86400000)
    .toISOString().slice(0, 10);
  const makeWindow = (start, end) => ({start, end, dates:new Set(), tokens:0, uncertain:0});
  const recent = makeWindow(at(-6), lastDay);
  const prior = makeWindow(at(-13), at(-7));
  const byName = new Map();

  for (const row of rows) {
    if (row.day < prior.start || row.day > lastDay) continue;
    const period = row.day >= recent.start ? recent : prior;
    const count = row.input + row.read + row.write + row.output;
    period.tokens += count;
    period.dates.add(row.day);
    if (row.project === 'Uncertain origin') period.uncertain += count;

    const name = row[dimension];
    if (!byName.has(name)) byName.set(name, {name, recent:null, prior:null});
    const bucket = byName.get(name);
    const key = period === recent ? 'recent' : 'prior';
    bucket[key] = (bucket[key] ?? 0) + count;
  }

  function summarize(period) {
    const days = period.dates.size;
    return {start:period.start, end:period.end, days, uncertain:period.uncertain,
      tokens:days ? period.tokens : null};
  }

  const both = recent.dates.size > 0 && prior.dates.size > 0;
  const full = recent.dates.size === 7 && prior.dates.size === 7;
  const delta = both ? recent.tokens - prior.tokens : null;
  const percent = full && prior.tokens > 0 ? 100 * delta / prior.tokens : null;

  // Rank contributions to the change in recorded totals. A source seen in
  // just one period keeps a null counterpart, never a fabricated observation.
  const shifts = [];
  if (both) {
    for (const source of byName.values()) {
      const change = (source.recent ?? 0) - (source.prior ?? 0);
      if (change) shifts.push({...source, change});
    }
    shifts.sort((a, b) => Math.abs(b.change) - Math.abs(a.change)
      || a.name.localeCompare(b.name, 'en'));
  }
  return {recent:summarize(recent), prior:summarize(prior), delta, percent, shifts};
}

if (typeof module !== 'undefined') module.exports = {compareWeeks};
