'use strict';

// Anchor each month independently, so a renewal on the 31st recovers after February.
function planCycle(asOf, renewal) {
  if (!Number.isInteger(renewal) || renewal < 1 || renewal > 31 ||
      !/^\d{4}-\d{2}-\d{2}$/.test(asOf)) return null;
  const stamp = Date.parse(asOf);
  const iso = ms => new Date(ms).toISOString().slice(0,10);
  if (!Number.isFinite(stamp) || iso(stamp)!==asOf) return null;
  const [year,month] = asOf.split('-').map(Number);
  if (year < 1000 || year > 9998) return null;
  const anchor = i => Math.min(Date.UTC(year,i,renewal), Date.UTC(year,i+1,0));
  const m = anchor(month-1) > stamp ? month-2 : month-1;
  return {start:iso(anchor(m)),end:iso(anchor(m+1)-86400000)};
}

function subscriptionValue(rows, prices, settings, stats={}) {
  const price = typeof module==='undefined' ? priceUsage : require('./pricing.js').priceUsage;
  const round = typeof module==='undefined' ? costCents : require('./budget.js').costCents;
  const {fee,extra,seats,annual,tool,start,end} = settings;
  const valid = n=>Number.isSafeInteger(n) && n>=0;
  if (![fee,extra,seats].every(valid) || !seats || !valid(fee*seats) || !start || !end || start>end) return null;
  const spend = Math.round(fee*seats/(annual?12:1))+extra;
  if (!valid(spend)) return null;
  let tokens=0, subtotal=0, missing=0, uncertain=false;
  const days = new Set();
  for (const row of rows) {
    if ((tool && row.tool!==tool) || row.day<start || row.day>end) continue;
    days.add(row.day);
    tokens += row.input+row.read+row.write+row.output;
    const value=price(row,prices.get(row.model));
    if (value===null) missing++;
    else subtotal+=value;
    if (row.project==='Uncertain origin') uncertain=true;
  }
  const cents=round(subtotal);
  const api=days.size && !missing && valid(cents) ? cents : null;
  const skipped=Boolean(stats.invalid || stats.unreadable);
  const reliable=api!==null && !uncertain && !skipped;
  return {api,spend,tokens,missing,days:days.size,uncertain,skipped,
    difference:reliable ? api-spend : null, multiple:reliable && spend ? api/spend : null};
}

if (typeof module!=='undefined') module.exports={planCycle,subscriptionValue};
