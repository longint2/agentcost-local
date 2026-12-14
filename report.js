'use strict';
const $ = id => document.getElementById(id);
const fields = ['input', 'read', 'write', 'output'];
const palette = ['#5066d9', '#33bf9c', '#efa944', '#27385b'];
const filters = ['tool', 'project', 'model'];
const groupButtons = {project: 'byProject', model: 'byModel', tool: 'byTool'};
const objects = key => [...new Set(data.rows.map(row => row[key]))].sort();
const add = (parent, tag, text = '', cls = '') => {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = cls;
  parent.appendChild(node);
  return node;
};
const sum = (rows, fn) => rows.reduce((n, row) => n + fn(row), 0);
const total = row => sum(fields, k => row[k]);
const compactFormat = new Intl.NumberFormat('en', {notation:'compact', maximumFractionDigits:2});
const compact = n => compactFormat.format(n);
const exact = n => n.toLocaleString('en-US');
const usdCents = cents => '$'+Math.floor(cents/100)+'.'+String(cents%100).padStart(2,'0');
const money = n => {
  const cents = costCents(n);
  if (!Number.isSafeInteger(cents)) return '—';
  return n > 0 && cents === 0 ? '<$0.01' : usdCents(cents);
};
const pct = (n,d) => d ? (100*n/d).toFixed(1) + '%' : '—';
const day = n => new Date(n*86400000).toISOString().slice(0,10);
const dateIndex = s => Date.parse(s) / 86400000;
const end = data.rows[data.rows.length - 1].day;
let zh = navigator.language.startsWith('zh');
let group = data.shared ? 'tool' : 'project';
let dollars = false;
let budgetCents = null;
let weeklyGroup = data.shared ? 'tool' : 'project';
const weeklyButtons = {project:'weekProject', model:'weekModel', tool:'weekTool'};
let prices = new Map(Object.entries(data.rates || {}));
const t = (en, cn) => zh ? cn : en;
const projectOrigin = 'Uncertain origin';
const displayValue = (key, value) =>
  key === 'project' && value === projectOrigin ? t(projectOrigin, '来源未确定') : value;
const labels = () => t(['Input','Cache read','Cache write','Output'],['普通输入','缓存读取','缓存写入','输出']);
const dimension = key => ({
  tool:t('Tool','工具'), model:t('Model','模型'), project:t('Project','项目')
})[key];

function initialize() {
  document.documentElement.lang = zh ? 'zh-CN' : 'en';
  if ($('demoLinks')) {
    $('demoLinks').hidden = false;
    $('demoPrivacy').textContent = t('Try the filters with sample data. No local files are read.',
      '用虚构数据体验筛选和费率试算，不读取本机文件。');
    $('demoIssue').textContent = t('Report a counting issue','反馈计数问题');
    $('demoDownload').textContent = t('Download toolkit','下载完整工具');
  }
  const copy = {
    title:t('Usage breakdown','用量明细'), expand:t('Detailed analysis','查看详细分析'), language:t('中文','English'),
    badge:data.shared ? t('Reduced report','精简分享版') :
      data.demo ? t('Demo · fictional rates','合成演示 · 虚构费率') : t('Offline snapshot','本地快照'),
    reset:t('Reset','重置'),edit:t('Edit rates','调整费率'),
    budgetTitle:t('USD budget','美元预算'),budgetHeading:t('Budget for this selection','当前筛选范围的预算'),
    limitLabel:t('Amount in USD','预算金额（美元）'),clearBudget:t('Clear budget','清除预算'),
    saveBudget:t('Apply budget','应用预算'),
    limitHelp:t('One amount follows your filters and current rates. Warnings start at 80%. This offline snapshot cannot track your bill or send alerts. Reloading clears the amount.',
      '同一预算随筛选条件与费率重新计算，达到 80% 时在页面内提醒。离线快照不会联网、监控账单或发送通知。刷新后清除预算。'),
    vol:'Tokens',usd:'USD',mix:t('Token mix','Token 构成'),split:t('Breakdown','用量明细'),
    ratesTitle:t('Model rates','模型费率'), apply:t('Apply','应用'),download:t('Save rates.json','保存 rates.json'),
    explain:t('USD per million tokens. Leave a whole row blank for unknown rates. Changes last until reload. Save the file and use --rates to reuse your settings.',
      '按每百万 Token 的美元单价填写。整行留空表示未定价。刷新后恢复原值，保存文件后可通过 --rates 复用。')
  };
  for (const [key,id] of Object.entries(groupButtons)) {
    copy[id] = dimension(key);
    $(id).onclick = () => { group = key; draw(); };
  }
  $('spikeRule').textContent = t('How spikes are detected','如何判断突增');
  $('spikeNotes').textContent = t(
    'A day must cost at least twice the median of the previous seven calendar days and at least $1 more. All eight days need priced records with known origins. Earlier dates can fall outside the chart. The highest-cost project and model are ranked separately.',
    '单日费用至少为前 7 个自然日费用中位数的两倍，并且至少多 1 美元。当天及前 7 天都需要有已定价且来源明确的记录，比较可使用图表范围之前的日期。项目与模型分别按当天费用排名。');
  $('weekGroup').hidden = data.shared;
  $('budget').hidden = data.shared;
  $('cancelBudget').setAttribute('aria-label',t('Cancel','取消'));
  for (const [key,id] of Object.entries(weeklyButtons)) {
    copy[id] = dimension(key);
    $(id).onclick = () => { weeklyGroup = key; draw(); };
  }
  for (const [id,text] of Object.entries(copy)) $(id).textContent = text;
  for (const id of ['edit','usd','project','model','table']) $(id).hidden = data.shared;
  for (const key of [...filters,'days']) {
    const select = $(key);
    const value = select.value;
    select.replaceChildren();
    if (key === 'days') {
      select.setAttribute('aria-label',t('Period','统计区间'));
      for (const n of [30,7,90,0]) select.add(new Option(n ? t('Last '+n+' days','最近 '+n+' 天') : t('All dates','全部日期'), n));
    } else {
      select.setAttribute('aria-label',dimension(key));
      select.add(new Option(t('All '+dimension(key).toLowerCase()+'s','全部'+dimension(key)), ''));
      for (const name of objects(key)) select.add(new Option(displayValue(key,name),name));
    }
    if (value) select.value = value;
    select.onchange = () => {
      if (!data.shared && select.value && key === weeklyGroup) {
        weeklyGroup = key === 'project' ? 'model' : 'project';
      }
      draw();
    };
  }
  $('legend').replaceChildren();
  labels().forEach((name,i) => {
    const span = add($('legend'),'span');
    add(span,'i','','dot').style.background = palette[i];
    span.append(name);
  });
  const stats = data.stats || {};
  const omitted = (stats.invalid || 0) + (stats.no_usage || 0);
  let info = data.demo ? t('Synthetic data.','演示使用合成数据。') :
    t((stats.files||0)+' files · '+(stats.duplicates||0)+' duplicates · '+omitted+' skipped · '+(stats.unreadable||0)+' unreadable.',
      '扫描 '+(stats.files||0)+' 个文件，合并 '+(stats.duplicates||0)+' 条重复记录，跳过 '+omitted+' 条异常或空记录，无法读取 '+(stats.unreadable||0)+' 个文件。');
  if (stats.replayed) info += t(
    ' Duplicates include '+exact(stats.replayed)+' replayed Codex records.',
    '其中包含 '+exact(stats.replayed)+' 条分支复制的 Codex 记录。');
  $('foot').textContent = t('Periods end on the latest log date. ','时间范围以最后一条日志为准。') +
    (data.shared ? t('Projects, models and prices omitted. Dates, tools and usage remain visible.','已移除项目、模型与价格，仍包含日期、工具及用量。') :
    info + t(' Estimates cover token rates only. The full dataset stays embedded when filtered.','估算仅包含 Token 费用。筛选不会删除报告内嵌的其他记录。'));
  setupSubscription();
  draw();
}

