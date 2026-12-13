'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {compareWeeks} = require('./weekly.js');

const day = n => new Date(Date.UTC(2025, 11, 25 + n)).toISOString().slice(0, 10);
const end = day(13);
function sample(n, input, props = {}) {
  return {day:day(n), input, read:0, write:0, output:0, model:'example',
    tool:'Codex', project:'alpha', calls:1, cost:null, ...props};
}
const days = (before, after) => Array.from({length:14}, (_, n) =>
  sample(n, n < 7 ? before : after));

test('two inclusive calendar windows cross the year and exclude adjacent rows', () => {
  const rows = [...days(10, 15), sample(-1, 300), sample(14, 400)];
  const result = compareWeeks(rows.reverse(), end, 'project');
  assert.deepEqual(result.prior, {start:'2025-12-25', end:'2025-12-31', days:7, tokens:70, uncertain:0});
  assert.deepEqual(result.recent, {start:'2026-01-01', end:'2026-01-07', days:7, tokens:105, uncertain:0});
  assert.equal(result.delta, 35);
  assert.equal(result.percent, 50);
});

test('four token categories counted once, irrespective of rates or call count', () => {
  const rows = [...days(1, 1), sample(7, 1, {read:2,write:3,output:4,calls:50,cost:1000})];
  const result = compareWeeks(rows, end, 'project');
  assert.equal(result.delta, 10);
  assert.equal(result.recent.days, 7);
});

test('incomplete periods compare only logged totals, with no percentage', () => {
  const rows = days(10, 10).filter(r => r.day !== day(4));
  rows.push(sample(9, 50));
  const {prior, recent, delta, percent} = compareWeeks(rows, end, 'project');
  assert.equal(prior.days, 6);
  assert.equal(recent.days, 7);
  assert.equal(delta, 60);
  assert.equal(percent, null);
});

test('an absent window is unknown, even if the filtered rows end weeks earlier', () => {
  for (const rows of [[], [sample(-15, 70)], [sample(0, 20)], [sample(10, 21)]]) {
    const result = compareWeeks(rows, end, 'project');
    assert.equal(result.delta, null);
    assert.equal(result.percent, null);
    assert.deepEqual(result.shifts, []);
    assert.ok(result.recent.tokens === null || result.prior.tokens === null);
  }
});

test('zero baseline, complete drop, and flat totals remain distinct', () => {
  const rise = compareWeeks(days(0, 4), end, 'project');
  assert.equal(rise.delta, 28);
  assert.equal(rise.percent, null);
  assert.equal(compareWeeks(days(5, 0), end, 'model').percent, -100);
  const flat = compareWeeks(days(8, 8), end, 'tool');
  assert.equal(flat.delta, 0);
  assert.equal(flat.percent, 0);
  assert.deepEqual(flat.shifts, []);
});

test('new and prior-only sources retain missing observations and reconcile to the delta', () => {
  const rows = [...days(10, 9), sample(0, 22, {project:'old'}), sample(10, 33, {project:'new'})];
  const result = compareWeeks(rows, end, 'project');
  assert.deepEqual(result.shifts, [
    {name:'new', recent:33, prior:null, change:33},
    {name:'old', recent:null, prior:22, change:-22},
    {name:'alpha', recent:63, prior:70, change:-7},
  ]);
  assert.equal(result.shifts.reduce((n,x) => n + x.change, 0), result.delta);
});

test('uncertain tokens from either period remain visible when grouped by model', () => {
  const rows = [...days(7, 5), sample(0, 8, {project:'Uncertain origin', model:'m'}),
    sample(13, 17, {project:'Uncertain origin',model:'m'})];
  const result = compareWeeks(rows, end, 'model');
  assert.equal(result.prior.uncertain, 8);
  assert.equal(result.recent.uncertain, 17);
  assert.deepEqual(result.shifts.map(x => [x.name, x.change]), [['example', -14], ['m', 9]]);
});

test('reduced reports can compare tools without adding project, model or price data', () => {
  const rows = days(2, 4).map((row, i) => ({
    ...row, project:'Hidden', model:'Hidden', tool:i < 7 ? 'Codex' : 'Claude Code'
  }));
  const result = compareWeeks(rows, end, 'tool');
  assert.deepEqual(result.shifts.map(x => x.name), ['Claude Code', 'Codex']);
  assert.doesNotMatch(JSON.stringify(result), /Hidden|model|project|cost/);
});

const costWeeks = (before, after) => days(1,1).map((r,i) => ({...r,cost:i<7 ? before : after}));

test('USD compares period totals after rounding, not rounded rows', () => {
  const rows = costWeeks(.004, .006);
  const result = compareWeeks(rows,end,'project',true);
  assert.equal(result.prior.cents,3);
  assert.equal(result.recent.cents,4);
  assert.equal(result.delta,1);
  assert.equal(result.percent,100/3);
  assert.deepEqual(result.shifts,[{name:'alpha',prior:3,recent:4,change:1}]);
  assert.equal(compareWeeks(rows,end,'project').delta,0);
});

test('USD does not compare an unpriced or unsafe week to a priced week', () => {
  for (const cost of [null,undefined,-1,NaN,Infinity,1e15]) {
    const rows = costWeeks(1,2);
    rows.push(sample(1,1,{cost}));
    const r = compareWeeks(rows,end,'project',true);
    assert.equal(r.prior.cents,null);
    assert.equal(r.recent.cents,1400);
    assert.equal(r.delta,null);
    assert.equal(r.percent,null);
    assert.deepEqual(r.shifts,[]);
    assert.equal(compareWeeks(rows,end,'project').delta,-1);
  }
});

test('USD changes rank by cost, keep zero prices and identify one-sided sources', () => {
  const rows = [...costWeeks(0,0),sample(0,9,{cost:1,model:'old'}),
    sample(10,2,{cost:5,model:'new'}),sample(-1,8)];
  const {delta,percent,shifts} = compareWeeks(rows,end,'model',true);
  assert.equal(delta,400);
  assert.equal(percent,400);
  assert.deepEqual(shifts,[{name:'new',recent:500,prior:null,change:500},
    {name:'old',recent:null,prior:100,change:-100}]);
  assert.equal(compareWeeks(costWeeks(0,1),end,'tool',true).percent,null);
});

test('USD reports matching days and uncertain tokens without inferring missing activity', () => {
  const rows = costWeeks(1,2).slice(1);
  rows[0].project = 'Uncertain origin';
  const r = compareWeeks(rows,end,'tool',true);
  assert.equal(r.prior.days,6);
  assert.equal(r.prior.uncertain,1);
  assert.equal(r.delta,800);
  assert.equal(r.percent,null);
  assert.equal(compareWeeks(rows.slice(-7),end,'tool',true).delta,null);
});
