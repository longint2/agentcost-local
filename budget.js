'use strict';

// Parse text directly so blank inputs, exponents and fractional cents cannot
// silently turn into valid budgets. User-entered USD amounts are exact cents.
function parseBudget(text) {
  const value = text.trim();
  if (!/^(?:\d+(?:\.\d{1,2})?|\.\d{1,2})$/.test(value)) return null;
  const [whole, fraction = ''] = value.split('.');
  const cents = Number(whole + fraction.padEnd(2,'0'));
  return Number.isSafeInteger(cents) && cents > 0 ? cents : null;
}

// Compare at display precision, after summing all records in the selection.
function costCents(total) {
  return Math.round((total + Number.EPSILON * total) * 100);
}

// Classify only the selected snapshot. Do not infer prices, zero activity,
// or a future bill. A partial subtotal can still cross a threshold.
function checkBudget(limit, rows, days, stats = {}) {
  if (!Number.isSafeInteger(limit) || limit <= 0) throw new RangeError('Invalid budget');
  const active = new Set();
  const gaps = new Set();
  let total = 0;
  let priced = 0;
  let uncertain = false;
  for (const row of rows) {
    active.add(row.day);
    if (row.project === 'Uncertain origin') uncertain = true;
    if (Number.isFinite(row.cost) && row.cost >= 0) {
      total += row.cost;
      priced++;
    }
  }
  if (rows.length === 0) gaps.add('empty');
  else {
    if (priced !== rows.length) gaps.add('rates');
    if (active.size < days) gaps.add('dates');
    if (stats.invalid || stats.unreadable || stats.no_usage) gaps.add('scan');
    if (uncertain) gaps.add('uncertain');
  }
  const complete = gaps.size === 0;
  const rounded = costCents(total);
  const cents = priced && Number.isSafeInteger(rounded) ? rounded : null;
  if (priced && cents === null) gaps.add('range');
  const remaining = cents !== null && (complete || cents >= limit) ? limit - cents : null;
  const ratio = cents === null ? null : cents / limit;
  const state = cents === null ? 'unknown' : cents > limit ? 'over'
    : cents === limit ? 'reached' : ratio >= 0.8 ? 'near'
    : complete ? 'below' : 'partial';
  return {state, cents, remaining, ratio, gaps:[...gaps], days:active.size,
    underCent:total > 0 && cents === 0};
}

if (typeof module !== 'undefined') module.exports = {parseBudget,checkBudget,costCents};
