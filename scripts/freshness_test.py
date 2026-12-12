"""Offline time boundaries and synthetic public Actions metadata."""
import io
import json
import unittest
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import freshness as f
import schedule_status as status

NOW = f.instant('2026-12-12T03:19:00Z')  # Saturday
DAY = 24 * 3600


def stamp(t):
    return t.isoformat().replace('+00:00', 'Z')


def job(n, offset=4*DAY, cities=None, remote=False):
    return {'id': f'job-{n}', 'pool': 'remote' if remote else 'local',
            'cities': ['中国'] if remote else cities or ['杭州'],
            'reviewUntil': stamp(NOW+timedelta(seconds=offset))}


def data(*jobs):
    return {'schemaVersion': 2, 'checkedAt': stamp(NOW), 'jobs': list(jobs)}


def history(states=('success',), triage=('success',), artifact='ok'):
    """Build a bounded API stub. Tuples allow the two board jobs to differ."""
    pages = {}
    for workflow, outcomes in [('boards', states), ('triage', triage)]:
        rows = []
        for i, pair in enumerate(outcomes):
            rid = (100 if workflow == 'boards' else 200) - i
            names = f.JOBS[workflow]
            if isinstance(pair, str):
                pair = [pair] * len(names)
            start = NOW.replace(hour=0, minute=30) - timedelta(days=i+(workflow == 'triage'))
            row = dict(repository={'full_name': f.REPO}, head_branch='main', event='schedule',
                       path=f'.github/workflows/{workflow}.yml', head_sha='a'*40,
                       status='in_progress' if 'pending' in pair else 'completed', id=rid, run_attempt=1,
                       run_started_at=stamp(start), created_at=stamp(start))
            rows.append(row)
            jobs = [dict(name=name, run_id=rid, run_attempt=1,
                         status='in_progress' if state == 'pending' else 'completed',
                         conclusion=state, completed_at=stamp(start+timedelta(minutes=5)))
                    for name, state in zip(names, pair)]
            pages[f'/runs/{rid}/attempts/1/jobs?per_page=100'] = dict(jobs=jobs, total_count=len(jobs))
            item = dict(name='board-state', expired=artifact == 'expired', size_in_bytes=42,
                        created_at=stamp(start + timedelta(seconds=-60 if artifact == 'old' else 60)),
                        workflow_run=dict(id=rid, head_sha='a'*40, head_branch='main'))
            items = [] if artifact == 'missing' else [item]
            pages[f'/runs/{rid}/artifacts?per_page=100'] = dict(artifacts=items, total_count=len(items))
        pages[f'/workflows/{workflow}.yml/runs?branch=main&event=schedule&per_page={f.HISTORY}'] = dict(
            total_count=len(rows), workflow_runs=rows)
    return pages


def check(d, now=NOW, pages=None, previous=None):
    report = f.forecast(d, now)
    previous = previous or {'metrics': {}, 'levels': {}}
    stub = history() if pages is None else pages
    snapshot = f.assess(report, now, previous['metrics'], previous['levels'], stub.__getitem__)
    return report, snapshot


class ScheduleStatus(unittest.TestCase):
    def test_rollout_and_outage(self):
        empty = lambda path: {'workflow_runs': [], 'total_count': 0}
        first = status.FIRST['freshness']
        before = status.observe(first-timedelta(seconds=1), empty)
        self.assertEqual(before['boards']['state'], 'no-scheduled-history')
        self.assertEqual(before['freshness']['state'], 'not-due')
        self.assertEqual(status.observe(first, empty)['freshness']['state'], 'no-scheduled-history')
        self.assertEqual(status.observe(first, {}.__getitem__)['boards']['state'], 'unknown')
        self.assertEqual(status.observe(first, empty)['triage']['state'], 'not-due')
        friday = f.instant('2026-12-18T00:30:00Z')
        self.assertEqual(status.observe(friday, empty)['triage']['sinceUTC'], friday.isoformat())
        self.assertEqual(status.observe(friday-timedelta(seconds=1), empty)['triage']['sinceUTC'],
                         status.FIRST['triage'].isoformat())
        for name, cron in [('boards','8 0 * * *'), ('triage','30 0 * * 2,5'), ('freshness','37 1,13 * * *')]:
            workflow = Path(__file__).resolve().parents[1]/'.github/workflows'/f'{name}.yml'
            self.assertIn(f"cron: '{cron}'", workflow.read_text())

    def test_old_rerun_and_wrong_scope(self):
        pages = history()
        row = next(iter(v for k,v in pages.items() if k.startswith('/workflows/boards')))['workflow_runs'][0]
        row.update(conclusion='success', run_attempt=2)
        def board(now):
            return status.observe(now, pages.__getitem__)['boards']
        self.assertEqual(board(NOW)['state'], 'observed-since-slot')
        self.assertEqual(board(NOW+timedelta(days=1))['state'], 'none-since-slot')
        row.update(status='in_progress', conclusion=None)
        self.assertEqual(board(NOW)['status'], 'in_progress')
        row.update(event='push')
        self.assertEqual(board(NOW)['state'], 'unknown')

    def test_transport(self):
        with patch.object(status.subprocess, 'check_output') as call:
            for response in (b'{}\n302', b'not-json\n200', b'{}\n403'):
                call.return_value = response
                self.assertEqual(status.observe(NOW)['boards']['state'], 'unknown')
            call.return_value = b'{"workflow_runs":[],"total_count":0}\n200'
            self.assertEqual(status.observe(NOW)['boards']['state'], 'no-scheduled-history')


