'use strict';
const $ = id => document.getElementById(id);
const mobile = matchMedia('(max-width:850px)');
const key = 'zemu.saved.v1';
let data, page = 'jobs', selected = null, saved = new Set();
try { saved = new Set(JSON.parse(localStorage.getItem(key) || '[]')); } catch {}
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
  node.append(section('产品在做什么', c.product), section('服务谁', c.audience));
  if (c.remoteEligibility) node.append(section('远程资格', c.remoteEligibility.text), link('资格依据', c.remoteEligibility.source));
  const links = el('div', '', 'actions');
  links.append(link('公司资料', c.source));
  if (c.extraSource) links.append(link('补充来源', c.extraSource));
  node.append(links, el('small', [c.legalName, c.checkedOn ? '核查于 ' + c.checkedOn : '原核查日待确认'].filter(Boolean).join(' · ')));
}
function details(item) {
  const d = $('detail');
  d.replaceChildren(button('关闭 ×', closeDetail, 'close'));
  d.hidden = false;
  d.scrollTop = 0;
  if (page === 'companies') {
    d.append(el('h2', item.name));
    profile(d, item);
    if (item.careers) d.append(link('官方招聘', item.careers, 'primary-link'));
    const jobs = data.jobs.filter(j => j.company === item.name && !due(j));
    d.append(section('相关岗位', jobs.length ? '点击查看详情' : '暂无复核期内的岗位'));
    for (const j of jobs) d.append(button(j.title, () => {
      page = 'jobs'; reset(); selected = j; render(); details(j); d.focus();
    }, 'pill'));
    return;
  }
  const j = item;
  d.append(el('h2', j.title), el('p', j.company, 'company-name'),
    el('div', [places(j), j.family, j.mode, j.experience, j.salary].filter(Boolean).join(' · '), 'drawer-meta'));
  const links = el('div', '', 'actions');
  if (due(j)) d.append(el('p', '复核期限已过，在招状态待确认。', 'notice'));
  else links.append(link(j.source === 'Jobicy' ? '查看来源' : '前往申请', j.applyUrl || j.url, 'primary-link'));
  if (due(j) || (j.applyUrl && j.applyUrl !== j.url)) links.append(link('职位原文', j.url));
  if (j.evidence && j.evidence !== j.url) links.append(link('核验依据', j.evidence));
  d.append(links, section('这个岗位会做什么', j.roleSummary));
  const signals = el('section', '', 'signals');
  for (const [k,label] of Object.entries({hours:'工时', flexibility:'灵活性', autonomy:'自主权', international:'国际化'})) {
    const v = j.signals?.[k] || 'unknown';
    const tag = el('span', '', 'status status-' + v);
    tag.append(el('i'), label + ' · ' + (v === 'evidence' ? '有依据' : '待确认'));
    signals.append(tag);
  }
  d.append(signals, section('来源与时效', (j.source === 'official' ? '雇主招聘页' : j.source) +
    ' · 核查于 ' + j.verifiedAt + ' · 内部复核 ' + new Date(j.reviewUntil).toLocaleString('zh-CN')));
  profile(d, data.companies.find(c => c.name === j.company));
}
function closeDetail() {
  $('detail').hidden = true;
  $('list').querySelector('.selected .job-main')?.focus({preventScroll:true});
}
function row(item) {
  const isJob = page === 'jobs';
  const r = el('article', '', 'job-row' + (item === selected ? ' selected' : ''));
  if (isJob) {
    const has = saved.has(item.id);
    const star = button(has ? '★' : '☆', () => {
      if (has) saved.delete(item.id); else saved.add(item.id);
      try { localStorage.setItem(key, JSON.stringify([...saved])); } catch {}
      render();
    }, 'save');
    star.setAttribute('aria-label', (has ? '取消收藏 ' : '收藏 ') + item.title);
    r.append(star);
  }
  const open = button('', () => {
    selected = item;
    $('list').querySelector('.selected')?.classList.remove('selected');
    r.classList.add('selected');
    details(item); $('detail').focus({preventScroll:true});
  }, 'job-main');
  open.append(el('h3', isJob ? item.title : item.name),
    el('p', isJob ? item.company + ' · ' + item.family : (item.legalName || item.category || '公司档案')));
  const meta = el('div', '', 'job-meta');
  if (isJob) meta.append(el('strong', places(item)), item.verifiedAt);
  else meta.append(item.careers ? '招聘入口 ↗' : (item.checkedOn || '日期待确认'));
  r.append(open, meta);
  return r;
}
function render() {
  const jobs = page === 'jobs', rules = page === 'rules';
  document.querySelectorAll('[data-page]').forEach(b => b.classList.toggle('active', b.dataset.page === page));
  $('title').textContent = {jobs:'探索工作机会', companies:'公司观察', rules:'规则与来源'}[page];
  $('tools').hidden = rules;
  for (const id of ['city','family','saved','expired']) $(id).hidden = !jobs;
  $('detail').hidden = true;
  const list = $('list');
  list.className = rules ? 'wide' : '';
  list.replaceChildren();
  if (rules) {
    $('sub').textContent = '每条记录可回到原始来源。请在投递前确认最新状态。';
    for (const [title, body] of [
      ['范围','优先杭州，兼顾上海和明确允许在中国大陆工作的远程岗位。跨行业观察，聚焦工程、数据、产品和设计。'],
      ['证据','雇主职位和 Jobicy 来源分别标注。工作方式四项独立展示，有依据不代表条件优越。公司入档不代表正在招聘。'],
      ['时效','页面读取已提交的数据快照。超过内部复核期限的岗位移入待复核，雇主未必已停止招聘。'],
      ['收藏与隐私','搜索和筛选在浏览器内完成。收藏仅保存在本机浏览器，可取消收藏或清除本站数据。网站托管服务可能记录访问请求。点击外链后适用对方的隐私政策。']
    ]) list.append(section(title,body));
    return;
  }
  const q = $('search').value.trim().toLowerCase();
  const all = jobs ? data.jobs : [...data.companies, ...data.watchlist.map(w => ({...w, name:w.employer}))];
  const items = all.filter(x => {
    if (jobs && (due(x) !== pressed('expired') || (pressed('saved') && !saved.has(x.id)))) return false;
    const city = $('city').value;
    if (jobs && city && !(city === 'remote' ? x.pool === 'remote' : x.cities.includes(city))) return false;
    if (jobs && $('family').value && x.family !== $('family').value) return false;
    return [x.company,x.name,x.title,x.family,x.mode,x.roleSummary,x.product,x.audience,x.legalName,x.category]
      .join(' ').toLowerCase().includes(q);
  });
  $('expired').textContent = '待复核 ' + data.jobs.filter(due).length;
  $('sub').textContent = jobs ? items.length + (pressed('expired') ? ' 个待复核岗位 · 在招状态待确认' : ' 个复核期内岗位 · 按需筛选并收藏')
    : items.length + ' 条记录 · 公司档案与官方招聘入口';
  if (!items.length) {
    list.append(el('p', jobs && !pressed('expired') && data.jobs.every(due) ?
      '这份快照已到复核期。点击「待复核」查看历史岗位。' : '没有符合条件的记录，请调整筛选。','notice'));
    return;
  }
  if (!items.includes(selected)) selected = mobile.matches ? null : items[0];
  list.append(...items.map(row));
  if (selected && !mobile.matches) details(selected);
}
function reset() {
  selected = null;
  for (const id of ['search','city','family']) $(id).value = '';
  for (const id of ['saved','expired']) $(id).setAttribute('aria-pressed','false');
}
async function start() {
  const res = await fetch('./data/dashboard.json', {cache:'no-store', credentials:'omit', redirect:'error', mode:'same-origin'});
  if (!res.ok) throw Error('HTTP ' + res.status);
  data = await res.json();
  if (data.schemaVersion !== 1) throw Error('数据版本不兼容');
  $('date').textContent = '数据快照 ' + data.checkedAt.slice(0,10);
  $('city').add(new Option('全部地区',''));
  for (const city of new Set(data.jobs.flatMap(j => j.cities).filter(c => c !== "中国"))) $('city').add(new Option(city,city));
  $('city').add(new Option('中国可远程','remote'));
  $('family').add(new Option('全部职能',''));
  for (const f of new Set(data.jobs.map(j => j.family))) $('family').add(new Option(f,f));
  document.querySelectorAll('[data-page]').forEach(b => b.onclick = () => {
    page = b.dataset.page; reset(); render(); window.scrollTo(0,0);
  });
  for (const id of ['search','city','family']) $(id).oninput = render;
  for (const id of ['saved','expired']) $(id).onclick = () => {
    $(id).setAttribute('aria-pressed', String(!pressed(id))); render();
  };
  $('reset').onclick = () => { reset(); render(); };
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && mobile.matches) closeDetail(); });
  mobile.addEventListener('change', render);
  render();
}
start().catch(err => {
  $('title').textContent = '暂时无法读取数据';
  $('sub').textContent = '请用本地 HTTP 服务预览，并检查 data/dashboard.json。' + err.message;
});
