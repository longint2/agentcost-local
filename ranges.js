'use strict';

// Input dates are already local or UTC calendar days. Use UTC arithmetic so
// crossing a daylight saving boundary never changes the number of columns.
function shiftDay(day, count) {
  return new Date(Date.parse(day) + count * 86400000).toISOString().slice(0, 10);
}

function selectRange(snapshot, first, last) {
  if (first > last || first < snapshot.earliest || last > snapshot.last)
    throw new RangeError('Dates outside report');
  const entries = Object.entries(snapshot.history).filter(([day]) => day >= first && day <= last);
  const custom = first !== snapshot.first || last !== snapshot.last;
  const days = 1 + (Date.parse(last) - Date.parse(first)) / 86400000;
  const counts = {input:0, read:0, write:0, output:0};
  const costs = {...counts};
  const unknown = new Set();
  let tokens = 0, subtotal = 0, hasPrice = false, overflow = false;
  let incomplete = Boolean(snapshot.incomplete);
  for (const [, item] of entries) {
    for (const v of Object.values(item.usage)) tokens += v;
    if (snapshot.shared) continue;
    for (const k of Object.keys(counts)) {
      counts[k] += item.counts[k];
      costs[k] += item.costs?.[k] || 0;
    }
    for (const id of item.missing || []) unknown.add(id);
    if (item.overflow) overflow = true;
    if (item.uncertain) incomplete = true;
    if (item.amounts) {
      hasPrice = true;
      for (const v of Object.values(item.amounts)) subtotal += v;
    }
  }
  const usable = hasPrice && !overflow && subtotal < Number.MAX_SAFE_INTEGER / 100;
  const priced = usable && !unknown.size;
  const tools = snapshot.byTool
    ? [...new Set(entries.flatMap(([,item]) => Object.keys(item.usage)))]
    : snapshot.tools;
  // Keep the graph readable across long periods without rounding daily charges.
  const step = days <= 31 ? 1 : days <= 217 ? 7 : Math.ceil(days / 31);
  const dates = Array.from({length:Math.ceil(days / step)}, (_, i) => shiftDay(first, i * step));
  const daily = Object.create(null);
  const volumes = Object.create(null);
  const estimates = Object.create(null);
  const unpriced = Object.create(null);
  let missingTokens = 0;
  for (const [day, item] of entries) {
    const index = Math.floor((Date.parse(day) - Date.parse(first)) / (86400000 * step));
    const key = dates[index];
    const group = daily[key] || (daily[key] = Object.create(null));
    const volume = volumes[key] || (volumes[key] = Object.create(null));
    if (!priced && usable) {
      const costs = estimates[key] || (estimates[key] = Object.create(null));
      const absent = unpriced[key] || (unpriced[key] = Object.create(null));
      for (const [name, value] of Object.entries(item.amounts || {}))
        costs[name] = (costs[name] || 0) + value;
      for (const [name, count] of Object.entries(item.unpriced || {})) {
        absent[name] = (absent[name] || 0) + count;
        missingTokens += count;
      }
    }
    for (const [name, count] of Object.entries(item.usage))
      volume[name] = (volume[name] || 0) + count;
    for (const [name, value] of Object.entries(priced ? item.amounts : item.usage))
      group[name] = (group[name] || 0) + value;
  }
  return {first, last, tools, custom, dates, step, daily, counts, costs, tokens,
    priced, incomplete, missing:unknown.size, subtotal:usable ? subtotal : null,
    volumes, estimates, unpriced, missingTokens, antigravity:entries.some(([,item])=>item.antigravity),
    empty:!entries.length, byTool:snapshot.byTool, shared:snapshot.shared,
    utc:snapshot.utc, demo:snapshot.demo, skipped:snapshot.skipped};
}

if (typeof module !== 'undefined') module.exports = {shiftDay, selectRange};
