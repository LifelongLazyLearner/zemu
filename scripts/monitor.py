"""Compare public job boards. Emit review hints, never edit public records."""
import argparse
import hashlib
import json
import os
import re
import time
from collections import Counter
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
EXCLUDED = re.compile(
    r'实习|劳务派遣|独立承包|自由职业|仅限在校生|零工|'
    r'\b(intern(ship)?s?|co[ -]?op|freelanc(er|e)|contractors?|gig work|student[ -]only)\b', re.I)
UNCERTAIN = re.compile(r'兼职|临时工|\b(part[ -]?time|temporary|fixed[ -]term)\b', re.I)
ABSENCE = 48 * 3600
RETENTION = 180 * 86400
TOPICS = {
    'residency': r'based in|reside|residing|relocat|commut|常驻|搬迁',
    'hours': r'time[ -]?zone|overlap|EST hours|US hours|intensity|weekend|时区|周末',
    'terms': r'contractor|employer[ -]of[ -]record|employment type|eor\b|劳动合同',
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


def candidate(title, term):
    """Only a discovery hint. Missing hours or type never establish regular employment."""
    if EXCLUDED.search(title):
        return False
    values = [term.get(k) for k in ('id', 'label', 'name')] if isinstance(term, dict) else [term]
    terms = {re.sub(r'[\s_-]+', '', str(x)).lower() for x in values if x}
    if terms & {'intern', 'internship', 'student', 'studentonly', 'workingstudent',
                'apprenticeship', 'contractor', 'independentcontractor', 'salariedcontractor', 'salariedindependentcontractor',
                'freelance', 'freelancer', 'gig', 'coop', 'laborcontractor', 'dispatch'}:
        return False
    if any(EXCLUDED.search(str(x)) for x in values if x):
        return False
    # Keep ambiguous commitments out of automatic matching. A contract manager
    # can be a permanent employee, so never reject the word "contract" globally.
    if UNCERTAIN.search(title) or re.search(r'\bcontract\s*$|\(contract\)', title, re.I):
        return None
    if terms and (terms & {'contract', 'parttime', 'temporary', 'temp', 'fixedterm'}
                  or not terms & {'permanent', 'regular', 'fulltime', 'employee', '全职'}):
        return None
    return True


def count(value):
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and re.fullmatch('[0-9]+', value):
        return int(value)
    raise BoardError('invalid count')


def pages(kind, board, fetch=read):
    if kind not in API or not SLUG.fullmatch(board) or '..' in board:
        raise BoardError('bad board')
    root = API[kind].format(board)
    rows, seen, total = [], set(), None
    retry_timeout = kind == 'lever'
    for _ in range(MAX_PAGES):
        url = root
        if kind == 'lever':
            url += f'?mode=json&skip={len(rows)}&limit={PAGE}'
        if kind == 'smartrecruiters':
            url += f'?offset={len(rows)}&limit={PAGE}'
        try:
            doc = fetch(url)
        except TimeoutError:
            # One extra GET per Lever board, not per page. Never retry HTTP denials.
            if not retry_timeout:
                raise
            retry_timeout = False
            time.sleep(2)
            doc = fetch(url)
        if kind != 'lever' and not isinstance(doc, dict):
            raise BoardError('invalid response')
        if kind == 'smartrecruiters':
            if total is None:
                total = count(doc['totalFound'])
            if total != count(doc['totalFound']) or count(doc['offset']) != len(rows):
                raise BoardError('changing board')
            block = doc['content']
        elif kind == 'lever':
            block = doc
        else:
            block = doc.get('jobs')
            if kind == 'greenhouse':
                meta = doc.get('meta', {})
                if not isinstance(meta, dict):
                    raise BoardError('invalid metadata')
                if 'total' in meta:
                    total = count(meta['total'])
        if not isinstance(block, list) or (kind in ('lever', 'smartrecruiters') and len(block) > PAGE):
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
            if type(job.get('isListed', True)) is not bool:
                raise BoardError('invalid posting metadata')
            relevant = job.get('isListed', True) and bool(REGION.search(geo))
            fields = [
                title, place, term, job.get('workplaceType'), job.get('isRemote'),
                job.get('descriptionPlain'), job.get('updated_at'), job.get('releasedDate')
            ]
            if kind == 'lever':
                # Lever often puts all the requirements in lists and leaves
                # descriptionPlain empty. Retain only the final digest.
                sections = {k: job[k] for k in ('lists', 'additionalPlain', 'descriptionBodyPlain',
                                                 'openingPlain', 'salaryRange', 'salaryDescriptionPlain')
                            if job.get(k)}
                if sections:
                    fields.append(sections)
                # Use the independent work mode to prioritize form checks only
                # after matching the actual location. Keep the form budget.
                if str(job.get('workplaceType', '')).lower() == 'remote':
                    geo += ' remote'
            rows.append((uid, relevant and candidate(title, term), geo, digest(fields)))
        if total is not None:
            if len(rows) == total:
                return rows
            if not block or kind != 'smartrecruiters' or len(rows) > total:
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
    """Track identities within one provider and exact board token."""
    kind, board = key
    events = Counter()
    old = previous.get('roles', {})
    if rows is None:
        events['unavailable'] += 1
        # Preserve evidence and identity but interrupt any absence streak.
        failed = {**previous, 'failures': previous.get('failures', 0) + 1}
        failed.pop('dropSince', None)
        if old:
            failed['roles'] = {}
            for token, entry in old.items():
                record = dict(entry)
                if 'missing' in record:
                    record.setdefault('inactive', record.pop('missing'))
                failed['roles'][token] = record
        return failed, events

    if previous.get('failures'):
        events['recovered'] += 1
    current = {}
    total = len(rows)
    trusted = previous.get('total')
    empty = total == 0
    if empty != previous.get('empty', False):
        events['empty-board' if empty else 'nonempty-again'] += 1
    state = {'ok': now, 'failures': 0, 'roles': current, 'total': total, 'empty': empty}
    # Count the entire provider inventory, never the filtered China subset.
    drop = trusted is not None and trusted >= 5 and 2 * total < trusted
    pending = False
    if drop:
        since = previous.get('dropSince', now)
        if 'dropSince' not in previous:
            events['suspicious-drop'] += 1
        if now - since < ABSENCE:
            state.update(total=trusted, dropSince=since)
            pending = True
        else:
            events['drop-confirmed'] += 1
    elif 'dropSince' in previous:
        events['drop-recovered'] += 1

    # The inactive marker is immutable until return. Prune at exactly 180 days.
    old = {k: v for k, v in old.items()
           if now - v.get('closedAt', v.get('inactive', v.get('missing', now))) < RETENTION}
    due_forms = []
    for uid, relevant, geo, fingerprint in rows:
        token = digest(uid)
        before = old.get(token, {})
        if not relevant:
            if relevant is None:
                events['check-terms'] += 1
            if before:
                if not before.get('moved') and 'closedAt' not in before:
                    events['moved-or-reclassified'] += 1
                record = {**before, 'moved': True}
                record.setdefault('inactive', before.get('missing', now))
                record.pop('missing', None)
                current[token] = record
            continue
        if not before:
            events['new' if 'ok' in previous else 'baseline'] += 1
        elif 'closedAt' in before:
            # Reserved for explicitly confirmed historical closures only.
            events['reopened'] += 1
        elif 'missing' in before or 'inactive' in before:
            events['returned'] += 1
        elif before['fingerprint'] != fingerprint:
            events['changed'] += 1
        record = {'fingerprint':fingerprint}
        if before.get('form'):
            record.update(form=before['form'], checked=before['checked'])
        inspect = kind in ('lever','greenhouse') and (re.search('remote|远程', geo, re.I) or len(rows) <= 30)
        changed = fingerprint != before.get('fingerprint')
        if before.get('form') and (changed or before.get('formPending')):
            record['formPending'] = True
        if inspect and budget is not None and (not record.get('form') or record.get('formPending')
                                               or now-record['checked'] >= 604800):
            due_forms.append((uid, record))
        current[token] = record

    # Rotate only due candidates so a permanently unreadable form cannot
    # monopolize the limited requests. Never advance checked on deferral.
    if due_forms:
        offset = now//86400 % len(due_forms)
        for uid, record in due_forms[offset:] + due_forms[:offset]:
            if not budget[0]:
                events['form-deferred'] += 1
                continue
            budget[0] -= 1
            try:
                topics = questions(kind, board, uid, fetch)
                signature = digest(topics)
                if signature != record.get('form'):
                    for topic in topics:
                        events['form-'+topic] += 1
                    if record.get('form'):
                        events['form-changed'] += 1
                record.update(form=signature, checked=now)
                record.pop('formPending', None)
            except Exception:
                # Preserve the last good comparison, including removed topics.
                events['form-unavailable'] += 1
    present = {digest(uid) for uid, *_ in rows}
    for token in old.keys() - present:
        entry = dict(old[token])
        current[token] = entry
        if 'closedAt' in entry or entry.get('moved') or entry.get('review'):
            continue
        # An anomalous first sample starts a provisional clock only. A second
        # trustworthy absence is required and can only request human review.
        since = entry.setdefault('missing', now)
        entry.setdefault('inactive', since)
        if not pending and now - since >= ABSENCE:
            events['check-closure'] += 1
            entry['review'] = True
        elif not pending and 'missing' not in old[token]:
            events['missing'] += 1
    return state, events


def valid_state(snapshot):
    """Accept the existing unversioned cache and the extended per-board record."""
    def number(x):
        return type(x) is int and x >= 0

    def hashed(x):
        return isinstance(x, str) and re.fullmatch('[0-9a-f]{24}', x)

    if not isinstance(snapshot, dict) or not snapshot:
        return False
    for name, board in snapshot.items():
        kind, _, token = name.partition('/')
        if kind not in API or not SLUG.fullmatch(token) or '..' in token:
            return False
        if not isinstance(board, dict) or not number(board.get('failures')):
            return False
        if set(board) - {'roles', 'ok', 'failures', 'total', 'empty', 'dropSince'}:
            return False
        if any(not number(board[k]) for k in ('ok', 'total', 'dropSince') if k in board):
            return False
        if 'ok' not in board:
            if not board['failures'] or set(board) != {'failures'}:
                return False
            continue
        if not isinstance(board.get('roles'), dict) or type(board.get('empty', False)) is not bool:
            return False
        for uid, role in board['roles'].items():
            if not hashed(uid) or not isinstance(role, dict) or not hashed(role.get('fingerprint')):
                return False
            dates = {'missing', 'inactive', 'checked', 'closedAt'}
            if set(role) - dates - {'fingerprint', 'form', 'review', 'moved', 'formPending'}:
                return False
            if any(not number(role[k]) for k in dates & role.keys()):
                return False
            if any(type(role[k]) is not bool for k in ('review', 'moved') if k in role):
                return False
            if 'formPending' in role and (role['formPending'] is not True or 'form' not in role):
                return False
            if ('form' in role) != ('checked' in role) or ('form' in role and not hashed(role['form'])):
                return False
    return True


def previous_state(path):
    if path is None:
        print('::warning::Board history unavailable. Baseline only. Check continuity.')
        return {}
    try:
        state = json.loads(path.read_text(encoding='utf-8'))
        if valid_state(state):
            return state
    except (OSError, ValueError, RecursionError):
        pass
    raise SystemExit('Invalid board history. Recovery required from a trusted main snapshot.')


def failure_code(error):
    # Only bounded diagnostics. Provider text and raw exception messages stay private.
    if isinstance(error, TimeoutError):
        return 'timeout'
    if isinstance(error, OSError):
        return 'network'
    if isinstance(error, BoardError):
        reason = str(error)
        if re.fullmatch(r'http-[1-5][0-9]{2}', reason):
            return reason
        if reason in ('blocked-address', 'unreviewed-host', 'oversized', 'check-content'):
            return reason
        return {'repeated posting identifier or page': 'duplicate-page-or-id',
                'page limit reached': 'page-limit', 'changing board': 'changing-board',
                'missing page': 'missing-page'}.get(reason, 'invalid-response')
    if isinstance(error, (json.JSONDecodeError, UnicodeDecodeError)):
        return 'decode'
    return 'unknown'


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
        except Exception as error:
            state[name], events = update(previous, None, now, key, fetch, budget)
            events['failure-' + failure_code(error)] += 1
        else:
            state[name], events = update(previous, rows, now, key, fetch, budget)
        fails = state[name]['failures']
        if fails == 3:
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
    previous = previous_state(args.previous)
    if data['schemaVersion'] != 2:
        print('Registry pending. Continue standard posting triage.')
        return
    now = int(time.time())
    snapshot, queue, bad = monitor(data, previous, now)
    if not valid_state(snapshot):
        raise BoardError('Refusing to publish invalid board history')
    args.out.mkdir(exist_ok=True, parents=True)
    (args.out/'state.json').write_text(json.dumps(snapshot))
    # Public artifacts contain only hashes, counts and already published board identifiers.
    # Keep unobserved time explicit without converting it to a closure.
    gaps = sorted(name for name in snapshot if name in previous and 'ok' in previous[name]
                  and now - previous[name]['ok'] > 36 * 3600)
    report = {'boards':len(snapshot),'failed':bad,'queue':queue,
              'baselineOnly': not previous, 'priorSuccessOver36h':gaps}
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
