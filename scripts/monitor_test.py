"""Deterministic fixtures for public boards. No network or credentials."""
import json
import unittest
from unittest.mock import patch
import monitor as m

ROW = {'id': 12, 'title': 'Analyst', 'location': {'name': 'Hangzhou'}}
GH = ('greenhouse', 'sample')
NOW = 1900000000


class Monitor(unittest.TestCase):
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
