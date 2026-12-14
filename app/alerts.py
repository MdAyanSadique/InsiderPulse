"""Persistent cluster alerts over imported data. Run with python -m app.alerts --help."""
import argparse
import hashlib
import json
import os
import smtplib
import ssl
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from email.message import EmailMessage

from app.analytics import replay
from app.core import connect


def init(db):
    db.execute('''CREATE TABLE IF NOT EXISTS cluster_alerts (
        alert_id TEXT PRIMARY KEY, source TEXT NOT NULL, issuer_id TEXT NOT NULL,
        signal_date TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL,
        sent_at TEXT)''')
    db.commit()


def alert_id(source, signal):
    # One notification per exact set of filing transaction rows, even across replays.
    rows = sorted((r['accession'], r['line']) for r in signal['transactions'])
    key = json.dumps([source, signal['issuer_id'], rows], separators=(',', ':'))
    return hashlib.sha256(key.encode()).hexdigest()


def scan(db, source, start, end, window=7, min_insiders=3, min_value=Decimal('0')):
    init(db)
    signals = replay(db, source, start, end, window, min_insiders, min_value)
    found = []
    for signal in signals:
        key = alert_id(source, signal)
        cur = db.execute('INSERT OR IGNORE INTO cluster_alerts VALUES (?,?,?,?,?,?,NULL)',
                         (key, source, signal['issuer_id'], signal['signal_date'],
                          json.dumps(signal), datetime.now(timezone.utc).isoformat()))
        found.append((key, signal, cur.rowcount == 1))
    db.commit()
    return found


def message_text(source, s):
    label = 'FICTIONAL DEMO' if source == 'demo' else 'SEC / locally imported filings'
    lines = [f'{label} — InsiderPulse cluster alert',
             f"Company: {s['company']} ({s['ticker']})",
             f"Historical signal date: {s['signal_date']}",
             f"Purchase window: {s['start']} to {s['end']}",
             f"Distinct insiders: {s['insider_count']}",
             f"Reported purchase value: ${Decimal(s['purchase_value']):,.2f}",
             f"Activity score: {s['score']}/100 (not a probability)", '', 'Source transactions:']
    for r in s['transactions']:
        lines.append(f"{r['transaction_date']} | {r['insider']} | {r['source_url'] or 'Fictional'}")
    lines += ['', 'Local coverage may be incomplete; amendments are not reconciled.',
              'Informational only. This is not a buy/sell recommendation.']
    return '\n'.join(lines)


def send_pending(db, source, found, sender):
    """Only send unsent alerts from this scan. Sequential runs only."""
    sent = 0
    for key, s, _ in found:
        row = db.execute('SELECT sent_at FROM cluster_alerts WHERE alert_id=?', (key,)).fetchone()
        if row['sent_at'] is not None:
            continue
        sender(f"InsiderPulse {'DEMO ' if source == 'demo' else ''}alert: {s['ticker']}", message_text(source, s))
        db.execute('UPDATE cluster_alerts SET sent_at=? WHERE alert_id=?',
                   (datetime.now(timezone.utc).isoformat(), key))
        db.commit()
        sent += 1
    return sent


def smtp_sender():
    names = ['ALERT_SMTP_USER', 'ALERT_SMTP_PASSWORD', 'ALERT_EMAIL_TO']
    values = {n: os.getenv(n, '') for n in names}
    missing = [n for n in names if not values[n]]
    if missing:
        raise ValueError('Missing environment variables: ' + ', '.join(missing))
    host = os.getenv('ALERT_SMTP_HOST', 'smtp.gmail.com')
    port = int(os.getenv('ALERT_SMTP_PORT', '587'))
    if port not in (465, 587):
        raise ValueError('Use port 465 (SSL) or 587 (STARTTLS)')
    def send(subject, body):
        msg = EmailMessage()
        msg['Subject'] = subject
        msg['From'] = values['ALERT_SMTP_USER']
        msg['To'] = values['ALERT_EMAIL_TO']
        msg.set_content(body)
        context = ssl.create_default_context()
        stage = 'connection / server greeting'
        try:
            client = (smtplib.SMTP_SSL(host, port, context=context, timeout=30)
                      if port == 465 else smtplib.SMTP(host, port, timeout=30))
            try:
                if port == 587:
                    stage = 'STARTTLS handshake'
                    smtp = client
                    smtp.ehlo()
                    smtp.starttls(context=context)
                    smtp.ehlo()
                stage = 'authentication'
                client.login(
    values['ALERT_SMTP_USER'],
    values['ALERT_SMTP_PASSWORD'],
    initial_response_ok=False
)
                stage = 'message submission'
                refused = client.send_message(msg)
                if refused:
                    raise smtplib.SMTPRecipientsRefused(refused)
                # Once submission succeeded, a failed QUIT must not cause a resend.
                try:
                    client.quit()
                except (OSError, smtplib.SMTPException):
                    pass
            finally:
                client.close()
        except (OSError, smtplib.SMTPException) as exc:
            raise RuntimeError(f'SMTP port {port}, {stage}: {type(exc).__name__}: {exc}') from exc
    return send


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', choices=['demo','sec'], default='sec')
    p.add_argument('--start', type=date.fromisoformat)
    p.add_argument('--end', type=date.fromisoformat)
    p.add_argument('--window', type=int, default=7)
    p.add_argument('--min-insiders', type=int, default=3)
    p.add_argument('--min-value', type=Decimal, default=Decimal('0'))
    p.add_argument('--send-email', action='store_true', help='Explicitly send pending alerts for this scan')
    p.add_argument('--history', action='store_true', help='Show stored alerts instead of scanning')
    a = p.parse_args()
    if not 1 <= a.window <= 90 or not 2 <= a.min_insiders <= 20 or not a.min_value.is_finite() or a.min_value < 0:
        p.error('Invalid window, minimum insiders or purchase value')
    if a.history and a.send_email:
        p.error('--history cannot send email')
    end = a.end or date.today()
    start = a.start or end - timedelta(days=6)
    try:
        with closing(connect()) as db:
            init(db)
            if a.history:
                for row in db.execute('SELECT * FROM cluster_alerts WHERE source=? ORDER BY signal_date DESC, alert_id', (a.source,)):
                    s = json.loads(row['payload'])
                    print(f"{row['signal_date']} | {s['ticker']} | {s['insider_count']} insiders | email: {'sent' if row['sent_at'] else 'not sent'}")
                return
            found = scan(db, a.source, start, end, a.window, a.min_insiders, a.min_value)
            for _, s, new in found:
                print(('NEW ALERT' if new else 'ALREADY RECORDED') + f" | {s['ticker']} | {s['signal_date']} | {s['insider_count']} insiders | ${Decimal(s['purchase_value']):,.2f} | score {s['score']}/100")
            print(f'{len(found)} qualifying signals; {sum(new for _,_,new in found)} new alerts.')
            if a.send_email:
                print(f'{send_pending(db, a.source, found, smtp_sender())} emails sent.')
            else:
                print('Local history saved. No email sent (use --send-email explicitly).')
    except (ValueError, OSError, smtplib.SMTPException, RuntimeError) as exc:
        p.exit(1, f'Alert run stopped: {exc}\n')


if __name__ == '__main__':
    main()
