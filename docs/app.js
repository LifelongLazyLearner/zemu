'use strict';
const $ = id => document.getElementById(id);
const mobile = matchMedia('(max-width:850px)');
const key = 'zemu.saved.v1';
const filters = {family:'职能', industry:'行业', seniority:'资历', workMode:'办公方式', ownership:'企业背景'};
let employers, data, page = 'jobs', selected = null, saved = new Set();
const follows = new Map();
const memoryKey = 'zemu.follows.v1';
const pageKey = 'zemu.view';
try {
  const view = localStorage.getItem(pageKey);
  if (['companies','jobs'].includes(view)) page = view;
} catch {}
const temporary = new Set();
function persisted(k) {
  temporary.delete(k);
  $('storage').hidden = !temporary.size;
}
function remember(k, value) {
  try { localStorage.setItem(k, value); }
  catch {
    temporary.add(k);
    $('storage').hidden = false;
    return;
  }
  persisted(k);
}
function rolesFor(id) {
  const current=[], pending=[];
  for (const job of data.jobs) {
    if (job.employerId===id) (due(job)?pending:current).push(job);
  }
  return {current,pending};
}
const currentIds = id => data.jobs.filter(j=>j.employerId===id).map(j=>j.id);
const isNew = j => follows.has(j.employerId) && !follows.get(j.employerId).includes(j.id) && !due(j);
function followButton(e,compact=false) {
  const id = e.employerId, has = follows.has(id);
  const b = button(compact ? (has?'✓':'＋') : (has?'✓ 已关注':'＋ 关注公司'), () => {
    if (has) follows.delete(id); else follows.set(id, currentIds(id));
    remember(memoryKey,JSON.stringify([...follows]));
    refreshReading(compact?null:'.follow');
  },compact?'save':'pill follow');
  b.setAttribute('aria-label',(has?'取消关注 ':'关注 ')+e.name);
  b.setAttribute('aria-pressed',String(has));
  return b;
}
const pressed = id => $(id).getAttribute('aria-pressed') === 'true';
const due = job => Date.parse(job.reviewUntil) <= Date.now();
const places = job => job.cities.join(' / ') + (job.pool === 'remote' ? ' · 远程' : '');

