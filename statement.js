'use strict';
const $=id=>document.getElementById(id);
const put=(el,tag,text,cls='')=>{
  const n=document.createElement(tag);
  n.textContent=text;
  n.className=cls;
  el.append(n);
  return n;
};
let zh=navigator.language.startsWith('zh');
const t=(en,cn)=>zh?cn:en;
const sum=values=>values.reduce((n,v)=>n+v,0);
const total=values=>sum(Object.values(values));
const money=n=>n>0 && n<.005?'<$0.01':'$'+n.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
const tokens=n=>new Intl.NumberFormat(t('en-US','zh-CN'),{notation:'compact',maximumFractionDigits:2}).format(n);
const format=n=>data.priced?money(n):tokens(n);
const dayText=(date,year=false)=>new Intl.DateTimeFormat(t('en-US','zh-CN'),{
  timeZone:'UTC',year:year?'numeric':undefined,month:'short',day:'numeric'
}).format(new Date(date+'T00:00:00Z'));
const colors=['#176c56','#84cbb0','#ddac61','#8997c5','#a5afb6'];
const dayValue=d=>total(data.daily[d]||{});
let data,dates,dayCount,totals,groups,amount,peak,peakDay,combined,searchable;
let fee=snapshot.fee, selectedPlan='', selected=null;
let monthly={fee,plan:''};

