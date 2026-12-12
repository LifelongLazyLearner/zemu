// Loaded by the loopback smoke test only. No external navigation or form input.
(() => {
  const root=document.documentElement;
  const stage=value=>{root.dataset.smoke=value;};
  const find=selector=>document.querySelector(selector);
  const check=value=>{if(!value) throw Error('Browser assertion');};
  const view=matchMedia('(max-width:850px)').matches?'phone':'desktop';
  const widthOK=()=>check(root.scrollWidth<=root.clientWidth);
  const click=selector=>{
    const node=find(selector);
    check(node?.getClientRects().length && !node.disabled);
    node.click();
  };
  function run(){
    stage('layout');
    widthOK();
    if (find('.job-main')) {
      stage('details');
      click('.job-main');
      check(find('#detail .actions a')?.protocol==='https:');
      widthOK();
      stage('focus');
      const field=find('#search');
      field.focus({preventScroll:true});
      if (view==='phone') {
        check(document.activeElement===find('#detail'));
        check(find('#detail').getAttribute('aria-label')===find('#detail h2').textContent);
        check(find('#list').inert && find('.topbar').inert);
        document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));
        check(find('#detail').hidden && document.activeElement===find('.selected .job-main'));
        field.focus({preventScroll:true});
        check(document.activeElement===field);
        click('.job-main');
      } else check(document.activeElement===field);
      stage('save');
      click('#detail .save-detail');
      check(find('#detail .save-detail').getAttribute('aria-pressed')==='true');
      stage('cross-tab');
      const drawer=find('#detail');
      drawer.scrollTop=90;
      const top=drawer.scrollTop;
      window.dispatchEvent(new StorageEvent('storage',{key:'zemu.saved.v1'}));
      check(!drawer.hidden && drawer.scrollTop===top);
      if (view==='phone') check(document.activeElement===drawer);
      click('#detail .follow');
      check(!drawer.hidden && drawer.scrollTop===top);
      check(find('#detail .follow').getAttribute('aria-pressed')==='true');
      if(view==='phone') click('#detail .close');
      check(!find('#list').inert && !find('#tools').inert);
      click('#saved');
      check(find('#savedInfo').innerText.includes('复核期内 1'));
      check(document.querySelectorAll('.job-main').length===1);
      stage('expired');
      Date.now=()=>Infinity;
      window.dispatchEvent(new Event('pageshow'));
      click('#savedInfo button');
      click('.job-main');
      check(!find('#detail .actions .primary-link'));
      widthOK();
      stage('remove');
      click('#detail .save-detail');
      check(find('#detail').hidden && !find('.job-main'));
      check(!find('#list').inert && !find('.topbar').inert);
      Date.now=()=>0;
      window.dispatchEvent(new Event('pageshow'));
    }
    click('#reset');
    if (find('.similar')) {
      stage('compare');
      click('.similar summary');
      const title=find('.similar .job-main h3').textContent;
      click('.similar .save');
      check(find('.similar').open && find('.similar .save').getAttribute('aria-pressed')==='true');
      click('.similar .job-main');
      window.dispatchEvent(new StorageEvent('storage',{key:'zemu.saved.v1'}));
      check(find('.similar').open && find('.similar .job-main h3').textContent===title);
      check(find('#detail h2').textContent===title);
      if(view==='phone') click('#detail .close');
      click('.similar .save');
      check(find('.similar').open && find('.similar .save').getAttribute('aria-pressed')==='false');
      widthOK();
    }
    stage('remote-search');
    const city=find('#city'), search=find('#search');
    city.value='remote';
    city.dispatchEvent(new Event('input'));
    const remoteResults=find('#list').innerText;
    click('#reset');
    for (const query of ['China remote','中国大陆 远程办公']) {
      search.value=query;
      search.dispatchEvent(new Event('input'));
      check(find('#list').innerText===remoteResults);
      widthOK();
    }
    click('#reset');
    stage('pending-matches');
    city.value='remote';
    city.dispatchEvent(new Event('input'));
    const count=document.querySelectorAll('.job-main').length;
    if (count) {
      Date.now=()=>Infinity;
      window.dispatchEvent(new Event('pageshow'));
      check(!find('.job-main') && find('#list').innerText.includes(count+' 个符合条件的职位待复核'));
      click('#list .pill');
      check(city.value==='remote' && document.querySelectorAll('.job-main').length===count);
      click('.job-main');
      check(!find('#detail .actions .primary-link'));
      widthOK();
      stage('pending-company');
      const title=find('#detail h2').textContent;
      const buttons=()=>[...document.querySelectorAll('#detail button')];
      buttons().find(b=>b.textContent.endsWith('的档案和职位')).click();
      check(find('#detail').innerText.includes('待复核'));
      widthOK();
      buttons().find(b=>b.textContent===title).click();
      check(find('#expired').getAttribute('aria-pressed')==='true');
      check(find('#detail h2').textContent===title && !find('#detail .actions .primary-link'));
      check(find('#detail .actions a')?.protocol==='https:');
      if(view==='phone') click('#detail .close');
      Date.now=()=>0;
      window.dispatchEvent(new Event('pageshow'));
    }
    click('#reset');
    stage('companies');
    click('[data-page=companies]');
    check(!find('#hiring').hidden);
    widthOK();
    stage('shared-filters');
    history.replaceState(null,'','#filters:view=jobs&city=remote&family=obsolete');
    window.dispatchEvent(new Event('hashchange'));
    check(find('#city').value==='remote' && find('#share').disabled);
    check(!find('.job-main') && find('#detail').hidden);
    check(find('#list').innerText.includes('职能') && !find('#list').innerText.includes('obsolete'));
    widthOK();
    click('#list .pill');
    check(!location.hash && find('#city').value==='remote' && !find('#share').disabled);
    click('#reset');
    if (find('.job-main')) {
      stage('quota');
      click('.job-main');
      const write=Storage.prototype.setItem;
      try {
        Storage.prototype.setItem=()=>{throw new DOMException('Full','QuotaExceededError');};
        click('#detail .save-detail');
        window.dispatchEvent(new StorageEvent('storage',{key:'zemu.follows.v1'}));
        check(find('#detail .save-detail').getAttribute('aria-pressed')==='true');
        check(find('#detail').innerText.includes('收藏更改仅在本页有效'));
        widthOK();
      } finally {
        Storage.prototype.setItem=write;
      }
      click('#detail .save-detail');
      check(find('#storage').hidden && !find('#detail').innerText.includes('收藏更改仅在本页有效'));
    }
    stage('passed-'+view);
  }
  stage('load');
  const ready=()=>{
    if (find('#tools').hidden) return;
    observer.disconnect();
    run();
  };
  const observer=new MutationObserver(ready);
  observer.observe(find('#tools'),{attributes:true,attributeFilter:['hidden']});
  ready();
})();
