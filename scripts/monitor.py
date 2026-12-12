"""Compare public job boards. Emit review hints, never edit public records."""
import argparse
import hashlib
import json
import os
import re
import time
from collections import Counter
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from triage import public_get

ROOT = Path(__file__).resolve().parents[1]
PROVIDERS = {
    'job-boards.greenhouse.io': 'greenhouse',
    'job-boards.eu.greenhouse.io': 'greenhouse',
    'boards.greenhouse.io': 'greenhouse',
    'jobs.lever.co': 'lever',
    'jobs.ashbyhq.com': 'ashby',
    'jobs.smartrecruiters.com': 'smartrecruiters',
    'careers.smartrecruiters.com': 'smartrecruiters',
}
# Custom domains remain on posting triage until a complete public board is confirmed.
API = {
    'greenhouse': 'https://boards-api.greenhouse.io/v1/boards/{}/jobs',
    'ashby': 'https://api.ashbyhq.com/posting-api/job-board/{}',
    'lever': 'https://api.lever.co/v0/postings/{}',
    'smartrecruiters': 'https://api.smartrecruiters.com/v1/companies/{}/postings',
}
HOSTS = {urlsplit(u).hostname for u in API.values()} | {'jobs.lever.co'}
SLUG = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,89}')
REGION = re.compile(r'杭州|上海|中国|Hang[ -]?zhou|Shang[ -]?hai|Mainland China|\b(?:CN|CHN|China|PRC)\b', re.I)
EXCLUDED = re.compile(r'实习|劳务派遣|独立承包|兼职|\b(intern(ship)?s?|co-op|freelanc(er|e)|contractor|part[ -]time|temporary)\b', re.I)
TOPICS = {
    'residency': r'based in|reside|residing|relocat|commut|常驻|搬迁',
    'hours': r'time[ -]?zone|overlap|EST hours|US hours|intensity|weekend|时区|周末',
    'terms': r'contractor|employer of record|employment type|eor\b|劳动合同',
    'travel': r'travel|出差',
    'language': r'fluency|fluent|Mandarin|working English|工作语言',
    'pay-unit': r'\b(?:USD|RMB|CNY)\b',
}
PAGE = 100
MAX_PAGES = 80
MAX_FORMS = 12


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:24]


def channels(data):
    found = {}
    # Keep the provider/token identity used by historical snapshots. A group
    # board is polled once and does not imply a vacancy at every affiliate.
    for employer in data.get('employers', []):
        for channel in employer.get('channels', []):
            kind, token = channel['provider'], channel['boardToken']
            if (channel['status'] != 'verified' or kind not in API or not SLUG.fullmatch(token)
                    or '..' in token or token.lower() in ('jobs', 'apply')
                    or channel['scope'] not in ('group', 'employer')):
                raise ValueError('Invalid board registration')
            if kind == 'smartrecruiters' and token.lower() == 'boschgroup':
                token = 'BoschGroup'
            found.setdefault((kind, token), set()).add(employer['employerId'])
    # Additive migration keeps other approved URL-derived feeds visible.
    for row in data.get('employers', []) + data['jobs']:
        owner = row.get('employerId')
        if not owner:
            continue
        for key in ('careers', 'presenceUrl', 'source', 'extraSource', 'url', 'applyUrl', 'evidence'):
            u = urlsplit(row.get(key, ''))
            if u.scheme != 'https':
                continue
            if u.netloc in PROVIDERS:
                kind, token = PROVIDERS[u.netloc], u.path.strip('/').split('/')[0]
            else:
                continue
            if not SLUG.fullmatch(token) or '..' in token or token in ('jobs', 'apply'):
                continue
            if kind == 'smartrecruiters' and token.lower() == 'boschgroup':
                token = 'BoschGroup'
            found.setdefault((kind, token), set()).add(owner)
    return found


class BoardError(ValueError):
    """Only fixed diagnostics, never copy a response into logs."""


def read(url, html=False):
    time.sleep(0.45)
    status, body = public_get(url, HOSTS, 20_000_000, as_html=html)
    if status:
        raise BoardError(status)
    return body if html else json.loads(body)


