"""Bounded read-only integration probe. Print no raw job or applicant data."""
import json
import sys
from collections import Counter
from pathlib import Path
from monitor import BoardError, channels, pages, questions


if __name__ == '__main__':
    sample = json.loads(Path(sys.argv[1]).read_text())
    boards = sorted(channels(sample)) or [
        ('greenhouse','alamarbiosciences'),('lever','veeva'),
        ('ashby','morse-micro'),('smartrecruiters','WildBrain')
    ]
    total, passed, forms = Counter(), Counter(), set()
    spellings = {}
    for provider, slug in boards[:45]:
        total[provider] += 1
        try:
            rows = pages(provider,slug)
            passed[provider] += 1
            if provider == 'smartrecruiters':
                key = slug.casefold()
                ids = {row[0] for row in rows}
                if key in spellings:
                    match = bool(ids) and ids == spellings[key]
                    print('Case variants:', slug, 'same nonempty posting IDs:', match)
                else:
                    spellings[key] = ids
            print(provider, slug, 'board parsed', len(rows), 'records', flush=True)
        except BoardError as exc:
            print(f'::warning::{provider}/{slug} check required ({exc})')
            continue
        except Exception as exc:
            print(f'::warning::{provider}/{slug} unavailable ({type(exc).__name__})')
            continue
        if provider in ('greenhouse','lever') and provider not in forms:
            uid = next((uid for uid, match, *_ in rows if match), None)
            if uid:
                try:
                    questions(provider,slug,uid)
                    print(provider, 'public form parsed')
                    forms.add(provider)
                except Exception as exc:
                    print(f'::warning::{provider}/{slug} form unavailable ({type(exc).__name__})')
    print('Parsed',dict(passed),'out of',dict(total))
    if not passed:
        raise SystemExit('No feeds could be parsed')