function setPeriod(first,last){
  if(data && !data.custom)monthly={fee,plan:selectedPlan};
  data=selectRange(snapshot,first,last);
  dates=data.dates;
  dayCount=dates.length;
  selected=null;
  totals=new Map();
  for(const row of Object.values(data.daily)){
    for(const [k,v] of Object.entries(row)) totals.set(k,(totals.get(k)||0)+v);
  }
  const ordered=[...totals.keys()].sort((a,b)=>totals.get(b)-totals.get(a));
  groups=ordered.length>5?[...ordered.slice(0,4).map(k=>[k]),ordered.slice(4)]:ordered.map(k=>[k]);
  amount=sum([...totals.values()]);
  peak=Math.max(...dates.map(dayValue));
  peakDay=dates.find(d=>dayValue(d)===peak);
  combined=data.tools.length>1;
  // Comparing multiple months to one monthly fee would overstate the multiple.
  searchable=!data.custom && Boolean(snapshot.monthly?.length);
  fee=data.custom?null:monthly.fee;
  selectedPlan=data.custom?'':monthly.plan;
  $('form').hidden=true;
  $('comparison').hidden=$('enter').hidden=false;
  render();
}
function columnLabel(d){
  if(data.step===1)return dayText(d);
  const right=d===dates[dayCount-1]?data.last:shiftDay(d,data.step-1);
  return d===right?dayText(d):dayText(d)+'–'+dayText(right);
}
function closePicker(focus=true){
  $('picker').hidden=true;
  $('pick').setAttribute('aria-expanded','false');
  if(focus)$('pick').focus();
}
function showPicker(){
  if(!$('picker').hidden){closePicker();return;}
  $('rangeError').textContent='';
  $('start').value=data.first;
  $('end').value=data.last;
  $('picker').hidden=false;
  $('pick').setAttribute('aria-expanded','true');
  $('start').focus();
}
function changeRange(first,last){
  closePicker();
  if(first!==data.first || last!==data.last)setPeriod(first,last);
}
function rangeControls(){
  const picker=$('picker');
  $('pick').title=t('Choose date range','选择时间段');
  $('pick').setAttribute('aria-label',$('pick').title+' · '+$('dates').textContent);
  $('cycle').textContent=t('This cycle','本账期');
  $('week').textContent=t('Last 7 days','近 7 天');
  $('month').textContent=t('Last 30 days','近 30 天');
  $('all').textContent=t('All','全部');
  $('startLabel').textContent=t('From','开始日期');
  $('endLabel').textContent=t('Through','结束日期');
  $('dismiss').textContent=t('Cancel','取消');
  $('update').textContent=t('Apply','应用');
  $('restore').textContent=t('Back to this cycle','返回本账期');
  $('noData').textContent=t('No records in this period','这段时间没有用量记录');
  $('availability').textContent=t('Available dates','可选日期')+'  '+snapshot.earliest+' – '+snapshot.last+(snapshot.utc?' UTC':'');
  for(const id of ['start','end']){
    $(id).min=snapshot.earliest;
    $(id).max=snapshot.last;
  }
  picker.oninput=()=>{$('rangeError').textContent='';};
  picker.onsubmit=event=>{
    event.preventDefault();
    const a=$('start').value,b=$('end').value;
    if(!a || !b || !picker.checkValidity() || a>b){
      $('rangeError').textContent=a && b && a>b
        ?t('Start must be on or before the end.','开始日期不能晚于结束日期。')
        :t('Choose two dates within the available range.','请在可选范围内填写两个日期。');
      return;
    }
    changeRange(a,b);
  };
}
$('pick').onclick=showPicker;
$('dismiss').onclick=()=>closePicker();
$('restore').onclick=$('cycle').onclick=()=>changeRange(snapshot.first,snapshot.last);
$('all').onclick=()=>changeRange(snapshot.earliest,snapshot.last);
for(const [id,length] of [['week',7],['month',30]]){
  $(id).onclick=()=>{
    const first=shiftDay(snapshot.last,1-length);
    changeRange(first<snapshot.earliest?snapshot.earliest:first,snapshot.last);
  };
}
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!$('picker').hidden)closePicker();
});
document.addEventListener('click',e=>{
  if(!$('picker').hidden&&!e.target.closest('.period'))closePicker(false);
});
document.addEventListener('focusin',e=>{
  if(!$('picker').hidden&&!e.target.closest('.period'))closePicker(false);
});
function pretty(name){
  if(data.byTool)return name;
  return name.replace(/^gpt-([\d.]+)-(astra|sol|luna|terra)$/i,
    (_,version,family)=>'GPT-'+version+' '+family[0].toUpperCase()+family.slice(1));
}
function compare(){
  const box=$('compare'), note=$('comparison');
  box.hidden=!data.priced||data.incomplete;
  if(box.hidden)return;
  note.replaceChildren();
  const label=data.custom?t("Cost for period","区间实付"):selectedPlan||(combined?t('Combined monthly fees','合计月费'):t('Monthly fee','月费'));
  if(fee>0){
    const ratio=Math.round((amount+Number.EPSILON*amount)*100)/fee;
    const multiple=amount>0&&ratio<.01?'<0.01':ratio.toFixed(2);
    note.append(t('',label+' '+money(fee/100)+'，估值为其 '));
    put(note,'b',multiple+t('×',' 倍'));
    note.append(t(' '+(selectedPlan||label.toLowerCase())+' ('+money(fee/100)+')',''));
  }else if(fee===0)note.textContent=(selectedPlan?selectedPlan+' · ':'')+(data.custom?t('No charge for period','区间实付为零'):t('No monthly charge','月费为零'));
  $('enter').textContent=fee==null?t('Compare '+label.toLowerCase()+' →','对比'+label+' →'):t('Edit','修改');
  $('form').classList.toggle('search',searchable);
  $('usd').hidden=searchable;
  $('label').textContent=searchable?t('Plan name or monthly fee (USD)','套餐名或月费（美元）'):label;
  $('fee').inputMode=searchable?'text':'decimal';
  $('fee').maxLength=searchable?120:12;
  if(!$('form').hidden)matchPlans();
  $('apply').textContent=t('Compare','对比');
  $('cancel').setAttribute('aria-label',t('Cancel','取消'));
}
function edit(open){
  $('form').hidden=!open;
  $('matches').replaceChildren();
  $('comparison').hidden=$('enter').hidden=open;
  $('error').textContent='';
  if(open){
    $('fee').value=fee==null?'':String(fee/100);
    $('fee').focus();$('fee').select();
  }else $('enter').focus();
}
function matchPlans(){
  const list=$('matches'),query=$('fee').value.trim().toLowerCase();
  list.replaceChildren();
  $('error').textContent='';
  if(!searchable || !query || /^[.$0-9]/.test(query))return;
  const terms=query.split(/\s+/);
  const matches=snapshot.monthly.filter(([name])=>terms.every(q=>name.toLowerCase().includes(q)));
  if(!matches.length)put(list,'small',t('No match. Enter the monthly amount in USD.','未匹配到套餐，可直接输入美元月费。'));
  for(const [name,price] of matches.slice(0,4)){
    const button=put(list,'button',name);
    button.type='button';
    put(button,'b',money(price));
    button.onclick=()=>usePlan(name,price);
  }
  if(matches.length>4)put(list,'small',t('Type more to narrow the results.','继续输入可缩小范围。'));
}
function usePlan(name,price){
  selectedPlan=name;
  fee=Math.round(price*100);
  edit(false);
  compare();
}
$('fee').oninput=matchPlans;
$('enter').onclick=()=>edit(true);
$('cancel').onclick=()=>edit(false);
$('form').onkeydown=e=>{if(e.key==='Escape')edit(false);};
$('form').onsubmit=e=>{
  e.preventDefault();
  const raw=$('fee').value.trim().replace(/^\$\s*/,'');
  if(searchable && $('matches').children.length){
    const exact=snapshot.monthly.find(([name])=>name.toLowerCase()===raw.toLowerCase());
    if(exact)usePlan(...exact);
    else if($('matches').querySelector('button')){
      $('error').textContent=t('Select a matching plan.','请选择匹配的套餐。');
      $('matches').querySelector('button').focus();
    }
    return;
  }
  if(raw.length>12 || !/^(?:\d+(?:\.\d{1,2})?|\.\d{1,2})$/.test(raw)){
    $('error').textContent=t('Enter USD with up to two decimals.','请输入美元金额，最多两位小数。');
    return;
  }
  usePlan('',Number(raw));
};