// All imported strings are text. Only absolute HTTPS destinations may leave the site.
function el(tag, text = '', cls = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = cls;
  return node;
}
function button(text, action, cls) {
  const b = el('button', text, cls);
  b.onclick = action;
  return b;
}
function link(label, url, cls) {
  const a = el('a', label + ' ↗', cls);
  if (/^https:\/\//i.test(url)) {
    let target;
    try { target = new URL(url); } catch { return a; }
    if (target.username || target.password || target.port || target.protocol !== 'https:') return a;
    a.href = target.href;
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
  }
  return a;
}
function section(title, text) {
  const s = el('section');
  s.append(el('h3', title), el('p', text || '待确认'));
  return s;
}
function profile(node, c) {
  if (!c) return;
  node.append(followButton(c));
  if (temporary.has(memoryKey)) node.append(el('p','关注更改仅在本页有效，刷新后会丢失。','notice'));
  if (c.industry) node.append(el('p',[c.industry,c.ownership==='未确认'?'':c.ownership].filter(Boolean).join(' · '),'company-name'));
  if(c.ownershipSource && ![c.source,c.extraSource].includes(c.ownershipSource)) node.append(link('企业背景依据',c.ownershipSource));
  if(c.careers) node.append(link('官方招聘',c.careers,'primary-link'));
  if(!c.product) {
    if(c.presenceUrl) node.append(link('相关资料',c.presenceUrl));
    return;
  }
  node.append(section('产品在做什么', c.product), section('服务谁', c.audience));
  if (c.remoteEligibility) node.append(section('远程资格', c.remoteEligibility.text), link('资格依据', c.remoteEligibility.source));
  const links = el('div', '', 'actions');
  if (c.source !== c.careers) links.append(link('公司资料', c.source));
  if (c.extraSource && c.extraSource !== c.source) links.append(link('补充来源', c.extraSource));
  node.append(links, el('small', [c.legalName, c.checkedOn ? '核查于 ' + c.checkedOn : ''].filter(Boolean).join(' · ')));
}
// On phones the drawer covers the page. Keep the desktop split view interactive.
function showDetail(visible, label='') {
  const drawer=$('detail');
  drawer.hidden=!visible;
  const modal=visible && mobile.matches;
  if (!modal && !drawer.getAttribute('aria-modal')) return;
  for (const node of document.querySelectorAll('.topbar, main > :not(#layout), #list')) node.inert=modal;
  if (modal) {
    drawer.setAttribute('role','dialog');
    drawer.setAttribute('aria-modal','true');
    drawer.setAttribute('aria-label',label);
  } else {
    for (const attr of ['role','aria-modal','aria-label']) drawer.removeAttribute(attr);
  }
}
function details(item) {
  const d = $('detail');
  d.replaceChildren(button('关闭 ×', closeDetail, 'close'));
  showDetail(true, page==='jobs'?item.title:item.name);
  d.scrollTop = 0;
  if (page === 'companies') {
    d.append(el('h2', item.name));
    profile(d, item);

    const {current,pending}=rolesFor(item.employerId);
    const roleButton = j => button((isNew(j)?'新收录 · ':'')+j.title, () => {
      page = 'jobs'; reset(); selected = j;
      $('expired').setAttribute('aria-pressed',String(due(j)));
      render(); details(j); d.focus();
    }, 'pill');
    if (current.length) d.append(el('h3','复核期内'), ...current.map(roleButton));
    if (pending.length) d.append(section('待复核','这些职位是否仍在招聘，请查看雇主原文。'), ...pending.map(roleButton));
    if (!current.length && !pending.length) d.append(section('相关岗位','择木暂未收录这家公司的职位。'));
    if (follows.has(item.employerId) && !temporary.has(memoryKey)) d.append(el('p','关注保存在此浏览器。下次打开「找职位」可查看关注动态。','highlight'));
    return;
  }
  const j = item;
  d.append(el('h2', j.title), el('p', j.company, 'company-name'),
    el('div', [places(j), j.family,j.employmentType==='full_time'&&!j.mode?.includes('全职')?'全职':null,j.mode==='办公方式未披露'?null:j.mode,j.experience,j.salary].filter(v=>v && v!=='详见官网' && !v.includes('待确认')).join(' · '), 'drawer-meta'));
  d.append(saveButton(j));
  if (temporary.has(key)) d.append(el('p','收藏更改仅在本页有效，刷新后会丢失。','notice'));
  const links = el('div', '', 'actions');
  if (due(j)) d.append(el('p', '复核期限已过，在招状态待确认。', 'notice'));
  else {
    const apply=link(j.source === 'Jobicy' ? '查看来源' : '前往申请', j.applyUrl || j.url, 'primary-link');
    apply.onclick = event => {
      if (due(j)) { event.preventDefault(); refreshExpiry(); }
    };
    links.append(apply);
  }
  if (due(j) || (j.applyUrl && j.applyUrl !== j.url)) links.append(link('职位原文', j.url));
  if (j.evidence && j.evidence !== j.url) links.append(link('核验依据', j.evidence));
  d.append(links, section('这个岗位会做什么', j.roleSummary));
  const facts = j.workplaceEvidence || {};
  const labels = {language:'语言要求', collaboration:'协作范围', reporting:'汇报关系', autonomy:'决策范围',
    schedule:'时间安排', travel:'出差', benefits:'福利', location:'工作地点'};
  if(Object.keys(facts).some(k=>k!=='application')){
    const panel=el('section','','facts');
    panel.append(el('h3','招聘原文披露'));
    for(const [key,value] of Object.entries(facts)){
      if(key==='application') continue;
      const line=el('p');
      line.append(el('strong',labels[key]),el('span',value));
      panel.append(line);
    }
    d.append(panel);
  }
  const reminders=[];
  if (j.pool==='remote') {
    reminders.push(/外勤|经常出差/.test(j.mode+(facts.location||''))?'岗位涉及外勤，先确认出差范围和频率。':'先确认可常驻的城市、签约主体和跨时区工作要求。');
  }
  if (j.workMode==='通勤圈限制') reminders.push('有通勤距离要求，请先确认住址是否符合。');
  if (facts.application) reminders.push(facts.application);
  else if (facts.location?.includes('申请表')) reminders.push('请查看原文中的申请表问题，确认自己满足地点和工作许可要求。');
  if (reminders.length) {
    const notes=section('投递前须知',reminders.join(' '));
    notes.className='notice';
    d.append(notes);
  }
  const questions=[];
  if (j.pool==='remote') questions.push('劳动合同由哪家主体签署？工作日最晚需要在线到北京时间几点？');
  if (j.workMode==='通勤圈限制') questions.push('哪些情况需要到办公室？通常提前多久通知？');
  if (facts.travel || /外勤/.test(j.mode)) questions.push('过去一个季度，团队平均每月有几天需要出差或外勤？');
  if (facts.reporting) questions.push('直属主管与合作团队的优先级不一致时，由谁决定？');
  if (facts.autonomy) questions.push('能举一个最近由这个岗位直接拍板的项目决定吗？');
  if(!j.workMode || j.workMode==='未披露' || j.workMode==='混合') questions.push('每周需到办公室几天？');
  if(j.pool!=='remote' && !facts.schedule) questions.push(facts.collaboration?'跨时区会议通常安排在什么时候？':'团队如何安排核心工时和高峰期工作？');
  if(!facts.autonomy) questions.push('哪些决定可以独立做，哪些需要审批？');
  if(!facts.reporting) questions.push('直属主管和主要合作团队分别在哪里？');
  if(questions.length) {
    const panel=el('section'), list=el('ol');
    panel.append(el('h3','面试时可以问'),list);
    for (const question of questions.slice(0,3)) list.append(el('li',question));
    d.append(panel);
  }
  d.append(section('来源与时效', (j.source === 'official' ? '雇主招聘页' : j.source) +
    ' · 核查于 ' + j.verifiedAt + ' · 内部复核 ' + new Date(j.reviewUntil).toLocaleString('zh-CN')));
  const company = employers.get(j.employerId);
  if (company) {
    d.append(button('查看 '+company.name+' 的档案和职位',()=>{
      page='companies'; reset(); selected=company; render(); details(company); d.focus();
    },'pill'));
    profile(d,company);
  }
}
function closeDetail() {
  if ($('detail').hidden) return;
  showDetail(false);
  $('list').querySelector('.selected .job-main')?.focus({preventScroll:true});
}
// Keep an open detail only if the same record still passes all filters.
function refreshReading(focusSelector=null) {
  const drawer=$('detail');
  const reading=drawer.hidden?null:selected;
  const top=drawer.scrollTop;
  render();
  if (!reading || selected!==reading) return;
  if (mobile.matches) {
    details(reading);
    drawer.focus({preventScroll:true});
  }
  drawer.scrollTop=top;
  if (focusSelector) drawer.querySelector(focusSelector)?.focus({preventScroll:true});
}
function saveButton(item,compact=false) {
  const has=saved.has(item.id);
  const label=has?'取消收藏':'收藏';
  const star=button((has?'★':'☆')+(compact?'':' '+label), () => {
    if (has) saved.delete(item.id); else saved.add(item.id);
    remember(key,JSON.stringify([...saved]));
    refreshReading(compact?null:'.save-detail');
  },compact?'save':'pill save-detail');
  star.setAttribute('aria-label',label+' '+item.title);
  star.setAttribute('aria-pressed',String(has));
  return star;
}

