import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {checkPublic} from './privacy.mjs';
const original=JSON.parse(readFileSync(new URL('../docs/data/dashboard.json',import.meta.url)));
checkPublic(original);
const base={schemaVersion:1,checkedAt:original.checkedAt,jobs:[{}],companies:[{}],watchlist:[{}]};
const cases=[
  d=>d.notes='hidden',
  d=>d.jobs[0].candidate={},
  d=>d.jobs[0].signals={internal:'unknown'},
  d=>d.companies[0].remoteEligibility={text:'OK',private:true},
  d=>d.jobs[0].salary={name:'private'},
  ...['user@example.org','user％40example.org','138 0000 0000','+1 202-555-0110','身份证：123456789012345678',
    'Bearer abc','github_pat_'+'x'.repeat(30),'微信号：example','<script>alert(1)</script>'].map(s=>d=>d.companies[0].product=s),
  ...['http://example.org','javascript:alert(1)','https://user:pw@example.org','https://127.0.0.1/',
    'https://host.local','https://example.org/?token=abc','https://example.org/#secret=abc',
    'https://example.org/?job=abc&job=def','https://example.org/user%2540example.org',
    'https://example.org/?redirect=https://example.org'].map(s=>d=>d.watchlist[0].presenceUrl=s)
];
for (const mutate of cases) {
  const d=structuredClone(base);
  mutate(d);
  assert.throws(()=>checkPublic(d),/Public data check failed/);
}
console.log('Blocked',cases.length,'synthetic unsafe records');
const sr = 'https://jobs.smartrecruiters.com/';
const probe = url => checkPublic({...base,watchlist:[{careers:url}]});
for (const path of ['Example/744000161988939','Example/3743990016837426-role','BoschGroup/744000163958639--pt']) probe(sr+path);
for (const url of [
  sr+'Example/11010519491231002X',sr+'Example/744000161988939?token=example',
  sr+'Example/744000161988939-13800000000',sr+'Example/744000161988939/extra',
  sr+'Example/744000161988939%2Fextra',sr+'Example/744000161988939#more',
  'https://jobs.smartrecruiters.com.invalid/Example/744000161988939',
  'https://other.example/Example/3743990016837426-role'
]) assert.throws(()=>probe(url));
assert.throws(()=>checkPublic({...base,companies:[{product:'744000161988939'}]}));
const v2={schemaVersion:2,checkedAt:base.checkedAt,jobs:[],employers:[]};
for(const workplaceEvidence of [{language:'user@example.org'},{note:'private'},{travel:{secret:'secret'}}])
  assert.throws(()=>checkPublic({...v2,jobs:[{workplaceEvidence}]}));
console.log('Verified scoped requisition paths and nested evidence checks');

import {checkModel} from './model.mjs';
const profile={employerId:'sample',name:'Sample',product:'Tools',audience:'Teams',source:'https://example.org/',industry:'工业制造',ownership:'未确认'};
const role={employerId:'sample',family:'工程',seniority:'未披露',workMode:'未披露',mode:'未披露',
  source:'official',url:'https://example.org/posting',evidence:'https://example.org/posting',applyUrl:'https://example.org/apply',
  cities:['杭州'],pool:'local',workplaceEvidence:{},roleSummary:'Test'};
const validate=(jobs,employers=[profile])=>checkModel({jobs,employers});
validate([role]);
for(const change of [{employerId:'missing'},{family:'TBD'},{mode:'详见官网'},{pool:'remote',cities:['中国'],workMode:'远程'},
  {applyUrl:'https://official-test.example.org/'},{roleSummary:'本次据原文更正'}]){
  assert.throws(()=>validate([{...role,...change}]));
}
assert.throws(()=>validate([role,role]));
assert.throws(()=>validate([role],[profile,profile]));
assert.throws(()=>validate([role],[{...profile,industry:'官方招聘链接'}]));
assert.throws(()=>validate([role],[{...profile,ownership:'合资'}]));
console.log('Verified employer references, duplicate checks, restrictions and enums');

import {applyIndexingPolicy as output} from './build-seo.mjs';
const html=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
assert.match(output(html,v2,'preview'),/noindex,nofollow/);
assert.match(output(html,base,'production'),/noindex,nofollow/);
assert.doesNotMatch(output(html,v2,'production'),/noindex,nofollow/);
assert.throws(()=>output(html,{...v2,jobs:[{notes:'private'}]},'production'));
probe('https://public.gowu.ai/jobs/detail.html?slug=ir-investor-relations');
probe('https://careers.smartrecruiters.com/ubisoft2?search=shanghai');
assert.throws(()=>probe('https://unknown.example.com/?slug=unknown'));
assert.throws(()=>probe('https://careers.smartrecruiters.com/ubisoft2?search=someone'));
assert.throws(()=>checkPublic({...v2,jobs:[{workplaceEvidence:{application:'name@example.org'}}]}));
assert.throws(()=>validate([],[{...profile,name:'ByteDance'}]));
assert.throws(()=>validate([{...role,pool:'remote',workMode:'远程',cities:['中国'],workplaceEvidence:{location:'Remote APAC'}}]));
assert.throws(()=>validate([{...role,workMode:'远程'}]));
console.log('Verified production-only indexing, scoped query keys and eligibility checks');

const channel={channelId:'sample-gh',provider:'greenhouse',boardToken:'Sample',scope:'employer',
  status:'verified',verifiedOn:'2026-01-01'};
function registered(channels, extra=[]){
  const d={...v2,employers:[{...profile,channels},...extra]};
  checkPublic(d);
  checkModel(d);
}
registered([channel]);
for(const bad of [{channelId:'!'},{boardToken:'../other'},{provider:'custom'},{scope:'other'},
  {verifiedOn:'2026-02-30'},{verifiedOn:'9999-01-01'},{status:'pending'},{boardToken:'name@example.org'},
  {boardToken:'ghp_abcdefghijklmnopqrstuvwxyz'},{url:'https://example.org'}])
  assert.throws(()=>registered([{...channel,...bad}]));
assert.throws(()=>registered([channel,channel]));
assert.throws(()=>registered([channel,{...channel,channelId:'duplicate'}]));
const affiliate={...profile,employerId:'second',name:'Second',
  channels:[{...channel,channelId:'second-gh',scope:'group'}]};
assert.throws(()=>registered([channel],[affiliate]));
registered([{...channel,scope:'group'}],[affiliate]);
for(const phrase of ['待确认','待核实','未知','不明确','暂不确定','尚未确认','尚待 确认'])
  assert.throws(()=>validate([{...role,pool:'remote',cities:['中国'],workMode:'远程',
    workplaceEvidence:{location:'中国大陆是否可以常驻'+phrase}}]));
console.log('Verified durable channels, shared scopes and uncertain mainland location exclusions');
