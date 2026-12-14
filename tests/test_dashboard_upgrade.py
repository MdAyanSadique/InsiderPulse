from datetime import date, timedelta
from decimal import Decimal
from fastapi.testclient import TestClient
from app.core import connect, seed, purchases, store
from app.main import app
import json

D=date(2026,12,13)

def test_activity_totals(tmp_path,monkeypatch):
    p=tmp_path/'activity.db';monkeypatch.setenv('INSIDERPULSE_DB',str(p))
    db=connect(p);seed(db,D);base=dict(purchases(db,'demo',D)[0]);store(db,[dict(base,accession='extra'+str(i),line=0) for i in range(205)]);db.close()
    c=TestClient(app);d=c.get('/api/dashboard?as_of=2026-12-13').json()
    assert len(d['transactions'])==200 and sum(x['count'] for x in d['activity'])==d['stats']['purchases']==211
    assert sum(Decimal(x['value']) for x in d['activity'])==Decimal(d['stats']['purchase_value'])
    assert c.get('/api/dashboard?source=sec&as_of=2026-12-13').json()['activity']==[]

def test_alert_history(tmp_path,monkeypatch):
    p=tmp_path/'alert.db';monkeypatch.setenv('INSIDERPULSE_DB',str(p));c=TestClient(app)
    assert c.get('/api/alerts').json()=={'alerts':[],'total':0,'sent':0,'pending':0}
    db=connect(p)
    db.execute('CREATE TABLE cluster_alerts (alert_id TEXT PRIMARY KEY,source TEXT,issuer_id TEXT,signal_date TEXT,payload TEXT,created_at TEXT,sent_at TEXT)')
    payload=json.dumps(dict(ticker='TEST',company='Example',insider_count=3,purchase_value='42.00',score=24))
    db.executemany('INSERT INTO cluster_alerts VALUES (?,?,?,?,?,?,?)', [('a','sec','1',str(D),payload,'2026-12-13T10:00:00Z','2026-12-13T10:01:00Z'),('b','sec','1',str(D),payload,'2026-12-13T11:00:00Z',None),('c','demo','1',str(D),payload,'2026-12-13T11:00:00Z',None)])
    db.commit();db.close()
    d=c.get('/api/alerts?limit=1').json();assert d['total']==2 and d['sent']==1 and d['pending']==1 and len(d['alerts'])==1 and d['alerts'][0]['sent_at'] is None
    assert c.get('/api/alerts?source=demo').json()['total']==1
    assert c.get('/api/alerts?limit=0').status_code==422
    assert c.get('/api/alerts?source=invalid').status_code==422
    assert c.get('/static/premium.js').status_code==200
