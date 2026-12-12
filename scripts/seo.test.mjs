import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {applyIndexingPolicy, escapeHtml, render, sources, writeBuild} from './build-seo.mjs';
import {checkDist} from './check-dist.mjs';

const root = mkdtempSync(join(tmpdir(),'zemu-test-'));
const dist = join(root, 'dist');
const hash = buffer => createHash('sha256').update(buffer).digest('hex');
const template = readFileSync(new URL('../docs/index.html', import.meta.url),'utf8');
const sample = render('production');
const input = JSON.parse(sample['data/dashboard.json']);
const remote = 'remote-china/index.html';
const pages = ['index.html','hangzhou/index.html', remote];
try {
  const baseline = Object.keys(sample).map(key => hash(sample[key]));
  for (const instant of [0, 2208988800000]) {
    const now = Date.now;
    try {
      Date.now = () => instant;
      writeBuild(render('production'), dist);
      checkDist(dist,'production');
      assert.deepEqual(Object.keys(sample).map(key => hash(readFileSync(join(dist,key)))),baseline);
    } finally { Date.now = now; }
  }
  for (const page of pages) {
    assert(sample[page].includes('content="index,follow"'));
    assert(!/JobPosting|reviewUntil|个在招职位/.test(sample[page]));
  }
  assert(!sample['robots.txt'].includes('Disallow'));
  for (const env of ['preview', undefined, 'development', 'Production']) {
    const files = render(env);
    writeBuild(files, dist);
    checkDist(dist, env);
    assert.throws(() => checkDist(dist, 'production'));
    for (const page of pages) assert(files[page].includes('content="noindex,nofollow"'));
  }
  assert.equal(applyIndexingPolicy(template, {schemaVersion:1}, 'production'), template);
  assert.throws(() => applyIndexingPolicy(template.replace('noindex,nofollow','index,follow'),input,'preview'));
  assert.equal(escapeHtml('"><&\''), '&quot;&gt;&lt;&amp;&#39;');
  for (const invalid of ['<img src=x>', 'unsafe@example.org', 'https://example.org/', '%2540']) {
    const topics = sources();
    topics.hangzhou.intro = invalid;
    assert.throws(() => render('production',topics));
  }
  for (const change of [{employerId:'no-such-employer'}, {sourceKey:'product'}, {notes:'unapproved'}]) {
    const topics = sources();
    Object.assign(topics.hangzhou.sections[0].items[0], change);
    assert.throws(() => render('production',topics));
  }
  // The real dataset can lose every role on a page. Use a known job to exercise both paths.
  const role = input.jobs.find(j => j.pool === 'remote');
  if (role) {
    const topics = sources();
    const example = topics['remote-china'].sections[0].items[0];
    Object.assign(example, {employerId:role.employerId,jobId:role.id,note:'示例限制'});
    topics['remote-china'].sections = [{heading:'核验',tip:'查看来源',items:[example]}];
    assert(render('production',topics)[remote].includes('示例限制'));
    const refreshed = structuredClone(input);
    refreshed.jobs.find(j=>j.id===role.id).verifiedAt = '2030-01-01';
    assert.equal(render('production',topics,JSON.stringify(refreshed))[remote],render('production',topics)[remote]);
    const retired = {...input, jobs:input.jobs.filter(j => j.id !== role.id)};
    assert(!render('production',topics,JSON.stringify(retired))[remote].includes('示例限制'));
    example.employerId = input.employers.find(e => e.employerId!==role.employerId).employerId;
    assert.throws(() => render('production',topics));
  }
  for (const [file,value] of [
    [remote, '<script>alert(1)</script>'], ['index.html', '<a onclick="x()">'],
    ['robots.txt','Disallow: /data/'], ['sitemap.xml','<url/>'], ['unexpected.txt','extra']
  ]) {
    writeBuild(sample, dist);
    writeFileSync(join(dist,file),value,{flag:'a'});
    assert.throws(() => checkDist(dist,'production'));
  }
  writeBuild(sample,dist);
  symlinkSync('index.html',join(dist,'extra.html'));
  assert.throws(() => checkDist(dist,'production'));
  assert.equal(readFileSync(new URL('../docs/index.html',import.meta.url),'utf8'),template);
  console.log('Verified reproducibility, environment gates, source safety, retirement and output integrity');
} finally { rmSync(root, {recursive:true,force:true}); }

import {feeds} from './feeds.mjs';
import {origin} from './build-seo.mjs';
const role={id:'sample',employerId:'a',title:'R&D <Lead>',url:origin+'/?a=1&b=2',
  cities:['杭州','上海'],mode:'混合',pool:'local',source:'official',
  verifiedAt:'2026-12-09',reviewUntil:'2026-12-15T00:00:00Z'};
const fixture={checkedAt:'2026-12-12T00:00:00Z',employers:[{name:'A&B',employerId:'a'}],
  jobs:[role,{...role,id:'expired',reviewUntil:'2026-12-12T00:00:00Z'},
    {...role,id:'remote',cities:['中国'],pool:'remote',mode:'远程'}]};
const rss=feeds(fixture,origin);
const ids=text=>[...text.matchAll(/<guid isPermaLink="false">zemu:([^<]+)<\/guid>/g)].map(m=>m[1]);
assert.deepEqual(ids(rss['feeds/all.xml']),['sample','remote']);
assert.deepEqual(ids(rss['feeds/hangzhou.xml']),['sample']);
assert.deepEqual(ids(rss['feeds/remote.xml']),['remote']);
assert(rss['feeds/all.xml'].includes('A&amp;B · R&amp;D &lt;Lead&gt;'));
assert(rss['feeds/all.xml'].includes('?a=1&amp;b=2'));
assert(!rss['feeds/all.xml'].includes('<pubDate>'));
role.verifiedAt='2026-12-12';
assert.deepEqual(ids(feeds(fixture,origin)['feeds/hangzhou.xml']),['sample']);
role.title='bad\u0001';
assert.throws(()=>feeds(fixture,origin));
console.log('Verified RSS markets, snapshot cutoff, stable IDs and XML escaping');