function savedSummary(jobs) {
  const info=$('savedInfo');
  info.replaceChildren();
  info.hidden=!jobs || !pressed('saved') || !saved.size;
  if (info.hidden) return;
  const known=data.jobs.filter(j=>saved.has(j.id));
  const past=known.filter(due).length, current=known.length-past, missing=saved.size-known.length;
  const summary='全部收藏 · 复核期内 '+current+' · 待复核 '+past+(missing?' · 本期未收录 '+missing:'');
  info.append(el('span',summary));
  const expired=pressed('expired');
  if (expired?current:past) info.append(button(expired?'查看全部复核期内收藏':'查看全部待复核收藏',()=>{
    reset();
    $('saved').setAttribute('aria-pressed','true');
    $('expired').setAttribute('aria-pressed',String(!expired));
    render();
    $('saved').focus({preventScroll:true});
  },'pill'));
  if (missing) info.append(el('small','本期未收录的职位仍保留收藏标记，招聘状态未知。'));
}
function row(item) {
  const isJob = page === 'jobs';
  const r = el('article', '', 'job-row' + (item === selected ? ' selected' : ''));
  r.append(isJob ? saveButton(item,true) : followButton(item,true));
  const open = button('', () => {
    selected = item;
    $('list').querySelector('.selected')?.classList.remove('selected');
    r.classList.add('selected');
    details(item); $('detail').focus({preventScroll:true});
  }, 'job-main');
  open.append(el('h3', isJob ? item.title : item.name),
    el('p', isJob ? [item.company,item.family,item.workMode==='未披露'?'':item.workMode].filter(Boolean).join(' · ') : [item.industry,item.ownership==='未确认'?'':item.ownership,item.legalName].filter(Boolean).join(' · ') || '公司档案'));
  if (isJob) {
    const facts=item.workplaceEvidence||{};
    const highlight = facts.application || facts.schedule || facts.travel || facts.reporting || facts.location || facts.language || facts.autonomy || facts.collaboration;
    if (highlight) open.append(el('span',highlight,'highlight'));
  } else if(item.product) open.append(el('span',item.product,'highlight'));
  const meta = el('div', '', 'job-meta');
  if (isJob) {
    if(isNew(item)) meta.append(el('b','新收录'));
    meta.append(el('strong', places(item)), item.verifiedAt);
  }
  else {
    const {current,pending}=rolesFor(item.employerId), updates=current.filter(isNew).length;
    if(updates) meta.append(el('b',updates+' 条新收录'));
    if (current.length) meta.append(el('span','复核期内 '+current.length));
    if (pending.length) meta.append(el('span','待复核 '+pending.length));
    if (!current.length && !pending.length) meta.append('暂未收录职位');
  }
  r.append(open, meta);
  return r;
}
// Remember only the currently rendered groups, never persist expansion.
const groupPanels=new Map();
let visibleUpdates=[];
const filterNames={...filters, city:'地区', hiring:'收录状态'};
let unavailableFilters=[];
const normalize = value => value.normalize('NFKC').toLowerCase().trim();
const synonyms = [
  '杭州 hangzhou', '上海 shanghai', '远程 remote', '混合 hybrid', '英文 英语 english',
  '苹果 apple', '亚马逊 amazon', '爱彼迎 airbnb', '博世 bosch', '道富 state-street',
  '工程师 engineer engineering', '软件 software', '设计师 designer', '市场营销 marketing',
  '财务 finance', '供应链 supply-chain', '运营 operations', '招聘 recruiting',
  '数据 data', '法务 legal', '采购 procurement', '销售 sales', '人力资源 hr',
  '名义雇主 eor', '产品经理 pm product-manager', '产品 product', '机器学习 ml', '人工智能 ai'
].map(group=>group.split(' '));
const aliases = new Map(synonyms.flatMap(group=>group.map(term=>[term,group])));
const unhyphenate = text => text.replace(/[-‐‑]/g,' ');
function searchIndex(x) {
  const text=normalize([x.company,x.name,x.title,x.family,x.mode,x.roleSummary,x.product,x.audience,
    x.legalName,x.industry,x.seniority,x.ownership,x.workMode,...(x.cities||[]),
    x.pool==='remote'?'远程':'',...Object.values(x.workplaceEvidence||{})].join(' '));
  return {text, spaced:unhyphenate(text), words:new Set(text.match(/[a-z0-9]+/g)||[])};
}
function matches(index, terms) {
  return terms.every(term=>(aliases.get(term)||[term]).some(word=>{
    if (aliases.has(word) && /^[a-z]+$/.test(word)) return index.words.has(word);
    return index.text.includes(word) || (/.[-‐‑]./.test(word) && index.spaced.includes(unhyphenate(word)));
  }));
}
// A location restriction or a negative sentence can also contain “remote”.
const remoteTerm = term => /^(?:remote|(?:中国大陆|中国|全)?远程(?:办公|工作)?)$/.test(term);
// The remote pool already guarantees this geography even when the title omits it.
const remoteScope = new Set(['中国','中国大陆','china','mainland']);
const indexes=new WeakMap();
function searchable(item) {
  if (!indexes.has(item)) indexes.set(item,searchIndex(item));
  return indexes.get(item);
}
// Ignore late clipboard results after a view change or a newer copy request.
let copyRequest=0;
function render() {
  copyRequest++;
  $('shareStatus').hidden=true;
  const jobs = page === 'jobs', rules = page === 'rules';
  document.querySelectorAll('[data-page]').forEach(b => b.classList.toggle('active', b.dataset.page === page));
  $('title').textContent = rules?'规则与来源':'回国工作，也能保留你喜欢的工作方式。';
  $('intro').textContent = rules?'每条记录都可以回到原始来源。':jobs?'优先看杭州与中国大陆远程，也收录上海机会。':'先了解公司，关注感兴趣的团队，之后回来查看新职位。';
  const changes=data.jobs.filter(isNew);
  const hiring = new Set(data.jobs.filter(j=>!due(j)).map(j=>j.employerId));
  $('tools').hidden = rules;
  savedSummary(jobs);
  $('search').placeholder = jobs ? '多词搜索，如 杭州 engineer' : '搜索公司、业务或产品';
  $('following').textContent = '我的关注 '+data.employers.filter(e=>follows.has(e.employerId)).length;
  $('changes').hidden = !jobs || (!changes.length && !pressed('changes'));
  $('changes').textContent = '关注动态 '+changes.length;
  $('markRead').hidden = true;
  $('hiring').hidden = jobs || rules;
  for (const id of ['city','family','seniority','workMode','saved','expired']) $(id).hidden = !jobs;
  for(const k of Object.keys(filters)){
    const select=$(k);
    const rows=jobs ? data.jobs : data.employers;
    if(!rules && select.datasetPage!==page){
      select.replaceChildren();
      select.add(new Option('全部'+filters[k],''));
      for(const value of new Set(rows.map(r=>r[k]).filter(Boolean))) select.add(new Option(value,value));
      select.datasetPage=page;
    }
    select.hidden=rules || (!jobs && !['industry','ownership'].includes(k)) || select.children.length<2;
  }
  showDetail(false);
  const list = $('list');
  const expanded=new Map();
  for (const [id,{panel,first}] of groupPanels) {
    if (panel.open) expanded.set(id,first);
  }
  groupPanels.clear();
  list.className = rules ? 'wide' : '';
  list.replaceChildren();
  $('share').disabled=unavailableFilters.length>0;
  if (unavailableFilters.length) {
    // Never silently broaden an old shared search or display raw URL values.
    selected=null;
    visibleUpdates=[];
    $('detail').replaceChildren();
    $('sub').textContent='分享条件未完整恢复';
    list.append(el('p','链接中的'+unavailableFilters.map(k=>filterNames[k]).join('、')+'选项在当前列表中不可用。请重新选择，或跳过这些条件。','notice'),
      button('跳过失效条件并查看结果',()=>{ clearTopic(); render(); $('search').focus(); },'pill'));
    return;
  }
  if (rules) {
    $('sub').textContent = '每条记录可回到原始来源。请在投递前确认最新状态。';
    for (const [title, body] of [
      ['范围','面向准备回国和已经回国的求职者，优先杭州和中国大陆可远程职位，也看上海。按团队职责筛选，收录研发、专业职能和独立创业团队。暂不收录实习、独立合同工、人力外包或产线倒班岗位。'],
      ['证据','工作方式以具体岗位的原文为准。企业背景不能说明工时、管理风格或福利。公司入档不代表正在招聘。'],
      ['时效','「复核期内」表示上次核查时可以申请。「待复核」表示已到下次核查时间。申请前请以雇主原文为准。'],
      ['收藏与隐私','搜索和筛选在浏览器内完成。收藏、关注、已读状态和上次入口仅保存在当前浏览器。关注后再次打开网站，点击找职位中的关注动态，查看上次标记已读后新收录的岗位。没有后台推送。网站托管服务可能记录访问请求。点击外链后适用对方的隐私政策。']
    ]) list.append(section(title,body));
    return;
  }
  const q = normalize($('search').value);
  const terms = [...new Set(q.split(/\s+/))];
  const remoteOnly=jobs && terms.some(remoteTerm);
  const keywords=remoteOnly?terms.filter(t=>!remoteTerm(t) && !remoteScope.has(t)):terms;
  const all = jobs ? data.jobs : data.employers;
  const matchesFilters = x => {
    if (remoteOnly && x.pool!=='remote') return false;
    if (jobs && pressed('saved') && !saved.has(x.id)) return false;
    if (pressed('following') && !follows.has(x.employerId)) return false;
    if (jobs && pressed('changes') && !isNew(x)) return false;
    if (!jobs && $('hiring').value && (hiring.has(x.employerId))!==($('hiring').value==='yes')) return false;
    const city = $('city').value;
    if (jobs && city && !(city === 'remote' ? x.pool === 'remote' : x.cities.includes(city))) return false;
    for(const k of Object.keys(filters)) if($(k).value && x[k]!==$(k).value) return false;
    return !q || matches(searchable(x),keywords);
  };
  const items = all.filter(x=>(!jobs || due(x)===pressed('expired')) && matchesFilters(x));
  visibleUpdates=jobs?items.filter(isNew):[];
  $('markRead').hidden = !pressed('changes') || !visibleUpdates.length;
  const priority = x => x.pool==='remote'||x.cities.includes('杭州') ? 0 : 1;
  if (jobs) items.sort((a,b)=>priority(a)-priority(b) || b.verifiedAt.localeCompare(a.verifiedAt));
  else items.sort((a,b)=>
    Number(follows.has(b.employerId))-Number(follows.has(a.employerId)) ||
    Number(hiring.has(b.employerId))-Number(hiring.has(a.employerId)));
  $('expired').textContent = '待复核 ' + data.jobs.filter(due).length;
  $('sub').textContent = jobs ? items.length + (pressed('expired') ? ' 个待复核岗位 · 在招状态待确认' : ' 个复核期内职位')
    : items.length + ' 家公司 · 仅统计择木收录的职位';
  if (remoteOnly) $('intro').textContent='仅显示明确支持中国大陆远程办公的职位。限定通勤范围的职位可按城市查找。';
  if (!items.length) {
    selected=null;
    if (remoteOnly && $('city').value && $('city').value!=='remote') {
      list.append(el('p','当前城市筛选只显示当地岗位。清除地区筛选即可查看中国大陆远程职位。','notice'),
        button('清除地区筛选',()=>{ $('city').value=''; clearTopic(); render(); $('city').focus(); },'pill'));
      return;
    }
    if (jobs && !pressed('expired') && !pressed('changes')) {
      const pending=all.filter(x=>due(x) && matchesFilters(x)).length;
      if (pending) {
        list.append(el('p',pending+' 个符合条件的职位待复核，在招状态尚未确认。','notice'),
          button('保留筛选，查看待复核职位',()=>{
            $('expired').onclick();
            $('expired').focus({preventScroll:true});
          },'pill'));
        return;
      }
    }
    list.append(el('p', jobs && pressed('saved') && !saved.size ? '还没有收藏职位。点击职位旁的 ☆ 即可收藏。' :
      jobs && pressed('saved') && !data.jobs.some(j=>saved.has(j.id)) ? '本期没有可查看的收藏职位。' :
      jobs && pressed('saved') && !data.jobs.some(j=>saved.has(j.id) && due(j)===pressed('expired')) ?
        (pressed('expired')?'没有待复核的收藏职位。':'没有复核期内的收藏职位。') :
      pressed('following') && !follows.size ? '还没有关注公司。到「找公司」点击 ＋，下次回来就能看更新。' :
      jobs && !pressed('expired') && data.jobs.length && data.jobs.every(due) ?
      '这份快照中的职位均待复核。当前筛选下没有匹配的职位。' : '没有符合条件的记录，请调整筛选。','notice'));
    return;
  }
  if (!items.includes(selected)) selected = mobile.matches ? null : items[0];
  const grouped=jobs && !q && !pressed('saved') && !pressed('expired') && !pressed('changes') && !pressed('following') && !['city',...Object.keys(filters)].some(k=>$(k).value);
  const ordered=items;
  const groups = new Map();
  if(grouped) for(const job of ordered){
    const key=job.employerId;
    if(!groups.has(key)) groups.set(key,[]);
    groups.get(key).push(job);
  }
  for(const item of ordered){
    const key=item.employerId;
    const group=grouped?groups.get(key):[item];
    if(!group) continue;
    groups.delete(key);
    const previous=expanded.get(key);
    const first=group.includes(previous)?previous:group.includes(selected)?selected:item;
    const entry=row(first);
    if(group.length>1){
      const more=el('details','','similar');
      more.open=expanded.has(key);
      groupPanels.set(key,{panel:more,first});
      more.append(el('summary','这家公司还有 '+(group.length-1)+' 个岗位'));
      for(const j of group) if(j!==first) more.append(row(j));
      entry.append(more);
    }
    list.append(entry);
  }
  if (selected && !mobile.matches) details(selected);
}
function clearTopic(changed) {
  unavailableFilters=changed ? unavailableFilters.filter(k=>k!==changed) : [];
  if (window.location.hash.startsWith('#filters:') || ['#hangzhou','#remote-china'].includes(window.location.hash)) {
    window.history.replaceState(null, '', window.location.pathname + window.location.search);
  }
}
function reset(keepTopic = false) {
  groupPanels.clear();
  if (!keepTopic) clearTopic();
  selected = null;
  for (const id of ['search','city','hiring',...Object.keys(filters)]) $(id).value = '';
  for (const id of ['saved','expired','changes','following']) $(id).setAttribute('aria-pressed','false');
}
// Share only public dropdowns. Never copy input text or browser preferences.
const shareKeys = view => view==='jobs' ? ['city',...Object.keys(filters)] : ['hiring','industry','ownership'];
function shareURL() {
  const url=new URL(window.location.href);
  url.search='';
  url.hash='';
  const params=new URLSearchParams({view:page});
  for(const k of shareKeys(page)) if($(k).value) params.set(k,$(k).value);
  url.hash='filters:'+params;
  return url.href;
}
async function copyFilters() {
  const request=++copyRequest, link=shareURL(), status=$('shareStatus');
  status.hidden=true;
  try {
    await navigator.clipboard.writeText(link);
    if (request!==copyRequest) return;
    status.textContent='已复制，仅包含当前页面和下拉筛选项。';
  } catch {
    if (request!==copyRequest) return;
    const a=el('a','长按或右键复制筛选链接');
    a.href=link;
    status.replaceChildren(a);
  }
  status.hidden=false;
}
// Topic links override the starting view for this visit only.
function openTopic() {
  const hash = window.location.hash;
  unavailableFilters=[];
  if (hash.startsWith('#filters:') && hash.length<=2048) {
    const params=new URLSearchParams(hash.slice(9));
    const view=params.get('view');
    if (!['companies','jobs'].includes(view)) return;
    page=view;
    reset(true);
    // Populate this view's available options before restoring shared values.
    render();
    for(const k of shareKeys(view)) {
      const value=params.get(k);
      if(!value) continue;
      if([...$(k).children].some(option=>option.value===value)) $(k).value=value;
      else unavailableFilters.push(k);
    }
    return;
  }
  if (hash !== '#hangzhou' && hash !== '#remote-china') return;
  page = 'jobs';
  reset(true);
  $('city').value = hash === '#hangzhou' ? '杭州' : 'remote';
}
const snapshotKey = 'zemu.public.v2';
function validSnapshot(d) {
  if (d?.schemaVersion !== 2 || !Array.isArray(d.employers) || !Array.isArray(d.jobs) ||
      !Number.isFinite(Date.parse(d.checkedAt)) || typeof d.checkedAt !== 'string') return false;
  const filled = s => typeof s==='string' && !!s.trim();
  const names = new Set(d.employers.map(e=>e.employerId));
  return names.size===d.employers.length && d.employers.every(e=>filled(e.employerId) && filled(e.name)) &&
    d.jobs.every(j=>names.has(j.employerId) && filled(j.id) && filled(j.title) && filled(j.roleSummary) &&
      filled(j.verifiedAt) && filled(j.reviewUntil) && Number.isFinite(Date.parse(j.reviewUntil)) &&
      Array.isArray(j.cities) && j.cities.length && j.cities.every(filled) && j.workplaceEvidence);
}
function unavailable() {
  $('title').textContent = '暂时无法加载最新数据';
  $('intro').textContent = '请检查网络连接，稍后重试。';
  $('sub').textContent = '';
  $('tools').hidden = true;
  showDetail(false);
  document.querySelectorAll('[data-page]').forEach(b=>b.disabled=true);
  const list = $('list');
  list.className = 'wide';
  const retry = button('重新加载', () => {
    retry.disabled = true;
    $('sub').textContent = '正在重新加载…';
    return start().catch(unavailable);
  },'pill');
  list.replaceChildren(retry);
  try {
    const d = JSON.parse(localStorage.getItem(snapshotKey));
    if (!validSnapshot(d)) return;
    const names = new Map(d.employers.map(e=>[e.employerId,e.name]));
    const day = d.checkedAt.slice(0,10);
    // Cached records are untrusted. Render text only, never links or actions.
    list.append(button('查看上次保存的只读快照（'+day+'）', () => {
      $('title').textContent = '历史快照 · '+day;
      $('intro').textContent = '仅供回顾。在招状态未经核实，请重新加载后再投递。';
      list.replaceChildren(retry);
      if (!d.jobs.length) list.append(el('p','这份快照没有职位记录。'));
      for (const j of d.jobs) {
        const item = section(names.get(j.employerId)+' · '+j.title, j.roleSummary);
        item.append(el('p',places(j)+' · 核查于 '+j.verifiedAt+(due(j)?' · 已过复核期':'')));
        list.append(item);
      }
    },'pill'));
  } catch { /* Retry remains available without storage. */ }
}

