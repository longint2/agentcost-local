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

// Hold models and token counts fixed. Reprice cache reads and writes at
// each model's regular input rate. A write premium can outweigh read discounts.
function cacheEffect(rows, prices) {
  const round = typeof module === 'undefined' ? costCents : require('./budget.js').costCents;
  let actual = 0, ordinary = 0, cached = 0;
  for (const row of rows) {
    const rate = prices.get(row.model);
    const estimate = priceUsage(row,rate);
    if (estimate === null) return null;
    actual += estimate;
    cached += row.read + row.write;
    ordinary += ((row.input + row.read + row.write) * rate.input
      + row.output * rate.output) / 1e6;
  }
  const current = round(actual), baseline = round(ordinary);
  if (!cached || ![current,baseline].every(Number.isSafeInteger)) return null;
  return {current,baseline,delta:current-baseline};
}

if (typeof module !== 'undefined') module.exports = {priceUsage, compareRates, cacheEffect};
