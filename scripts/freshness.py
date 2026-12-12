"""Forecast public review deadlines and observe scheduled main runs, read-only."""
import argparse
import json
import os
import re
from datetime import datetime, timedelta, timezone
from http.client import HTTPSConnection, HTTPException
from pathlib import Path

UTC = timezone.utc
SHANGHAI = timezone(timedelta(hours=8))
REPO = 'LifelongLazyLearner/zemu'
API = f'/repos/{REPO}/actions'
DASHBOARD = Path(__file__).resolve().parents[1] / 'docs/data/dashboard.json'
MARKETS = {'all': None, 'hangzhou': '杭州', 'remote': 'remote', 'shanghai': '上海'}
JOBS = {'boards': ('boards', 'live'), 'triage': ('triage',)}
HOUR = 3600
HISTORY = 6
PENDING = ('queued', 'in_progress', 'pending', 'requested', 'waiting')


def require(ok):
    if not ok:
        raise ValueError('Invalid observation')


def instant(value):
    require(isinstance(value, str) and 'T' in value and value.endswith('Z'))
    result = datetime.fromisoformat(value[:-1] + '+00:00')
    require(result.tzinfo == UTC)
    return result


# First eligible UTC slots after main merges 30ca7da, b2dc154 and 5ef4076.
FIRST = {'boards': instant('2026-12-12T00:08:00Z'),
         'freshness': instant('2026-12-12T13:37:00Z'),
         'triage': instant('2026-12-15T00:30:00Z')}


def forecast(data, now):
    """Match the dashboard before grouping. Never infer an employer closing date."""
    require(now.utcoffset() == timedelta(0) and data['schemaVersion'] == 2)
    checked = instant(data['checkedAt'])
    require(checked <= now and isinstance(data['jobs'], list))
    seen = set()
    markets = {k: [] for k in MARKETS}
    for job in data['jobs']:
        key, pool, cities = job['id'], job['pool'], job['cities']
        require(isinstance(key, str) and re.fullmatch('[a-zA-Z0-9_-]{1,90}', key) and key not in seen)
        seen.add(key)
        require(pool in ('local', 'remote') and isinstance(cities, list) and cities
                and all(isinstance(x, str) and x.strip() for x in cities))
        require(cities == ['中国'] if pool == 'remote' else '中国' not in cities)
        until = instant(job['reviewUntil'])
        for market, city in MARKETS.items():
            if city is None or (pool == 'remote' if market == 'remote' else city in cities):
                markets[market].append((until, key))

    result = {}
    for market, records in markets.items():
        active = sorted((t, key) for t, key in records if t > now)
        n = len(active)
        item = {'active': n, 'overdue': len(records)-n,
                'nextReviewShanghai': active[0][0].astimezone(SHANGHAI).isoformat() if n else None,
                'overdueIds': sorted(key for t, key in records if t <= now)}
        days = item['dueByDayShanghai'] = {}
        for t, key in active:
            if t <= now + timedelta(days=7):
                days.setdefault(t.astimezone(SHANGHAI).date().isoformat(), []).append(key)
        for hours in (48, 72, 168):
            due = [key for t, key in active if t <= now + timedelta(hours=hours)]
            item[f'due{hours}'] = len(due)
            item[f'due{hours}Ids'] = due
            item[f'remaining{hours}'] = n - len(due)
            item[f'fraction{hours}'] = len(due)/n if n else None
            item[f'cliff{hours}'] = 4 * len(due) > n
        if n == 0:
            item['status'] = 'all-overdue' if records else 'empty-source'
        elif item['remaining72'] == 0:
            item['status'] = 'projected-zero'
        else:
            item['status'] = 'cliff48' if item['cliff48'] else 'cliff72' if item['cliff72'] else 'ok'
        result[market] = item
    # One entry per opening, even when the same job covers multiple cities.
    priority = set(result['hangzhou']['due168Ids'] + result['remote']['due168Ids'])
    urgent = set(result['all']['due48Ids'])
    queue = sorted(result['all']['due168Ids'], key=lambda k: (k not in urgent, k not in priority))
    return {'asOf': now.isoformat(), 'checkedAt': data['checkedAt'], 'reviewQueue168': queue,
            'stale': now - checked > timedelta(days=7), 'markets': result}


