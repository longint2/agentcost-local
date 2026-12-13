'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {parseBudget, checkBudget} = require('./budget.js');

const usage = (cost, day='2026-12-12', project='sample') => ({day, cost, project});
const evaluate = (...costs) => checkBudget(1000, costs.map(n => usage(n)), 1);

test('parse positive USD amounts as cents, rejecting ambiguous input', () => {
  for (const [text, expected] of [['50',5000],[' 50.10 ',5010],['.05',5],['0.1',10],['001',100]]) {
    assert.equal(parseBudget(text), expected);
  }
  for (const text of ['', '0', '0.00', '-1', 'NaN', '1.234', '$10', '50,00', '1e2', 'Infinity',
    '90071992547409.92']) assert.equal(parseBudget(text), null, text);
  for (const limit of [null, NaN, 0, -12, 1.5]) assert.throws(()=>checkBudget(limit, [], 1), RangeError);
});

test('80%, 100%, and overspend boundaries are inclusive and distinct', () => {
  const check = (amount, expectedState, centsLeft) => {
    const result = evaluate(amount);
    assert.equal(result.state, expectedState);
    assert.equal(result.remaining, centsLeft);
  };
  check(0,'below',1000);
  check(7.99,'below',201);
  check(8,'near',200);
  check(9.99,'near',1);
  check(10,'reached',0);
  check(10.01,'over',-1);
});

test('sum estimates before rounding, including tiny amounts and decimal ties', () => {
  assert.equal(evaluate(.004, .004, .004).cents, 1);
  assert.equal(evaluate(1.005).cents, 101);
  assert.equal(evaluate(.00001).underCent, true);
  assert.equal(checkBudget(30,[usage(.1),usage(.2)],1).state, 'reached');
});

test('no matching records, unpriced usage and explicit zero costs stay distinct', () => {
  assert.equal(evaluate().state, 'unknown');
  assert.deepEqual(evaluate().gaps, ['empty']);
  assert.equal(evaluate(null).cents, null);
  assert.equal(evaluate(null).ratio, null);
  assert.equal(evaluate(0).cents, 0);
  assert.equal(evaluate(0,null).remaining, null);
});

test('partially priced rows never imply a positive balance but still show a warning', () => {
  for (const [amount,state,balance] of [[6,'partial',null],[8,'near',null],
    [10,'reached',0],[12,'over',-200]]) {
    const result = evaluate(null,amount);
    assert.equal(result.state, state);
    assert.equal(result.remaining, balance);
    assert.deepEqual(result.gaps, ['rates']);
  }
});

test('date coverage counts distinct dates and cannot be inferred from repeated rows', () => {
  const rows = [usage(2),usage(1)];
  const partial = checkBudget(1000,rows,2);
  assert.deepEqual(partial.gaps,['dates']);
  assert.equal(partial.days,1);
  assert.equal(partial.remaining,null);
  rows.push(usage(1,'2026-12-11'));
  assert.equal(checkBudget(1000,rows,2).remaining,600);
});

test('scan anomalies and uncertain usage suppress a positive balance', () => {
  for (const key of ['invalid','no_usage','unreadable']) {
    const result = checkBudget(1000,[usage(4)],1,{[key]:1});
    assert.deepEqual(result.gaps, ['scan']);
    assert.equal(result.remaining,null);
  }
  const dubious = checkBudget(1000,[usage(1,'2026-12-10','Uncertain origin')],1);
  assert.deepEqual(dubious.gaps,['uncertain']);
  assert.equal(dubious.remaining,null);
  assert.equal(checkBudget(1000,[usage(4)],1,{duplicates:3,replayed:1}).remaining,600);
});

test('invalid and out-of-range estimates are unavailable', () => {
  for (const cost of [-1,NaN,Infinity,Number.MAX_VALUE]) {
    assert.equal(evaluate(cost).remaining,null);
    assert.equal(evaluate(cost).state,'unknown');
  }
});
