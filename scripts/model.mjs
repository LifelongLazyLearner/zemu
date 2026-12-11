import assert from 'node:assert/strict';
const functions = '战略咨询 财务投资 市场品牌 销售合作 供应链采购 运营项目 人力资源 法务合规 产品 设计 数据 工程 专业服务'.split(' ');
const industries = '软件与人工智能 金融服务 工业制造 医疗健康 物流运输 消费零售 传媒娱乐 专业服务 教育 旅行酒店 能源材料 其他'.split(' ');
const ownership = '跨国集团 合资 外资参股 本土国际化 未确认'.split(' ');
const levels = '初级 有经验 资深 管理 高管 未披露'.split(' ');
const modes = '现场 混合 远程 通勤圈限制 未披露'.split(' ');
const id = s=>typeof s==='string' && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(s);
const filled = s=>typeof s==='string' && !!s.trim() && !/详见官网|官方招聘链接|本次据|本次更正|该职位编号原先/.test(s);
export function checkModel(d){
  assert(Array.isArray(d.employers) && Array.isArray(d.jobs));
  const ids=new Set(), names=new Set(), postings=new Set(), requisitions=new Set();
  for(const e of d.employers){
    assert(id(e.employerId) && !ids.has(e.employerId),'Duplicate or invalid employer ID');
    assert(!/^(阿里巴巴|腾讯|字节跳动|美团|拼多多|京东|百度|网易|快手|小红书|蚂蚁集团|Alibaba|Tencent|ByteDance|Meituan|PDD|JD[.]com|Baidu|NetEase|Kuaishou|Xiaohongshu|TikTok|Douyin|Ant International)(?:集团|控股|国际|中国|科技|公司|$|[ (（.-])/i.test(e.name.trim()),'Excluded parent or subsidiary');
    assert(filled(e.name) && !names.has(e.name.trim().toLowerCase()),'Duplicate or invalid employer');
    ids.add(e.employerId);
    names.add(e.name.trim().toLowerCase());
    assert(industries.includes(e.industry) && ownership.includes(e.ownership),'Invalid employer enum');
    if(e.ownership!=='未确认') assert(e.ownershipSource,'Missing ownership source');
    if(e.product!==undefined || e.audience!==undefined || e.source!==undefined){
      assert([e.product,e.audience,e.source].every(filled),'Incomplete profile');
    } else assert(filled(e.careers),'Missing directory link');
    for (const url of [e.source,e.extraSource,e.careers,e.presenceUrl,e.ownershipSource].filter(Boolean))
      assert(!/(?:^|[.-])(?:test|staging)\./i.test(new URL(url).hostname),'Non-production source');
  }
  const profiles=new Set(d.employers.filter(e=>e.product).map(e=>e.employerId));
  for(const j of d.jobs){
    assert(profiles.has(j.employerId),'Missing employer profile');
    assert(functions.includes(j.family) && levels.includes(j.seniority) && modes.includes(j.workMode),'Invalid job enum');
    assert(j.source==='official' && filled(j.roleSummary) && filled(j.mode),'Invalid job source or copy');
    for(const v of [j.salary,j.experience].filter(x=>x!==undefined)) assert(filled(v));
    assert(j.workplaceEvidence && Object.values(j.workplaceEvidence).every(filled),'Invalid workplace facts');
    for(const url of [j.url,j.evidence,j.applyUrl]) assert(!/(?:^|[.-])(?:test|staging)[.]/i.test(new URL(url).hostname),'Non-production URL');
    if(j.pool==='remote') assert(j.workMode==='远程' && j.cities.length===1 && j.cities[0]==='中国' &&
      filled(j.workplaceEvidence.location) && /中国|大陆/.test(j.workplaceEvidence.location) &&
      !/不含中国|不支持中国|仅限境外|不含大陆/.test(j.workplaceEvidence.location),'Missing mainland evidence');
    else assert(!j.cities.includes('中国') && j.workMode!=='远程','Invalid local city');
    if(j.employmentType!==undefined) assert(['full_time','regular'].includes(j.employmentType),'Invalid employment type');
    if(j.requisitionId!==undefined){
      assert(/^[A-Za-z0-9_-]{2,80}$/.test(j.requisitionId),'Invalid requisition ID');
      const reqKey=j.employerId+'|'+j.requisitionId.toLowerCase();
      assert(!requisitions.has(reqKey),'Duplicate requisition');
      requisitions.add(reqKey);
    }
    const u=new URL(j.url);
    const req=u.hostname==='jobs.smartrecruiters.com' && u.pathname.match(/^\/[^/]+\/(\d+)/)?.[1];
    const coupang=u.hostname==='www.coupang.jobs' && u.pathname.match(/[/]jobs[/](\d+)/)?.[1];
    const key=req ? 'sr:'+req : coupang ? 'cp:'+coupang : u.origin+u.pathname.replace(/\/$/,'')+u.search+u.hash.split(':~:')[0];
    assert(!postings.has(key),'Duplicate posting');
    postings.add(key);
  }
}

export function metrics(d) {
  const counts = new Map();
  for (const j of d.jobs) counts.set(j.employerId,(counts.get(j.employerId)||0)+1);
  const dimensions = j => {
    const keys = new Set(Object.keys(j.workplaceEvidence).filter(k=>k!=='application'));
    if (j.workMode!=='未披露') keys.add('location');
    return keys.size;
  };
  return {
    employers:d.employers.length, hiring:counts.size, jobs:d.jobs.length,
    functions:new Set(d.jobs.map(j=>j.family)).size,
    engineeringAndProduct:d.jobs.filter(j=>['工程','产品'].includes(j.family)).length,
    withWorkplaceFacts:d.jobs.filter(j=>dimensions(j)>0).length,
    withTwoFacts:d.jobs.filter(j=>dimensions(j)>=2).length,
    concentrated:[...counts].filter(([,n])=>n>3 || n/d.jobs.length>0.15).length
  };
}
