'use strict';

function priceUsage(usage, rate) {
  if (!rate) return null;
  const cost = (usage.input * rate.input + usage.read * rate.read
    + usage.write * rate.write + usage.output * rate.output) / 1e6;
  return Number.isFinite(cost) && cost >= 0 ? cost : null;
}

// Reprice exactly the same four token counts at each configured rate.
// Do not mutate the original rows, applied rates or budget.
function compareRates(usage, prices, current) {
  const round = typeof module === 'undefined' ? costCents : require('./budget.js').costCents;
  const baseline = current === null ? null : round(current);
  const scenarios = [];
  for (const [model, rate] of prices) {
    const cost = priceUsage(usage,rate);
    if (cost === null) continue;
    const cents = round(cost);
    if (!Number.isSafeInteger(cents)) continue;
    const delta = Number.isSafeInteger(baseline) ? cents - baseline : null;
    scenarios.push({model,cost,delta});
  }
  return scenarios.sort((a,b) => a.cost - b.cost || a.model.localeCompare(b.model,'en'));
}

if (typeof module !== 'undefined') module.exports = {priceUsage, compareRates};