def pages(kind, board, fetch=read):
    if kind not in API or not SLUG.fullmatch(board) or '..' in board:
        raise BoardError('bad board')
    root = API[kind].format(board)
    rows, seen, total = [], set(), None
    for _ in range(MAX_PAGES):
        url = root
        if kind == 'lever':
            url += f'?mode=json&skip={len(rows)}&limit={PAGE}'
        if kind == 'smartrecruiters':
            url += f'?offset={len(rows)}&limit={PAGE}'
        doc = fetch(url)
        if kind == 'smartrecruiters':
            if total is None:
                total = int(doc['totalFound'])
            if total != int(doc['totalFound']) or int(doc.get('offset', len(rows))) != len(rows):
                raise BoardError('changing board')
            block = doc['content']
        elif kind == 'lever':
            block = doc
        else:
            block = doc['jobs']
            if kind == 'greenhouse':
                total = doc.get('meta', {}).get('total')
        if not isinstance(block, list):
            raise BoardError('incomplete response')
        for job in block:
            uid = str(job.get('id') or job.get('uuid') or '')
            if kind == 'ashby' and not uid:
                uid = urlsplit(job['jobUrl']).path.rstrip('/').split('/')[-1]
            title = job.get('name') if kind == 'smartrecruiters' else job.get('text' if kind == 'lever' else 'title')
            if not SLUG.fullmatch(uid):
                raise BoardError('unusable posting identifier')
            if uid in seen:
                raise BoardError('repeated posting identifier or page')
            if not isinstance(title, str) or not title.strip():
                raise BoardError('missing title')
            if kind == 'greenhouse' and not uid.isdigit():
                raise BoardError('invalid requisition')
            seen.add(uid)
            if kind == 'lever':
                loc = job['categories']
                place = [loc.get('location'), loc.get('allLocations')]
                term = loc.get('commitment')
            else:
                place = [job['location'], job.get('secondaryLocations')]
                term = job.get('employmentType') or job.get('typeOfEmployment')
            # Match only location metadata, never a passing mention in description text.
            geo = json.dumps(place, ensure_ascii=False)
            eligible = bool(REGION.search(geo)) and not EXCLUDED.search(title + ' ' + str(term))
            rows.append((uid, eligible and job.get('isListed', True), geo, digest([
                title, place, term, job.get('workplaceType'), job.get('isRemote'),
                job.get('descriptionPlain'), job.get('updated_at'), job.get('releasedDate')
            ])))
        if total is not None:
            if len(rows) == int(total):
                return rows
            if not block or kind != 'smartrecruiters' or len(rows) > int(total):
                raise BoardError('missing page')
        elif kind != 'lever' or len(block) < PAGE:
            return rows
    raise BoardError('page limit reached')


class Labels(HTMLParser):
    def __init__(self):
        super().__init__()
        self.labels = []
        self.skip = False

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.skip = True

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self.skip = False

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.labels.append(data.strip())


def questions(kind, board, uid, fetch=read):
    # Request only public form definitions. Never read answers or send a form.
    if kind == 'greenhouse':
        doc = fetch(API[kind].format(board) + '/' + uid + '?questions=true')
        labels = [q['label'] for q in doc['questions']]
    elif kind == 'lever':
        parser = Labels()
        parser.feed(fetch(f'https://jobs.lever.co/{board}/{uid}/apply', True))
        labels = parser.labels
    else:
        return []
    if not labels:
        raise BoardError('unreadable form')
    matches = {}
    for name, pattern in TOPICS.items():
        lines = [q.strip() for q in labels if re.search(pattern, q, re.I)]
        if lines:
            matches[name] = digest(lines)
    return matches