function renderChart(rows, start, spikes) {
  const span = dateIndex(end) - dateIndex(start) + 1;
  const step = Math.ceil(span/45);
  const buckets = Array.from({length:Math.ceil(span/step)}, (_,i) => ({
    from:day(dateIndex(start)+step*i), values:[0,0,0,0], count:0
  }));
  for (const row of rows) {
    const bin = buckets[Math.floor((dateIndex(row.day)-dateIndex(start))/step)];
    bin.count += row.calls;
    fields.forEach((key,i) => {
      bin.values[i] += dollars ? row[key]*prices.get(row.model)[key]/1e6 : row[key];
    });
  }
  for (const event of spikes) {
    const bin = buckets[Math.floor((dateIndex(event.day)-dateIndex(start))/step)];
    bin.spike = true;
  }
  const metric = b => sum(b.values,v=>v);
  const peak = Math.max(...buckets.map(metric));
  const format = dollars ? money : compact;
  $('start').textContent = start;
  $('end').textContent = end;
  $('peak').textContent = t('Peak ','峰值 ')+format(peak);
  $('trend').textContent = (step === 1 ? t('Daily ','每日') : t(step+'-day ','每 '+step+' 天')) +
    (dollars ? t('cost','费用') : t('tokens','用量'));
  $('chart').replaceChildren();
  let active;
  for (const bin of buckets) {
    const bar = add($('chart'),'button','','bar');
    const range = bin.from + (step===1 ? '' : ' – '+day(Math.min(dateIndex(end),dateIndex(bin.from)+step-1)));
    if (bin.spike) bar.classList.add('flagged');
    bar.dataset.start = bin.from;
    const parts = bin.values.map((value,i)=>labels()[i]+' '+format(value));
    const text = range+'  ·  '+(bin.count
      ? (dollars ? money(metric(bin)) : exact(metric(bin)))+'  ·  '+parts.join('  ·  ')
      : t('No records','没有记录')) + (bin.spike ? t('  ·  Cost spike','  ·  费用突增') : '');
    bar.setAttribute('aria-pressed','false');
    bar.setAttribute('aria-label',text);
    bar.onmouseenter = bar.onfocus = bar.onclick = () => {
      if (active) active.setAttribute('aria-pressed','false');
      active = bar;
      bar.setAttribute('aria-pressed','true');
      $('detail').textContent = text;
    };
    if (metric(bin) === peak) bar.onclick();
    bin.values.forEach((v,i)=>{
      if (!v) return;
      const segment = add(bar,'i');
      segment.style.height = 100*v/peak+'%';
      segment.style.background = palette[i];
    });
  }
  if (!rows.length) $('detail').textContent = t('No matches. Reset filters or widen the period.','没有匹配的记录，试试重置筛选或扩大时间范围。');
}

function breakdown(rows,n) {
  const buckets = new Map();
  for (const row of rows) {
    const b = buckets.get(row[group]) || {tokens:0,cost:0,known:true};
    b.tokens += total(row);
    b.known &&= row.cost !== null;
    b.cost += row.cost || 0;
    buckets.set(row[group],b);
  }
  for (const [key,id] of Object.entries(groupButtons)) $(id).setAttribute('aria-pressed',key===group);
  const list = $('list');
  list.replaceChildren();
  const header = add(list,'div','','record');
  const share = dollars ? t('USD share','费用占比') : t('Token share','用量占比');
  for (const label of [dimension(group),'','Tokens',share,t('Est. cost','估算费用')]) add(header,'span',label);
  header.children[1].className = 'meter';
  header.children[1].style.visibility = 'hidden';
  const metric = bucket => dollars ? bucket.cost : bucket.tokens;
  const ranked = [...buckets].sort((a,b)=>metric(b[1])-metric(a[1]));
  const denominator = dollars ? sum(rows,r=>r.cost) : n;
  for (const [key,b] of ranked) {
    const line = add(list,'div','','record');
    add(line,'b',displayValue(group,key));
    add(add(line,'div','','meter'),'i').style.width = pct(metric(b),denominator);
    add(line,'span',compact(b.tokens)).title = exact(b.tokens);
    add(line,'span',pct(metric(b),denominator));
    add(line,'span',b.known ? money(b.cost) : '—');
  }
}