function refreshExpiry() {
  if (data.jobs.some(j=>j.pastDue!==due(j))) {
    for(const j of data.jobs) j.pastDue=due(j);
    refreshReading();
    if ($('detail').hidden) $('detail').replaceChildren();
  }
}
function readLists(changed=null) {
  // An unrelated storage event must not discard page-only changes.
  if (changed!==memoryKey) {
    try {
      const ids=JSON.parse(localStorage.getItem(key) || '[]');
      if (Array.isArray(ids) && ids.every(x=>typeof x==='string')) {
        saved=new Set(ids);
        persisted(key);
      }
    } catch { /* Preserve the last readable list. */ }
  }
  if (changed===key) return;
  try {
    const entries=JSON.parse(localStorage.getItem(memoryKey) || '[]');
    if (!Array.isArray(entries) || !entries.every(x=>Array.isArray(x) && typeof x[0]==='string' &&
        Array.isArray(x[1]) && x[1].every(id=>typeof id==='string'))) return false;
    follows.clear();
    for(const [id,items] of entries) follows.set(id,items);
    persisted(memoryKey);
    return true;
  } catch { return false; }
}
function syncLists({key:changed}) {
  if (changed!==null && changed!==key && changed!==memoryKey) return;
  readLists(changed);
  refreshReading();
}

