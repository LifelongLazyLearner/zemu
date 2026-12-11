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
