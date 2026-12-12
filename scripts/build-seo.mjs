import {feeds, feedPaths} from './feeds.mjs';
import assert from 'node:assert/strict';
import {mkdirSync, readFileSync, rmSync, writeFileSync} from 'node:fs';
import {dirname, join} from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {checkPublic, checkText} from './privacy.mjs';
import {checkModel} from './model.mjs';

const root = fileURLToPath(new URL('../', import.meta.url));
const read = file => readFileSync(join(root, file), 'utf8');
export const output = join(root, 'dist');
// Only the approved public host can appear in canonicals, even on a preview.
export const origin = 'https://zemu-brown.vercel.app';
export const routes = ['hangzhou', 'remote-china'];
const names = {hangzhou:'杭州雇主', 'remote-china':'大陆远程核验'};
const optOut = '<meta name="robots" content="noindex,nofollow">';
const entities = {'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'};
export const escapeHtml = s => s.replace(/[&<>"']/g, ch => entities[ch]);

export function applyIndexingPolicy(html, data, environment) {
  assert(html.includes(optOut) && html.match(/<meta name="robots"/g)?.length === 1, 'Missing safe robots default');
  if (environment !== 'production' || data.schemaVersion !== 2) return html;
  checkPublic(data);
  checkModel(data);
  return html.replace(optOut, '<meta name="robots" content="index,follow">');
}

function fields(object, allowed) {
  assert(object && typeof object === 'object' && !Array.isArray(object) &&
    Object.keys(object).every(k => allowed.split(' ').includes(k)), 'Unexpected editorial fields');
}
function copy(value) {
  const plain = checkText(value, 'editorial copy');
  assert(plain.trim() && !/https?:\/\/|www\./i.test(plain), 'Use a reference for links');
  return escapeHtml(value);
}
function date(s) {
  assert(typeof s === 'string' && /^\d{4}-\d\d-\d\d$/.test(s) &&
    new Date(s).toISOString().startsWith(s), 'Invalid content date');
  return s;
}
const external = (url, label) =>
  `<a href="${escapeHtml(url)}" rel="noopener noreferrer">${label} ↗</a>`;

function card(item, data, remote, dates, seen) {
  fields(item, 'observedOn employerId jobId sourceKey label note question');
  const observed = date(item.observedOn);
  const employer = data.employers.find(e => e.employerId === item.employerId);
  assert(employer?.product, 'Missing topic employer profile');
  const key = item.jobId || item.employerId;
  assert(!seen.has(key), 'Duplicate topic entry');
  seen.add(key);
  const label = copy(item.label);
  const note = item.note ? copy(item.note) : '';
  const question = item.question ? copy(item.question) : '';
  assert(!remote || (item.jobId && note && question), 'Remote examples require scoped evidence');
  let source, role;
  if (item.jobId !== undefined) {
    assert(!item.sourceKey && /^[a-z0-9-]+$/.test(checkText(item.jobId, 'job reference')));
    role = data.jobs.find(j => j.id === item.jobId);
    // Retiring a job must also remove the example, without blocking the weekly data release.
    if (!role) return '';
    assert(role.employerId === employer.employerId, 'Wrong job owner');
    assert(remote ? role.pool === 'remote' || role.workMode === '通勤圈限制' :
      role.cities.includes('杭州'), 'Unexpected geographic scope');
    source = role.url;
  } else {
    assert(['careers','source','presenceUrl','extraSource'].includes(item.sourceKey));
    source = employer[item.sourceKey];
  }
  assert(source, 'Missing editorial evidence');
  // Updating the live record must never re-date a manually reviewed case.
  dates.push(observed);
  if (!remote) dates.push(date(employer.checkedOn));
  const sourceLabel = role ? '岗位原文' : source === employer.careers ? '官方招聘' : '机构原文';
  const links = [external(source, sourceLabel)];
  if (!remote && employer.careers && source !== employer.careers)
    links.push(external(employer.careers, '官方招聘'));
  if (!remote && employer.source !== source && employer.source !== employer.careers)
    links.push(external(employer.source, '公司资料'));
  const title = role ? `<p class="role-title">${copy(role.title)}</p>` : '';
  const context = remote ? '' : `<p>${copy(employer.product)}</p>`;
  return `<article class="example">
  <header><span class="scope">${label}</span><h3>${copy(employer.name)}</h3>${title}</header>
  <div>${context}${note ? `<p>${note}</p>` : ''}
  ${question ? `<p class="ask"><strong>可以问</strong>${question}</p>` : ''}
  <footer>${links.join(' ')} <span>核查于 <time datetime="${observed}">${observed}</time></span></footer></div>
</article>`;
}

function metadata(url, title, description, graph) {
  const json = JSON.stringify({'@context':'https://schema.org', '@graph':graph}).replaceAll('<','\\u003c');
  return `<link rel="canonical" href="${url}">
  <meta property="og:url" content="${url}">
  <meta property="og:type" content="website">
  <meta property="og:title" content="${title}">
  <meta property="og:description" content="${description}">
  <script type="application/ld+json">${json}</script>`;
}

function home(template) {
  const title = '择木 Zemu｜回国工作，保留你喜欢的工作方式';
  const description = '面向准备回国和已回国的求职者，按公司与职能发现机会，核对工作地点、协作方式与官方申请入口。';
  const tags = metadata(origin+'/', title, description, [
    {'@type':'WebSite',name:'择木 Zemu',url:origin+'/'},
    {'@type':'Organization',name:'择木 Zemu',url:origin+'/'}
  ]);
  const labels=['全部岗位','杭州','大陆远程'];
  const discovery=feedPaths.map((file,i)=>`<link rel="alternate" type="application/rss+xml" title="择木 · ${labels[i]}" href="/${file}">`).join('\n  ');
  const intro = `<section id="seo-snapshot" aria-label="求职专题">
      <p>从雇主原文了解团队与工作地点。办公安排以具体岗位为准，申请前请核对官网。</p>
      <a href="/hangzhou/">杭州雇主与招聘渠道 →</a>
      <a href="/remote-china/">大陆远程与签约核验 →</a>
      <p>复制链接到 RSS 阅读器订阅岗位快照 · ${feedPaths.map((file,i)=>`<a href="/${file}">${labels[i]}</a>`).join(' · ')}</p>
    </section>`;
  return template.replace(/<title>.*<\/title>/, `<title>${title}</title>`)
    .replace(/<meta name="description".*?>/, `<meta name="description" content="${description}">\n  ${tags}`)
    .replace('</head>',discovery+'\n</head>')
    .replace('<noscript>', intro+'\n    <noscript>');
}

function guide(route, topic, data, csp) {
  fields(topic, 'updatedOn title description h1 intro sections checklist');
  const dates = [date(topic.updatedOn)], seen = new Set();
  const remote = route === 'remote-china', url = origin+'/'+route+'/';
  const title = copy(topic.title), description = copy(topic.description);
  const tags = metadata(url, title, description, [
    {'@type':'BreadcrumbList',itemListElement:[
      {'@type':'ListItem',position:1,name:'择木',item:origin+'/'},
      {'@type':'ListItem',position:2,name:names[route],item:url}
    ]}
  ]);
  const sections = topic.sections.map(section => {
    fields(section, 'heading tip items');
    const heading = copy(section.heading), tip = copy(section.tip);
    const cards = section.items.map(item => card(item, data, remote, dates, seen)).join('');
    return `<section class="group"><h2>${heading}</h2><p>${tip}</p><div class="examples">${cards}</div></section>`;
  }).join('\n');
  const nav = routes.map(id => `<a href="/${id}/"${id === route ? ' aria-current="page"' : ''}>${names[id]}</a>`).join('');
  const action = `<a class="topic-action" href="/#${route}">查看${remote?'大陆远程':'杭州'}职位 →</a>`;
  const questions = topic.checklist.map(q => `<li>${copy(q)}</li>`).join('');
  const html = `<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <meta name="referrer" content="no-referrer">
  ${csp}
  ${optOut}
  <title>${title}</title>
  <meta name="description" content="${description}">
  ${tags}
  <link rel="stylesheet" href="../style.css">
</head>
<body class="guide ${route}">
  <header class="topbar"><a href="/" class="brand">择木 <span>Zemu</span></a>
    <nav aria-label="主导航"><a href="/">找职位</a>${nav}</nav>
  </header>
  <main>
    <header class="lead"><div><h1>${copy(topic.h1)}</h1><p>${copy(topic.intro)}</p></div>${action}</header>
    ${sections}
    <section class="checklist"><h2>面试前，带上这三个问题</h2><ol>${questions}</ol>
    ${remote ? '<p>仅供核对招聘信息，不构成法律或税务建议。</p>' : ''}
    ${action}</section>
  </main>
</body>
</html>
`;
  return {html, modified:dates.sort().at(-1)};
}

export function sources() {
  return Object.fromEntries(routes.map(route => [route, JSON.parse(read('content/'+route+'.json'))]));
}

export function render(environment, topics = sources(), raw = read('docs/data/dashboard.json')) {
  const data = JSON.parse(raw);
  checkPublic(data);
  assert(data.schemaVersion === 2, 'Topic pages require the v2 registry');
  checkModel(data);
  const page = html => applyIndexingPolicy(html, data, environment);
  const template = read('docs/index.html');
  const csp = template.match(/<meta http-equiv="Content-Security-Policy"[^>]+>/)?.[0];
  assert(csp, 'Missing source CSP');
  const files = {
    ...feeds(data,origin),
    'index.html':page(home(template)),
    'app.js':read('docs/app.js'),
    'style.css':read('docs/style.css') + '\n' + read('content/topics.css'),
    'data/dashboard.json':raw,
    'robots.txt':`User-agent: *\nAllow: /\n\nSitemap: ${origin}/sitemap.xml\n`
  };
  // The home page has no independent editorial revision date.
  const entries = [`<url><loc>${origin}/</loc></url>`];
  for (const route of routes) {
    const {html, modified} = guide(route, topics[route], data, csp);
    files[route+'/index.html'] = page(html);
    entries.push(`<url><loc>${origin}/${route}/</loc><lastmod>${modified}</lastmod></url>`);
  }
  files['sitemap.xml'] = `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${entries.join('\n')}\n</urlset>\n`;
  return files;
}

export function writeBuild(files, directory) {
  rmSync(directory, {recursive:true,force:true});
  for (const [name, text] of Object.entries(files)) {
    const file = join(directory, name);
    mkdirSync(dirname(file), {recursive:true});
    writeFileSync(file, text);
  }
}
if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  writeBuild(render(process.env.VERCEL_ENV), output);
}
