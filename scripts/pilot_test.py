"""Offline pilot regression tests."""
import unittest
from datetime import timedelta
from unittest.mock import patch

import pilot as p

NOW = p.instant('2026-12-12T09:00:00Z')


def snapshot(*jobs, ids=('a', 'b', 'c')):
    return {'schemaVersion': 2, 'checkedAt': '2026-12-12T01:00:00Z',
            'employers': [{'employerId': key} for key in ids], 'jobs': list(jobs)}


def role(owner, key, due=NOW+timedelta(days=1)):
    return dict(id=key, employerId=owner, cities=['杭州', '上海'], pool='local',
                reviewUntil=due.strftime('%Y-%m-%dT%H:%M:%SZ'))


class Pilot(unittest.TestCase):
    def test_first_survives_removal_and_return(self):
        base = snapshot(role('a', 'old'))
        listed = snapshot(role('b', 'one'), role('b', 'two'), role('d', 'new'), ids='abcd')
        changes = [('first', NOW, listed), ('removed', NOW, snapshot(ids='ac'))]
        result = p.cohort(base, changes, NOW)
        self.assertEqual(result['baselineWithoutJobs'], 2)
        self.assertEqual(result['currentlyVisible'], [])
        self.assertEqual(result['missingProfiles'], ['b'])
        result = p.cohort(base, changes+[('return', NOW, listed)], NOW)
        self.assertEqual(result['firstMerged'], {'b': {'commit': 'first', 'day': '2026-12-12'}})
        self.assertEqual(result['currentlyVisible'], ['b'])

    def test_expiry_and_end_exclusive(self):
        data = snapshot(role('a', 'one', p.END), role('b', 'two', p.END+timedelta(days=1)))
        result = p.cohort(snapshot(), [('last', p.END-timedelta(seconds=1), snapshot(data['jobs'][0])),
                                       ('late', p.END, data)], p.END)
        self.assertEqual(result['firstMerged']['a']['day'], '2027-01-10')
        self.assertEqual(list(result['firstMerged']), ['a'])
        self.assertEqual(result['currentlyVisible'], ['b'])
        expired = snapshot(role('a', 'x', NOW))
        self.assertFalse(p.cohort(snapshot(), [('old', NOW, expired)], NOW)['firstMerged'])

    def test_mapping_is_separate(self):
        with patch.object(p, 'channels', return_value={'group': {'a', 'b'}}):
            result = p.cohort(snapshot(), [], NOW)
        self.assertEqual(result['remainingWithBoardMapping'], ['a', 'b'])
        self.assertEqual(result['remainingWithoutBoardMapping'], ['c'])
        self.assertFalse(result['firstMerged'])

    def test_daily_deadlines(self):
        data = snapshot(role('a', 'one', NOW), role('b', 'two', NOW+timedelta(hours=7)),
                        role('b', 'three', NOW+timedelta(days=7)),
                        role('c', 'later', NOW+timedelta(days=7, seconds=1)))
        self.assertEqual(p.workload(data, NOW), {'overdue': 1, '2026-12-13': 1, '2026-12-19': 1})

    def test_reject_partial_or_ambiguous_history(self):
        with patch.object(p, 'git', return_value='other'), self.assertRaises(ValueError):
            list(p.history('tip'))
        for bad in (snapshot(ids='aa'), snapshot(role('d', 'bad')),
                    snapshot(role('a', 'dup'), role('b', 'dup'))):
            with self.assertRaises(ValueError):
                p.cohort(snapshot(), [('bad', NOW, bad)], NOW)


if __name__ == '__main__':
    unittest.main()
