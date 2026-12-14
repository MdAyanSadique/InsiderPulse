"""Local scheduled SEC ingestion and alerts. Run python -m app.monitor --help."""
import argparse
import re
import time
from contextlib import closing
from datetime import date, datetime, timedelta
from decimal import Decimal
from xml.etree.ElementTree import ParseError
from zoneinfo import ZoneInfo

from app import alerts, ingest
from app.audit import record, start_run
from app.core import connect, parse_form4, store

BASE = 'https://www.sec.gov/Archives/'


def directory(day):
    return f'{BASE}edgar/daily-index/{day.year}/QTR{(day.month-1)//3+1}/'


def published_days(client, start, end):
    directories = {directory(start + timedelta(days=i))
                   for i in range((end-start).days+1)}
    days = set()
    for url in sorted(directories):
        html = client.get(url)
        names = re.findall(r'''href\s*=\s*["'](?:[^"']*/)?master\.(\d{8})\.idx["']''', html, re.I)
        if not names:
            raise RuntimeError('No master index links found in SEC listing; check access/format: ' + url)
        for name in names:
            d = date.fromisoformat(f'{name[:4]}-{name[4:6]}-{name[6:]}')
            if start <= d <= end and directory(d) == url:
                days.add(d)
    return sorted(days)



def validated_index_entries(text, url):
    """Validate pipe-delimited SEC master records, not an exact header spelling."""
    lines = text.lstrip('\ufeff').splitlines()
    header = None
    records = []
    for i, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or re.fullmatch(r'[-=\s]+', line):
            continue
        parts = [field.strip() for field in line.split('|')]
        if len(parts) == 5:
            labels = [re.sub(r'[^a-z0-9]', '', field.lower()) for field in parts]
            if labels == ['cik', 'companyname', 'formtype', 'datefiled', 'filename']:
                if records or header is not None:
                    raise RuntimeError(f'Unexpected repeated SEC master header: {url}, line {i}')
                header = i
                continue
            cik, company, form, filed, path = parts
            if (re.fullmatch(r'[0-9]+', cik) and company and form
                    and re.fullmatch(r'edgar/data/\d+/\d{10}-\d{2}-\d{6}\.txt', path)):
                try:
                    filed = date.fromisoformat(filed).isoformat()
                except ValueError:
                    raise RuntimeError(f'Invalid SEC filing date: {url}, line {i}') from None
                records.append('|'.join((cik, company, form, filed, path)))
                continue
        if header is not None or records or '|' in line:
            raise RuntimeError(f'Malformed SEC master index record: {url}, line {i}')
        # Allow plain-text SEC preamble only, never HTML/XML error responses.
        if line.startswith('<'):
            raise RuntimeError(f'SEC returned markup instead of a plain-text master index: {url}, line {i}')
    if not records:
        raise RuntimeError(f'Unexpected SEC master index format (no valid filing records): {url}; header found: {header is not None}')
    if header is None:
        print(f'Notice: standard header not found in {url}; validated {len(records)} filing records by their structure.', flush=True)
    return list(ingest.index_entries('\n'.join(records), True))


def complete(db, day):
    return db.execute("SELECT 1 FROM ingestion_runs WHERE index_date=? AND status='complete_index' LIMIT 1", (str(day),)).fetchone() is not None