const signed = (n,format) => (n > 0 ? '+' : n < 0 ? '−' : '') + format(Math.abs(n));
const changeSign = n => n > 0 ? 'up' : n < 0 ? 'down' : '';

function renderWeekly(filtered) {
  const {recent,prior,delta,percent,shifts} = compareWeeks(filtered,end,weeklyGroup,dollars);
  const unit = dollars ? 'cents' : 'tokens';
  const format = dollars ? usdCents : exact;
  const short = dollars ? usdCents : compact;
  $('weekTitle').textContent = t('Last 7 days vs previous 7','最近 7 天与前 7 天')+
    ' · '+(dollars ? 'USD' : 'Tokens');
  for (const [key,id] of Object.entries(weeklyButtons)) {
    $(id).setAttribute('aria-pressed',key === weeklyGroup);
  }
  const headline = $('weekDelta');
  headline.replaceChildren();
  add(headline,'strong',delta === null ? '—' : signed(delta,format),changeSign(delta));
  if (percent !== null) {
    const amount = Math.abs(percent);
    const sign = percent > 0 ? '+' : percent < 0 ? '−' : '';
    const change = amount > 0 && amount < .05
      ? (percent > 0 ? '↑' : '↓')+' <0.1%' : sign+amount.toFixed(1)+'%';
    add(headline,'b',change,changeSign(delta));
  }
  add(headline,'small',dollars ? t('Estimated change','估算费用变化') : t('Recorded change','记录差值'));
  $('weekPeriods').replaceChildren();
  for (const period of [recent,prior]) {
    const line = add($('weekPeriods'),'div','','week-period');
    const dates = add(line,'span',period.start+' – '+period.end);
    add(dates,'small',t(period.days+'/7 days with records',period.days+'/7 天有记录'));
    add(line,'b',period[unit] === null ? '—' : format(period[unit]));
  }
  const drivers = $('weekDrivers');
  drivers.replaceChildren();
  add(drivers,'h3',t('Largest shifts by '+dimension(weeklyGroup).toLowerCase(),
    '按'+dimension(weeklyGroup)+'看主要变化'));
  if (delta === null) {
    add(drivers,'small',dollars && recent.days && prior.days
      ? t('Check model rates for both weeks, including dates outside the chart.',
          '请核对两个时段的模型费率，包括图表范围之前的日期。')
      : t('Both periods need matching records to compare.','两个时段都需要有匹配记录才能比较。'));
  } else if (!shifts.length) {
    add(drivers,'small',t('No change in recorded totals by group.','各组记录总量均未变化。'));
  } else {
    for (const source of shifts.slice(0,3)) {
      const line = add(drivers,'div','','week-source');
      const label = add(line,'div',displayValue(weeklyGroup,source.name));
      if (source.prior === null || source.recent === null) {
        add(label,'small',source.prior === null ? t('Recent only','仅最近 7 天有记录') :
          t('Previous only','仅前 7 天有记录'));
      } else {
        const before = short(source.prior), after = short(source.recent);
        const full = format(source.prior)+' → '+format(source.recent);
        add(label,'small',before === after ? full : before+' → '+after).title = full;
      }
      const track = add(line,'div','','week-track');
      const bar = add(track,'i','',changeSign(source.change));
      bar.style.width = (50*Math.abs(source.change/shifts[0].change))+'%';
      add(line,'b',signed(source.change,format),changeSign(source.change));
    }
  }

  const notes = [];
  if (recent.days < 7 || prior.days < 7) {
    notes.push(t('Only logged usage is included. Days without matches can mean inactivity or missing logs. A percentage needs records on all 14 days.',
      '这里只统计已记录的用量。无匹配记录可能是当天未使用，也可能是日志缺失。14 天都有记录才显示百分比。'));
  } else if (prior[unit] === 0) {
    notes.push(t('The previous total is zero, so no percentage is shown.',
      '前 7 天的合计为零，无法计算变化百分比。'));
  }
  if (!data.shared && (prior.uncertain || recent.uncertain)) {
    notes.push(t('Totals include tokens of uncertain origin that may be counted twice',
      '合计含来源未确定、可能重复的 Token') +
      t(' (recent '+exact(recent.uncertain)+', previous '+exact(prior.uncertain)+').',
        '（最近 7 天 '+exact(recent.uncertain)+'，前 7 天 '+exact(prior.uncertain)+'）。'));
  }
  $('weekNote').textContent = notes.join(' ');
}