def github(path):
    """Only fixed public metadata routes. No credentials, redirects or response logging."""
    conn = HTTPSConnection('api.github.com', timeout=5)
    try:
        conn.request('GET', API + path, headers={'User-Agent': 'ZemuFreshness/1',
                                                'Accept': 'application/vnd.github+json'})
        response = conn.getresponse()
        require(response.status == 200 and response.headers.get_content_type() == 'application/json')
        raw = response.read(2_000_001)
        require(len(raw) <= 2_000_000)
        return json.loads(raw)
    finally:
        conn.close()


def positive(n):
    return type(n) is int and n > 0


def listing(doc, key, cap=None):
    rows, total = doc[key], doc['total_count']
    require(isinstance(rows, list) and type(total) is int and total >= 0)
    require(len(rows) == (min(total, cap) if cap else total))
    return rows


def runs_for(workflow, fetch):
    path = f'/workflows/{workflow}.yml/runs?branch=main&event=schedule&per_page={HISTORY}'
    page = fetch(path)
    rows = listing(page, 'workflow_runs', HISTORY)
    distinct = {}
    for row in rows:
        require(row['repository']['full_name'] == REPO and row['head_branch'] == 'main'
                and row['path'] == f'.github/workflows/{workflow}.yml' and row['event'] == 'schedule')
        require(row['status'] in (*PENDING, 'completed'))
        rid, attempt = row['id'], row['run_attempt']
        require(positive(rid) and positive(attempt) and re.fullmatch('[0-9a-f]{40}', row['head_sha']))
        if rid not in distinct or attempt > distinct[rid]['run_attempt']:
            distinct[rid] = row
    return sorted(distinct.values(), key=lambda r: instant(r['created_at']), reverse=True), page['total_count'] > HISTORY


def job_outcomes(row, names, fetch):
    rid, attempt = row['id'], row['run_attempt']
    path = f'/runs/{rid}/attempts/{attempt}/jobs?per_page=100'
    jobs = listing(fetch(path), 'jobs')
    result = {}
    for job in jobs:
        name = job['name']
        require(job['run_id'] == rid and job.get('run_attempt', attempt) == attempt and name not in result)
        if name not in names:
            continue
        if job['status'] == 'completed':
            conclusion = job['conclusion']
            require(conclusion in ('success', 'failure', 'timed_out', 'cancelled', 'skipped',
                                   'neutral', 'action_required', 'stale', 'startup_failure'))
            if conclusion in ('timed_out', 'startup_failure'):
                conclusion = 'failure'
            end = int(instant(job['completed_at']).timestamp()) if conclusion in ('success','failure') else None
            result[name] = (conclusion, end)
        else:
            require(job['status'] in PENDING and row['status'] != 'completed')
            result[name] = ('pending', None)
    for name in names:
        default = 'incomplete' if row['status'] == 'completed' else 'pending'
        result.setdefault(name, (default, None))
    return result


def artifact(row, fetch):
    if row['status'] != 'completed':
        return 'pending'
    rid = row['id']
    entries = listing(fetch(f'/runs/{rid}/artifacts?per_page=100'), 'artifacts')
    matches = [x for x in entries if x['name'] == 'board-state']
    if not matches:
        return 'missing'
    require(len(matches) == 1)
    item = matches[0]
    if item['expired'] is True or item['size_in_bytes'] == 0:
        return 'unavailable'
    require(item['expired'] is False and positive(item['size_in_bytes']))
    origin = item['workflow_run']
    require(origin['id'] == rid and origin['head_sha'] == row['head_sha'] and origin['head_branch'] == 'main')
    if instant(item['created_at']) < instant(row['run_started_at']):
        return 'attempt-unverified'
    return 'metadata-present'


def triage_slot(now):
    slot = now.replace(hour=0, minute=30, second=0, microsecond=0)
    if slot > now:
        slot -= timedelta(days=1)
    while slot.weekday() not in (1, 4):
        slot -= timedelta(days=1)
    return int(slot.timestamp())


# Incident state contains only known labels, counters and UTC seconds.
KINDS = {'ok': 0, 'cliff72': 1, 'cliff48': 2, 'projected-zero': 3,
         'empty-source': 4, 'all-overdue': 4}
METRICS = {'observed', 'revision'} | set(MARKETS) | {f'base-{k}' for k in MARKETS}
LEVELS = {'stale', 'artifact'}
for name in ('boards', 'live', 'triage'):
    METRICS.update((name+'-since', name+'-ok', name+'-slot'))
    LEVELS.update((name+'-failed', name+'-age', name+'-unknown'))
