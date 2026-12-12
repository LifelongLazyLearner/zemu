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

    def test_cache_ready_on_healthy_and_unhealthy_snapshots(self):
        with TemporaryDirectory() as tmp:
            root = m.Path(tmp)
            for bad, count in [(0, 0), (2, 1), (1, 3)]:
                with self.subTest(bad=bad, count=count):
                    state = {str(i): {'failures': count if i < bad else 0,
                                      'ok': NOW, 'roles': {}} for i in range(10)}
                    with self.assertRaisesRegex(SystemExit, 'Review board health') if bad else nullcontext():
                        self.run_scan(root, (state, [], bad))
                    self.assertEqual((root/'output').read_text(), 'state_ready=true\n')
                    self.assertEqual(json.loads((root/'boards/state.json').read_text()), state)
                    self.assertEqual(json.loads((root/'boards/review.json').read_text())['failed'], bad)

    def test_no_cache_on_interrupted_or_corrupt_write(self):
        with TemporaryDirectory() as tmp:
            root = m.Path(tmp)
            (root/'boards').mkdir()
            (root/'boards/state.json').write_text('{"old": true}')
            result = ({'new': {'failures': 0}}, [], 0)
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

    def test_lifecycle(self):
        rows=[('a',True,'Shanghai','v1'),('b',False,'SG','v1')]
        init, log=m.update({},rows,NOW,GH)
        self.assertEqual(log,{'baseline':1})
        self.assertEqual(m.update(init,rows,NOW+1,GH)[1],{})
        self.assertEqual(m.update(init,[('a',True,'Shanghai','v2'),('b',True,'China','v3')],NOW+1,GH)[1],{'changed':1,'new':1})
        failed,log=m.update(init,[],NOW+1,GH)
        self.assertEqual(failed['roles'],init['roles'])
        self.assertEqual(log,{'unavailable':1})
        pending,log=m.update(failed,rows[1:],NOW+2,GH)
        self.assertEqual(log,{'missing':1})
        self.assertEqual(m.update(pending,None,NOW+200000,GH)[1],{'unavailable':1})
        self.assertEqual(m.update(pending,rows,NOW+3600,GH)[1],{'returned':1})
        self.assertEqual(m.update(pending,rows[1:],NOW+172801,GH)[1],{'missing':1})
        self.assertEqual(m.update(pending,rows[1:],NOW+172802,GH)[1],{'check-closure':1})
        self.assertEqual(m.update(init,[('a',False,'SG','v1')],NOW+1,GH)[1],{'moved-or-reclassified':1})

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