function renderSpikes(filtered,start) {
  const panel = $('spikes');
  panel.hidden = data.shared || !prices.size;
  const events = $('events');
  events.replaceChildren();
  if (panel.hidden) return [];
  const {active,checked,spikes} = detectSpikes(filtered,start,end);
  const count = spikes.length;
  panel.classList.toggle('has-spikes',count > 0);
  $('spikeTitle').textContent = count
    ? t('Daily cost spikes · '+count,'单日费用突增 · '+count)
    : checked ? t('No cost spikes on checked days','已检查的日期未发现费用突增')
    : t('No eligible days to check for spikes','暂无可比较的连续费用记录');
  $('coverage').textContent = t(checked+' of '+active+' active days checked',
    '有记录的 '+active+' 天中已检查 '+checked+' 天');
  const stats = data.stats || {};
  if (stats.invalid || stats.unreadable || stats.no_usage) {
    add(events,'small',t('Skipped samples or files may affect these comparisons.',
      '扫描时有样本或文件被跳过，可能影响对比结果。'));
  }
  for (const item of spikes) {
    const line = add(events,'div','','event');
    const date = add(line,'button',item.day);
    date.setAttribute('aria-label',t('Show chart bar for ','在图中查看 ')+item.day);
    date.onclick = () => {
      const bars = [...$('chart').children];
      const bar = bars.reverse().find(b=>b.dataset.start <= item.day);
      bar.focus();
      bar.scrollIntoView({block:'center'});
    };
    const amount = add(line,'div');
    add(amount,'b',usdCents(item.cents));
    add(amount,'strong','+'+usdCents(item.excess));
    add(amount,'small',t('7-day median ','前 7 天中位数 ')+usdCents(item.baseline));
    for (const key of ['project','model']) {
      const cell = add(line,'div');
      add(cell,'small',t('Top '+key+' by cost','费用最高的'+dimension(key)));
      add(cell,'b',item[key]);
    }
  }
  return spikes;
}

function renderCache(rows) {
  const result = cacheEffect(rows,prices);
  $('cache').hidden = !result;
  if (!result) return;
  const {current,baseline,delta} = result;
  $('cacheTitle').textContent = t('Cache price effect ','缓存费率影响 ')+signed(delta,usdCents);
  $('cacheNote').textContent = t(
    'Pricing reads and writes as regular input would give '+usdCents(baseline)+
      ' versus '+usdCents(current)+' at current rates. Models and token counts stay fixed.',
    '若缓存读写均按各模型的普通输入单价计费，合计为 '+usdCents(baseline)+
      '，当前估算为 '+usdCents(current)+'。试算保持模型及 Token 数量不变。');
}

function renderScenarios(sums,count,current) {
  const panel = $('scenarios');
  const usage = Object.fromEntries(fields.map((k,i)=>[k,sums[i]]));
  const quotes = $('quotes');
  quotes.replaceChildren();
  const offers = count ? compareRates(usage,prices,current) : [];
  panel.hidden = offers.length === 0;
  if (panel.hidden) return;
  $('scenarioTitle').textContent = t('Compare rates on the same tokens','用同一批 Token 试算模型费用');
  $('scenarioNote').textContent = t(
    'Each row applies one model’s rates to all four token counts in this selection. Actual usage, quality and cache support can differ. Your budget stays unchanged.',
    '将当前筛选范围的四类 Token 数量分别套用每个模型的费率。实际用量、生成质量和缓存支持可能不同。试算不会改变预算。') +
    (current === null ? t(' Current estimate unavailable.',' 当前费用无法完整估算。') :
      t(' Current estimate ',' 当前估算 ')+money(current)+t('.','。'));
  const header = add(quotes,'div','','quote');
  for (const label of [t('Model rates','模型费率'),t('Estimate','试算费用'),t('vs current','与当前相比')]) {
    add(header,'small',label);
  }
  for (const {model,cost,delta} of offers) {
    const line = add(quotes,'div','','quote');
    add(line,'b',model);
    add(line,'span',money(cost));
    add(line,'b',delta === null ? '—' : signed(delta,usdCents),changeSign(delta));
  }
}

function budgetScope() {
  const names = filters.map(k => $(k).selectedOptions[0].textContent);
  return [$('dates').textContent,...names].join(' · ');
}

function renderBudget(rows, days) {
  if (data.shared) return;
  const panel = $('budget'), info = $('budgetInfo');
  info.replaceChildren();
  $('openBudget').textContent = budgetCents === null
    ? t('Set budget','设置预算') : t('Edit budget','调整预算');
  if (budgetCents === null) {
    panel.dataset.state = 'off';
    $('budgetStatus').textContent = t('Optional · compare this selection with a spending limit',
      '可选 · 对照预算查看当前筛选范围的估算费用');
    return;
  }
  const result = checkBudget(budgetCents,rows,days,data.stats);
  const {state,cents,remaining,ratio,gaps} = result;
  const incomplete = gaps.length > 0;
  panel.dataset.state = state;
  const states = {
    over:t('Estimate above budget','估算超出预算'), reached:t('Budget reached','已达预算'),
    near:t('80% threshold reached','已达 80% 提醒线'), below:t('Current estimate','当前估算'),
    partial:t('Incomplete estimate','估算不完整'), unknown:t('Estimate unavailable','暂无法估算')
  };
  $('budgetStatus').textContent = states[state];
  const amounts = add(info,'div','','row budget-amounts');
  const actual = cents === null ? '—' : result.underCent ? '<$0.01' : usdCents(cents);
  const label = incomplete ? t('Recorded subtotal','已计价小计') : t('Estimated','估算费用');
  const used = add(amounts,'div',label+' ');
  add(used,'b',actual+' / '+usdCents(budgetCents));
  if (ratio !== null) {
    const percent = Math.floor((ratio + Number.EPSILON * ratio)*1000)/10;
    const value = result.underCent ? null : cents > 0 && percent < .1 ? '<0.1' : percent.toFixed(1);
    if (value !== null) add(used,'span',' · '+value+'%');
  }
  const balance = remaining === null ? t('Remaining unknown','余额未知') :
    remaining < 0 ? t(usdCents(-remaining)+' over', '超出 '+usdCents(-remaining)) :
    remaining === 0 ? t('Limit reached','达到预算上限') :
    t(usdCents(remaining)+' remaining','剩余 '+usdCents(remaining));
  add(amounts,'b',balance,'balance');
  if (ratio !== null) {
    const meter = add(info,'div','','budget-meter');
    meter.setAttribute('aria-hidden','true');
    add(meter,'i').style.width = Math.min(100,100*ratio)+'%';
  }
  add(info,'small',budgetScope(),'budget-scope');
  const reason = {
    empty:t('No matching usage records.','筛选范围内没有记录。'),
    rates:t('Some model rates are missing.','部分模型缺少费率。'),
    dates:t('Matching records on '+result.days+' of '+days+' days. Other days may be idle or missing logs.',
      days+' 天中有 '+result.days+' 天有匹配记录，其他日期可能未使用或缺少日志。'),
    scan:t('Some files or samples were skipped during scanning.','扫描时有文件或样本被跳过。'),
    uncertain:t('Some usage may be repeated in forked sessions.','分支中可能包含重复用量。'),
    range:t('Check rates. Total is out of range.','合计超出范围，请检查费率。')
  };
  if (incomplete) add(info,'small',gaps.map(g=>reason[g]).join(' '),'budget-gaps');
  add(info,'small',t('Offline estimate only. No bill monitoring or notifications.',
    '仅供离线估算，不联网、不监控账单、不发送通知。'),'budget-disclaimer');
}

