"""Reconstruct the fixed pilot cohort from merged snapshots, without a state file."""
import json
import os
import subprocess
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from freshness import SHANGHAI, UTC, forecast, instant, require
from monitor import channels

ROOT = Path(__file__).resolve().parents[1]
BASE = 'e6ceb714c5fba49eb48e9974ced8cd908a7c3339'
DATA = 'docs/data/dashboard.json'
END = instant('2027-01-10T16:00:00Z')  # Jan 11 midnight in Shanghai


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, encoding='utf-8',
                                   stderr=subprocess.DEVNULL).strip()


def history(tip):
    # A shallow clone or a branch containing BASE only through a side merge
    # cannot establish the first appearance of a listing.
    require(BASE in git('rev-list', '--first-parent', tip).splitlines())
    previous = git('rev-parse', BASE + ':' + DATA)
    for sha in git('rev-list', '--reverse', '--first-parent', BASE + '..' + tip).splitlines():
        blob = git('rev-parse', sha + ':' + DATA)
        if blob != previous:
            when = datetime.fromtimestamp(int(git('show', '-s', '--format=%ct', sha)), UTC)
            yield sha, when, json.loads(git('show', blob))
            previous = blob


def registry(data):
    ids = {e['employerId'] for e in data['employers']}
    require(len(ids) == len(data['employers']) and data['schemaVersion'] == 2)
    require(all(j['employerId'] in ids for j in data['jobs']))
    require(len({j['id'] for j in data['jobs']}) == len(data['jobs']))
    return ids


def cohort(base, changes, now):
    target = registry(base) - {j['employerId'] for j in base['jobs']}
    first = {}
    current = base
    for sha, when, current in changes:
        registry(current)
        require(when <= now)
        for job in current['jobs']:
            key = job['employerId']
            if key in target and when < END and instant(job['reviewUntil']) > when:
                first.setdefault(key, {'commit': sha, 'day': str(when.astimezone(SHANGHAI).date())})

    visible = {j['employerId'] for j in current['jobs'] if instant(j['reviewUntil']) > now}
    remaining = target - first.keys()
    mapped = set().union(*channels(current).values())
    return {
        'baselineWithoutJobs': len(target), 'firstMerged': first,
        'currentlyVisible': sorted(target & visible),
        'missingProfiles': sorted(target - registry(current)),
        'remainingWithBoardMapping': sorted(remaining & mapped),
        'remainingWithoutBoardMapping': sorted(remaining - mapped),
    }


def workload(data, now):
    # One review per listing even if its location spans multiple markets.
    forecast(data, now)
    days = Counter()
    for job in data['jobs']:
        due = instant(job['reviewUntil'])
        if due <= now + timedelta(days=7):
            days['overdue' if due <= now else str(due.astimezone(SHANGHAI).date())] += 1
    return dict(sorted(days.items()))


def report(tip, now):
    base = json.loads(git('show', BASE + ':' + DATA))
    require((len(base['employers']), len(base['jobs'])) == (88, 44))
    result = cohort(base, history(tip), now)
    require(result['baselineWithoutJobs'] == 59)
    result['asOf'] = now.isoformat()
    result['tip'] = tip
    result['reviewsShanghai'] = workload(json.loads(git('show', tip + ':' + DATA)), now)
    return result


def summary(result):
    first = len(result['firstMerged'])
    visible = len(result['currentlyVisible'])
    manual = len(result['remainingWithoutBoardMapping'])
    mapped = len(result['remainingWithBoardMapping'])
    missing = len(result['missingProfiles'])
    days = ', '.join(f'{day} ({n})' for day, n in result['reviewsShanghai'].items())
    return (f'### Pilot through Jan 10 (Shanghai)\n\n'
            f'Of 59 initially unrepresented employers, {first} had a current listing at merge '
            f'during the pilot. {visible} have one in the current snapshot. '
            'Merge history does not establish publication or posting dates.\n\n'
            f'Remaining employers by board mapping — {mapped} mapped, {manual} unmapped. '
            f'Missing baseline profiles — {missing}. Mapping does not verify scan success.\n\n'
            f'Overdue and next seven days of internal reviews (Shanghai) — {days or "none"}.\n')


if __name__ == '__main__':
    try:
        scheduled = os.getenv('GITHUB_EVENT_NAME') == 'schedule'
        tip = git('rev-parse', 'HEAD' if scheduled else 'refs/remotes/origin/main')
        if scheduled:
            require(os.environ['GITHUB_REF'] == 'refs/heads/main' and os.environ['GITHUB_SHA'] == tip)
        result = report(tip, datetime.now(UTC))
        if scheduled:
            with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as stream:
                stream.write(summary(result))
        else:
            print(json.dumps(result, indent=2))
    except (ValueError, OSError, KeyError, TypeError, subprocess.CalledProcessError):
        raise SystemExit('Pilot history unavailable. Check full main history and snapshot format.') from None
