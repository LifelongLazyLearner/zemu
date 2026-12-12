import {feedPaths} from './feeds.mjs';
import assert from 'node:assert/strict';
import {lstatSync, readFileSync, readdirSync} from 'node:fs';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {checkDestination, checkPublic, checkText} from './privacy.mjs';
import {origin, output, render} from './build-seo.mjs';

const paths = ['/', '/hangzhou/', '/remote-china/'];
const htmlFiles = paths.map(path => path.slice(1)+'index.html');
const assets = [...feedPaths,'app.js','style.css','data/dashboard.json','robots.txt','sitemap.xml',...htmlFiles];
const decode = value => value.replaceAll('&quot;', '"').replaceAll('&#39;', "'")
  .replaceAll('&lt;', '<').replaceAll('&gt;', '>').replaceAll('&amp;', '&');

function checkPage(html, path, links, indexable) {
  const url = origin+path;
  const tags = html.match(/<[^>]+>/g) || [];
  const unique = (pattern, expected) => {
    const found = tags.filter(tag => pattern.test(tag));
    assert(found.length === 1 && found[0] === expected, 'Missing or conflicting page metadata');
  };
  unique(/rel="canonical"/i, `<link rel="canonical" href="${url}">`);
  unique(/name="robots"/i, `<meta name="robots" content="${indexable?'index,follow':'noindex,nofollow'}">`);
  unique(/http-equiv=/i, `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; object-src 'none'">`);
  assert(tags.filter(t => t === '<h1>' || t.startsWith('<h1 ')).length === 1);
  const js = '<script defer src="./app.js"></script>';
  assert(html.split(js).length === (path==='/' ? 2 : 1));
  const blocks = [...html.matchAll(/<script type="application\/ld\+json">([^<]+)<\/script>/g)];
  assert(blocks.length === 1, 'Expected one inert JSON-LD block');
  const json = JSON.parse(blocks[0][1]);
  const types = json['@graph'].map(node => node['@type']);
  assert(json['@context'] === 'https://schema.org');
  assert(types.join() === (path==='/' ? 'WebSite,Organization' : 'BreadcrumbList'));
  const clean = html.replace(js,'').replace(blocks[0][0],'');
  assert(!/<(?:script|style|base|object|embed|iframe|form|svg|img)\b|\s(?:on\w+|style|src|srcset)\s*=/i.test(clean),
    'Unexpected executable or embedded content');
  for (const match of clean.matchAll(/\b(?:content|title|aria-label)="([^"]*)"/g))
    checkText(decode(match[1]), 'page metadata');
  for (const text of clean.split(/<[^>]+>/)) checkText(decode(text), 'rendered text');
  const local = new Set([...paths, '/#hangzhou', '/#remote-china', origin+path,
    path==='/' ? './style.css' : '../style.css']);
  if (path==='/') for (const feed of feedPaths) {
    local.add('/'+feed);
    assert(clean.split('href="/'+feed+'"').length===3, 'Missing RSS discovery or subscription link');
  }
  for (const [,value] of clean.matchAll(/\shref="([^"]+)"/g)) {
    const target = decode(value);
    if (local.has(target)) continue;
    checkDestination(target, 'rendered link');
    assert(links.has(target), 'Unregistered source link');
  }
  if (path === '/') {
    for (const topic of paths.slice(1)) assert(clean.includes(`href="${topic}"`));
  } else {
    assert(clean.includes('href="/"') && clean.includes(`href="/#${path.slice(1,-1)}"`));
  }
}

export function checkDist(directory, environment) {
  const expected = render(environment);
  const read = path => readFileSync(join(directory, path),'utf8');
  assert(lstatSync(directory).isDirectory());
  const actual = [];
  function inspect(dir) {
    for (const entry of readdirSync(join(directory,dir), {withFileTypes:true})) {
      const path = dir+entry.name;
      if (entry.isDirectory()) {
        assert(['data','feeds','hangzhou','remote-china'].includes(path), 'Unexpected directory');
        inspect(path+'/');
      } else {
        assert(entry.isFile(), 'No symlinks or special files');
        actual.push(path);
      }
    }
  }
  inspect('');
  assert(actual.sort().join() === [...assets].sort().join(), 'Unexpected build files');
  // Exact regeneration also covers escaped attributes, scripts, CSS and structured data.
  for (const file of assets) assert(read(file) === expected[file], 'Stale or modified build file');
  const data = JSON.parse(read('data/dashboard.json'));
  checkPublic(data);
  const links = new Set([...data.jobs,...data.employers].flatMap(item =>
    [item.url, item.source, item.extraSource, item.careers, item.presenceUrl].filter(Boolean)));
  htmlFiles.forEach((file,i) => checkPage(read(file), paths[i], links, environment==='production'));
  const css = read('style.css');
  assert(!/@import|url\s*\(|https?:|[\\<]/i.test(css), 'External or unreviewed CSS');
  checkText(css.replaceAll('@media','media').replaceAll('>',' '), 'stylesheet');
  assert(read('robots.txt') === `User-agent: *\nAllow: /\n\nSitemap: ${origin}/sitemap.xml\n`);
  const xml = read('sitemap.xml');
  const rows = xml.trim().split('\n');
  assert(rows.length === 6 && rows[0] === '<?xml version="1.0" encoding="UTF-8"?>' &&
    rows[1] === '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' && rows.at(-1)==='</urlset>');
  paths.forEach((path,i) => {
    const match = rows[i+2].match(/^<url><loc>([^<]+)<\/loc>(?:<lastmod>(\d{4}-\d{2}-\d{2})<\/lastmod>)?<\/url>$/);
    assert(match && match[1] === origin+path, 'Invalid sitemap entry');
    checkText(match[1], 'sitemap URL');
  });
}
if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  checkDist(output, process.env.VERCEL_ENV);
  console.log('Verified three pages, metadata, source links, public assets and discovery files');
}