def import_batch(db, client, day, budget):
    """Resume using filing audit; budget is new filings inspected, not rows."""
    if complete(db, day):
        return 0
    run_id = start_run(db, str(day))
    inspected = added = 0
    try:
        url = directory(day) + f'master.{day:%Y%m%d}.idx'
        print(f'Checking SEC master index: {day}', flush=True)
        entries = validated_index_entries(client.get(url), url)
        known = {r[0] for r in db.execute('SELECT accession FROM filing_audit WHERE index_date=?', (str(day),))}
        remaining = [e for e in entries if e[0] not in known]
        selected = remaining[:budget]
        db.execute('UPDATE ingestion_runs SET total_filings=?,selected_filings=? WHERE id=?', (len(entries), len(selected), run_id)); db.commit()
        for acc, filed, path, form in selected:
            if form == '4/A':
                record(db, acc, str(day), form, 'amendment_unresolved', detail='Not incorporated; original may be stale')
            else:
                url = BASE + path
                try:
                    xml = ingest.extract_xml(client.get(url))
                    rows = parse_form4(xml, acc, max(filed, str(day)), url) if xml else []
                    added += store(db, rows)
                    record(db, acc, str(day), form, 'eligible' if rows else ('excluded' if xml else 'missing_xml'), len(rows))
                except (ValueError, ParseError) as exc:
                    record(db, acc, str(day), form, 'parse_error', detail=str(exc)[:250])
            inspected += 1
            db.execute('UPDATE ingestion_runs SET inspected=? WHERE id=?', (inspected, run_id)); db.commit()
        pending = len(remaining)-inspected
        detail = f'Cumulative audit: {len(entries)-pending}/{len(entries)}; {pending} remaining. This batch added {added} rows.'
        db.execute('UPDATE ingestion_runs SET status=?, detail=? WHERE id=?', ('complete_index' if not pending else 'limited', detail, run_id)); db.commit()
        print(f'{day}: {inspected} new filings inspected; {added} new rows; {pending} remaining.', flush=True)
        return inspected
    except Exception as exc:
        db.execute("UPDATE ingestion_runs SET status='failed',detail=? WHERE id=?", (str(exc)[:300], run_id)); db.commit()
        raise


def cycle(args):
    end = args.end or (datetime.now(ZoneInfo('America/New_York')).date()-timedelta(days=1))
    start = end-timedelta(days=args.lookback_days-1)
    print(f'\n[{datetime.now().astimezone().isoformat(timespec="seconds")}] Scan {start} to {end}', flush=True)
    with closing(connect()) as db:
        if not args.scan_only:
            client = ingest.SecClient()
            days = published_days(client, start, end)
            print(f'{len(days)} published daily indexes in range.', flush=True)
            budget = args.max_filings
            for day in days:
                if budget <= 0:
                    break
                budget -= import_batch(db, client, day, budget)
            missing = [d for d in days if not complete(db, d)]
            print(f'{len(missing)} published indexes still incomplete in range.', flush=True)
            if missing:
                print('Coverage is partial; alerts reflect locally imported records only.', flush=True)
        else:
            print('Scan-only: no SEC requests.', flush=True)
        found = alerts.scan(db, 'sec', start, end, args.window, args.min_insiders, Decimal('0'))
        for _, s, new in found:
            if new:
                print(f"NEW ALERT | {s['ticker']} | {s['signal_date']} | {s['insider_count']} insiders", flush=True)
        print(f'{len(found)} qualifying signals; {sum(new for _, _, new in found)} new alerts.', flush=True)
        if args.send_email:
            print(f'{alerts.send_pending(db, "sec", found, alerts.smtp_sender())} emails sent.', flush=True)
        else:
            print('Email disabled (use --send-email explicitly).', flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--once', action='store_true')
    p.add_argument('--scan-only', action='store_true', help='Use the local database without contacting SEC')
    p.add_argument('--end', type=date.fromisoformat, help='Fixed historical cutoff (requires --once)')
    p.add_argument('--lookback-days', type=int, default=14)
    p.add_argument('--window', type=int, default=7)
    p.add_argument('--min-insiders', type=int, default=3)
    p.add_argument('--max-filings', type=int, default=250, help='Maximum new filings inspected per cycle')
    p.add_argument('--interval-minutes', type=int, default=60)
    p.add_argument('--send-email', action='store_true')
    a = p.parse_args()
    if a.end and not a.once:
        p.error('--end requires --once')
    if not (1 <= a.lookback_days <= 90 and 1 <= a.window <= 90 and 2 <= a.min_insiders <= 20 and 1 <= a.max_filings <= 1000 and a.interval_minutes >= 30):
        p.error('Invalid options (interval must be at least 30 minutes)')
    try:
        while True:
            cycle(a)
            if a.once:
                return
            print(f'Next scan in {a.interval_minutes} minutes. Ctrl+C to stop.', flush=True)
            time.sleep(a.interval_minutes*60)
    except KeyboardInterrupt:
        print('\nMonitor stopped.')
    except Exception as exc:
        # Fail closed: in particular never hammer SEC after 403/429.
        p.exit(1, f'Monitor stopped: {type(exc).__name__}: {exc}\nCheck the cause before restarting.\n')


if __name__ == '__main__':
    main()
