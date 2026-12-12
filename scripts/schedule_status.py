"""Observe scheduled main launches outside Actions, without credentials or state."""
import json
import subprocess
from datetime import datetime, timedelta

import freshness as f

# First eligible UTC slots after main merges 30ca7da, b2dc154 and 5ef4076.
FIRST = {'boards': f.instant('2026-12-12T00:08:00Z'),
         'freshness': f.instant('2026-12-12T13:37:00Z'),
         'triage': f.instant('2026-12-15T00:30:00Z')}


def public_runs(path):
    # Use the same proxy-aware transport as verify_release, without redirects.
    raw = subprocess.check_output([
        'curl', '-q', '--silent', '--fail', '--max-time', '15', '--max-filesize', '2000000',
        '--write-out', '\n%{http_code}', 'https://api.github.com' + f.API + path
    ], timeout=20, stderr=subprocess.DEVNULL)
    body, code = raw.rsplit(b'\n', 1)
    f.require(code == b'200' and len(body) <= 2_000_000)
    return json.loads(body)


def observe(now, fetch=public_runs):
    f.require(now.tzinfo == f.UTC)
    report = {}
    for name, first in FIRST.items():
        if now < first:
            report[name] = {'state': 'not-due', 'firstUTC': first.isoformat()}
            continue
        if name == 'triage':
            slot = datetime.fromtimestamp(f.triage_slot(now), f.UTC)
        else:
            interval = timedelta(hours=12 if name == 'freshness' else 24)
            slot = first + ((now-first) // interval) * interval
        item = report[name] = {'sinceUTC': slot.isoformat(), 'state': 'unknown'}
        try:
            rows, _ = f.runs_for(name, fetch)
            if not rows:
                item['state'] = 'no-scheduled-history'
                continue
            latest = rows[0]
            created = f.instant(latest['created_at'])
            f.require(created <= now)
            item.update(latestRun=latest['id'], attempt=latest['run_attempt'],
                        createdUTC=created.isoformat(), status=latest['status'])
            if latest['status'] == 'completed':
                outcome = latest['conclusion']
                f.require(outcome in ('success', 'failure', 'cancelled', 'timed_out', 'skipped',
                                      'neutral', 'action_required', 'stale', 'startup_failure'))
                item['conclusion'] = outcome
            # Creation time cannot prove which cron tick triggered a delayed run.
            item['state'] = 'observed-since-slot' if created >= slot else 'none-since-slot'
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError,
                RecursionError, OverflowError):
            continue
    return report


if __name__ == '__main__':
    print(json.dumps(observe(datetime.now(f.UTC)), indent=2))
