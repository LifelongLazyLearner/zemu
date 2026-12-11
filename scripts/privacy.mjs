import {isIP} from 'node:net';

// Report field locations only. CI logs must never echo a rejected value.
function requireSafe(ok, path) {
  if (!ok) throw new Error('Public data check failed at ' + path);
}
function text(value, path) {
  requireSafe(typeof value === 'string', path);
  let s = value.normalize('NFKC').replace(/[\u200B-\u200F\uFEFF]/gu,'');
  for (let i=0; i<3 && /%[0-9a-f]{2}/i.test(s); i++) {
    try { s = decodeURIComponent(s).normalize('NFKC'); }
    catch { requireSafe(false,path); }
  }
  // Do not mistake groups of digits in public requisition UUIDs for phones.
  s=s.replace(/\b[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}\b/gi,'UUID');
  const forbidden = [
    /@|\b(?:mailto|tel|sms):|\[at\]|(?:微信号|手机号|身份证|家庭住址|联系人|wechat|phone|passport|e-?mail|ssn)\s*[:=]/i,
    /(?<!\d)(?:\+?86[ .-]?)?1[3-9]\d[ .-]?\d{4}[ .-]?\d{4}(?!\d)/,
    /(?:\+\d{1,3}[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}\b|\+\d{9,15}\b|\b\d{3}-\d{2}-\d{4}\b/,
    /\d{15,19}[Xx]?|\b(?:\d{1,3}\.){3}\d{1,3}\b/,
    /\bBearer\s+|PRIVATE KEY|(?:gh[pousr]_|github_pat_|sk-(?:proj-)?|AKIA|AIza|xox[baprs]-)[\w-]{12,}|eyJ[\w-]+\.eyJ[\w-]+\.|(?:password|secret|token|api[_-]?key)\s*[:=]|appgprj_|chatgpt\.site/i,
    /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u202A-\u202E\u2066-\u2069]|<\/?[a-z][^>]*>/i
  ];
  requireSafe(!forbidden.some(re=>re.test(s)),path);
  return s;
}
const params = new Map([
  ['gh_jid', /^\d{1,10}$/], ['id', /^\d{1,10}$/],
  ['job', /^[a-z0-9-]{1,90}$/], ['location', /^[A-Za-z ,.-]{1,60}$/]
]);
function destination(value,path) {
  const decoded = text(value,path);
  requireSafe(/^https:\/\//.test(value) && !/[\\\s]/.test(value) &&
    !/https?:\/\//i.test(decoded.slice(8)),path);
  let u;
  try { u = new URL(value); } catch { requireSafe(false,path); }
  requireSafe(u && !u.username && !u.password && !u.port && !isIP(u.hostname) &&
    /^[a-z0-9.-]+\.[a-z]{2,}$/.test(u.hostname) &&
    !/\.(internal|local|localhost|lan|home|test|invalid|onion)$/.test(u.hostname),path);
  for (const [k,v] of u.searchParams) {
    requireSafe(params.get(k)?.test(v) && u.searchParams.getAll(k).length===1,path);
  }
  requireSafe(!u.hash || /^#[\w-]+(?::~:text=[\w %,.-]+)?$/.test(u.hash),path);
}
function fields(obj, keys, path) {
  requireSafe(obj && typeof obj==='object' && !Array.isArray(obj),path);
  requireSafe(Object.keys(obj).every(k=>keys.split(' ').includes(k)),path);
}
function record(obj,keys,links,path) {
  fields(obj,keys,path);
  for (const [k,v] of Object.entries(obj)) {
    const at=path+'.'+k;
    if (links.split(' ').includes(k)) destination(v,at);
    else if (k==='cities') {
      requireSafe(Array.isArray(v),at);
      for (const city of v) requireSafe(['中国','上海','杭州'].includes(city),at);
    } else if (k==='signals') {
      fields(v,'hours flexibility autonomy international',at);
      for (const signal of Object.values(v)) requireSafe(['evidence','unknown','confirm','history'].includes(signal),at);
    } else if (k==='remoteEligibility') record(v,'text source','source',at);
    else requireSafe(!/(?:https?:\/\/|www\.)/i.test(text(v,at)),at);
  }
}
export function checkPublic(d) {
  fields(d,'schemaVersion checkedAt jobs companies watchlist','root');
  text(d.checkedAt,'checkedAt');
  for (const [group,keys,links] of [
    ['jobs','id company title family cities pool mode url source roleSummary applyUrl evidence signals verifiedAt reviewUntil salary category sector experience','url applyUrl evidence'],
    ['companies','name legalName product audience source extraSource checkedOn remoteEligibility','source extraSource'],
    ['watchlist','employer category careers presenceUrl','careers presenceUrl']
  ]) {
    requireSafe(Array.isArray(d[group]),group);
    d[group].forEach((item,i)=>record(item,keys,links,group+'['+i+']'));
  }
}