def update(previous, rows, now, key, fetch=read, budget=None):
    kind, board = key
    old = previous.get('roles', {})
    events = Counter()
    if rows is None:
        events['unavailable'] += 1
        return {**previous, 'failures': previous.get('failures', 0)+1}, events
    current = {}
    if not rows and old:
        # Bulk disappearances are outages until checked, even when the response was HTTP 200.
        return update(previous, None, now, key)
    for uid, relevant, geo, fingerprint in rows:
        token = digest(uid)
        before = old.get(token, {})
        if not relevant:
            if before:
                events['moved-or-reclassified'] += 1
            continue
        if not before:
            events['new' if 'ok' in previous else 'baseline'] += 1
        elif before.get('missing') is not None:
            events['returned'] += 1
        elif before['fingerprint'] != fingerprint:
            events['changed'] += 1
        record = {'fingerprint':fingerprint}
        if before.get('form'):
            record.update(form=before['form'], checked=before['checked'])
        inspect = kind in ('lever','greenhouse') and (re.search('remote|远程', geo, re.I) or len(rows) <= 30)
        if inspect and budget and budget[0] and (fingerprint != before.get('fingerprint') or now-record.get('checked',0) >= 604800):
            budget[0] -= 1
            try:
                topics = questions(kind, board, uid, fetch)
                signature = digest(topics)
                if signature != before.get('form'):
                    for topic in topics:
                        events['form-'+topic] += 1
                    if before.get('form'):
                        events['form-changed'] += 1
                record.update(form=signature, checked=now)
            except Exception:
                record.pop('checked', None)
                record.pop('form', None)
                events['form-unavailable'] += 1
        current[token] = record
    present = {digest(uid) for uid, *_ in rows}
    for token in old.keys()-present:
        entry = old[token]
        since = entry.get('missing', now)
        if now-since >= 48*3600:
            events['check-closure'] += 1
        else:
            current[token] = {**entry, 'missing':since}
            events['missing'] += 1
    return {'ok':now,'failures':0,'roles':current}, events


def monitor(data, prior, now, fetch=read):
    boards = channels(data)
    if not boards:
        raise BoardError('No employer boards. Check data version.')
    state, queue, bad, budget = {}, [], 0, [MAX_FORMS]
    ordered = sorted(boards)
    # Rotate the first board to share the bounded form budget across runs.
    offset = now//86400 % len(ordered)
    for key in ordered[offset:] + ordered[:offset]:
        kind, board = key
        name = kind + '/' + board
        previous = prior.get(name, {})
        try:
            rows = pages(kind, board, fetch)
        except Exception:
            rows = None
        state[name], events = update(previous, rows, now, key, fetch, budget)
        fails = state[name]['failures']
        if fails >= 3:
            events['repeated-failure'] += 1
        if fails:
            bad += 1
        if events:
            queue.append({'employers':sorted(boards[key]), 'board':name, 'flags':dict(events)})
    return state, queue, bad


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--previous', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    data = json.loads((ROOT/'docs/data/dashboard.json').read_text())
    previous = json.loads(args.previous.read_text()) if args.previous else {}
    if data['schemaVersion'] != 2:
        print('Registry pending. Continue standard posting triage.')
        return
    snapshot, queue, bad = monitor(data, previous, int(time.time()))
    args.out.mkdir(exist_ok=True, parents=True)
    (args.out/'state.json').write_text(json.dumps(snapshot))
    # Public artifacts contain only hashes, counts and already published board identifiers.
    report = {'boards':len(snapshot),'failed':bad,'queue':queue}
    (args.out/'review.json').write_text(json.dumps(report, indent=2))
    summary = json.dumps(report, indent=2)
    print(summary)
    if 'GITHUB_STEP_SUMMARY' in os.environ:
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as f:
            f.write('### Public board changes\nReview hints only. Inspect primary sources.\n\n```json\n'+summary+'\n```\n')
    # A complete scan can still fail the health check. Only mark this run's
    # outputs reusable after both files and the summary have been written.
    if 'GITHUB_OUTPUT' in os.environ:
        if (not snapshot or json.loads((args.out/'state.json').read_text()) != snapshot
                or json.loads((args.out/'review.json').read_text()) != report):
            raise BoardError('Incomplete board snapshot')
        with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
            f.write('state_ready=true\n')
    if bad/len(snapshot) > .15 or any(c['failures'] >= 3 for c in snapshot.values()):
        raise SystemExit('Review board health. Previous good snapshots retained.')


if __name__ == '__main__':
    main()
