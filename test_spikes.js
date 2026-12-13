'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {detectSpikes} = require('./spikes.js');

const date = offset => new Date(Date.UTC(2026, 0, 1 + offset)).toISOString().slice(0, 10);
const sample = (offset, cost, project = 'app', model = 'small') =>
  ({day:date(offset), cost, project, model});
const previous = amount => Array.from({length:7}, (_, i) => sample(i - 7, amount));
const one = rows => detectSpikes(rows, date(0), date(0));

test('the seven dates before the selection count toward the median, not the activity count', () => {
  // Seven days cross New Year. The high and low outliers do not set the median.
  const rows = [100, 10, .01, 2, 3, 1, .2].map((v, i) => sample(i - 7, v));
  rows.push(sample(-8, 40), sample(0, 4), sample(1, 500));
  assert.deepEqual(one(rows.reverse()), {
    checked:1, active:1,
    spikes:[{day:'2026-01-01', cents:400, baseline:200, excess:200,
      project:'app', model:'small'}],
  });
});

test('both thresholds are inclusive and a zero median requires one dollar', () => {
  for (const [baseline, cost, count] of [
    [0, .99, 0], [0, 1, 1],
    [.25, 1.24, 0], [.25, 1.25, 1],
    [1, 2, 1], [2, 3.99, 0], [2, 4, 1],
  ]) {
    const result = one([...previous(baseline), sample(0, cost)]);
    assert.equal(result.checked, 1);
    assert.equal(result.spikes.length, count, baseline+' to '+cost);
  }
});

test('round daily totals to cents only after summing sub-cent costs', () => {
  const rows = previous(.002);
  rows.push(...previous(.002), sample(0, .4975), sample(0, .4975));
  const {spikes} = one(rows);
  assert.equal(spikes.length, 1);
  assert.equal(spikes[0].baseline, 0);
  assert.equal(spikes[0].cents, 100);
});

test('a missing day cannot be backfilled from an older day or a duplicate sample', () => {
  const rows = previous(1).filter(r => r.day !== date(-2));
  rows.push(sample(-8, 1), sample(-1, 1), sample(0, 3));
  assert.deepEqual(one(rows), {checked:0, active:1, spikes:[]});
  assert.deepEqual(one(previous(2)), {checked:0, active:0, spikes:[]});
  assert.deepEqual(one([]), {checked:0, active:0, spikes:[]});
});

test('one invalid row invalidates the whole date and every window using it', () => {
  for (const value of [null, undefined, '2', -1, Infinity, NaN, Number.MAX_VALUE, 1e14]) {
    for (const offset of [0, -1, -7]) {
      const rows = [...previous(1), sample(0, 3), sample(offset, value)];
      assert.deepEqual(one(rows), {checked:0, active:1, spikes:[]});
    }
  }
  // Each amount fits in safe cents individually, but the daily total does not.
  assert.equal(one([...previous(1), sample(0, 5e13), sample(0, 5e13)]).checked, 0);
});

test('uncertain origin blocks the day and the next seven only', () => {
  const rows = [...previous(1), sample(0, 3, 'Uncertain origin')];
  for (let i = 1; i <= 8; i++) rows.push(sample(i, i === 8 ? 5 : 1));
  const result = detectSpikes(rows, date(0), date(8));
  assert.equal(result.active, 9);
  assert.equal(result.checked, 1);
  assert.deepEqual(result.spikes.map(s => s.day), [date(8)]);
});

test('project and model leaders are independent sums, not the largest raw record', () => {
  const rows = [...previous(1), sample(0, 2, 'core', 'x'), sample(0, 2, 'core', 'y'),
    sample(0, 3, 'cli', 'z'), sample(0, 1.5, 'web', 'z')];
  const result = one(rows);
  assert.deepEqual(result.spikes[0], {
    day:date(0), cents:850, baseline:100, excess:750, project:'core', model:'z'
  });
  assert.deepEqual(one(rows.reverse()), result);
});

test('spikes are ranked by excess, then by newest date, with deterministic leader ties', () => {
  const rows = [...previous(1), sample(0, 2, 'b', 'v'), sample(0, 2, 'a', 'u'),
    sample(1, 6), sample(2, 4)];
  const result = detectSpikes(rows, date(0), date(2));
  assert.equal(result.active, 3);
  assert.equal(result.checked, 3);
  assert.deepEqual(result.spikes.map(s => s.excess), [500, 300, 300]);
  assert.deepEqual(result.spikes.map(s => s.day), [date(1), date(2), date(0)]);
  assert.equal(result.spikes[2].project, 'a');
  assert.equal(result.spikes[2].model, 'u');
});

test('rolling windows cross leap day and use calendar dates in any browser timezone', () => {
  const rows = ['23','24','25','26','27','28','29'].map(day => ({
    ...sample(0, 1), day:'2024-02-'+day
  }));
  rows.push({...sample(0, 3), day:'2024-03-01'});
  const full = detectSpikes(rows, '2024-03-01', '2024-03-01');
  assert.equal(full.spikes.length, 1);
  rows.splice(6, 1);
  assert.equal(detectSpikes(rows, '2024-03-01', '2024-03-01').checked, 0);
});
