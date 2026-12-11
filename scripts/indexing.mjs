// Vercel runs this only in the build workspace after validation.
import {readFileSync, writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {checkPublic} from './privacy.mjs';
import {checkModel} from './model.mjs';

export function output(html,data,environment) {
  if (environment!=='production' || data.schemaVersion!==2) return html;
  checkPublic(data);
  checkModel(data);
  const tag='<meta name="robots" content="noindex,nofollow">';
  if (!html.includes(tag)) throw Error('Expected the source page to opt out of indexing');
  return html.replace(tag,'<meta name="robots" content="index,follow">');
}
if(process.argv[1] && pathToFileURL(process.argv[1]).href===import.meta.url){
  const html=new URL('../docs/index.html',import.meta.url);
  const data=JSON.parse(readFileSync(new URL('../docs/data/dashboard.json',import.meta.url)));
  const result=output(readFileSync(html,'utf8'),data,process.env.VERCEL_ENV);
  writeFileSync(html,result);
}
