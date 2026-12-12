"""Deterministic fixtures for public boards. No network or credentials."""
from contextlib import nullcontext
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch
import monitor as m

ROW = {'id': 12, 'title': 'Analyst', 'location': {'name': 'Hangzhou'}}
GH = ('greenhouse', 'sample')
NOW = 1900000000


class Monitor(unittest.TestCase):
    def test_trusted_archive(self):
        import hashlib
        import io
        from zipfile import ZipFile
        import recover_board as recovery
        state = {'ashby/demo': {'ok': NOW, 'failures': 1, 'roles': {}}}
        run = dict(id=9, repository=dict(full_name=recovery.REPO),
                   head_repository=dict(full_name=recovery.REPO), head_branch='main',
                   path='.github/workflows/boards.yml', event='schedule', status='completed',
                   conclusion='failure', head_sha='a'*40, run_started_at='2026-12-12T01:00:00Z')
        item = dict(name='board-state', expired=False, created_at='2026-12-12T01:01:00Z',
                    workflow_run=dict(id=9, head_sha=run['head_sha'], head_branch='main'))
        def fetch(path):
            return run if path == '/runs/9' else dict(total_count=1, artifacts=[item])
        def pack(data, count=1, extra=False):
            buf = io.BytesIO()
            with ZipFile(buf, 'w') as z:
                z.writestr('state.json', json.dumps(data))
                z.writestr('review.json', json.dumps(dict(boards=count, failed=1)))
                if extra:
                    z.writestr('../other', 'unexpected')
            raw = buf.getvalue()
            item['digest'] = 'sha256:' + hashlib.sha256(raw).hexdigest()
            return raw
        raw = pack(state)
        self.assertEqual(recovery.recover(9, raw, fetch), state)
        for obj, change in [(run, dict(event='push')), (run, dict(head_branch='other')),
                            (run, dict(path='other')), (item, dict(expired=True)),
                            (item, dict(created_at='2026-12-11T00:00:00Z')),
                            (item['workflow_run'], dict(head_sha='b'*40))]:
            with patch.dict(obj, change), self.assertRaises(ValueError):
                recovery.recover(9, raw, fetch)
        with self.assertRaises(ValueError):
            recovery.recover(9, raw+b'bad', fetch)
        for args in [({},), (state, 2), (state, 1, True)]:
            with self.assertRaises(ValueError):
                recovery.recover(9, pack(*args), fetch)

    def test_reject_invalid_snapshot_before_publication(self):
        with TemporaryDirectory() as tmp:
            root = m.Path(tmp)
            with self.assertRaises(m.BoardError):
                self.run_scan(root, ({'ashby/demo': {'failures': -1}}, [], 0))
            self.assertFalse((root/'boards').exists())
            self.assertEqual((root/'output').read_text(), '')

    def test_observation_gap_boundary(self):
        with TemporaryDirectory() as tmp:
            root = m.Path(tmp)
            prior = {'ashby/older': {'ok': NOW-36*3600-1, 'failures': 0, 'roles': {}},
                     'ashby/boundary': {'ok': NOW-36*3600, 'failures': 0, 'roles': {}}}
            with patch.object(m, 'previous_state', return_value=prior), patch.object(m.time, 'time', return_value=NOW):
                self.run_scan(root, (prior, [], 0))
            report = json.loads((root/'boards/review.json').read_text())
            self.assertFalse(report['baselineOnly'])
            self.assertEqual(report['priorSuccessOver36h'], ['ashby/older'])
            self.run_scan(root, (prior, [], 0))
            self.assertTrue(json.loads((root/'boards/review.json').read_text())['baselineOnly'])

    def test_durable_boards(self):
        channel = dict(provider='smartrecruiters', boardToken='BoschGroup',
                       scope='group', status='verified')
        employers = [dict(employerId=name, channels=[dict(channel)]) for name in ('one', 'two')]
        data = dict(employers=employers, jobs=[dict(employerId='one',
                    url='https://jobs.smartrecruiters.com/boschgroup/123')])
        expected = {('smartrecruiters', 'BoschGroup'): {'one', 'two'}}
        self.assertEqual(m.channels(data), expected)
        data['jobs'].clear()
        self.assertEqual(m.channels(data), expected)
        for token in ('REXEL1', 'rexel1'):
            employers[0]['channels'].append(dict(channel, boardToken=token))
            expected['smartrecruiters', token] = {'one'}
        self.assertEqual(m.channels(data), expected)
        for bad in [dict(boardToken='../invalid'), dict(provider='unknown'), dict(status='pending')]:
            with self.assertRaises(ValueError):
                m.channels(dict(employers=[dict(employerId='a', channels=[dict(channel, **bad)])], jobs=[]))

    def run_scan(self, root, result):
        output = root/'output'
        output.write_text('')
        args = ['monitor.py', '--out', str(root/'boards')]
        with patch.dict(m.os.environ, {'GITHUB_OUTPUT': str(output),
                                      'GITHUB_STEP_SUMMARY': str(root/'summary')}), \
             patch('sys.argv', args), patch('builtins.print'), \
             patch.object(m, 'monitor', return_value=result):
            m.main()

    def test_manual_baseline_after_corrupt_history(self):
        with TemporaryDirectory() as tmp:
            root = m.Path(tmp)
            prior = root/'previous.json'
            prior.write_text('{')
            with self.assertRaisesRegex(SystemExit, 'Invalid board history'):
                m.previous_state(prior)
            state = {'ashby/sample': {'ok': NOW, 'failures': 0, 'roles': {}}}
            self.run_scan(root, (state, [], 0))
            self.assertTrue(json.loads((root/'boards/review.json').read_text())['baselineOnly'])
            self.assertEqual((root/'output').read_text(), 'state_ready=true\n')
            self.assertEqual(prior.read_text(), '{')

    def test_cache_ready_on_healthy_and_unhealthy_snapshots(self):
        with TemporaryDirectory() as tmp:
            root = m.Path(tmp)
            for bad, count in [(0, 0), (3, 1), (4, 1), (1, 2), (1, 3)]:
                with self.subTest(bad=bad, count=count):
                    state = {"ashby/"+str(i): {'failures': count if i < bad else 0,
                                      'ok': NOW, 'roles': {}} for i in range(20)}
                    with self.assertRaisesRegex(SystemExit, 'Review board health') if bad > 3 or count >= 3 else nullcontext():
                        self.run_scan(root, (state, [], bad))
                    self.assertEqual((root/'output').read_text(), 'state_ready=true\n')
                    self.assertEqual(json.loads((root/'boards/state.json').read_text()), state)
                    self.assertEqual(json.loads((root/'boards/review.json').read_text())['failed'], bad)

    def test_no_cache_on_interrupted_or_corrupt_write(self):
        with TemporaryDirectory() as tmp:
            root = m.Path(tmp)
            (root/'boards').mkdir()
            (root/'boards/state.json').write_text('{"old": true}')
            result = ({'ashby/demo': {'failures': 0, 'ok': NOW, 'roles': {}}}, [], 0)
            write = m.Path.write_text
            for target in ['state.json', 'review.json']:
                def faulty(path, value):
                    if path.name == target:
                        if target == 'review.json':
                            raise OSError('Interrupted')
                        return 0  # A stale but valid JSON file remains.
                    return write(path, value)
                with patch.object(m.Path, 'write_text', faulty), self.assertRaises((m.BoardError, OSError)):
                    self.run_scan(root, result)
                self.assertEqual((root/'output').read_text(), '')

    def test_config(self):
        d = dict(jobs=[dict(employerId='a', url='https://jobs.lever.co/team/a'),
                       dict(employerId='b', applyUrl='https://jobs.lever.co/team/b'),
                       dict(employerId='c', url='https://jobs.lever.co.example.com/team'),
                       dict(employerId='d', url='https://jobs.lever.co/..'),
                       dict(employerId='e', url='https://user@jobs.lever.co/team')])
        self.assertEqual(m.channels(d), {('lever','team'):{'a','b'}})
        with self.assertRaises(ValueError):
            m.pages('ashby','bad/path',self.fail)

    def test_greenhouse(self):
        a = [ROW, dict(ROW, id=2, title='Intern'),dict(ROW,id=3,title='Contractor'),
             dict(ROW,id=4,location={'name':'APAC'}),dict(ROW,id=5,location={'name':'Remote - China'})]
        rows = m.pages(*GH, lambda url:{'jobs':a, 'meta':{'total':len(a)}})
        self.assertEqual([r[1] for r in rows],[True,False,False,False,True])
        with self.assertRaises(ValueError):
            m.pages(*GH,lambda url:{'jobs':a,'meta':{'total':8}})

    def test_ashby(self):
        records=[dict(title='Designer',jobUrl='https://jobs.ashbyhq.com/sample/xyz',location='US',
                      secondaryLocations=[{'location':'Shanghai'}],workplaceType='Hybrid'),
                 dict(ROW,isListed=False)]
        rows=m.pages('ashby','sample', lambda url:{'jobs':records})
        self.assertEqual([(r[0],r[1]) for r in rows],[('xyz',True),('12',False)])

    @patch.object(m,'PAGE',1)
    def test_paging(self):
        def sr(url):
            pos = int('offset=1' in url)
            return dict(totalFound=2,offset=pos,content=[dict(id=pos+1,name='Lab',location={'city':'杭州'})])
        self.assertEqual(len(m.pages('smartrecruiters','co',sr)),2)
        lever = [dict(id='a',text='Lab',categories={'location':'Shanghai','commitment':'Full-time'})]
        self.assertEqual(len(m.pages('lever','co',lambda url:[] if 'skip=1' in url else lever)),1)
        with self.assertRaises(ValueError):
            m.pages('lever','co',lambda url:lever)

    @patch.object(m, 'PAGE', 1)
    @patch.object(m.time, 'sleep')
    def test_lever_timeout_budget(self, sleep):
        row = [dict(id='a', text='Lab', categories={'location':'Shanghai'})]
        fetch = unittest.mock.Mock(side_effect=[row, TimeoutError(), []])
        self.assertEqual(len(m.pages('lever', 'co', fetch)), 1)
        self.assertEqual(fetch.call_args_list[1], fetch.call_args_list[2])
        sleep.assert_called_once_with(2)
        # A later page cannot consume another retry or publish a partial result.
        fetch = unittest.mock.Mock(side_effect=[TimeoutError(), row, TimeoutError(), []])
        with self.assertRaises(TimeoutError):
            m.pages('lever', 'co', fetch)
        self.assertEqual(fetch.call_count, 3)
        for error in [m.BoardError('http-429'), m.BoardError('http-403')]:
            fetch = unittest.mock.Mock(side_effect=error)
            with self.assertRaises(m.BoardError):
                m.pages('lever', 'co', fetch)
            fetch.assert_called_once()
        fetch = unittest.mock.Mock(side_effect=TimeoutError())
        with self.assertRaises(TimeoutError):
            m.pages('greenhouse', 'co', fetch)
        fetch.assert_called_once()

    def test_lever_section_edits(self):
        job = dict(id='abc', text='Developer', categories={'location':'Shanghai'},
                   descriptionPlain='', lists=[dict(text='Requirements',content='Two years')])
        key = ('lever','demo')
        def snapshot(**changes):
            return m.pages(*key, lambda url: [dict(job, **changes)])
        old, _ = m.update({}, snapshot(), NOW, key)
        for change in [dict(lists=[dict(text='Requirements',content='Three years')]),
                       dict(additionalPlain='Weekly travel'), dict(descriptionBodyPlain='New terms'),
                       dict(salaryRange={'currency':'CNY','max':123})]:
            state, events = m.update(old, snapshot(**change), NOW+1, key)
            self.assertEqual(events, {'changed':1})
            self.assertNotIn('Three years', json.dumps(state))
            self.assertFalse(m.update(state, snapshot(**change), NOW+2, key)[1])
        self.assertFalse(m.update(old, snapshot(createdAt=123), NOW+1, key)[1])

    def test_large_lever_remote_form(self):
        key = ('lever','demo')
        jobs = [dict(id=str(i), text='Developer', categories={'location':'China'},
                     workplaceType='remote' if i == 30 else 'onsite') for i in range(31)]
        jobs.append(dict(jobs[-1], id='99', categories={'location':'USA'}))
        seen = []
        def fetch(url, html):
            seen.append(url)
            return '<label>Must reside in China?</label>'
        rows = m.pages(*key,lambda url:jobs)
        _, events = m.update({},rows,NOW,key,fetch,[1])
        self.assertEqual(seen, ['https://jobs.lever.co/demo/30/apply'])
        self.assertEqual(events, {'baseline':31, 'form-residency':1})

    def test_changed_posting_survives_exhausted_form_budget(self):
        def scan(state, day, slots, rev, label):
            rows = [('12', True, 'China', m.digest(rev))]
            fetch = lambda _: {'questions':[{'label':label}]}
            state, flags = m.update(state, rows, NOW+day*86400, GH, fetch, [slots])
            self.assertTrue(m.valid_state({'greenhouse/sample':state}))
            return state, flags
        first, _ = scan({},0,1,'a','Based in Shanghai?')
        queued, flags = scan(first,1,0,'b','Based in Beijing?')
        self.assertEqual(flags['changed'],1)
        self.assertEqual(flags['form-deferred'],1)
        self.assertNotIn('Beijing',json.dumps(queued))
        retry, flags = scan(queued,2,1,'b','Based in Beijing?')
        self.assertEqual(flags['form-changed'],1)
        self.assertFalse(flags['changed'])
        self.assertFalse(scan(retry,3,1,'b','Based in Beijing?')[1])

    def test_form_failure_preserves_last_comparison(self):
        rows = [('12',True,'China',m.digest('a'))]
        first,_ = m.update({},rows,NOW,GH,lambda _: {'questions':[{'label':'US hours'}]},[1])
        later = [('12',True,'China',m.digest('b'))]
        failed,flags = m.update(first,later,NOW+1,GH,lambda _: {},[1])
        self.assertEqual(flags['form-unavailable'],1)
        self.assertEqual(failed['roles'][m.digest('12')]['checked'],NOW)
        recovered,flags = m.update(failed,later,NOW+2,GH,lambda _: {'questions':[{'label':'Other'}]},[1])
        self.assertEqual(flags['form-changed'],1)
        self.assertNotIn('formPending',recovered['roles'][m.digest('12')])
        failed['roles'][m.digest('12')]['formPending']='invalid'
        self.assertFalse(m.valid_state({'greenhouse/sample':failed}))

    def test_repeated_form_failure_does_not_starve_later_rows(self):
        rows=[(str(i),True,'China',m.digest(i)) for i in range(3)]
        attempts=set()
        def fail(url):
            attempts.add(url)
            raise TimeoutError()
        state={}
        for day in range(3):
            state,flags=m.update(state,rows,NOW+day*86400,GH,fail,[1])
            self.assertEqual(flags['form-unavailable'],1)
            self.assertEqual(flags['form-deferred'],2)
        self.assertEqual(len(attempts),3)

    def test_lifecycle(self):
        rows=[('a',True,'Shanghai','v1'),('b',False,'SG','v1')]
        init, log=m.update({},rows,NOW,GH)
        self.assertEqual(log,{'baseline':1})
        self.assertEqual(m.update(init,rows,NOW+1,GH)[1],{})
        self.assertEqual(m.update(init,[('a',True,'Shanghai','v2'),('b',True,'China','v3')],NOW+1,GH)[1],{'changed':1,'new':1})
        failed,log=m.update(init,None,NOW+1,GH)
        self.assertEqual(failed['roles'],init['roles'])
        self.assertEqual(log,{'unavailable':1})
        pending,log=m.update(failed,rows[1:],NOW+2,GH)
        self.assertEqual(log,{'missing':1,'recovered':1})
        self.assertEqual(m.update(pending,None,NOW+200000,GH)[1],{'unavailable':1})
        self.assertEqual(m.update(pending,rows,NOW+3600,GH)[1],{'returned':1})
        self.assertEqual(m.update(pending,rows[1:],NOW+172801,GH)[1],{})
        self.assertEqual(m.update(pending,rows[1:],NOW+172802,GH)[1],{'check-closure':1})
        self.assertEqual(m.update(init,[('a',False,'SG','v1')],NOW+1,GH)[1],{'moved-or-reclassified':1})

    def test_complete_empty_and_incomplete_responses(self):
        for provider, payload in [('greenhouse', {'jobs': [], 'meta': {'total': 0}}),
                                  ('ashby', {'jobs': []}), ('lever', []),
                                  ('smartrecruiters', {'content': [], 'offset': 0, 'totalFound': 0})]:
            self.assertEqual(m.pages(provider, 'demo', lambda _: payload), [])
        for payload in [{'jobs': [], 'meta': {'total': 1}}, {'jobs': [ROW, ROW]},
                        {'jobs': {}, 'meta': {}}, {'jobs': [], 'meta': {'total': False}}]:
            with self.assertRaises(m.BoardError):
                m.pages(*GH, lambda _: payload)
        rows = [('a', True, 'Hangzhou', 'v1')]
        old, _ = m.update({}, rows, NOW, GH)
        empty, log = m.update(old, [], NOW+1, GH)
        self.assertEqual(log, {'empty-board': 1, 'missing': 1})
        self.assertEqual(empty['failures'], 0)
        self.assertEqual(m.update(empty, [], NOW+2, GH)[1], {})
        self.assertEqual(m.update(empty, rows, NOW+3, GH)[1], {'returned': 1, 'nonempty-again': 1})
        self.assertNotIn('empty-board', m.update({}, [('x', False, 'US', 'v1')], NOW, GH)[1])

    @patch.object(m, 'PAGE', 1)
    def test_partial_pagination(self):
        row = dict(id=2, name='Lab', location={'city': '杭州'})
        for last in [dict(totalFound=3, offset=1, content=[]), dict(totalFound=2, offset=0, content=[]),
                     dict(totalFound=2, offset=1, content=[]), dict(totalFound=2, offset=1, content=[row])]:
            pages = iter([dict(totalFound=2, offset=0, content=[row]), last])
            with self.assertRaises(m.BoardError):
                m.pages('smartrecruiters', 'test', lambda _: next(pages))
        with patch.object(m, 'MAX_PAGES', 1), self.assertRaises(m.BoardError):
            m.pages('smartrecruiters', 'test', lambda _: dict(totalFound=2, offset=0, content=[row]))

    def test_unfiltered_drop_and_recovery(self):
        rows = [(str(i), True, 'Shanghai', 'same') for i in range(10)]
        for start, end, warn in [(10, 2, True), (5, 0, True), (10, 5, False), (4, 1, False)]:
            old, _ = m.update({}, rows[:start], NOW, GH)
            first, log = m.update(old, rows[:end], NOW+1, GH)
            self.assertEqual('suspicious-drop' in log, warn)
            if warn:
                self.assertNotIn('missing', log)
                self.assertEqual(first['total'], start)
                self.assertEqual(m.update(first, rows[:start], NOW+2, GH)[1]['drop-recovered'], 1)
                recent, hints = m.update(first, rows[:end], NOW+m.ABSENCE, GH)
                self.assertEqual(hints, {})
                reduced, log = m.update(recent, rows[:end], NOW+1+m.ABSENCE, GH)
                self.assertEqual(reduced['total'], end)
                self.assertEqual(log['check-closure'], start-end)
                self.assertEqual(m.update(reduced, rows[:end], NOW+2+m.ABSENCE, GH)[1], {})
        # Different numbers of matches on equally large complete boards.
        old, _ = m.update({}, rows, NOW, GH)
        changed = [(uid, False, 'US', sig) for uid, _, _, sig in rows]
        moved, log = m.update(old, changed, NOW+1, GH)
        self.assertEqual(log, {'moved-or-reclassified': 10})
        self.assertEqual(m.update(moved, rows, NOW+2, GH)[1], {'returned': 10})
        old.pop('total')
        self.assertNotIn('suspicious-drop', m.update(old, rows[:1], NOW+1, GH)[1])

    def test_history_boundary_and_outage(self):
        rows = [('a', True, 'China', m.digest('role'))]
        t = NOW+1
        old, _ = m.update({}, rows, NOW, GH)
        absent, _ = m.update(old, [], t, GH)
        failed, _ = m.update(absent, None, t+1, GH)
        self.assertEqual(failed['ok'], t)
        again, flags = m.update(failed, [], t+m.ABSENCE, GH)
        self.assertEqual(flags, {'recovered': 1, 'missing': 1})
        reviewed, flags = m.update(again, [], t+2*m.ABSENCE, GH)
        self.assertEqual(flags, {'check-closure': 1})
        self.assertEqual(m.update(reviewed, rows, t+5*86400, GH)[1]['returned'], 1)
        closed = reviewed['roles'][m.digest('a')]
        self.assertNotIn('closedAt', closed)
        closed['closedAt'] = t+2*m.ABSENCE
        reopened, flags = m.update(reviewed, rows, t+5*86400, GH)
        self.assertEqual(flags, {'reopened': 1, 'nonempty-again': 1})
        self.assertEqual(m.update(reopened, rows, t+6*86400, GH)[1], {})
        for offset, expected in [(-1, 'reopened'), (0, 'new')]:
            then = closed['closedAt']+m.RETENTION+offset
            self.assertEqual(m.update(reviewed, rows, then, GH)[1][expected], 1)
        self.assertEqual(m.update(absent, [], t+m.RETENTION, GH)[0]['roles'], {})

    def test_commitments_and_topics(self):
        for title in ['Contract Manager', 'Internal Auditor', 'Internals Developer']:
            self.assertTrue(m.candidate(title, 'Permanent'))
        for value in ['Contractor', 'Salaried Independent Contractor', 'Intern', 'Internship',
                      'Co-op', 'Student Only', 'Freelance', 'Gig']:
            self.assertFalse(m.candidate('Analyst', value))
        for value in ['PartTime', 'part-time', 'PART_TIME', 'Temporary', 'Contract', 'Fixed term']:
            self.assertIsNone(m.candidate('Analyst', value))
        for kind, payload in [
            ('ashby', {'jobs': [dict(ROW, employmentType='PartTime')]}),
            ('greenhouse', {'jobs': [dict(ROW, employmentType='CONTRACT')]}),
            ('lever', [dict(id='a', text='Lab', categories={'location': '杭州', 'commitment': 'Temporary'})]),
            ('smartrecruiters', dict(totalFound=1, offset=0, content=[dict(
                id='a', name='Lab', typeOfEmployment={'id': 'contract', 'label': 'Contract'}, location='上海')]))]:
            self.assertIsNone(m.pages(kind, 'demo', lambda _: payload)[0][1])
        for variant in ['employer of record', 'employer-of-record']:
            topics = m.questions(*GH, '12', lambda _: {'questions': [{'label': variant}]})
            self.assertEqual(list(topics), ['terms'])
        rows = [('12', True, 'Remote China', 'v1')]
        _, flags = m.update({}, rows, NOW, GH, self.fail, [0])
        self.assertEqual(flags, {'baseline': 1, 'form-deferred': 1})
        snap, flags = m.update({}, rows, NOW, GH, lambda _: {}, [1])
        self.assertEqual(flags['form-unavailable'], 1)
        self.assertEqual(snap['failures'], 0)

    def test_failure_reason_is_bounded_and_redacted(self):
        data = {'jobs': [dict(employerId='demo', url='https://jobs.lever.co/demo/1')]}
        for error, code in [(TimeoutError('SENTINEL'), 'timeout'),
                            (m.BoardError('http-429'), 'http-429'),
                            (m.BoardError('repeated posting identifier or page'), 'duplicate-page-or-id'),
                            (m.BoardError('http-429 SENTINEL'), 'invalid-response'),
                            (RuntimeError('SENTINEL'), 'unknown')]:
            with self.subTest(code=code), patch.object(m, 'pages', side_effect=error):
                state, report, count = m.monitor(data, {}, NOW)
                self.assertEqual(count, 1)
                self.assertEqual(state, {'lever/demo': {'failures': 1}})
                self.assertEqual(report[0]['flags'], {'unavailable': 1, 'failure-' + code: 1})
                self.assertNotIn('SENTINEL', json.dumps(report))

    def test_two_boards_same_id_isolation(self):
        data = {'jobs': [dict(employerId='demo', url='https://jobs.smartrecruiters.com/'+x+'/1')
                         for x in ['REXEL1', 'rexel1']]}
        def fetch(url):
            if '/REXEL1/' in url:
                raise TimeoutError('SENTINEL')
            return dict(totalFound=1, offset=0, content=[dict(id='1', name='Lab', location='上海')])
        state, report, count = m.monitor(data, {}, NOW, fetch)
        self.assertEqual((len(state), count), (2, 1))
        self.assertNotIn('SENTINEL', json.dumps([state, report]))
        self.assertEqual(state['smartrecruiters/REXEL1']['failures'], 1)
        self.assertEqual(len(state['smartrecruiters/rexel1']['roles']), 1)
        healthy = lambda _: fetch('/rexel1/')
        both, events, bad = m.monitor(data, state, NOW+1, healthy)
        self.assertEqual((len(both), bad), (2, 0))
        self.assertEqual(events[0]['flags'], {'baseline': 1, 'recovered': 1})
        self.assertEqual(m.monitor(data, both, NOW+2, healthy)[1], [])

    def test_redacted_files_and_recovery_gate(self):
        import io
        with TemporaryDirectory() as tmp:
            root = m.Path(tmp)
            data = {'jobs': [dict(employerId='demo', url='https://job-boards.greenhouse.io/demo/jobs/12')]}
            def fetch(url):
                if 'questions=true' in url:
                    return {'questions': [{'label': 'SENTINEL based in China?'}]}
                return {'jobs': [dict(ROW, title='SENTINEL')]}
            scan = m.monitor(data, {}, NOW, fetch)
            out = io.StringIO()
            with patch('sys.stdout', out), patch('sys.stderr', out):
                self.run_scan(root, scan)
                source = root/'previous'
                source.write_bytes(b'{SENTINEL')
                args = ['monitor.py', '--out', str(root/'other'), '--previous', str(source)]
                with patch('sys.argv', args), patch.object(m, 'monitor') as run, self.assertRaises(SystemExit):
                    m.main()
                run.assert_not_called()
                self.assertFalse((root/'other').exists())
            logs = out.getvalue() + ''.join(p.read_text() for p in root.rglob('*')
                                            if p.is_file() and p != source)
            self.assertNotIn('SENTINEL', logs)

    def test_history_validation_and_summary_failure(self):
        record = {'fingerprint': m.digest('title'), 'missing': NOW}
        valid = {'greenhouse/demo': {'ok': NOW, 'failures': 0, 'roles': {m.digest('1'): record}}}
        with TemporaryDirectory() as tmp:
            root = m.Path(tmp)
            source = root/'previous.json'
            source.write_text(json.dumps(valid))
            self.assertEqual(m.previous_state(source), valid)
            with patch('builtins.print') as warn:
                self.assertEqual(m.previous_state(None), {})
                warn.assert_called_once()
            for payload in [b'\xff', b'{SENTINEL', b'{}', b'{"version":3}', b'[]',
                            b'{"ashby/demo":{"ok":2,"failures":0,"roles":{"key":"SENTINEL"}}}']:
                source.write_bytes(payload)
                with self.assertRaisesRegex(SystemExit, 'Recovery required') as err:
                    m.previous_state(source)
                self.assertNotIn('SENTINEL', str(err.exception))
            (root/'summary').mkdir()
            with self.assertRaises(OSError):
                self.run_scan(root, (valid, [], 0))
            self.assertEqual((root/'output').read_text(), '')

    def test_no_raw_outputs(self):
        d={'jobs':[dict(employerId='demo',url='https://job-boards.greenhouse.io/sample/jobs/12')]}
        def read(url):
            if 'questions=true' in url:
                return {'questions':[{'label':'Based in Shanghai? Unique content'}]}
            return {'jobs':[dict(ROW,title='Unique content')]}
        result=m.monitor(d,{},NOW,read)
        self.assertEqual(result[1][0]['flags']['form-residency'],1)
        self.assertNotIn('Unique content',json.dumps(result))
        self.assertNotIn('Shanghai',json.dumps(result))
        self.assertEqual(list(m.questions('lever','ab','cd',lambda url,html:'<script>USD</script>US hours?')),['hours'])
        def moved(url):
            return {'questions':[{'label':'Based in Beijing?'}]} if 'questions=true' in url else read(url)
        self.assertEqual(m.monitor(d,result[0],NOW+604801,moved)[1][0]['flags']['form-changed'],1)
        def broken(*args):
            raise TimeoutError()
        prev=result[0]
        for _ in range(3):
            prev,report,count=m.monitor(d,prev,NOW+1,broken)
        self.assertEqual(report[0]['flags']['repeated-failure'],1)
        self.assertEqual(count,1)


if __name__=='__main__':
    unittest.main()
