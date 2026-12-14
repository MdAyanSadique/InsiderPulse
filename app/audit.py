from datetime import datetime, timezone

def init(db):
    db.executescript('''CREATE TABLE IF NOT EXISTS filing_audit (
        accession TEXT PRIMARY KEY, index_date TEXT NOT NULL, form TEXT NOT NULL,
        status TEXT NOT NULL, row_count INTEGER NOT NULL, detail TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS ingestion_runs (
        id INTEGER PRIMARY KEY, index_date TEXT NOT NULL, started_at TEXT NOT NULL,
        total_filings INTEGER, selected_filings INTEGER, inspected INTEGER DEFAULT 0,
        status TEXT NOT NULL, detail TEXT DEFAULT '');''')
    db.commit()

def record(db, accession, day, form, status, count=0, detail=''):
    db.execute('INSERT OR REPLACE INTO filing_audit VALUES (?,?,?,?,?,?)', (accession,day,form,status,count,detail)); db.commit()

def start_run(db, day):
    cur=db.execute('INSERT INTO ingestion_runs(index_date,started_at,status) VALUES (?,?,?)',(day,datetime.now(timezone.utc).isoformat(),'running')); db.commit(); return cur.lastrowid

def coverage(db, as_of):
    rows=[dict(r) for r in db.execute('SELECT * FROM ingestion_runs WHERE index_date<=? ORDER BY id DESC LIMIT 30',(as_of,))]
    counts={r['status']:r['n'] for r in db.execute('SELECT status,COUNT(*) n FROM filing_audit WHERE index_date<=? GROUP BY status',(as_of,))}
    return {'recent_runs':rows,'filing_counts':counts,'scope':'Local ingestion only; not proof of complete market coverage. Amendments logged but not reconciled.'}