$('openBudget').onclick = () => {
  if (data.shared) return;
  $('limit').value = budgetCents === null ? '' : usdCents(budgetCents).slice(1);
  $('limit').removeAttribute('aria-invalid');
  $('limitError').textContent = '';
  $('clearBudget').hidden = budgetCents === null;
  $('editorScope').textContent = budgetScope();
  $('budgetEditor').showModal();
  $('limit').select();
};
$('cancelBudget').onclick = () => $('budgetEditor').close();
$('clearBudget').onclick = () => {
  budgetCents = null;
  $('limit').value = '';
  $('budgetEditor').close();
  draw();
};
$('budgetForm').onsubmit = event => {
  event.preventDefault();
  if (data.shared) return;
  const limit = parseBudget($('limit').value);
  if (limit === null) {
    $('limitError').textContent = t('Enter a positive USD amount with up to two decimals, such as 50.00.',
      '请输入大于零的美元金额，最多两位小数，例如 50.00。');
    $('limit').setAttribute('aria-invalid','true');
    $('limit').focus();
    return;
  }
  budgetCents = limit;
  $('budgetEditor').close();
  draw();
};

function draw() {
  const days = Number($('days').value);
  const start = days ? day(dateIndex(end)-days+1) : data.rows[0].day;
  // Price the same lookback rows on every edit. The first chart date
  // needs seven preceding days and the weekly panel needs fourteen days.
  const earliest = day(Math.min(dateIndex(start)-7,dateIndex(end)-13));
  const filtered = data.rows.filter(r=>r.day >= earliest
    && filters.every(k=>!$(k).value || r[k]===$(k).value));
  for (const row of filtered) row.cost = priceUsage(row,prices.get(row.model));
  const rows = filtered.filter(r=>r.day>=start);
  const missing = rows.filter(r=>r.cost===null);
  const estimate = sum(rows,r=>r.cost ?? 0);
  const inRange = Number.isSafeInteger(costCents(estimate));
  const canPrice = rows.length>0 && missing.length===0 && inRange && !data.shared;
  if (!canPrice) dollars = false;
  $('usd').disabled = !canPrice;
  $('vol').setAttribute('aria-pressed',!dollars);
  $('usd').setAttribute('aria-pressed',dollars);
  $('dates').textContent = start+' — '+end+' · '+(data.utc ? 'UTC' : t('Local dates','本地日期'));
  const n = sum(rows,total);
  const sums = fields.map(k=>sum(rows,r=>r[k]));
  const input = n-sums[3];
  const activeDays = new Set(rows.map(r=>r.day)).size;
  const priced = n-sum(missing,total);
  const records = sum(rows,r=>r.calls);
  const cards = [
    [t('Total tokens','总 Token'),compact(n),exact(n)+' tokens'],
    data.shared ? [t('Daily average','活跃日均用量'),activeDays ? compact(n/activeDays) : '—',t('Per active day','按有活动的日期计算')] :
      [t('Estimated cost','估算费用'),canPrice ? money(estimate) : '—',
        canPrice ? t('USD · configured rates','美元 · 按配置费率') : t('Priced ','已定价 ')+pct(priced,n)],
    [t('Cache read share','输入缓存读取占比'),pct(sums[1],input),compact(sums[1])+t(' cached tokens',' 缓存读取')],
    [t('Usage records','用量记录'),exact(records),activeDays+t(' active days',' 天有活动')]
  ];
  $('cards').replaceChildren();
  for (const [label,num,hint] of cards) {
    const card = add($('cards'),'article');
    add(card,'small',label);
    add(card,'strong',num);
    add(card,'small',hint);
  }
  const uncertain = sum(rows.filter(r=>r.project===projectOrigin),total);
  const notices = [];
  if (!inRange) notices.push(t('Estimated total out of range. Check rates.',
    '估算总额超出范围，请检查费率。'));
  if (uncertain && !data.shared) notices.push(t(
    'The total includes '+exact(uncertain)+' Codex tokens of uncertain origin. Some may repeat earlier usage. Filter by “Uncertain origin” to inspect them.',
    '合计包含 '+exact(uncertain)+' 个来源未确定的 Codex Token，可能与分支前的用量重复。可选择“来源未确定”单独查看。'));
  if (missing.length && !data.shared) notices.push(
    t('Missing rates for '+compact(n-priced)+' tokens. Edit rates to see the full estimate.',
      compact(n-priced)+' 个 Token 缺少费率。点击“调整费率”补齐后查看总额。') +
    (priced ? t(' Priced subtotal: ',' 已定价部分合计 ')+money(estimate) : ''));
  $('note').replaceChildren();
  for (const message of notices) add($('note'),'span',message);
  let offset = 0;
  $('breakdown').replaceChildren();
  const slices = sums.map((v,i)=>{
    const line = add($('breakdown'),'div','','stat');
    const name = add(line,'span');
    add(name,'i','','dot').style.background = palette[i];
    name.append(labels()[i]);
    const amount = add(line,'span',compact(v));
    add(amount,'small',pct(v,n));
    const from = offset;
    offset += n ? 100*v/n : 0;
    return palette[i]+' '+from+'% '+offset+'%';
  });
  document.querySelector('.ring').style.background = n ? 'conic-gradient('+slices.join(',')+')' : '#edf0f5';
  $('ringNum').textContent = compact(n);
  $('ringText').textContent = 'Tokens';
  renderSubscription();
  renderBudget(rows,dateIndex(end)-dateIndex(start)+1);
  const spikes = renderSpikes(filtered,start);
  renderChart(rows,start,spikes);
  renderWeekly(filtered);
  if (!data.shared) {
    renderCache(rows);
    breakdown(rows,n);
    renderScenarios(sums,rows.length,canPrice ? estimate : null);
  }
}

