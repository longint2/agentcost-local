'use strict';

// Compare recorded daily USD amounts only. Dates are calendar labels already
// assigned by the report, so offsets must not depend on the browser timezone.
function detectSpikes(rows, start, end) {
  const toCents = typeof costCents === 'function' ? costCents : require('./budget.js').costCents;
  const index = day => Date.parse(day) / 86400000;
  const first = index(start);
  const last = index(end);
  const days = new Map();

  for (const row of rows) {
    const date = index(row.day);
    if (!Number.isInteger(date) || date < first - 7 || date > last) continue;
    if (!days.has(date)) {
      days.set(date, {day:row.day, cost:0, valid:true, projects:new Map(), models:new Map()});
    }
    const entry = days.get(date);
    if (!Number.isFinite(row.cost) || row.cost < 0 || row.project === 'Uncertain origin') {
      entry.valid = false;
      continue;
    }
    entry.cost += row.cost;
    entry.projects.set(row.project, (entry.projects.get(row.project) || 0) + row.cost);
    entry.models.set(row.model, (entry.models.get(row.model) || 0) + row.cost);
  }

  // Round once after aggregating every matching row on the date.
  for (const entry of days.values()) {
    const cents = toCents(entry.cost);
    if (entry.valid && Number.isSafeInteger(cents)) entry.cents = cents;
  }

  // Resolve ties by name to keep results stable across different scan orders.
  function largest(totals) {
    let winner, highest = -1;
    for (const [name, amount] of totals) {
      if (amount > highest || (amount === highest && name < winner)) {
        winner = name;
        highest = amount;
      }
    }
    return winner;
  }

  let active = 0, checked = 0;
  const spikes = [];
  for (const [date, entry] of days) {
    if (date < first) continue;
    active++;
    const {day, cents} = entry;
    if (cents === undefined) continue;
    const history = [];
    for (let offset = 1; offset <= 7; offset++) {
      const prior = days.get(date - offset)?.cents;
      if (prior === undefined) break;
      history.push(prior);
    }
    if (history.length !== 7) continue;
    checked++;
    const baseline = history.sort((a,b) => a-b)[3];
    const excess = cents - baseline;
    // Comparing the difference avoids doubling a potentially large integer.
    if (excess >= 100 && excess >= baseline) {
      spikes.push({day, cents, baseline, excess,
        project:largest(entry.projects), model:largest(entry.models)});
    }
  }
  spikes.sort((a,b) => b.excess - a.excess || b.day.localeCompare(a.day));
  return {checked, active, spikes};
}

if (typeof module !== 'undefined') module.exports = {detectSpikes};
