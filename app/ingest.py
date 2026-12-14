"""Download a bounded subset of Form 4 filings from one SEC daily index."""
import argparse
import os
import re
import time
from datetime import date
from contextlib import closing
from urllib.parse import urlparse
import requests
from app.core import connect, parse_form4, seed, store


class SecClient:
    def __init__(self):
        agent = os.getenv('SEC_USER_AGENT', '')
        if '@' not in agent:
            raise ValueError('Set SEC_USER_AGENT to your name and real contact email first.')
        self.session = requests.Session()
        self.session.headers['User-Agent'] = agent
        self.last = 0

    def get(self, url):
        parsed = urlparse(url)
        if parsed.scheme != 'https' or parsed.hostname not in ('www.sec.gov','data.sec.gov'):
            raise ValueError('Only official SEC HTTPS URLs are allowed.')
        time.sleep(max(0, 0.4 - (time.monotonic() - self.last)))
        self.last = time.monotonic()
        r = self.session.get(url, timeout=40, allow_redirects=False)
        if r.status_code == 429 or r.status_code == 403:
            raise RuntimeError(f'SEC returned {r.status_code}; stop and check fair access or try later.')
        if r.status_code != 200:
            raise RuntimeError(f'SEC returned {r.status_code}: {url}')
        return r.text


def extract_xml(text):
    m = re.search(r'<ownershipDocument(?:\s[^>]*)?>.*?</ownershipDocument\s*>', text, re.S)
    return m.group(0) if m else None


def index_entries(text, include_amendments=False):
    seen = set()
    for line in text.splitlines():
        p = line.split('|')
        if len(p) != 5 or p[2] not in (('4','4/A') if include_amendments else ('4',)):
            continue
        _, _, _, filed, path = p
        if not re.fullmatch(r'edgar/data/\d+/\d{10}-\d{2}-\d{6}\.txt', path):
            continue
        acc = path.rsplit('/',1)[-1][:-4]
        if acc not in seen:
            seen.add(acc)
            yield (acc, filed, path, p[2]) if include_amendments else (acc, filed, path)


def run(day, limit):
    client = SecClient()
    quarter = (day.month - 1)//3 + 1
    url = f'https://www.sec.gov/Archives/edgar/daily-index/{day.year}/QTR{quarter}/master.{day:%Y%m%d}.idx'
    from app.audit import record, start_run
    from xml.etree.ElementTree import ParseError
    inserted=skipped=inspected=0
    with closing(connect()) as db:
        run_id=start_run(db,day.isoformat())
        try:
            entries=list(index_entries(client.get(url),True)); selected=entries[:limit]
            db.execute('UPDATE ingestion_runs SET total_filings=?,selected_filings=? WHERE id=?',(len(entries),len(selected),run_id));db.commit()
            for acc,filed,path,form in selected:
                if form=='4/A':
                    record(db,acc,day.isoformat(),form,'amendment_unresolved',detail='Not incorporated; original may be stale'); skipped+=1
                else:
                    source='https://www.sec.gov/Archives/'+path
                    try:
                        xml=extract_xml(client.get(source))
                        rows=parse_form4(xml,acc,max(filed,day.isoformat()),source) if xml else []
                        inserted+=store(db,rows)
                        record(db,acc,day.isoformat(),form,'eligible' if rows else ('excluded' if xml else 'missing_xml'),len(rows))
                        if not rows: skipped+=1
                    except (ValueError, ParseError) as exc:
                        record(db,acc,day.isoformat(),form,'parse_error',detail=str(exc)[:250]); skipped+=1
                inspected+=1
                db.execute('UPDATE ingestion_runs SET inspected=? WHERE id=?',(inspected,run_id));db.commit()
            db.execute('UPDATE ingestion_runs SET status=? WHERE id=?',('complete_index' if len(selected)==len(entries) else 'limited',run_id));db.commit()
        except Exception as exc:
            db.execute('UPDATE ingestion_runs SET status=?,detail=? WHERE id=?',('failed',str(exc)[:300],run_id));db.commit();raise
    print(f'Inspected {inspected}; excluded/flagged {skipped}; new rows {inserted}. Review coverage endpoint.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('demo')
    daily = sub.add_parser('daily')
    daily.add_argument('--date', type=date.fromisoformat, required=True)
    daily.add_argument('--limit', type=int, default=25)
    args = parser.parse_args()
    if args.command == 'demo':
        with closing(connect()) as db:
            print(f'Seeded {seed(db)} fictional purchase rows.')
    else:
        if not 1 <= args.limit <= 1000:
            parser.error('--limit must be 1–1000')
        run(args.date, args.limit)


if __name__ == '__main__':
    main()
