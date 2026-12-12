"""Offline checks for release comparison and header scopes."""
import json
import unittest
from unittest.mock import patch

import verify_release as v


class Release(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((v.ROOT / 'vercel.json').read_text())
        self.rules = v.policies(self.config)
        self.required = self.rules['/']
        self.headers = {k: [value] for k, value in self.required.items()}

    def test_scope_and_exact_content(self):
        self.assertIn('cache-control', self.rules['/data/dashboard.json'])
        self.assertNotIn('cache-control', self.rules['/'])
        for path in v.ASSETS.values():
            self.assertIn('content-security-policy', self.rules[path])
        self.assertEqual(v.compare(b'x', self.required, '200', self.headers, b'x'), [])
        self.assertEqual(v.compare(b'x', self.required, '200', self.headers, b'x '), ['content'])

    def test_reject_redirect_and_conflicting_headers(self):
        self.assertEqual(v.compare(b'x', self.required, '302', self.headers, b'x'), ['HTTP status'])
        self.headers.pop('referrer-policy')
        self.headers['x-robots-tag'].append('index')
        self.assertCountEqual(v.compare(b'x', self.required, '200', self.headers, b'x'),
                              ['referrer-policy', 'x-robots-tag'])

    def test_unknown_scope_and_missing_exclusion(self):
        for source in ('/future', '/'):
            with self.assertRaises(ValueError):
                v.policies({'headers': [{'source': source, 'headers': []}]})

    def test_unavailable_response(self):
        with patch.object(v, 'read', return_value=b'x'), \
             patch.object(v.subprocess, 'check_output', side_effect=OSError):
            self.assertTrue(v.check('a'*40, 'index.html', self.rules))

    def test_requires_sha(self):
        with self.assertRaises(ValueError):
            v.main('main')


if __name__ == '__main__':
    unittest.main()