class Forecast(unittest.TestCase):
    def test_boundaries_and_timezone(self):
        bucket = f.forecast(data(*(job(i, v) for i, v in enumerate(
            [-1, 0, 1, 48*3600, 48*3600+1, 72*3600, 72*3600+1]))), NOW)['markets']['all']
        self.assertEqual((bucket['overdue'], bucket['active'], bucket['due48'], bucket['due72']), (2,5,2,4))
        self.assertEqual((bucket['remaining48'], bucket['remaining72']), (3,1))
        self.assertEqual(bucket['nextReviewShanghai'], '2026-12-12T11:19:01+08:00')

    def test_week_queue(self):
        sample = data(job(1, 7*DAY), job(2, 7*DAY+1), job(3, 0), job(4, 5*DAY, remote=True),
                      job(5, 3*DAY, ['上海']), job(6, 4*DAY, ['杭州', '上海']), job(7, DAY, ['上海']))
        report = f.forecast(sample, NOW)
        self.assertEqual(report['reviewQueue168'], ['job-7','job-6','job-4','job-1','job-5'])
        self.assertEqual(report['markets']['all']['due168'], 5)
        self.assertEqual(report['markets']['hangzhou']['dueByDayShanghai']['2026-12-19'], ['job-1'])
        self.assertEqual(report['markets']['shanghai']['due168'], 3)
        self.assertEqual(report['markets']['remote']['status'], 'ok')

    def test_markets(self):
        sample = [job(i, 60*3600 if i < 6 else 4*DAY) for i in range(12)]
        sample += [job(i, cities=['杭州','上海']) for i in (12,13)]
        sample += [job(i, cities=['上海']) for i in range(14,43)]
        sample += [job(i, remote=True) for i in range(43,49)]
        sample[6]['title'] = 'Remote China'
        result = f.forecast(data(*sample), NOW)
        buckets = result['markets']
        self.assertEqual([v['active'] for v in buckets.values()], [49,14,6,31])
        self.assertEqual([v['cliff72'] for v in buckets.values()], [False,True,False,False])
        self.assertEqual(buckets['hangzhou']['fraction72'], 6/14)
        self.assertFalse(result['stale'])

    def test_thresholds(self):
        for n, due, expected in [(4,1,'ok'), (7,2,'cliff48'), (1,1,'projected-zero'), (0,0,'empty-source')]:
            result = f.forecast(data(*(job(i, 1 if i < due else 4*DAY) for i in range(n))), NOW)
            bucket = result['markets']['all']
            self.assertEqual(bucket['status'], expected)
            self.assertEqual(bucket['fraction48'], due/n if n else None)
        self.assertEqual(f.forecast(data(job(1,0)), NOW)['markets']['all']['status'], 'all-overdue')
        self.assertFalse(f.forecast(data(), NOW+timedelta(days=7))['stale'])
        self.assertTrue(f.forecast(data(), NOW+timedelta(days=7, seconds=1))['stale'])

    def test_malformed(self):
        for bad in [data(job(1),job(1)), data(dict(job(1),id='::warning::SENTINEL')),
                    data(dict(job(1),cities=[])), data(dict(job(1),pool='remote')),
                    data(dict(job(1),reviewUntil='2026-12-12T00:00:00')),
                    dict(data(),checkedAt='unknown'), dict(data(),schemaVersion=1)]:
            with self.assertRaises(ValueError):
                f.forecast(bad, NOW)

    def test_observed_loss_persists_until_recovery(self):
        full = data(*(job(i) for i in range(14)))
        reduced = data(*full['jobs'][:8])
        _, prev = check(full)
        report, prev = check(reduced, previous=prev)
        self.assertEqual(report['markets']['hangzhou']['status'], 'ok')
        self.assertIn(('opened', 'hangzhou-drop'), report['transitions'])
        report, prev = check(reduced, previous=prev)
        self.assertFalse(report['transitions'])
        report, _ = check(full, previous=prev)
        self.assertIn(('recovered', 'hangzhou-drop'), report['transitions'])


