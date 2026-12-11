import {readFileSync, readdirSync} from 'node:fs';
import assert from 'node:assert/strict';
const root = new URL('../docs/',import.meta.url);
const read = f => readFileSync(new URL(f,root),'utf8');
const files = readdirSync(root,{recursive:true,withFileTypes:true});
for (const f of files) assert(!f.isSymbolicLink(), '禁止符号链接');
assert.deepEqual(readdirSync(root).sort(),['app.js','data','index.html','style.css']);
assert.deepEqual(readdirSync(new URL('data/',root)),['dashboard.json']);
const raw = read('data/dashboard.json');
assert(!/bearer\s+|private key|[\w.-]+@[\w.-]+\.[a-z]+|[?&](token|key|signature|auth)=|chatgpt\.site/i.test(raw),'请移除凭据或联系信息');
const d = JSON.parse(raw);
const date = s => typeof s==='string' && /^\d{4}-\d\d-\d\d$/.test(s) && new Date(s).toISOString().startsWith(s);
const utc = s => typeof s==='string' && s.endsWith('Z') && Number.isFinite(Date.parse(s));
const https = s => {
  const url = new URL(s);
  assert(url.protocol==='https:' && !url.username && !url.password, '仅支持无凭据的 HTTPS');
};
function required(o,fields) {
  for (const k of fields.split(' ')) assert(typeof o[k]==='string' && o[k].trim(), '缺少 '+k);
}
function unique(items) { assert.equal(new Set(items).size,items.length,'发现重复记录'); }
assert.equal(d.schemaVersion,1);
assert(utc(d.checkedAt));
for (const key of ['jobs','companies','watchlist']) assert(Array.isArray(d[key]));
unique(d.jobs.map(j=>j.id));
unique(d.jobs.map(j=>j.company+'|'+j.url));
unique(d.companies.map(c=>c.name.toLowerCase().trim()));
unique(d.watchlist.map(w=>w.employer));
for (const j of d.jobs) {
  required(j,'id company title family pool mode url source roleSummary');
  assert(!/实习|\bintern(ship)?\b/i.test(j.title),j.id);
  assert(['local','remote'].includes(j.pool));
  assert(['official','Jobicy'].includes(j.source));
  assert(Array.isArray(j.cities) && j.cities.length && j.cities.every(s=>typeof s==='string' && s.trim()));
  assert(date(j.verifiedAt) && utc(j.reviewUntil) && Date.parse(j.reviewUntil)>Date.parse(j.verifiedAt),j.id);
  https(j.url);
  if (j.source==='official') { https(j.evidence); https(j.applyUrl); }
}
for (const c of d.companies) {
  required(c,'name product audience source');
  https(c.source);
  if (c.extraSource) https(c.extraSource);
  if (c.checkedOn) assert(date(c.checkedOn));
  if (c.remoteEligibility) { required(c.remoteEligibility,'text source'); https(c.remoteEligibility.source); }
}
for (const w of d.watchlist) { required(w,'employer category careers'); https(w.careers); }
for (const path of ['./style.css','./app.js']) assert(read('index.html').includes(path));
assert(read('app.js').includes('./data/dashboard.json'));
console.log('OK',d.jobs.length,'jobs,',d.companies.length,'profiles,',d.watchlist.length,'watchlist');