function editRates() {
  $('entries').replaceChildren();
  $('warning').textContent = '';
  for (const model of objects('model')) {
    const fieldset = add($('entries'),'fieldset');
    fieldset.dataset.model = model;
    add(fieldset,'b',model);
    fields.forEach((key,i)=>{
      const input = add(add(fieldset,'label',labels()[i]),'input');
      input.type = 'number';
      input.step = 'any';
      input.min = '0';
      input.placeholder = '—';
      input.value = prices.get(model)?.[key] ?? '';
    });
  }
  $('rates').showModal();
}

function readForm() {
  if (!$('form').reportValidity()) return null;
  const result = new Map();
  for (const row of document.querySelectorAll('fieldset')) {
    const inputs = [...row.querySelectorAll('input')];
    if (inputs.every(x=>x.value==='')) continue;
    const invalid = inputs.find(x=>x.value==='' || !Number.isFinite(x.valueAsNumber*Number.MAX_SAFE_INTEGER));
    if (invalid) {
      invalid.focus();
      $('warning').textContent = t('Fill all four rates or clear this model. Check the amounts.',
        '请填写完整的四项合理费率，或将该模型整行清空。');
      return null;
    }
    result.set(row.dataset.model,Object.fromEntries(fields.map((k,i)=>[k,inputs[i].valueAsNumber])));
  }
  $('warning').textContent = '';
  return result;
}
$('edit').onclick = editRates;
$('close').onclick = ()=>$('rates').close();
$('form').onsubmit = event=>{
  event.preventDefault();
  const next = readForm();
  if (!next) return;
  prices = next;
  $('rates').close();
  draw();
};
$('download').onclick = ()=>{
  const next = readForm();
  if (!next) return;
  saveSettings(Object.fromEntries(next),'rates.json');
};
function saveSettings(obj,filename) {
  const text = JSON.stringify(obj,null,2);
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([text],{type:'application/json'}));
  link.download = filename;
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),1000);
};
$('language').onclick = ()=>{ zh = !zh; initialize(); };
$('vol').onclick = ()=>{ dollars = false; draw(); };
$('usd').onclick = ()=>{ dollars = true; draw(); };
$('reset').onclick = ()=>{
  for (const el of document.querySelectorAll('.filters select')) el.selectedIndex = 0;
  group = data.shared ? 'tool' : 'project';
  weeklyGroup = group;
  dollars = false;
  draw();
};
let subReady=false;
const subPresets=()=>data.catalog?.plans || {};
function presetPrice() {
  const selected=subPresets()[$('plan').value];
  const mode=$('billing').value;
  const value=mode==='custom' ? null : selected?.[mode==='year'?2:1];
  return value==null ? '' : String(value);
}
function loadFee() {
  $('fee').value=presetPrice();
}
function setupSubscription() {
  $('subData').hidden=data.shared;
  if (data.shared) return;
  $('subscription').hidden=false;
  const copy={
    savePlan:t('Download settings','下载设置'),
    subToolLabel:t('Usage source','用量来源'),planLabel:t('Plan · editable price','套餐 · 可改为实付价'),
    billingLabel:t('Billing','付费方式'),seatLabel:t('Seats covered by these logs','日志对应席位数'),
    extraLabel:t('Extra spend this period · USD','本期额外支出合计 · 美元'),
    asOfLabel:t('Month containing this date','选择账期内任意一天'),renewLabel:t('Renewal day · 1–31','每月续费日 · 1–31'),
    fromLabel:t('First date','起始日'),toLabel:t('Last date','结束日'),
    fxLabel:t('Optional · CNY per USD','可选 · 1 美元折合人民币'),
    subHelp:t('Annual fees are divided by 12. Save subscription.json beside the Mac launcher to reuse these settings. Extra charges apply once.',
      '年费按 12 个月分摊。将设置文件放到 Mac 启动脚本旁即可复用，额外支出仅计本期。')
  };
  for (const [k,v] of Object.entries(copy)) $(k).textContent=v;
  const tools=objects('tool');
  $('subToolField').hidden=tools.length===1;
  $('fee').placeholder=t('Amount','填金额');
  function populate(id,options,fallback) {
    const s=$(id), previous=subReady?s.value:fallback;
    s.replaceChildren(...options.map(([value,label])=>new Option(label,value)));
    s.value=previous;
  }
  populate('subTool',[...tools.map(x=>[x,x]),['',t('All sources combined','合并所有来源')]],
    tools.includes('Codex')?'Codex':tools[0]);
  populate('plan',[['',t('Custom · any provider','自定义 · 任意厂商')],
    ...Object.entries(subPresets()).map(([key,[name]])=>[key,name])],'');
  populate('billing',[['month',t('Monthly','按月')],['year',t('Annual · monthly share','按年 · 折算月费')],
    ['custom',t('Custom dates · full fee','自选日期 · 整期费用')]],'month');
  if (!subReady) {
    $('asOf').value=end;
    $('subFrom').value=end.slice(0,8)+'01';
    $('subTo').value=end;
    $('subEditor').hidden=true;
    if (data.demo) { $('fee').value='20'; $('renew').value='13'; }
    if(data.subscription) {
      for(const key of ['tool','plan','billing','seats','renew','fx'])
        $(key==='tool'?'subTool':key).value=data.subscription[key];
      $('fee').value=data.subscription.fee || presetPrice();
    }
    subReady=true;
  }
  $('savePlan').onclick=()=>{
    if ($('savePlan').disabled) return;
    const doc={tool:$('subTool').value};
    for(const id of ['plan','billing','seats','renew','fx']) doc[id]=$(id).value.trim();
    doc.seats=String(Number(doc.seats));
    doc.renew=String(Number(doc.renew));
    const price=parseBudget($('fee').value) || 0;
    doc.fee=Number(presetPrice())===price/100 && presetPrice()!=='' ? '' : usdCents(price).slice(1);
    saveSettings(doc,'subscription.json');
  };
  $('subToggle').onclick=()=>{
    $('subEditor').hidden=!$('subEditor').hidden;
    renderSubscription();
  };
  for (const el of document.querySelectorAll('#subEditor input, #fee')) el.oninput=renderSubscription;
  $('subTool').onchange=()=>{
    $('plan').value='';
    $('extra').value='0';
    $('seats').value='1';
    $('fee').value='';
    renderSubscription();
  };
  $('plan').onchange=$('billing').onchange=()=>{
    loadFee();
    renderSubscription();
  };
  const c=data.catalog, d=c?.dates;
  $('subSource').textContent=data.demo?t('Sample usage and model rates · how this works','合成用量与虚构模型费率 · 计算说明'):
    t('Price sources · ','价格来源 · ')+(c?.auto?t('Daily checks on startup','启动时每日检查'):t('Offline','离线模式'));
  $('subNote').textContent=(d?t('Models.dev rates ','Models.dev 模型费率 ')+d.models+
    t(' · GeekInData AI (ai.geekindata.com, CC BY 4.0, adapted) personal / team ',' · GeekInData AI（ai.geekindata.com，CC BY 4.0，已整理）个人 / 团队 ')+d.personal+' / '+d.teams+
    ' · GitHub '+d.github+' · Kiro '+d.kiro+'. ' : '')+
    t('Local overrides win. Standard text rates use the logged input count per record for available tiers. Missing cache prices use regular input. Speed, regional terms, tools and credits can change actual charges. This offline file never refreshes itself. Run python3 agentcost.py --updates on to enable daily price checks when generating new reports.',
      '手动费率优先。按标准文本价估算，有阶梯时按单条记录的输入量计算。缺少缓存单价时按普通输入价。加速模式、地区、工具和积分会影响实付。离线文件不会自行更新。运行 python3 agentcost.py --updates on 可在生成新报告时每日检查价格。');
}
// The headline follows the billing cycle. Drill-down filters never alter it.
function summaryDate(value,year=false) {
  return new Intl.DateTimeFormat(zh?'zh-CN':'en-US',{
    timeZone:'UTC', month:'short', day:'numeric', year:year?'numeric':undefined
  }).format(new Date(value+'T00:00:00Z'));
}
function readableTokens(n) {
  if (!zh) return compact(n);
  const unit=n>=1e8?1e8:n>=1e4?1e4:1;
  return (n/unit).toLocaleString('zh-CN',{maximumFractionDigits:2})+
    (unit===1e8?' 亿':unit===1e4?' 万':'');
}

