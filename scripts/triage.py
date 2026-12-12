"""Read-only triage. Never renew a verification or decide a job has closed."""
from datetime import datetime, timedelta, timezone
from http.client import HTTPSConnection
from pathlib import Path
from urllib.parse import urlsplit
import ipaddress
import json
import os
import re
import socket
import time

HOSTS = frozenset("""
www.whatnot.com jobs.lever.co careers.veeva.com www.copulalab.com www.zenobot.ai
www.turingmarket.ai jobs.appliedmaterials.com efflora.ai kiraify.cn www.coupang.jobs www.fengkanai.com
www.ncs.com.cn www.optiver.com jobs.smartrecruiters.com job-boards.greenhouse.io
job-boards.eu.greenhouse.io careers.omp.com jobs.dsv.com careers.abbvie.com
careers.appliedmaterials.com www.databricks.com careers.fedex.com jobs.standardchartered.com jobs.tuv.com
""".split())
CLOSED = re.compile(r'no longer (?:available|accepting applications)|position (?:is closed|has been filled)|job has expired|已下线|停止招聘|已结束', re.I)


def public_get(url, allowed, limit, as_html=False):
    u = urlsplit(url)
    if u.scheme != 'https' or u.netloc not in allowed or u.username or u.port:
        return 'unreviewed-host', None
    # Pin a public address while keeping the original TLS hostname.
    address = socket.getaddrinfo(u.hostname, 443, type=socket.SOCK_STREAM)[0][4][0]
    ip = ipaddress.ip_address(address)
    if not ip.is_global or ip.is_multicast:
        return 'blocked-address', None
    conn = HTTPSConnection(u.hostname, timeout=9)
    conn._create_connection = lambda *args, **kwargs: socket.create_connection((address, 443), 9)
    try:
        mime = 'text/html' if as_html else 'application/json'
        conn.request('GET', u.path + ('?' + u.query if u.query else ''),
                     headers={'User-Agent': 'ZemuLinkCheck/1.1', 'Accept': mime})
        res = conn.getresponse()
        if res.status != 200:
            return 'http-' + str(res.status), None
        if res.headers.get_content_type() != mime:
            return 'check-content', None
        raw = res.read(limit+1)
        if len(raw)>limit:
            return 'oversized', None
        return None, raw.decode('utf8')
    finally:
        conn.close()


def probe(url):
    status, body = public_get(url, HOSTS, 2000000, as_html=True)
    if status:
        return status
    body = re.sub(r'<(script|style)\b.*?</\1>', ' ', body, flags=re.I | re.S)
    plain = ' '.join(re.sub(r'<[^>]*>', ' ', body).split())
    if CLOSED.search(plain):
        return 'closure-text'
    if len(plain) < 200:
        return 'thin-page'
    return None


def triage(jobs, now, fetch=probe):
    results, cache, last = [], {}, {}
    for num, job in enumerate(jobs, 1):
        reasons = []
        if datetime.fromisoformat(job['reviewUntil'].replace('Z', '+00:00')) <= now + timedelta(hours=48):
            reasons.append('review-due')
        for field in ('url', 'applyUrl'):
            if not job.get(field) or (field == 'applyUrl' and job[field] == job['url']):
                continue
            url = job[field].split('#')[0]
            if url not in cache:
                host = urlsplit(url).netloc
                if host in last:
                    time.sleep(max(0, last[host] + 1 - time.monotonic()))
                try:
                    cache[url] = fetch(url)
                except Exception:
                    cache[url] = 'request-failed'
                last[host] = time.monotonic()
            if cache[url]:
                reasons.append(field + '-' + cache[url])
        if reasons:
            identifier = job['id']
            if not re.fullmatch(r'[a-zA-Z0-9_-]{1,90}', identifier):
                identifier = 'row-' + str(num)
            results.append({'id': identifier, 'flags': reasons})
    return results


if __name__ == '__main__':
    data = json.loads((Path(__file__).resolve().parents[1] / 'docs/data/dashboard.json').read_text('utf-8'))
    report = triage(data['jobs'], datetime.now(timezone.utc))
    output = json.dumps(report, indent=2)
    print(output)
    if 'GITHUB_STEP_SUMMARY' in os.environ:
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
            f.write('### Posting review queue\nOnly warnings. Open the employer page before deciding.\n\n```json\n' + output + '\n```\n')
