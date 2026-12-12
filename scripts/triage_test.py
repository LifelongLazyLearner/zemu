from triage import triage, probe, datetime, timezone
from unittest.mock import patch, MagicMock

assert probe('https://jobs.lever.co.invalid/job') == 'unreviewed-host'
for host in ['jobs.tuv.com.example.org', 'jobs.tuv.com:443', 'user@jobs.tuv.com']:
    assert probe('https://' + host + '/role') == 'unreviewed-host'
with patch('socket.getaddrinfo', return_value=[(0, 0, 0, '', ('127.0.0.1', 443))]):
    assert probe('https://jobs.lever.co/job') == 'blocked-address'
    assert probe('https://jobs.tuv.com/role') == 'blocked-address'
with patch('triage.HTTPSConnection') as conn, patch('socket.getaddrinfo', return_value=[(0,0,0,'',('8.8.8.8',443))]):
    response = conn.return_value.getresponse.return_value
    response.status = 302
    assert probe('https://jobs.lever.co/job') == 'http-302'
    assert probe('https://jobs.tuv.com/role') == 'http-302'
    assert conn.call_count == 2
    response.status = 200
    response.headers.get_content_type.return_value = 'text/html'
    response.read.return_value = b'Position has been filled'
    assert probe('https://jobs.lever.co/job') == 'closure-text'
    response.read.return_value = b'Role ' * 60
    assert probe('https://jobs.tuv.com/role') is None
job = dict(id='one', url='https://example.org/a', applyUrl='https://example.org/a', reviewUntil='2026-01-03T00:00:00Z')
fetch = MagicMock(return_value=None)
assert triage([job], datetime(2026,1,1,tzinfo=timezone.utc), fetch) == [{'id':'one','flags':['review-due']}]
fetch.assert_called_once()
print('OK offline triage')