class Schedules(unittest.TestCase):
    def test_independent_job_health(self):
        for pair in [('failure','success'),('success','failure')]:
            result, state = check(data(), pages=history([pair,'success']))
            for name, expected in zip(('boards','live'), pair):
                self.assertEqual(result['schedules']['boards'][name]['latest'], expected)
                self.assertEqual(name+'-failed' in state['levels'], expected == 'failure')
        for status in ('pending','skipped','cancelled'):
            result, state = check(data(), pages=history([status,'success']))
            self.assertNotIn('boards-failed', state['levels'])
            self.assertFalse(result['schedules']['boards']['boards']['overdue'])

    def test_pending_does_not_mask_completed_failures(self):
        result, state = check(data(), pages=history(['pending']+['failure']*3+['success'], artifact='missing'))
        b = result['schedules']['boards']
        self.assertEqual(b['boards']['latest'], 'pending')
        self.assertEqual(b['boards']['consecutiveFailures'], 3)
        self.assertEqual(state['levels']['boards-failed'], 2)
        self.assertIn('/99/attempts/1', b['live']['failedRun'])
        self.assertEqual(b['artifactRunId'], 99)
        self.assertEqual(b['artifact'], 'missing')
        _, next_state = check(data(), pages=history([], []), previous=state)
        self.assertTrue(next_state['levels']['boards-unknown'])
        self.assertEqual(next_state['levels']['boards-failed'], 2)

    def test_partial_metadata_and_unrecognized_status(self):
        stub = history()
        row = stub['/runs/100/attempts/1/jobs?per_page=100']['jobs'][0]
        for key, value in [('status','invalid'), ('run_id',101), ('run_attempt',2)]:
            with patch.dict(row, {key: value}):
                self.assertEqual(check(data(), pages=stub)[0]['schedules']['boards'], 'unknown')

    def test_artifact(self):
        for mode, status in [('ok','metadata-present'),('missing','missing'),
                             ('expired','unavailable'),('old','attempt-unverified')]:
            result, _ = check(data(), pages=history(artifact=mode))
            self.assertEqual(result['schedules']['boards']['artifact'], status)
        result, _ = check(data(), pages=history([('success','pending')], artifact='missing'))
        self.assertEqual(result['schedules']['boards']['artifact'], 'pending')

    def test_first_observation_and_exact_36h(self):
        d, stub = data(), history([], [])
        _, state = check(d, pages=stub)
        self.assertEqual(state['levels']['boards-age'], 1)
        for elapsed in (36*3600, 36*3600+1):
            at = f.FIRST['boards']+timedelta(seconds=elapsed)
            report, state = check(d, at, stub, state)
            fresh, _ = check(d, at, stub)
            self.assertEqual(fresh['schedules']['boards']['boards']['overdue'], elapsed > 36*3600)
            self.assertEqual(report['schedules']['boards']['live']['overdue'], elapsed > 36*3600)
        report, _ = check(d, NOW+timedelta(hours=40), history(['pending','success']))
        board = report['schedules']['boards']['boards']
        self.assertTrue(board['overdue'])
        self.assertEqual(board['latest'], 'pending')
        self.assertEqual(board['consecutiveFailures'], 0)

    def test_triage_schedule(self):
        metrics, levels = {}, {}
        for fired, observed, overdue in [
            ('2026-12-11T00:30:00Z','2026-12-14T23:00:00Z',False),
            ('2026-12-15T00:30:00Z','2026-12-17T23:00:00Z',False),
            ('2026-12-15T00:30:00Z','2026-12-19T12:30:00Z',False),
            ('2026-12-15T00:30:00Z','2026-12-19T12:30:01Z',True)]:
            t = int(f.instant(fired).timestamp())
            result = f.observe_job('triage', [('success',t+10,t)], f.instant(observed), metrics, levels, False)
            self.assertEqual(result['overdue'], overdue)

    def test_wrong_scope_incomplete_history_and_reruns(self):
        for key, value in [('repository', {'full_name':'untrusted'}), ('head_branch','fix/preflight'),
                           ('event','workflow_dispatch'), ('event','push'), ('path','other.yml')]:
            stub = history()
            row = next(v for v in stub.values() if 'workflow_runs' in v)['workflow_runs'][0]
            row[key] = value
            report, _ = check(data(), pages=stub)
            self.assertEqual(report['schedules']['boards'], 'unknown')
        stub = history(['failure'])
        page = next(v for v in stub.values() if 'workflow_runs' in v)
        page['total_count'] = 2
        self.assertEqual(check(data(), pages=stub)[0]['schedules']['boards'], 'unknown')
        page['workflow_runs'].append(dict(page['workflow_runs'][0], run_attempt=2))
        new = stub['/runs/100/attempts/1/jobs?per_page=100']
        for row in new['jobs']:
            row['run_attempt'] = 2
        stub['/runs/100/attempts/2/jobs?per_page=100'] = new
        report, _ = check(data(), pages=stub)
        self.assertEqual(report['schedules']['boards']['boards']['consecutiveFailures'], 1)

    def test_transitions_and_missing_metadata(self):
        prev = None
        for seq, expected in [(['failure'], 'opened'), (['failure'], None),
                              (['failure']*3, 'escalated'), (None, None),
                              (['success'], 'recovered'), (['success'], None)]:
            report, prev = check(data(), pages=history(seq) if seq else {}, previous=prev)
            events = [label for label,key in report['transitions'] if key == 'boards-failed']
            self.assertEqual(events, [expected] if expected else [])
            if seq is None:
                self.assertEqual(prev['levels']['boards-failed'], 2)

    def test_bounded_metadata_failures(self):
        for code, payload in [(403,b''), (429,b''), (302,b''), (200,b'SENTINEL'), (200,b'0'*2_000_001)]:
            with patch.object(f, 'HTTPSConnection') as conn:
                response = conn.return_value.getresponse.return_value
                response.status = code
                response.headers.get_content_type.return_value = 'application/json'
                response.read.return_value = payload
                with self.assertRaises(ValueError):
                    f.github('/example')
                conn.return_value.request.assert_called_once()
                conn.return_value.close.assert_called_once()
        def broken(_):
            raise TimeoutError('SENTINEL')
        result = f.forecast(data(job(1, 1)), NOW)
        f.assess(result, NOW, {}, {}, broken)
        self.assertEqual(result['schedules']['boards'], 'unknown')
        self.assertEqual(result['markets']['hangzhou']['due48'], 1)
        self.assertNotIn('SENTINEL', json.dumps(result))

    def test_cache_and_redaction(self):
        with TemporaryDirectory() as tmp:
            cache = Path(tmp)/'cache'
            summary = Path(tmp)/'summary'
            self.assertEqual(f.cache_read(cache, 1)[2], 'missing')
            cache.write_bytes(b'{"SENTINEL":1}')
            self.assertEqual(f.cache_read(cache, 1)[2], 'invalid')
            out = io.StringIO()
            sample = data(dict(job(1, 60*3600), title='SENTINEL', url='SENTINEL'))
            with patch.object(f, 'HTTPSConnection', side_effect=OSError('SENTINEL')), \
                 patch.dict(f.os.environ, {'GITHUB_STEP_SUMMARY': str(summary)}), \
                 patch('sys.stdout', out), patch('sys.stderr', out):
                f.scheduled(sample, cache, NOW)
            logs = out.getvalue() + cache.read_text() + summary.read_text()
            self.assertNotIn('SENTINEL', logs)
            self.assertNotIn('recovered', logs)
            self.assertEqual(f.cache_read(cache, int(NOW.timestamp()))[2], 'restored')
            self.assertIn('hangzhou-supply', logs)

    def test_manual_observation_only_on_main(self):
        env = dict(GITHUB_REF='refs/heads/main', GITHUB_REPOSITORY=f.REPO,
                   GITHUB_EVENT_NAME='workflow_dispatch')
        with patch.dict(f.os.environ, env), patch('sys.argv', ['freshness.py','--scheduled-cache','sample']), patch.object(f, 'scheduled') as observe:
            f.main()
            observe.assert_called_once()
            for key, value in [('GITHUB_REF','refs/heads/fix/sample'), ('GITHUB_REPOSITORY','other'),
                               ('GITHUB_EVENT_NAME','pull_request')]:
                with patch.dict(f.os.environ, {key:value}), self.assertRaises(ValueError):
                    f.main()
            observe.assert_called_once()

    def test_cli_offline_and_production_clock(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'fixture.json'
            path.write_text(json.dumps(data(job(1))))
            args = ['freshness.py','--dashboard',str(path),'--as-of',stamp(NOW),'--json']
            out = io.StringIO()
            with patch('sys.argv', args), patch.object(f,'HTTPSConnection') as conn, patch('sys.stdout', out):
                f.main()
                conn.assert_not_called()
                self.assertEqual(json.loads(out.getvalue())['markets']['all']['active'],1)
                args += ['--scheduled-cache',str(path)]
                with self.assertRaises(ValueError):
                    f.main()


if __name__ == '__main__':
    unittest.main()