function miniChart(daily,priced) {
  const chart=$('miniBars'), caption=$('miniCaption');
  chart.replaceChildren();
  $('history').hidden=daily.size<2;
  if (daily.size<2) return;
  const dates=[...daily.keys()].sort();
  const first=dateIndex(dates[0]),last=dateIndex(dates[dates.length-1]);
  const step=Math.ceil((last-first+1)/31);
  const bins=Array.from({length:Math.ceil((last-first+1)/step)},()=>null);
  for (const [date,entry] of daily) {
    const i=Math.floor((dateIndex(date)-first)/step);
    bins[i]=(bins[i]||0)+(priced?entry.usd:entry.tokens);
  }
  const peak=Math.max(...bins);
  const label=step===1?t('Daily ','每日'):t(step+'-day ','每 '+step+' 天');
  caption.textContent=label+(priced?t('API value','估值'):t('tokens','用量'));
  bins.forEach((value,i)=>{
    const bin=add(chart,'div');
    if (value===null) return;
    const from=first+step*i;
    const range=summaryDate(day(from))+(step===1?'':' – '+summaryDate(day(Math.min(last,from+step-1))));
    bin.title=range+' · '+(priced?money(value):exact(value)+' tokens');
    const bar=add(bin,'i');
    bar.style.height=peak?100*value/peak+'%':'0%';
    if (i===bins.length-1) bar.className='latest';
  });
}

