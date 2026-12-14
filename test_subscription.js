'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {planCycle,subscriptionValue}=require('./subscription.js');
const prices=new Map([['example',{input:8,read:.4,write:10,output:40}]]);
const row={tool:'Codex',model:'example',day:'2026-12-14',input:20000,read:80000,write:0,output:10000};
const period={start:'2026-12-01',end:'2026-12-31',fee:2000,extra:0,seats:1,annual:false,tool:'Codex'};
const value=(options={},rows=[row],stats={})=>subscriptionValue(rows,prices,{...period,...options},stats);

test('renewals clamp across leap years, December and short months',()=>{
  assert.deepEqual(planCycle('2024-02-29',31),{start:'2024-02-29',end:'2024-03-30'});
  assert.deepEqual(planCycle('2025-02-27',31),{start:'2025-01-31',end:'2025-02-27'});
  assert.deepEqual(planCycle('2026-01-01',9),{start:'2025-12-09',end:'2026-01-08'});
  assert.deepEqual(planCycle('2026-12-31',1),{start:'2026-12-01',end:'2026-12-31'});
  for (const day of [0,32,1.5,NaN]) assert.equal(planCycle('2026-01-02',day),null);
  assert.equal(planCycle('2025-02-29',1),null);
});
test('subscription uses selected source, not other tools, out-of-cycle rows or stale prices',()=>{
  const rows=[...Array(10).fill({...row,cost:999}),{...row,day:'2027-01-01'},
    {...row,day:'2026-11-30'}, {...row,tool:'Other',model:'unknown'}];
  const x=value({},rows);
  assert.equal(x.tokens,1100000);
  assert.equal(x.api,592);
  assert.equal(x.difference,-1408);
  assert.equal(x.multiple,.296);
  assert.equal(value({tool:''},rows).api,null);
});
test('annual fee multiplied by seats before distributing cents and adding charges once',()=>{
  const x=value({annual:true,seats:3,fee:20000,extra:199});
  assert.equal(x.spend,5199);
  assert.equal(value({annual:true,fee:20000}).spend,1667);
  assert.equal(value({fee:0}).multiple,null);
  assert.equal(value({fee:0,extra:10}).multiple,5.9);
});
test('gaps, missing rates and uncertainty cannot produce a misleading ratio',()=>{
  for (const x of [value({},[]),value({},[row,{...row,model:'unknown'}]),
    value({},[{...row,project:'Uncertain origin'}]),value({},[row],{unreadable:1})]){
    assert.equal(x.multiple,null);
    assert.equal(x.difference,null);
  }
  assert.equal(value({},[row,{...row,model:'no'}]).api,null);
  for(const settings of [{fee:-1},{extra:null},{seats:0},{end:'2025-01-01'},
    {fee:Number.MAX_SAFE_INTEGER,seats:2}]) assert.equal(value(settings),null);
});
