"""Opt-in, bounded read-only integration probe. Print no job or applicant data."""
from monitor import pages, questions

if __name__ == '__main__':
    for provider, slug in [('greenhouse','alamarbiosciences'),('lever','veeva'),
                           ('ashby','morse-micro'),('smartrecruiters','WildBrain')]:
        try:
            rows = pages(provider,slug)
            print(provider, 'board parsed', len(rows), 'records')
        except Exception as exc:
            print(f'::warning::{provider} unavailable ({type(exc).__name__})')
            continue
        if provider in ('greenhouse','lever'):
            uid = next((uid for uid, match, *_ in rows if match), None)
            if uid:
                try:
                    questions(provider,slug,uid)
                    print(provider, 'public form parsed')
                except Exception as exc:
                    print(f'::warning::{provider} public form unavailable ({type(exc).__name__})')
