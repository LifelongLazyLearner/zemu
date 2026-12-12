"""Exercise the real dashboard in disposable Chrome profiles using local fixtures."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / 'docs'


def assets():
    # Keep production markup and CSP. Serve test scripts only on this loopback server.
    html = (DOCS / 'index.html').read_text()
    script = '<script defer src="./app.js"></script>'
    if html.count(script) != 1:
        raise ValueError('Check dashboard script path')
    html = html.replace(script, '<script defer src="./clock.js"></script>' + script +
                        '<script defer src="./scenario.js"></script>')
    data = json.loads((DOCS / 'data/dashboard.json').read_bytes())
    if data['schemaVersion'] != 2:
        raise ValueError('Expected the v2 release')
    # Run against actual copy and layout even after the last review window ends.
    for job in data['jobs']:
        job['reviewUntil'] = '2030-01-01T00:00:00Z'
    return {
        '/': ('text/html', html.encode()),
        '/clock.js': ('text/javascript', b'Date.now=()=>0;'),
        '/scenario.js': ('text/javascript', (ROOT / 'scripts/browser_scenario.js').read_bytes()),
        '/app.js': ('text/javascript', (DOCS / 'app.js').read_bytes()),
        '/style.css': ('text/css', (DOCS / 'style.css').read_bytes()),
        '/data/dashboard.json': ('application/json', json.dumps(data).encode()),
    }


def serve(files):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path not in files:
                self.send_error(404)
                return
            mime, body = files[self.path]
            self.send_response(200)
            self.send_header('Content-Type', mime + '; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    return ThreadingHTTPServer(('127.0.0.1', 0), Handler)


def smoke(chrome, url, width, view):
    with tempfile.TemporaryDirectory() as profile:
        result = subprocess.run([chrome, '--headless', '--disable-background-networking',
                                 '--no-first-run', '--user-data-dir=' + profile,
                                 f'--window-size={width},860', '--virtual-time-budget=6000',
                                 '--dump-dom', url], capture_output=True, timeout=35)
    match = re.search(rb'<html[^>]* data-smoke="([a-z-]+)"', result.stdout)
    stage = match[1].decode() if match else 'startup'
    if result.returncode or stage != 'passed-' + view:
        raise SystemExit(f'Browser check failed at {stage} for {view}, exit {result.returncode}')
    print('Chrome passed', view, width)


if __name__ == '__main__':
    chrome = shutil.which('google-chrome') or shutil.which('chromium')
    if not chrome:
        raise SystemExit('Chrome or Chromium required')
    with serve(assets()) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            for width, view in [(375, 'phone'), (1280, 'desktop')]:
                smoke(chrome, f'http://127.0.0.1:{server.server_port}/', width, view)
        finally:
            server.shutdown()
            worker.join()
