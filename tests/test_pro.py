from datetime import date,timedelta
from decimal import Decimal
from fastapi.testclient import TestClient
from app.core import connect,seed,purchases,clusters,store
from app.analytics import enrich,replay,backtest,load_prices
from app.audit import record,start_run,coverage
from app.main import app
from app.ingest import index_entries
import pytest
D=date(2026,12,13)

def test_replay_no_early_signal(tmp_path):
    db=connect(tmp_path/'a.db');seed(db,D)
    assert replay(db,'demo',D-timedelta(days=7),D-timedelta(days=1))==[]
    s=replay(db,'demo',D-timedelta(days=7),D+timedelta(days=6));assert len(s)==1 and s[0]['signal_date']==str(D)
    assert sum(s[0]['score_components'].values())==s[0]['score']<=100
    db.close()

def test_backtest_next_session_and_missing_prices():
    ds=[D+timedelta(days=i) for i in range(1,5)]
    prices={'SPY':{d:Decimal(100+i) for i,d in enumerate(ds)},'DEMO':{ds[0]:Decimal(100),ds[2]:Decimal(110)}}
    data=backtest([{'ticker':'DEMO','signal_date':str(D)},{'ticker':'MISSING','signal_date':str(D)}],prices,horizon=2)
    assert data['events'][0]['entry']==str(ds[0]);assert data['events'][0]['exit']==str(ds[2]);assert data['events'][0]['return_pct']==10
    assert data['summary']['mean_excess_pct']==8 and data['summary']['skipped']==1

def test_price_validation(tmp_path):
    p=tmp_path/'prices.csv';p.write_text('ticker,date,adjusted_close\nSPY,2026-12-14,100\nSPY,2026-12-14,101\n')
    with pytest.raises(ValueError):load_prices(p)
    p.write_text('ticker,date,adjusted_close\nSPY,2026-12-14,NaN\n')
    with pytest.raises(ValueError):load_prices(p)

def test_coverage_and_amendment(tmp_path):
    db=connect(tmp_path/'a.db');start_run(db,str(D));record(db,'A',str(D),'4/A','amendment_unresolved')
    assert coverage(db,str(D))['filing_counts']=={'amendment_unresolved':1}
    assert not coverage(db,str(D-timedelta(days=1)))['filing_counts'];db.close()
    line='123|Test Inc|4/A|2026-12-11|edgar/data/123/0000000123-26-000001.txt'
    assert list(index_entries(line,True))[0][-1]=='4/A'

def test_pro_api_and_csv(tmp_path,monkeypatch):
    p=tmp_path/'a.db';monkeypatch.setenv('INSIDERPULSE_DB',str(p));db=connect(p);seed(db,D);db.close()
    c=TestClient(app);r=c.get('/api/replay?start=2026-12-01&end=2026-12-13');assert r.status_code==200 and len(r.json()['signals'])==1
    assert c.get('/api/replay?start=2026-12-13&end=2026-12-12').status_code==422
    assert c.get('/api/coverage').status_code==200
    r=c.get('/api/export.csv?as_of=2026-12-13');assert r.status_code==200 and 'DEMO' in r.text and 'attachment' in r.headers['content-disposition']
    assert c.get('/api/dashboard?as_of=2026-12-13').json()['signals'][0]['score']>0

def test_sliding_window_matches_brute_force(tmp_path):
    import random
    from collections import defaultdict
    random.seed(17);db=connect(tmp_path/'a.db');seed(db,D);base=purchases(db,'demo',D)[0];db.close()
    rows=[dict(base,issuer_id='X',insider_id=str(random.randrange(6)),transaction_date=str(D-timedelta(days=random.randrange(30))),shares=str(random.randrange(1,100)),price='2') for _ in range(100)]
    for w in (1,3,7,14):
        expected=[]
        for end in sorted({r['transaction_date'] for r in rows}):
            start=str(date.fromisoformat(end)-timedelta(days=w-1));items=[r for r in rows if start<=r['transaction_date']<=end];value=sum(Decimal(r['shares'])*Decimal(r['price']) for r in items)
            if len({r['insider_id'] for r in items})>=3 and value>=100:expected.append((end,value))
        actual=clusters(rows,w,3,Decimal(100))
        assert bool(actual)==bool(expected)
        if expected:assert (actual[0]['end'],Decimal(actual[0]['purchase_value']))==expected[-1]

def test_backtest_api(tmp_path,monkeypatch):
    p=tmp_path/'a.db';monkeypatch.setenv('INSIDERPULSE_DB',str(p));db=connect(p);seed(db,D);db.close()
    c=TestClient(app);body={'source':'demo','start':'2026-12-01','end':'2026-12-13','horizon':1,'prices_csv':'ticker,date,adjusted_close\nSPY,2026-12-14,100\nSPY,2026-12-15,101\nDEMO,2026-12-14,100\nDEMO,2026-12-15,105\n'}
    r=c.post('/api/backtest',json=body);assert r.status_code==200,r.text
    assert r.json()['summary']['mean_excess_pct']==4
    body['prices_csv']='ticker,date,adjusted_close\nSPY,2026-12-14,\n';assert c.post('/api/backtest',json=body).status_code==422
