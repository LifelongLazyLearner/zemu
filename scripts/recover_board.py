"""Recover a local comparison input from a verified main board-state archive."""
import argparse
import hashlib
import io
import json
from http.client import HTTPException
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from freshness import REPO, github, instant, listing, positive, require
from monitor import valid_state

LIMIT = 16 * 1024 * 1024


def recover(run_id, archive, fetch=github):
    require(positive(run_id) and len(archive) <= LIMIT)
    run = fetch(f'/runs/{run_id}')
    require(run['id'] == run_id and run['repository']['full_name'] == REPO
            and run['head_repository']['full_name'] == REPO and run['head_branch'] == 'main'
            and run['path'] == '.github/workflows/boards.yml'
            and run['event'] in ('schedule', 'workflow_dispatch')
            and run['status'] == 'completed' and run['conclusion'] in ('success', 'failure'))
    entries = listing(fetch(f'/runs/{run_id}/artifacts?per_page=100'), 'artifacts')
    artifacts = [a for a in entries if a['name'] == 'board-state']
    require(len(artifacts) == 1)
    item = artifacts[0]
    source = item['workflow_run']
    require(source['id'] == run_id and source['head_sha'] == run['head_sha']
            and source['head_branch'] == 'main' and item['expired'] is False
            and instant(item['created_at']) >= instant(run['run_started_at'])
            and item['digest'] == 'sha256:' + hashlib.sha256(archive).hexdigest())
    # Never extract archive paths or use a review queue as a history file.
    with ZipFile(io.BytesIO(archive)) as z:
        require(sorted(z.namelist()) == ['review.json', 'state.json'])
        require(all(x.file_size <= LIMIT for x in z.infolist()))
        state = json.loads(z.read('state.json'))
        review = json.loads(z.read('review.json'))
    require(valid_state(state) and review['boards'] == len(state)
            and review['failed'] == sum(b['failures'] > 0 for b in state.values()))
    return state


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('run', type=int)
    parser.add_argument('archive', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    try:
        with args.archive.open('rb') as stream:
            state = recover(args.run, stream.read(LIMIT + 1))
        with args.output.open('x', encoding='utf-8') as stream:
            json.dump(state, stream)
    except (OSError, ValueError, TypeError, KeyError, BadZipFile, RuntimeError, HTTPException):
        raise SystemExit('Recovery refused. Check run, artifact digest and output path.') from None
    print('Verified local history for', len(state), 'board keys. Review gaps before comparing.')


if __name__ == '__main__':
    main()
