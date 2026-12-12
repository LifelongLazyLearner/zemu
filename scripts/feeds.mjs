import assert from 'node:assert/strict';

const markets = [
  ['all','全部岗位',()=>true],
  ['hangzhou','杭州',j=>j.cities.includes('杭州')],
  ['remote','中国大陆远程',j=>j.pool==='remote']
];
export const feedPaths = markets.map(([slug])=>'feeds/'+slug+'.xml');

function xml(value) {
  assert(typeof value==='string' && !/[^\u0009\u000A\u000D\u0020-\uD7FF\uE000-\uFFFD\u{10000}-\u{10FFFF}]/u.test(value));
  return value.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
}

// Published snapshots only. A review date is never a posting date.
export function feeds(data, origin) {
  const names=new Map(data.employers.map(e=>[e.employerId,e.name]));
  const at=Date.parse(data.checkedAt);
  assert(Number.isFinite(at));
  const jobs=data.jobs.filter(j=>Date.parse(j.reviewUntil)>at && j.source==='official')
    .sort((a,b)=>a.verifiedAt===b.verifiedAt ? 0 : a.verifiedAt>b.verifiedAt ? -1 : 1);
  return Object.fromEntries(markets.map(([,label,match],i)=>{
    const path=feedPaths[i];
    const items=jobs.filter(match).map(j=>{
      const name=names.get(j.employerId);
      assert(name && new URL(j.url).protocol==='https:');
      const place=j.pool==='remote'?'中国大陆远程':j.cities.join('、');
      return [
        '<item>',
        '<title>'+xml(name+' · '+j.title)+'</title>',
        '<link>'+xml(j.url)+'</link>',
        '<guid isPermaLink="false">'+xml('zemu:'+j.id)+'</guid>',
        '<description>'+xml(place+' · '+j.mode+' · 核查于 '+j.verifiedAt+'。请在雇主官网确认岗位状态。')+'</description>',
        '</item>'
      ].join('\n');
    });
    return [path,[
      '<?xml version="1.0" encoding="UTF-8"?>',
      '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>',
      '<title>择木 · '+label+'</title>',
      '<link>'+origin+'/</link>',
      '<atom:link href="'+origin+'/'+path+'" rel="self" type="application/rss+xml"/>',
      '<description>择木收录的岗位快照。核查日期不代表发布日期，岗位状态以雇主官网为准。</description>',
      '<language>zh-CN</language>',
      '<lastBuildDate>'+new Date(at).toUTCString()+'</lastBuildDate>',
      ...items,'</channel></rss>',''
    ].join('\n')];
  }));
}
