'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {selectRange,shiftDay} = require('./ranges.js');
const html = readFileSync(join(__dirname,'demo.html'),'utf8');
const demo = JSON.parse(html.match(/type="application\/json">(.+)<\/script>/)[1]);
const sum = row => Object.values(row).reduce((a,b)=>a+b,0);

test('inclusive cross-month range reconciles to the full demo and adjacent ranges',()=>{
  const all = selectRange(demo,demo.earliest,demo.last);
  const nov = selectRange(demo,demo.earliest,'2026-11-30');
  const dec = selectRange(demo,demo.first,demo.last);
  assert.equal(all.tokens,nov.tokens+dec.tokens);
  assert.equal(all.dates.length,30);
  assert.equal(sum(all.costs).toFixed(2),'45.50');
  assert.equal(sum(dec.costs).toFixed(2),'17.28');
  assert.equal(dec.custom,false);
  assert.equal(all.custom,true);
  for(const key of Object.keys(all.counts)){
    assert.equal(all.counts[key],nov.counts[key]+dec.counts[key]);
    assert.ok(Math.abs(all.costs[key]-nov.costs[key]-dec.costs[key])<1e-8);
  }
});

test('one day, trailing week, invalid ranges and missing days',()=>{
  const spike=selectRange(demo,'2026-12-02','2026-12-02');
  assert.equal(spike.dates.length,1);
  assert.equal(sum(spike.costs).toFixed(2),'4.30');
  assert.equal(sum(selectRange(demo,shiftDay(demo.last,-6),demo.last).costs).toFixed(2),'6.93');
  assert.throws(()=>selectRange(demo,demo.last,demo.first), RangeError);
  assert.throws(()=>selectRange(demo,'2025-01-01',demo.first), RangeError);
  const gap={...demo,history:{[demo.first]:demo.history[demo.first]}};
  assert.equal(selectRange(gap,demo.last,demo.last).empty,true);
});

test('missing rates and uncertain origins apply only to selected dates',()=>{
  const day=demo.history[demo.first], second='2026-12-02';
  const bad={usage:{Test:1000},counts:{input:1000,output:0,read:0,write:0},missing:[1],unpriced:{Test:1000},uncertain:true};
  const view={...demo,history:{[demo.first]:day,[second]:bad,'2026-12-03':bad}};
  const partial=selectRange(view,demo.first,demo.last);
  assert.equal(partial.priced,false);
  assert.equal(partial.incomplete,true);
  assert.equal(partial.missing,1);
  assert.equal(partial.missingTokens,2000);
  assert.equal(partial.unpriced[second].Test,1000);
  assert.equal(sum(partial.estimates[demo.first]),sum(day.amounts));
  assert.equal(partial.tokens,sum(day.usage)+2000);
  assert.equal(partial.subtotal,sum(day.amounts));
  assert.equal(sum(partial.daily[demo.first]),sum(day.usage));
  const clean=selectRange(view,demo.first,demo.first);
  assert.equal(clean.incomplete,false);
  assert.equal(clean.priced,true);
});

test('leap day, daylight saving, sparse multi-year charts and shared data',()=>{
  assert.equal(shiftDay('2024-03-01',-1),'2024-02-29');
  assert.equal(shiftDay('2025-03-09',1),'2025-03-10');
  const first='2024-02-29', last='2026-12-31';
  const view=selectRange({first,earliest:first,last,byTool:true,shared:true,
    history:{[first]:{usage:{T:1}},[last]:{usage:{T:5}}}},first,last);
  assert.ok(view.dates.length<=31);
  assert.equal(view.tokens,6);
  assert.equal(view.daily[view.dates.at(-1)].T,5);
  assert.equal(view.priced,false);
});