async function start() {
  const res = await fetch('./data/dashboard.json', {cache:'no-cache', credentials:'omit', redirect:'error',
    mode:'same-origin', signal:globalThis.AbortSignal?.timeout?.(15000)});
  if (!res.ok) throw Error();
  data = await res.json();
  const snapshot = validSnapshot(data) ? JSON.stringify(data) : null;
  if (!snapshot && data?.schemaVersion!==1) throw Error();
  if(data.schemaVersion===1){
    data.employers=[...data.companies,...data.watchlist.map(w=>({...w,name:w.employer}))];
    for(const e of data.employers) e.employerId=e.name;
    for(const j of data.jobs) j.employerId=j.company;
  } else if(data.schemaVersion!==2) throw Error('数据版本不兼容');
  employers=new Map(data.employers.map(c=>[c.employerId,c]));
  for(const j of data.jobs){
    const e=employers.get(j.employerId);
    if(e) Object.assign(j,{company:e.name,industry:e.industry,ownership:e.ownership});
  }
  // Other tabs may have changed either list while the request was pending.
  const readable=readLists();
  if(data.schemaVersion===2 && readable) {
    let migrated=false;
    for (const [id,keys] of follows) {
      const entry=data.employers.find(e=>e.name===id);
      if(entry && !follows.has(entry.employerId)) {
        follows.delete(id); follows.set(entry.employerId,keys);
        migrated=true;
      }
    }
    if (migrated) remember(memoryKey,JSON.stringify([...follows]));
  }
  document.querySelectorAll('[data-page]').forEach(b=>b.disabled=false);
  $('date').textContent = '数据快照 ' + data.checkedAt.slice(0,10);
  $('city').add(new Option('全部地区',''));
  for(const [val,name] of [['杭州','杭州'],['remote','中国大陆远程'],['上海','上海']]) $('city').add(new Option(name,val));
  $('markRead').onclick = () => {
    for(const id of follows.keys()) {
      const read=new Set(follows.get(id));
      for (const j of visibleUpdates) if(j.employerId===id) read.add(j.id);
      follows.set(id,[...read]);
    }
    remember(memoryKey,JSON.stringify([...follows]));
    if (!data.jobs.some(isNew)) $('changes').setAttribute('aria-pressed','false');
    render();
  };
  document.querySelectorAll('[data-page]').forEach(b => b.onclick = () => {
    page = b.dataset.page; if(page!=='rules') remember(pageKey,page); reset(); render(); window.scrollTo(0,0);
  });
  $('search').oninput=render;
  for(const k of ['city','hiring',...Object.keys(filters)]) $(k).oninput=()=>{ clearTopic(k); render(); };
  for (const id of ['saved','expired','changes','following']) $(id).onclick = () => {
    $(id).setAttribute('aria-pressed', String(!pressed(id)));
    if(id==='changes' && pressed(id)) $('expired').setAttribute('aria-pressed','false');
    if(id==='expired' && pressed(id)) $('changes').setAttribute('aria-pressed','false');
    render();
  };
  $('share').onclick=copyFilters;
  $('reset').onclick = () => { reset(); render(); };
  for (const j of data.jobs) j.pastDue=due(j);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshExpiry(); });
  window.addEventListener('pageshow', refreshExpiry);
  window.addEventListener('storage', syncLists);
  setInterval(refreshExpiry, 300000);
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && mobile.matches) closeDetail(); });
  mobile.addEventListener('change', render);
  openTopic();
  window.addEventListener('hashchange', () => { openTopic(); render(); });
  render();
  if (snapshot) {
    try { localStorage.setItem(snapshotKey,snapshot); } catch { /* Optional cache only. */ }
  }
}
start().catch(unavailable);