function renderSubscription() {
  const shared=data.shared, mode=$('billing').value, custom=mode==='custom', annual=mode==='year';
  const tool=shared?'':$('subTool').value;
  const period=shared?{start:data.rows[0].day,end}:custom
    ?{start:$('subFrom').value,end:$('subTo').value}
    :planCycle($('asOf').value,Number($('renew').value));
  const content=$('subContent'),warn=$('overviewWarning');
  content.replaceChildren();
  $('planDetails').textContent='';
  $('savePlan').disabled=true;
  $('figures').replaceChildren();
  warn.replaceChildren();
  warn.hidden=true;
  const notice=msg=>{warn.hidden=false;add(warn,'div',msg);};
  const expanded=!$('subEditor').hidden;
  $('subToggle').textContent=expanded?t('Collapse','收起'):t('Plan settings','套餐设置');
  $('subToggle').setAttribute('aria-expanded',expanded);
  for(const id of ['fromField','toField']) $(id).hidden=!custom;
  for(const id of ['renewField','asOfField']) $(id).hidden=custom;
  const seats=Number($('seats').value);
  $('feeLabel').textContent=(annual?t('Annual fee','年费'):custom?t('Period fee','本期费用'):t('Monthly fee','月费'))+
    (seats>1?t(' per seat',' / 席'):'');
  const scope=tool||t('All tools','全部工具');
  $('summaryTitle').textContent=scope;
  $('periodLabel').textContent='';
  $('headline').textContent='—';
  $('valueHint').textContent='';
  $('history').hidden=true;
  if (!period?.start || !period.end || period.start>period.end) {
    notice(t('Check your billing dates.','请检查账期起止日期和续费日。'));return;
  }
  const daily=new Map();
  let tokens=0,missing=false,unknownOrigin=false,value=0;
  for (const row of data.rows) {
    if ((tool && row.tool!==tool) || row.day<period.start || row.day>period.end) continue;
    const entry=daily.get(row.day)||{tokens:0,usd:0};
    const cost=priceUsage(row,prices.get(row.model));
    if (cost===null) missing=true;
    if (row.project===projectOrigin) unknownOrigin=true;
    entry.tokens+=total(row);
    tokens+=total(row);
    entry.usd+=cost??0;
    value+=cost??0;
    daily.set(row.day,entry);
  }
  const days=[...daily.keys()].sort(), first=days[0],last=days[days.length-1];
  if (!last) {notice(t('No usage recorded for this period.','本期未找到用量记录。'));return;}
  const priced=!shared && !missing && Number.isSafeInteger(costCents(value));
  $('summaryTitle').textContent=scope+' · '+(priced?t('Estimated API value','API 等价估值'):t('Token usage','Token 用量'));
  $('periodLabel').textContent=summaryDate(first,true)+(first===last?'':' – '+summaryDate(last,first.slice(0,4)!==last.slice(0,4)));
  $('headline').textContent=priced?money(value):readableTokens(tokens);
  $('headline').title=exact(tokens)+' tokens';
  $('valueHint').textContent=priced?t('Estimated at API rates. Actual charges may differ.','按 API 单价折算，实际扣费以账单为准。'):
    shared?t('Shared usage summary','精简用量摘要'):t('API estimate unavailable','暂时无法计算完整估值');
  miniChart(daily,priced);
  const dateNow=new Date();
  const today=day(Math.floor((dateNow.getTime()-(data.utc?0:dateNow.getTimezoneOffset()*60000))/86400000));
  const latest=last===today && !data.demo?t('Today','今日'):summaryDate(last);
  const figure=(title,text,tooltip)=>{
    const cell=add($('figures'),'div');
    add(cell,'span',title);
    add(cell,'b',text).title=tooltip||text;
  };
  const recent=daily.get(last);
  figure(latest+(priced?t(' · value','估值'):t(' · tokens','用量')),priced?money(recent.usd):readableTokens(recent.tokens),exact(recent.tokens)+' tokens');
  if (priced) figure(t('Total tokens','累计 Token'),readableTokens(tokens),exact(tokens));
  else figure(t('Active days','活跃天数'),String(days.length));
  if (shared) return;
  const stats=data.stats||{};
  if(!priced) {
    notice(missing?t('Some rates are missing.','部分模型缺少单价。'):t('Estimate out of range.','估值超出范围。'));
    add(warn,'button',t('Edit rates','补充费率')).onclick=editRates;
  }
  if(unknownOrigin||stats.invalid||stats.unreadable) notice(t('Some usage may be missing or duplicated. The multiple is unavailable.',
    '记录可能缺失或重复，暂不计算倍数。'));
  else if(stats.no_usage) notice(t('Some events lacked token counts.','部分事件缺少 Token 计数。'));
  const parseAmount=id=>/^(0+([.]0{1,2})?|[.]0{1,2})$/.test($(id).value.trim())?0:parseBudget($(id).value);
  const fee=parseAmount('fee'),extra=parseAmount('extra'),fx=$('fx').value.trim();
  if(seats<1 || !Number.isSafeInteger(seats) || seats>100000 || extra===null ||
      (fx && (!/^\d+(\.\d{1,6})?$/.test(fx) || Number(fx)<=0 || Number(fx)>100000))) {
    notice(t('Check seats, extra charges and exchange rate.','请检查席位数、额外支出和汇率。'));return;
  }
  if (fx && priced) $('valueHint').textContent='≈ ¥'+(value*Number(fx)).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2})+' · '+$('valueHint').textContent;
  if (fee===null) {
    content.textContent=$('fee').value?t('Use up to two decimal places.','请填非负金额，最多两位小数。'):
      priced?t('Enter a fee to compare.','填入金额即可对比。'):'';
    return;
  }
  const x=subscriptionValue(data.rows,prices,{...period,fee,extra,seats,annual,tool},data.stats);
  if(!x){notice(t('Amount out of range.','金额超出范围。'));return;}
  $('savePlan').disabled=custom || !tool;
  if (x.multiple!==null) {
    const baseline=annual || seats>1 || extra || custom ? t('period spend','本期支出'):t('monthly fee','月费');
    add(content,'span',t('Value vs '+baseline+' ','估值相当于'+baseline+'的 '));
    add(content,'b',x.multiple.toFixed(2)+(zh?' 倍':'×'));
  } else if (!x.spend) content.textContent=t('No fee to compare.','零支出不计算倍数。');
  const details=[period.start+' – '+period.end,t('Spend ','支出 ')+usdCents(x.spend)];
  if (x.difference!==null) details.push(t('Difference ','差额 ')+signed(x.difference,usdCents));
  $('planDetails').textContent=details.join(' · ');
}
initialize();