function mix(){
  $('mix').hidden=data.shared;
  if(data.shared)return;
  const parts=$('parts'),title=$('mixTitle');
  title.textContent=t('Token breakdown','用量明细');
  if(data.priced)put(title,'span',t('API value','API 估值'));
  parts.replaceChildren();
  for(const [key,label] of [
    ['input',t('Input','普通输入')],['read',t('Cache read','缓存读取')],
    ['write',t('Cache write','缓存写入')],['output',t('Output','输出')]
  ]){
    const n=data.counts[key];
    if(!n)continue;
    const row=put(parts,'div','','part');
    put(row,'span',label);
    const count=put(row,'span',tokens(n));
    count.title=n.toLocaleString();
    if(data.priced)put(row,'b',money(data.costs[key]));
  }
}
function groupValue(row,names){
  return sum(names.map(k=>Object.prototype.hasOwnProperty.call(row,k)?row[k]:0));
}
function groupTotal(series,date,names){
  return date?groupValue(series[date]||{},names)
    :sum(Object.values(series).map(row=>groupValue(row,names)));
}
function legend(date){
  const title=$('groupTitle'),el=$('ranking');
  const group=data.byTool?t('By tool','按工具'):t('By model','按模型');
  title.textContent=date?columnLabel(date)+' · '+format(dayValue(date)):group;
  el.replaceChildren();
  groups.forEach((names,i)=>{
    const v=date?groupValue(data.daily[date]||{},names):sum(names.map(k=>totals.get(k)));
    const line=put(el,'div','','line');
    const name=names.length>1?t('Other','其他'):pretty(names[0]);
    put(line,'i','').style.background=colors[i];
    const label=put(line,'span',name);
    if(data.byTool && data.priced){
      const volume=groupTotal(data.volumes,date,names);
      put(label,'small',tokens(volume)+t(' tokens',' Token'),'toolVolume');
    }
    if(!data.priced && data.subtotal!=null && v>0){
      const missing=groupTotal(data.unpriced,date,names);
      const cost=groupTotal(data.estimates,date,names);
      const estimate=missing===v?t('Unpriced','暂无单价'):
        (missing?t('Priced part ','已定价部分 '):'')+money(cost);
      put(label,'small',estimate,'toolVolume');
    }
    const base=date?dayValue(date):amount;
    put(line,'small',base?(v>0&&100*v/base<1?'<1%':Math.round(100*v/base)+'%'):'');
    put(line,'b',format(v));
    if(dayCount===1 && base>0){
      const share=put(line,'span','','share');
      put(share,'i','').style.cssText='width:'+100*v/base+'%;background:'+colors[i];
    }
  });
}
function chart(){
  const area=$('chart');
  area.replaceChildren();
  $('story').classList.toggle('single',dayCount===1);
  $('plot').hidden=dayCount===1;
  area.onpointerleave=null;
  if(dayCount===1){
    legend(null);
    return;
  }
  const now=new Date();
  const today=new Date(now.getTime()-(data.utc?0:now.getTimezoneOffset()*60000)).toISOString().slice(0,10);
  const latest=dates[dayCount-1];
  const lastLabel=today===latest&&!data.demo&&data.step===1?t('Today','今日'):columnLabel(latest);
  const lastValue=data.daily[latest]?format(dayValue(latest)):t('No records','无记录');
  const title=$('plotTitle');
  title.textContent=data.step===1
    ?(data.priced?t('Daily API value','每日估值'):t('Daily tokens','每日用量'))
    :t(data.step+'-day totals','每 '+data.step+' 天合计');
  const caption=put(title,'span','');
  const crossMonth=data.first.slice(0,7)!==data.last.slice(0,7);
  const labelEvery=Math.ceil(dayCount/(crossMonth?4:6));
  function highlight(day){
    for(const bar of area.children){
      bar.classList.toggle('muted',Boolean(day)&&bar.dataset.day!==day);
      bar.setAttribute('aria-pressed',String(bar.dataset.day===selected));
    }
    caption.textContent=day?columnLabel(day)+'  '+format(dayValue(day)):lastLabel+'  '+lastValue;
    legend(day);
  }
  for(const [i,d] of dates.entries()){
    const row=data.daily[d];
    const bar=put(area,'button','','bar');
    bar.dataset.day=d;
    bar.disabled=!row;
    const text=columnLabel(d)+' · '+(row?format(dayValue(d)):t('No records','无记录'));
    bar.setAttribute('aria-label',text);
    bar.title=text;
    const stack=put(bar,'span','','stack');
    if(row && peak){
      const v=dayValue(d);
      stack.style.height=100*v/peak+'%';
      if(v>0) {
        groups.forEach((names,j)=>{
          const part=groupValue(row,names);
          if(!part)return;
          const s=put(stack,'i','');
          s.style.height=100*part/v+'%';s.style.background=colors[j];
        });
        if(d===peakDay){
          const label=put(bar,'b',format(v),'peak');
          label.style.bottom='calc(100% + 6px)';
          if(dayCount>3 && i<dayCount*.16)label.style.left='0';
          else if(dayCount>3 && i>=dayCount*.84-1)label.style.right='0';
        }
      }
    }
    if(i===dayCount-1 || (i%labelEvery===0 && dayCount-1-i>=labelEvery))
      put(bar,'small',crossMonth||dayCount<4?dayText(d):String(Number(d.slice(-2))));
    bar.onpointerenter=e=>{if(row && e.pointerType==='mouse')highlight(d);};
    bar.onfocus=()=>highlight(d);
    bar.onclick=()=>{selected=selected===d?null:d;highlight(selected);};
    bar.onblur=()=>highlight(selected);
    bar.onkeydown=e=>{if(e.key==='Escape'){selected=null;highlight(null);}};
  }
  area.onpointerleave=()=>highlight(selected);
  highlight(selected);
}
function render(){
  $('error').textContent='';
  document.documentElement.lang=t('en','zh-CN');
  $('language').textContent=t('中文','English');
  $('demo').hidden=!data.demo;
  $('demo').textContent=t('Sample data · fictional rates','示例数据 · 虚构费率');
  const range=new Intl.DateTimeFormat(t('en-US','zh-CN'),{
    timeZone:'UTC',year:'numeric',month:'short',day:'numeric'
  });
  const sameMonth=data.first.slice(0,7)===data.last.slice(0,7);
  $('dates').textContent=zh && sameMonth && dayCount>1
    ?dayText(data.first,true)+'–'+Number(data.last.slice(-2))+'日'
    :range.formatRange(new Date(data.first),new Date(data.last));
  rangeControls();
  $('empty').hidden=!data.empty;
  $('summary').hidden=$('story').hidden=data.empty;
  $('note').textContent=data.priced?t('Estimated from logs. Check your bill for actual charges.','估值仅供参考，扣费以账单为准。'):t('Based on local records.','仅统计本机记录。');
  if(data.empty)return;
  if(!data.priced && data.subtotal!=null)$('note').textContent=t('Estimates cover only priced usage.','估值仅包含有单价的用量。');
  if(data.subtotal!=null && data.antigravity){
    $('note').textContent+=t(' Antigravity estimates can use base model rates.','Antigravity 部分型号按基础模型单价估算。');
  }
  const source=combined?t('All tools','全部工具'):data.tools[0];
  $('title').textContent=source+(data.priced?t(' · estimated API value',' · 按 API 单价估算'):t(' · total tokens',' · Token 总量'));
  $('value').textContent=format(amount);
  $('value').classList.toggle('long',format(amount).length>9);
  $('volume').hidden=!data.priced && data.subtotal==null;
  if(data.priced){
    $('volume').textContent=t('','共 ')+tokens(data.tokens)+t(' tokens',' Token');
  }else if(data.subtotal!=null){
    const count=tokens(data.tokens-data.missingTokens);
    $('volume').textContent=t(count+' priced tokens ≈ ','其中已定价的 '+count+' Token 约合 ')+money(data.subtotal);
  }
  $('volume').removeAttribute('title');
  $(data.priced?'volume':'value').title=data.tokens.toLocaleString()+t(' tokens',' Token');
  const warn=$('warning'),notes=[];
  if(!data.shared){
    if(data.missing){
      notes.push(t('Missing rates for '+data.missing+(data.missing===1?' model.':' models.'),data.missing+' 个模型缺少单价，已计入 Token。'));
    }else if(!data.priced)notes.push(t('Estimate out of range.','金额超出可估算范围。'));
    if(snapshot.compressed)notes.push(t('Could not read '+snapshot.compressed+' compressed log(s). Check the archive or decoder.','有 '+snapshot.compressed+' 个压缩日志读取失败，请检查文件和解压程序。'));
    else if(data.incomplete)notes.push(t('Some usage may be missing or duplicated.','记录可能不完整或有重复。'));
    if(data.skipped)notes.push(t('Scan skipped '+data.skipped+' sample(s) without usable counts.','扫描时跳过 '+data.skipped+' 条没有可用计数的记录。'));
  }
  warn.hidden=!notes.length;
  warn.textContent=notes.join(t(' ',''));
  compare();
  mix();
  chart();
}
$('language').onclick=()=>{zh=!zh;render();};
setPeriod(snapshot.first,snapshot.last);
