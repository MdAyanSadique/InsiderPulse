import os
import sqlite3
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from xml.etree import ElementTree as ET

DEFAULT_DB = Path(__file__).resolve().parents[1] / 'insiderpulse.db'


def connect(path=None):
    db = sqlite3.connect(path or os.getenv('INSIDERPULSE_DB', str(DEFAULT_DB)))
    db.row_factory = sqlite3.Row
    db.execute('''CREATE TABLE IF NOT EXISTS purchases (
        source TEXT NOT NULL, accession TEXT NOT NULL, line INTEGER NOT NULL,
        issuer_id TEXT NOT NULL, company TEXT NOT NULL, ticker TEXT NOT NULL,
        insider_id TEXT NOT NULL, insider TEXT NOT NULL, role TEXT NOT NULL,
        transaction_date TEXT NOT NULL, filing_date TEXT NOT NULL,
        shares TEXT NOT NULL, price TEXT NOT NULL, source_url TEXT NOT NULL,
        PRIMARY KEY(source, accession, line))''')
    db.execute("CREATE INDEX IF NOT EXISTS ix_purchases_source_dates ON purchases(source, filing_date, transaction_date)")
    db.execute("CREATE INDEX IF NOT EXISTS ix_purchases_source_ticker ON purchases(source, ticker)")
    from app.audit import init
    init(db)
    db.commit()
    return db


def store(db, rows):
    before = db.total_changes
    db.executemany('''INSERT OR IGNORE INTO purchases VALUES
        (:source,:accession,:line,:issuer_id,:company,:ticker,:insider_id,
         :insider,:role,:transaction_date,:filing_date,:shares,:price,:source_url)''', rows)
    db.commit()
    return db.total_changes - before


def parse_form4(xml, accession, filing_date, source_url):
    """Read single-owner Form 4, non-derivative purchases by officers/directors."""
    root = ET.fromstring(xml)
    for node in root.iter():
        node.tag = node.tag.split('}')[-1]
    if root.tag != 'ownershipDocument' or root.findtext('documentType') != '4':
        return []
    owners = root.findall('reportingOwner')
    # Joint ownership requires attribution/deduplication beyond this starter.
    if len(owners) != 1:
        return []
    owner = owners[0]
    rel = owner.find('reportingOwnerRelationship')
    if rel is None:
        return []
    yes = lambda x: (x or '').strip().lower() in ('1', 'true')
    officer = yes(rel.findtext('isOfficer'))
    director = yes(rel.findtext('isDirector'))
    if not (officer or director):
        return []
    role = (rel.findtext('officerTitle') or 'Officer').strip() if officer else 'Director'
    base = dict(source='sec', accession=accession,
                issuer_id=(root.findtext('issuer/issuerCik') or '').strip().lstrip('0'),
                company=(root.findtext('issuer/issuerName') or '').strip(),
                ticker=(root.findtext('issuer/issuerTradingSymbol') or '').strip(),
                insider_id=(owner.findtext('reportingOwnerId/rptOwnerCik') or '').strip().lstrip('0'),
                insider=(owner.findtext('reportingOwnerId/rptOwnerName') or '').strip(),
                role=role, filing_date=date.fromisoformat(filing_date).isoformat(),
                source_url=source_url)
    if not base['issuer_id'] or not base['insider_id']:
        return []
    result = []
    for i, tx in enumerate(root.findall('nonDerivativeTable/nonDerivativeTransaction')):
        if tx.findtext('transactionCoding/transactionCode') != 'P':
            continue
        if tx.findtext('transactionAmounts/transactionAcquiredDisposedCode/value') != 'A':
            continue
        try:
            shares = Decimal(tx.findtext('transactionAmounts/transactionShares/value') or '')
            price = Decimal(tx.findtext('transactionAmounts/transactionPricePerShare/value') or '')
            day = date.fromisoformat(tx.findtext('transactionDate/value') or '')
            if not (shares.is_finite() and price.is_finite() and shares > 0 and price > 0):
                continue
            if day.isoformat() > base['filing_date']:
                continue
        except (InvalidOperation, ValueError):
            continue
        result.append(dict(base, line=i, transaction_date=day.isoformat(), shares=str(shares), price=str(price)))
    return result