for market in MARKETS:
    LEVELS.update((market+'-supply', market+'-drop'))


def cache_read(path, ts):
    try:
        prior = json.loads(path.read_text(encoding='utf-8'))
        require(prior['v'] == 1 and set(prior) == {'v', 'metrics', 'levels'})
        for group, allowed, maximum in [('metrics', METRICS, ts), ('levels', LEVELS, 4)]:
            section = prior[group]
            require(isinstance(section, dict) and set(section) <= allowed)
            require(all(type(v) is int and 0 <= v <= maximum for v in section.values()))
        require({'observed', 'revision', *MARKETS} <= prior['metrics'].keys())
        return prior['metrics'], prior['levels'], 'restored'
    except FileNotFoundError:
        return {}, {}, 'missing'
    except (ValueError, TypeError, KeyError, OSError, RecursionError):
        return {}, {}, 'invalid'


def observe_job(name, samples, now, metrics, levels, truncated):
    ts = int(now.timestamp())
    state = samples[0][0] if samples else 'no-scheduled-run'
    # Cache loss cannot restart the grace period for a missing first launch.
    first = FIRST['triage' if name == 'triage' else 'boards']
    since = metrics[name+'-since'] = min(metrics.get(name+'-since', ts), int(first.timestamp()), ts)
    if samples:
        since = metrics[name+'-since'] = min(since, samples[-1][2])
    # Never count a rerun or a pending/neutral attempt as another failure.
    completed = [s for s in samples if s[0] != 'pending']
    failures = 0
    for outcome, _, _ in completed:
        if outcome != 'failure':
            break
        failures += 1
    if completed and completed[0][0] in ('success', 'failure'):
        levels[name+'-failed'] = 2 if failures >= 3 else int(failures > 0)
    successes = [(end, start) for outcome, end, start in samples if outcome == 'success']
    if successes:
        metrics[name+'-ok'] = max(metrics.get(name+'-ok', 0), max(t for t, _ in successes))
        if name == 'triage':
            metrics['triage-slot'] = max(metrics.get('triage-slot', 0), max(t for _, t in successes))
    last = metrics.get(name+'-ok')
    age = ts - (last or since)
    require(age >= 0)
    if name == 'triage':
        # A Friday success is still current on Monday. A delayed run has its own grace.
        deadline_slot = triage_slot(now - timedelta(hours=36, seconds=1))
        overdue = (deadline_slot >= since and metrics.get('triage-slot', 0) < deadline_slot)
    else:
        overdue = age > 36*HOUR
    uncertain = state in ('incomplete', 'cancelled', 'skipped', 'action_required', 'stale', 'neutral')
    if (truncated and not successes) or (not samples and last is not None):
        uncertain = True
    levels[name+'-unknown'] = int(uncertain)
    levels[name+'-age'] = 2 if overdue else int(last is None)
    return {'latest': state, 'consecutiveFailures': failures, 'lastSuccessUtcSeconds': last,
            'overdue': overdue, 'historyLimited': truncated and not successes}


def observe_workflow(workflow, now, metrics, levels, fetch):
    names = JOBS[workflow]
    rows, truncated = runs_for(workflow, fetch)
    samples = {name: [] for name in names}
    result = {}
    for row in rows:
        stamp = int(instant(row['created_at']).timestamp())
        require(stamp <= now.timestamp())
        outcomes = job_outcomes(row, names, fetch)
        for name in names:
            samples[name].append((*outcomes[name], stamp))
        if all(any(s[0] == 'success' for s in seq) for seq in samples.values()):
            break
    if rows:
        result['latestRun'] = f"https://github.com/{REPO}/actions/runs/{rows[0]['id']}/attempts/{rows[0]['run_attempt']}"
    for name in names:
        result[name] = observe_job(name, samples[name], now, metrics, levels, truncated)
        if result[name]['consecutiveFailures']:
            failed = next(r for r, s in zip(rows, samples[name]) if s[0] == 'failure')
            result[name]['failedRun'] = (f"https://github.com/{REPO}/actions/runs/"
                                         f"{failed['id']}/attempts/{failed['run_attempt']}")
            if name == 'live':
                result[name]['investigate'] = 'Compare the deployed commit and files before inferring drift.'
    if workflow == 'boards' and rows:
        completed = next((r for r in rows if r['status'] == 'completed'), None)
        if completed:
            result['artifactRunId'] = completed['id']
            try:
                status = artifact(completed, fetch)
            except (OSError, ValueError, KeyError, TypeError, HTTPException, RecursionError):
                status = 'unknown'
            if status != 'pending':
                levels['artifact'] = int(status != 'metadata-present')
        else:
            status = 'pending'
        result['artifact'] = status
    return result


