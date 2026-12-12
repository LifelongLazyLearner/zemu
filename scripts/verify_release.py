"""Compare production assets and response policies to a specific merged tree."""
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = 'https://zemu-brown.vercel.app'
ASSETS = {'index.html': '/', 'app.js': '/app.js', 'style.css': '/style.css',
          'data/dashboard.json': '/data/dashboard.json'}


def read(sha, path):
    return subprocess.check_output(['git', 'show', sha + ':' + path], cwd=ROOT,
                                   stderr=subprocess.DEVNULL)


def policies(config):
    rules = {path: {} for path in ASSETS.values()}
    for group in config['headers']:
        source = group['source']
        if source != '/(.*)' and source not in rules:
            raise ValueError('Unexpected header scope')
        for path, headers in rules.items():
            if source in ('/(.*)', path):
                for item in group['headers']:
                    headers[item['key'].lower()] = item['value']
    for headers in rules.values():
        if headers.get('x-robots-tag') != 'noindex, nofollow':
            raise ValueError('Unexpected indexing policy')
    return rules


def compare(expected, required, status, headers, body):
    if status != '200':
        return ['HTTP status']
    errors = [] if expected == body else ['content']
    for key, value in required.items():
        if headers.get(key) != [value]:
            errors.append(key)
    return errors


def check(sha, asset, rules):
    path = ASSETS[asset]
    try:
        expected = read(sha, 'docs/' + asset)
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'body'
            response = subprocess.check_output([
                'curl', '-q', '--silent', '--max-time', '25', '--retry', '1',
                '--max-filesize', str(max(len(expected)*2, 1048576)),
                '--output', str(output), '--write-out', '%{http_code} %{header_json}',
                ORIGIN + path], timeout=60, stderr=subprocess.DEVNULL)
            code, raw = response.split(b' ', 1)
            return compare(expected, rules[path], code.decode(), json.loads(raw), output.read_bytes())
    except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
        return ['unverified response or missing Git object']


def main(sha):
    if not re.fullmatch('[0-9a-f]{40}', sha):
        raise ValueError('Expected full commit SHA')
    rules = policies(json.loads(read(sha, 'vercel.json')))
    print('Target', sha)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda asset: check(sha, asset, rules), ASSETS))
    for path, errors in zip(ASSETS.values(), results):
        print(path, ', '.join(errors) if errors else 'content and headers match')
    return int(any(results))


if __name__ == '__main__':
    try:
        raise SystemExit(main(sys.argv[1] if len(sys.argv) == 2 else ''))
    except (ValueError, OSError, subprocess.SubprocessError, KeyError, TypeError):
        raise SystemExit('Require a local full commit SHA and the approved header configuration.') from None
