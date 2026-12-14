'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {priceUsage,compareRates,cacheEffect} = require('./pricing.js');

const usage = Object.freeze({input:1e6,read:2e6,write:3e6,output:4e6});
const rate = Object.freeze({input:1,read:.1,write:1.5,output:3});
const free = {input:0,read:0,write:0,output:0};

test('price all four categories, keeping unknown and free distinct', () => {
  assert.equal(priceUsage(usage,rate),17.7);
  assert.equal(priceUsage(usage,free),0);
  assert.equal(priceUsage(usage,undefined),null);
  assert.equal(priceUsage(usage,{input:1}),null);
  assert.equal(priceUsage(usage,{...rate,input:1e308}),null);
});

test('same workload comparison is sorted by quote with stable ties', () => {
  const rates = new Map([['b',rate],['a',rate],['free',free]]);
  assert.deepEqual(compareRates(usage,rates,12.50),[
    {model:'free',cost:0,delta:-1250},
    {model:'a',cost:17.7,delta:520},
    {model:'b',cost:17.7,delta:520},
  ]);
  assert.deepEqual([...rates.keys()],['b','a','free']);
});

test('without full pricing show only hypothetical amounts, never savings', () => {
  const rates = new Map([['free',free],['unknown',null],['huge',{...rate,input:1e15}]]);
  assert.deepEqual(compareRates(usage,rates,null),[{model:'free',cost:0,delta:null}]);
  assert.deepEqual(compareRates(usage,new Map(),0),[]);
});

test('compare prices in displayed cents and preserve a zero baseline', () => {
  const rates = new Map([['a',{...free,input:1.005}]]);
  assert.equal(compareRates(usage,rates,0)[0].delta,101);
  assert.equal(compareRates(usage,rates,1.009)[0].delta,0);
});

test('default demo shows only the latest month with no account assumptions', () => {
  const {readFileSync} = require('node:fs');
  const {join} = require('node:path');
  const {costCents} = require('./budget.js');
  const html = readFileSync(join(__dirname,'demo.html'),'utf8');
  const data = JSON.parse(html.match(/type="application\/json">(.+)<\/script>/)[1]);
  assert.equal(data.first,'2026-12-01');
  assert.equal(data.last,'2026-12-12');
  assert.equal(data.fee,null);
  const {selectRange}=require('./ranges.js');
  const view=selectRange(data,data.first,data.last);
  assert.equal(costCents(Object.values(view.costs).reduce((a,b)=>a+b)),1728);
  assert.equal(view.tokens,Object.values(view.counts).reduce((a,b)=>a+b));
});

test('the detailed demo reproduces the documented USD walkthrough', t => {
  const {readFileSync} = require('node:fs');
  const {join} = require('node:path');
  const {costCents} = require('./budget.js');
  const {detectSpikes} = require('./spikes.js');
  const {compareWeeks} = require('./weekly.js');
  const {mkdtempSync,rmSync} = require('node:fs');
  const {execFileSync} = require('node:child_process');
  const dir = mkdtempSync(join(require('node:os').tmpdir(),'agentcost-test-'));
  t.after(()=>rmSync(dir,{recursive:true}));
  const file = join(dir,'detailed.html');
  const python = process.env.PYTHON || (process.platform==='win32'?'python':'python3');
  execFileSync(python,['-B',join(__dirname,'agentcost.py'),'--demo','--detailed','-o',file]);
  const html = readFileSync(file,'utf8');
  const data = JSON.parse(html.match(/^const data = (.+);$/m)[1]);
  const prices = new Map(Object.entries(data.rates));
  const totals = {input:0,read:0,write:0,output:0};
  let estimate = 0;
  for (const row of data.rows) {
    for (const field of Object.keys(totals)) totals[field] += row[field];
    row.cost = priceUsage(row,prices.get(row.model));
    estimate += row.cost;
  }
  assert.equal(costCents(estimate),4550);
  assert.deepEqual(cacheEffect(data.rows,prices),{current:4550,baseline:8052,delta:-3502});
  const start = '2026-11-13', end = '2026-12-12';
  assert.deepEqual(detectSpikes(data.rows,start,end),{
    checked:23,active:30,spikes:[{day:'2026-12-02',cents:430,baseline:192,excess:238,
      project:'atlas',model:'demo-large'}]
  });
  const weekly = compareWeeks(data.rows,end,'project',true);
  assert.equal(weekly.delta,-644);
  assert.equal(weekly.shifts[0].change,-311);
  const offers = compareRates(totals,prices,estimate);
  assert.equal(offers[0].model,'demo-fast');
  assert.equal(offers[0].delta,-3199);
});

test('cache read discounts and write premiums use the original model on each row', () => {
  const prices = new Map([['a',rate],['b',{...rate,input:2,write:4}]]);
  const a = {...usage,model:'a',write:0};
  const b = {...usage,model:'b',read:0};
  assert.equal(cacheEffect([a],prices).delta,-180);
  assert.equal(cacheEffect([b],prices).delta,600);
  assert.equal(cacheEffect([a,b],prices).delta,420);
  assert.equal(cacheEffect([a,b],new Map([['a',rate]])),null);
  assert.equal(cacheEffect([{...a,read:0}],prices),null);
  assert.equal(cacheEffect([],prices),null);
});