def amount(row):
    return Decimal(row['shares']) * Decimal(row['price'])


def purchases(db, source, as_of, lookback=90, ticker=None):
    start = as_of - timedelta(days=lookback - 1)
    sql = '''SELECT * FROM purchases WHERE source=? AND filing_date<=?
             AND transaction_date BETWEEN ? AND ?'''
    args = [source, as_of.isoformat(), start.isoformat(), as_of.isoformat()]
    if ticker:
        sql += ' AND UPPER(ticker)=?'
        args.append(ticker.upper())
    return [dict(x) for x in db.execute(sql + ' ORDER BY transaction_date DESC, accession, line', args)]


def clusters(rows, window=7, min_insiders=3, min_value=Decimal('0')):
    """Latest qualifying window per issuer; seven calendar days includes the end day."""
    groups = defaultdict(list)
    for row in rows:
        groups[row['issuer_id']].append(row)
    signals = []
    for group in groups.values():
        ordered = sorted(group, key=lambda r: r['transaction_date'])
        # Sliding window; each row enters and leaves the window at most once.
        from collections import Counter
        counts = Counter(); left = right = 0; total = Decimal('0'); best = None
        while right < len(ordered):
            end = ordered[right]['transaction_date']
            start = (date.fromisoformat(end) - timedelta(days=window-1)).isoformat()
            while right < len(ordered) and ordered[right]['transaction_date'] == end:
                row=ordered[right]; counts[row['insider_id']]+=1; total+=amount(row); right+=1
            while left < right and ordered[left]['transaction_date'] < start:
                row=ordered[left]; counts[row['insider_id']]-=1; total-=amount(row); left+=1
                if not counts[row['insider_id']]: del counts[row['insider_id']]
            if len(counts)>=min_insiders and total>=min_value:
                best=(left,right,start,end,len(counts),total)
        if best:
            left,right,start,end,n,total=best; items=ordered[left:right]
            signals.append(dict(issuer_id=items[-1]['issuer_id'], company=items[-1]['company'],
                ticker=items[-1]['ticker'], start=start, end=end, insider_count=n,
                purchase_value=str(total), transaction_count=len(items),
                observed_by=max(r['filing_date'] for r in items),
                explanation=f'{n} distinct officers/directors; {len(items)} purchases in {window} calendar days.',
                transactions=items))
    return sorted(signals, key=lambda s: (s['end'], Decimal(s['purchase_value'])), reverse=True)


def seed(db, today=None):
    today = today or date.today()
    # Synthetic examples; distinct data source prevents mixing with SEC records.
    db.execute("DELETE FROM purchases WHERE source='demo'")
    rows = []
    for i, (ticker, role, person, days, shares, price) in enumerate([
        ('DEMO','CEO','Alex Example',6,10000,50),('DEMO','CFO','Sam Example',4,6000,50),
        ('DEMO','Director','Jordan Example',1,4000,50),('DEMO','CEO','Alex Example',2,100,50),
        ('SAMPLE','CEO','Taylor Example',3,2000,25),('SAMPLE','Director','Riley Example',1,1000,25)]):
        day = today - timedelta(days=days)
        rows.append(dict(source='demo',accession=f'demo-{i}',line=0,issuer_id=ticker,
            company='ABC Technologies (fictional)' if ticker=='DEMO' else 'Sample Corp (fictional)',ticker=ticker,
            insider_id=person,insider=person,role=role,transaction_date=day.isoformat(),
            filing_date=(day+timedelta(days=1)).isoformat(),shares=str(shares),price=str(price),source_url=''))
    return store(db, rows)