def assess(report, now, prior, existing, fetch=github):
    ts = int(now.timestamp())
    revision = int(instant(report['checkedAt']).timestamp())
    metrics = dict(prior, observed=ts, revision=revision)
    report['batchTimestampChanged'] = prior.get('revision') != revision if prior else None
    levels = {'stale': int(report['stale'])}
    for name, bucket in report['markets'].items():
        n = metrics[name] = bucket['active']
        before = prior.get(name)
        bucket['previousActive'] = before
        levels[name+'-supply'] = KINDS[bucket['status']]
        # Keep a loss incident open until supply actually recovers.
        ref = prior.get('base-'+name, before)
        loss = bool(ref and n*4 < ref*3)
        levels[name+'-drop'] = int(loss)
        metrics['base-'+name] = ref if loss else n
    health = report['schedules'] = {}
    for workflow, names in JOBS.items():
        trial, observed = metrics.copy(), {}
        try:
            health[workflow] = observe_workflow(workflow, now, trial, observed, fetch)
        except (OSError, ValueError, KeyError, TypeError, HTTPException, RecursionError):
            health[workflow] = 'unknown'
            for name in names:
                levels[name+'-unknown'] = 1
        else:
            metrics.update(trial)
            levels.update(observed)
    # Keys with no new observation retain their state, never an assumed recovery.
    incidents = existing.copy()
    changes = []
    for key, level in sorted(levels.items()):
        old = existing.get(key, 0)
        if level == 0:
            incidents.pop(key, None)
            if old:
                changes.append(('recovered', key))
        else:
            incidents[key] = max(old, level)
            if level > old:
                changes.append(('escalated' if old else 'opened', key))
    report['activeIncidents'] = incidents
    report['transitions'] = changes
    return {'v': 1, 'metrics': metrics, 'levels': incidents}


def scheduled(data, cache, now):
    report = forecast(data, now)
    prior, existing, continuity = cache_read(cache, int(now.timestamp()))
    report['previousObservation'] = continuity
    snapshot = assess(report, now, prior, existing)
    if continuity != 'restored':
        print('::warning::Freshness history missing or invalid. Incident continuity unknown.')
    for transition, key in report['transitions']:
        kind = 'notice' if transition == 'recovered' else 'warning'
        print(f'::{kind}::{key} {transition}')
    with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as stream:
        stream.write('### Review deadlines and scheduled checks\n')
        stream.write('Review deadlines do not indicate closure. Artifact metadata cannot verify contents.\n\n')
        stream.write('| Market | Visible | Overdue | Due 48h | Due 72h | Due 7d | Next review (Shanghai) | Status |\n')
        stream.write('|---|---:|---:|---:|---:|---:|---|---|\n')
        for name, b in report['markets'].items():
            stream.write(f"| {name} | {b['active']} | {b['overdue']} | {b['due48']} | {b['due72']} | {b['due168']} "
                         f"| {b['nextReviewShanghai'] or '-'} | {b['status']} |\n")
        stream.write('\n```json\n' + json.dumps(report, indent=2) + '\n```\n')
    cache.write_text(json.dumps(snapshot), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dashboard', type=Path)
    parser.add_argument('--as-of')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--scheduled-cache', type=Path)
    args = parser.parse_args()
    if args.scheduled_cache:
        require(not args.as_of and not args.dashboard and not args.json)
        require(os.environ.get('GITHUB_EVENT_NAME') in ('schedule', 'workflow_dispatch')
                and os.environ.get('GITHUB_REF') == 'refs/heads/main'
                and os.environ.get('GITHUB_REPOSITORY') == REPO)
        scheduled(json.loads(DASHBOARD.read_text(encoding='utf-8')), args.scheduled_cache, datetime.now(UTC))
    else:
        require(args.as_of and args.json and args.dashboard)
        print(json.dumps(forecast(json.loads(args.dashboard.read_text(encoding='utf-8')), instant(args.as_of))))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
        raise SystemExit('Invalid freshness input or failed local observation.') from None
