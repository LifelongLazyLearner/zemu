// Dependency-free smoke test. This simulates DOM state, not browser layout.
import {readFileSync} from 'node:fs';
import {createServer} from 'node:http';
import {once} from 'node:events';
import vm from 'node:vm';
import assert from 'node:assert/strict';
const server = createServer((req,res)=>{
  const path = req.url.replace(/^\/zemu\//,'/').slice(1) || 'index.html';
  if (!['index.html','app.js','style.css','data/dashboard.json'].includes(path)) {
    res.writeHead(404).end(); return;
  }
  res.end(readFileSync(new URL('../docs/'+path, import.meta.url)));
});
class Element {
  children=[]; attrs={}; value=''; classList={toggle(){}, add(){},remove(){}};
  append(...nodes){ this.children.push(...nodes); }
  replaceChildren(...nodes){ this.children=nodes; }
  add(node){ this.append(node); }
  setAttribute(k,v){ this.attrs[k]=v; }
  getAttribute(k){ return this.attrs[k]; }
  removeAttribute(k){ delete this.attrs[k]; }
  querySelector(){ return null; }
  focus(){}
}
server.listen(0,'127.0.0.1');
await once(server,'listening');
try {
  for (const mobile of [false,true]) {
    const base='http://127.0.0.1:'+server.address().port+(mobile?'/zemu/':'/');
    const get=async path=>{
      const res=await fetch(new URL(path,base)); assert.equal(res.status,200);return res;
    };
    const html=await (await get('./')).text();
    const controls=Object.fromEntries([...html.matchAll(/id="([^"]+)"/g)].map(m=>[m[1],new Element()]));
    const tabs=Array.from(html.matchAll(/data-page="([^"]+)"/g),m=>({dataset:{page:m[1]},classList:{toggle(){}}}));
    await get('./style.css');
    const js=await (await get('./app.js')).text();
    const d=await (await get('./data/dashboard.json')).json();
    const memory=new Map(), events={};
    const ctx=vm.createContext({URL,URLSearchParams,setInterval(fn,ms){assert.equal(ms,300000);events.tick=fn;},document:{getElementById:k=>controls[k],createElement:()=>new Element(),
      querySelectorAll:q=>q==='[data-page]'?tabs:[controls.tools,controls.list],addEventListener(){}},Option:class extends Element {constructor(label,value){super();this.value=value;}},
      window:{scrollTo(){},location:{href:base+'?private=1',hash:'',pathname:'/',search:''},
        history:{replaceState(){ctx.window.location.hash='';}},addEventListener(k,f){events[k]=f;}},
      matchMedia:()=>({matches:mobile,addEventListener(){}}),fetch:get,localStorage:{getItem:k=>memory.get(k),setItem:(k,v)=>memory.set(k,v)},console});
    vm.runInContext('Date.now=()=>0',ctx);
    await vm.runInContext(js,ctx);
    if (d.schemaVersion===2 && d.jobs.length) {
      const owner=d.jobs[0].employerId;
      vm.runInContext('Date.now=()=>Infinity',ctx);
      const snapshot=JSON.parse(vm.runInContext(`JSON.stringify(currentIds(${JSON.stringify(owner)}))`,ctx));
      assert.deepEqual(snapshot,d.jobs.filter(j=>j.employerId===owner).map(j=>j.id));
      vm.runInContext('Date.now=()=>0',ctx);
    }
    const {list,search,detail,saved,reset,city,expired}=controls;
    assert.equal(list.children.length,new Set(d.jobs.map(j=>(j.employerId||j.company))).size || 1);
    if (d.jobs.length) {
      if(d.schemaVersion===2){
        for(const k of ['family','industry','ownership','workMode','seniority']){
          const field = j => j[k] ?? d.employers.find(e=>e.employerId===j.employerId)[k];
          controls[k].value=field(d.jobs[0]);
          controls[k].oninput();
          assert.equal(list.children.length,d.jobs.filter(j=>field(j)===controls[k].value).length);
          reset.onclick();
        }
      }
      search.value=d.jobs[0].title; search.oninput();
      list.children[0].children[1].onclick(); assert.equal(detail.hidden,false);
      assert.equal(Boolean(controls.tools.inert),mobile);
      assert.equal(Boolean(list.inert),mobile);
      assert.equal(detail.getAttribute('aria-modal')==='true',mobile);
      if (mobile) detail.children[0].onclick();
      assert(!list.inert && !controls.tools.inert);
      list.children[0].children[0].onclick(); saved.onclick(); assert.equal(list.children.length,1);
      reset.onclick();city.value='remote';city.oninput();
      assert.equal(list.children.length,d.jobs.filter(j=>j.pool==='remote').length || 1);
      reset.onclick();vm.runInContext('Date.now=()=>Infinity; render()',ctx);expired.onclick();
      assert.equal(list.children.length,d.jobs.length || 1);
    }
    tabs[1].onclick();assert.equal(list.children.length,(d.employers?.length ?? (d.companies.length+d.watchlist.length)) || 1);
    assert.equal(memory.get('zemu.view'),'companies');
    if (d.schemaVersion===2 && d.employers.length && d.jobs.length) {
      // A company with only pending roles must still lead to the source.
      const owner=d.jobs[0].employerId;
      const index=d.employers.findIndex(e=>e.employerId===owner);
      const companyRow=list.children[index];
      assert.match(companyRow.children[2].children[0].textContent,/待复核/);
      companyRow.children[1].onclick();
      const role=detail.children.find(node=>node.textContent===d.jobs[0].title);
      role.onclick();
      assert.equal(expired.getAttribute('aria-pressed'),'true');
      assert.equal(detail.children[1].textContent,d.jobs[0].title);
      const actions=detail.children.find(node=>node.className==='actions');
      assert(!actions.children.some(node=>node.className==='primary-link'));
      assert(actions.children.some(node=>node.href===d.jobs[0].url));
      tabs[1].onclick();
      vm.runInContext('Date.now=()=>0; render()',ctx);
      controls.hiring.value='no';controls.hiring.oninput();
      const silent=d.employers.filter(e=>!d.jobs.some(j=>j.employerId===e.employerId));
      assert.equal(list.children.length,silent.length || 1);
      reset.onclick();
      list.children[0].children[0].onclick();
      controls.following.onclick();
      assert.equal(list.children.length,1);
      assert.equal(JSON.parse(memory.get('zemu.follows.v1')).length,1);
      tabs[0].onclick();
      assert(controls.changes.hidden);
      vm.runInContext("data.jobs.push({...data.jobs[0],id:'test-new',employerId:[...follows.keys()][0]});render()",ctx);
      assert(!controls.changes.hidden);
      controls.changes.onclick();
      assert.equal(list.children.length,1);
      controls.markRead.onclick();
      assert(controls.changes.hidden);
      assert(JSON.parse(memory.get('zemu.follows.v1'))[0][1].includes('test-new'));
      vm.runInContext('data.jobs.pop()',ctx);
    }
    tabs[1].onclick();
    for (const [hash, value] of [['#hangzhou','杭州'],['#remote-china','remote']]) {
      ctx.window.location.hash=hash;
      events.hashchange();
      assert.equal(city.value,value);
      assert.equal(memory.get('zemu.view'),'companies');
      assert.equal(list.children.length,d.jobs.filter(j=>value==='remote'?j.pool==='remote':j.cities.includes(value)).length || 1);
    }
    reset.onclick();
    assert.equal(ctx.window.location.hash,'');
    if (d.jobs.length) {
      // An expanded employer should stay open while comparing and saving jobs.
      vm.runInContext(`data.jobs.push(...['first','second'].map(id=>({...data.jobs[0],id:'group-'+id,
        employerId:'test-group',title:'Comparison '+id})));render()`,ctx);
      const groupRow=()=>list.children.find(row=>row.children[1]?.children[0]?.textContent.startsWith('Comparison '));
      const expanded=()=>groupRow().children.find(node=>node.className==='similar');
      const firstTitle=groupRow().children[1].children[0].textContent;
      expanded().open=true;
      expanded().children[1].children[0].onclick();
      assert(expanded().open);
      assert.equal(expanded().children[1].children[0].textContent,'★');
      expanded().children[1].children[1].onclick();
      events.storage({key:'zemu.saved.v1'});
      assert(expanded().open);
      assert.equal(groupRow().children[1].children[0].textContent,firstTitle);
      assert.equal(detail.hidden,false);
      expanded().children[1].children[0].onclick();
      expanded().open=false;
      events.storage({key:'zemu.saved.v1'});
      assert(!expanded().open);
      vm.runInContext('data.jobs.splice(-2)',ctx);
      reset.onclick();
      // Exercise the input handler, including normalization and splitting.
      vm.runInContext(`data.jobs.push({...data.jobs[0],id:'fixture',title:'Fixture Back-end Engineer',cities:['杭州']})`,ctx);
      for (const query of ['fixture  杭州\tengineer','fixture　hangzhou 工程师','fixture back-end','fixture back end','fixture back‑end']) {
        search.value=query;
        search.oninput();
        assert.equal(controls.sub.textContent,'1 个复核期内职位',query);
      }
      vm.runInContext('data.jobs.pop()',ctx);
      reset.onclick();
    }
    if (d.schemaVersion===2 && d.jobs.length) {
      const remoteCount=d.jobs.filter(j=>j.pool==='remote').length;
      for (const q of ['远程','Remote','ＲＥＭＯＴＥ','中国大陆远程','中国远程','全远程',
        'China remote','Remote China','mainland China remote','中国大陆 远程','远程办公','远程工作','中国大陆远程办公']) {
        search.value=q;
        search.oninput();
        assert.equal(controls.sub.textContent,remoteCount+' 个复核期内职位',q);
      }
      vm.runInContext(`data.jobs.push(
        {...data.jobs[0],id:'local-only',roleSummary:'test',workplaceEvidence:{},title:'TestRole',pool:'local',mode:'不支持远程',workMode:'现场'},
        {...data.jobs[0],id:'hybrid',roleSummary:'test',workplaceEvidence:{},title:'TestRole',pool:'local',mode:'远程 / 混合',workMode:'通勤圈限制'},
        {...data.jobs[0],id:'remote-only',employerId:'unfollowed-fixture',cities:['中国'],roleSummary:'test',workplaceEvidence:{},title:'TestRole',pool:'remote',mode:'异地办公',workMode:'远程'}
      )`,ctx);
      for (const [q,n] of [['testrole remote',1],['远程 testrole',1],
        ['中国大陆 远程办公 testrole',1],['testrole China remote',1],['mainland China remote testrole',1],
        ['China remote no-such-fixture',0],['testrole',3],['testrole 不支持远程',1]]) {
        search.value=q;
        search.oninput();
        assert.equal(controls.sub.textContent,n+' 个复核期内职位',q);
      }
      search.value='testrole remote';
      search.oninput();
      assert.match(controls.intro.textContent,/通勤范围/);
      city.value='杭州';
      city.oninput();
      assert.equal(list.children[1].textContent,'清除地区筛选');
      list.children[1].onclick();
      assert.equal(city.value,'');
      assert.equal(search.value,'testrole remote');
      assert.equal(controls.sub.textContent,'1 个复核期内职位');
      // Only the remote match crosses its review deadline. Other jobs remain active.
      city.value='remote';
      city.oninput();
      vm.runInContext("data.jobs.at(-1).reviewUntil='2000-01-01T00:00:00Z'; Date.now=()=>946684800000",ctx);
      events.tick();
      assert.equal(controls.sub.textContent,'0 个复核期内职位');
      assert.match(list.children[0].textContent,/1 个符合条件的职位待复核/);
      assert(detail.hidden);
      controls.following.onclick();
      assert.equal(list.children.length,1);
      controls.following.onclick();
      list.children[1].onclick();
      assert.equal(search.value,'testrole remote');
      assert.equal(city.value,'remote');
      assert.equal(expired.getAttribute('aria-pressed'),'true');
      assert.equal(list.children.length,1);
      list.children[0].children[1].onclick();
      assert(!JSON.stringify(detail.children).includes('前往申请'));
      if (mobile) detail.children[0].onclick();
      expired.onclick();
      search.value='remote no-such-fixture';
      search.oninput();
      assert.equal(list.children.length,1);
      vm.runInContext('Date.now=()=>0; data.jobs.splice(-3)',ctx);
      reset.onclick();
    }
    const match=q=>vm.runInContext('matches(searchIndex({name:"Apple",title:"Software Engineer",cities:["杭州"]}),'+JSON.stringify(q)+')',ctx);
    assert(match(['苹果','hangzhou','软件']));
    assert(!match(['苹果','上海']));
    assert(!match(['ai']));
    city.value='remote'; search.value='private';
    const shared=new URL(vm.runInContext('shareURL()',ctx));
    assert.equal(shared.pathname,new URL(base).pathname);
    assert(!shared.href.includes('private'));
    // The user may change filters while the clipboard permission prompt is open.
    let decline;
    ctx.navigator={clipboard:{writeText:()=>new Promise((_,reject)=>{decline=reject;})}};
    const delayed=controls.share.onclick();
    city.value='杭州';city.oninput();
    decline(new Error('denied'));
    await delayed;
    assert(controls.shareStatus.hidden,'outdated fallback link appeared after filter change');
    let finish;
    ctx.navigator.clipboard.writeText=()=>new Promise(resolve=>{finish=resolve;});
    const earlier=controls.share.onclick();
    delete ctx.navigator;
    await controls.share.onclick();
    finish();
    await earlier;
    assert(!controls.shareStatus.hidden);
    assert(!controls.shareStatus.textContent?.includes('已复制'));
    const fallback=new URL(controls.shareStatus.children[0].href);
    assert.equal(new URLSearchParams(fallback.hash.slice(9)).get('city'),'杭州');
    assert(!fallback.href.includes('private'));
    ctx.window.location.hash=shared.hash+'&saved=yes&family=unknown';
    events.hashchange();
    assert.equal(city.value,'remote');
    assert.equal(search.value,'');
    assert.equal(controls.family.value,'');
    assert.equal(saved.getAttribute('aria-pressed'),'false');
    assert.equal(controls.sub.textContent,'分享条件未完整恢复');
    assert.match(list.children[0].textContent,/职能/);
    assert(!list.children[0].textContent.includes('unknown'));
    assert(detail.hidden && controls.share.disabled);
    list.children[1].onclick();
    assert.equal(city.value,'remote');
    assert.equal(ctx.window.location.hash,'');
    assert.equal(controls.share.disabled,false);
    assert.equal(controls.sub.textContent,d.jobs.filter(j=>j.pool==='remote').length+' 个复核期内职位');
    ctx.window.location.hash='#filters:view=companies&industry=retired&ownership=obsolete';
    events.hashchange();
    assert.match(list.children[0].textContent,/行业、企业背景/);
    controls.industry.value=controls.industry.children[1].value;
    controls.industry.oninput();
    assert(controls.share.disabled);
    assert.match(list.children[0].textContent,/企业背景/);
    assert(!list.children[0].textContent.includes('行业'));
    ctx.window.location.hash='#filters:view=jobs&city=remote&saved=yes';
    events.hashchange();
    assert.equal(controls.share.disabled,false);
    assert.equal(city.value,'remote');
    ctx.window.location.hash='#filters:view=jobs&city=unknown';
    events.hashchange();
    city.value='杭州';
    city.oninput();
    assert.equal(controls.share.disabled,false);
    assert.equal(city.value,'杭州');
    reset.onclick();
    tabs[2].onclick();assert.equal(list.children.length,4);
    if(d.schemaVersion===2 && d.jobs.length){
      tabs[0].onclick();
      // Saved openings move across review windows and can leave the snapshot.
      const testId=d.jobs[0].id;
      memory.set('zemu.saved.v1',JSON.stringify([testId,'missing-private-id']));
      events.storage({key:'zemu.saved.v1'});
      saved.onclick();
      const info=controls.savedInfo;
      assert.equal(info.hidden,false);
      assert.match(info.children[0].textContent,/复核期内 1 · 待复核 0 · 本期未收录 1/);
      assert(!JSON.stringify(info.children).includes('missing-private-id'));
      assert(!vm.runInContext('shareURL()',ctx).includes('missing-private-id'));
      vm.runInContext('Date.now=()=>Infinity',ctx);
      events.tick();
      assert.match(info.children[0].textContent,/复核期内 0 · 待复核 1/);
      info.children[1].onclick();
      assert.equal(expired.getAttribute('aria-pressed'),'true');
      assert.equal(saved.getAttribute('aria-pressed'),'true');
      assert.equal(list.children.length,1);
      list.children[0].children[1].onclick();
      assert(!JSON.stringify(detail.children).includes('前往申请'));
      vm.runInContext('Date.now=()=>0',ctx);
      events.tick();
      info.children[1].onclick();
      assert.equal(expired.getAttribute('aria-pressed'),'false');
      list.children[0].children[1].onclick();
      detail.scrollTop=119;
      memory.set('zemu.saved.v1',JSON.stringify([testId,'missing-private-id','second-tab']));
      events.storage({key:'zemu.saved.v1'});
      assert.equal(detail.hidden,false);
      assert.equal(detail.scrollTop,119);
      assert.match(info.children[0].textContent,/本期未收录 2/);
      const remove=detail.children.find(e=>e.textContent==='★ 取消收藏');
      remove.onclick();
      assert(!list.inert && !controls.tools.inert);
      assert.deepEqual(JSON.parse(memory.get('zemu.saved.v1')),['missing-private-id','second-tab']);
      assert(detail.hidden);
      reset.onclick();
      assert(info.hidden);
      memory.set('zemu.saved.v1','[]');
      events.storage({key:'zemu.saved.v1'});
      saved.onclick();
      assert.match(list.children[0].textContent,/还没有收藏/);
      reset.onclick();
      memory.set('zemu.saved.v1',JSON.stringify(['shared']));
      events.storage({key:'zemu.saved.v1'});
      assert(vm.runInContext("saved.has('shared')",ctx));
      vm.runInContext('Date.now=()=>Infinity',ctx);
      events.tick();
      assert.equal(controls.expired.textContent,'待复核 '+d.jobs.length);
      assert(detail.hidden);
      vm.runInContext('Date.now=()=>0',ctx);
      // A full quota can block writes while the older lists are still readable.
      memory.delete('zemu.saved.v1');
      memory.delete('zemu.follows.v1');
      events.storage({key:null});
      const write=ctx.localStorage.setItem;
      ctx.localStorage.setItem=()=>{throw Error('quota');};
      list.children[0].children[1].onclick();
      const action=cls=>detail.children.find(e=>e.className?.includes(cls));
      action('save-detail').onclick();
      events.storage({key:'zemu.follows.v1'});
      assert.equal(action('save-detail').getAttribute('aria-pressed'),'true');
      assert(JSON.stringify(detail.children).includes('收藏更改仅在本页有效'));
      action('follow').onclick();
      events.storage({key:'zemu.saved.v1'});
      assert.equal(action('follow').getAttribute('aria-pressed'),'true');
      assert(JSON.stringify(detail.children).includes('关注更改仅在本页有效'));
      assert(!controls.storage.hidden);
      ctx.localStorage.setItem=write;
      tabs[1].onclick();
      list.children[0].children[1].onclick();
      assert(!JSON.stringify(detail.children).includes('关注保存在此浏览器'));
      action('follow').onclick();
      assert(controls.storage.hidden);
      tabs[0].onclick();
      const cache=memory.get('zemu.public.v2');
      assert.deepEqual(JSON.parse(cache),d);
      const offline=vm.createContext({...ctx,fetch:async(path,opts)=>{
        assert.equal(opts.cache,'no-cache');
        return {ok:false,status:503};
      }});
      await vm.runInContext(js,offline);
      assert.equal(list.children.length,2);
      assert.equal(list.children[0].textContent,'重新加载');
      list.children[1].onclick();
      assert.match(controls.title.textContent,/历史快照/);
      assert.equal(list.children.length,d.jobs.length+1);
      assert(!JSON.stringify(list.children).includes('前往申请'));
      assert(!JSON.stringify(list.children).includes('"href"'));
      assert.equal(memory.get('zemu.public.v2'),cache);
      memory.set('zemu.public.v2','{');
      await list.children[0].onclick();
      assert.equal(list.children.length,1);
      // Another tab edited preferences after the failed fetch.
      const updated=[[d.employers[0].employerId,['job-read-elsewhere']]];
      memory.set('zemu.follows.v1',JSON.stringify(updated));
      memory.set('zemu.saved.v1',JSON.stringify(['saved-elsewhere']));
      offline.fetch=get;
      vm.runInContext('Date.now=()=>0',offline);
      await list.children[0].onclick();
      assert(!controls.tools.hidden);
      assert(!tabs[0].disabled);
      assert.deepEqual(JSON.parse(memory.get('zemu.follows.v1')),updated);
      assert(vm.runInContext("saved.has('saved-elsewhere')",offline));
      assert.equal(vm.runInContext("JSON.stringify([...follows])",offline),JSON.stringify(updated));
      assert.deepEqual(JSON.parse(memory.get('zemu.public.v2')),d);
    }
    console.log('OK',mobile?'subpath/mobile':'root/desktop');
  }
} finally { server.close(); }
