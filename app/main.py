from contextlib import closing
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, Query, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from app.core import connect, purchases, clusters, amount

from app.analytics import enrich, replay
from app.audit import coverage
import csv, io, json
from collections import defaultdict

app = FastAPI(title='InsiderPulse', version='1.0.0')
static = Path(__file__).parent / 'static'
app.mount('/static', StaticFiles(directory=static), name='static')

@app.get('/')
def home():
    return FileResponse(static / 'index.html')

@app.get('/api/health')
def health():
    return {'status':'ok'}

@app.get('/api/dashboard')
def dashboard(source: Literal['demo','sec']='demo', as_of: date | None=None,
              lookback: int=Query(90, ge=1, le=365), window: int=Query(7, ge=1, le=90),
              min_insiders: int=Query(3, ge=2, le=20),
              min_value: Decimal=Query(Decimal('0'), ge=0, le=1000000000000),
              ticker: str | None=Query(None, max_length=20)):
    as_of = as_of or date.today()
    with closing(connect()) as db:
        rows = purchases(db, source, as_of, lookback, ticker)
    signals = sorted((enrich(s) for s in clusters(rows, window, min_insiders, min_value)), key=lambda s:(s['score'],s['end']),reverse=True)
    daily = defaultdict(lambda: [0, Decimal('0')])
    for row in rows:
        item = daily[row['transaction_date']]
        item[0] += 1
        item[1] += amount(row)
    activity = [{'date':day, 'count':n, 'value':str(value)} for day, (n, value) in sorted(daily.items())]
    return {'activity':activity, 'source':source, 'as_of':as_of, 'stats':{'purchases':len(rows),
        'companies':len({r['issuer_id'] for r in rows}), 'clusters':len(signals),
        'purchase_value':str(sum((amount(r) for r in rows), Decimal('0')))},
        'signals':signals, 'transactions':[dict(r, value=str(amount(r))) for r in rows[:200]],
        'transaction_display_limit':200}

@app.get('/api/coverage')
def coverage_api(as_of: date | None=None):
    with closing(connect()) as db: return coverage(db,(as_of or date.today()).isoformat())

@app.get('/api/replay')
def replay_api(start: date,end: date,source: Literal['demo','sec']='demo',window: int=Query(7,ge=1,le=90),min_insiders: int=Query(3,ge=2,le=20),min_value: Decimal=Query(Decimal('0'),ge=0,le=1000000000000),ticker: str|None=Query(None,max_length=20)):
    try:
        with closing(connect()) as db: signals=replay(db,source,start,end,window,min_insiders,min_value,ticker)
    except ValueError as e: raise HTTPException(422,str(e)) from e
    return {'source':source,'start':start,'end':end,'signals':signals,'method':'End-of-day replay; calendar-day cooldown; local coverage only.'}

@app.get('/api/export.csv')
def export(source: Literal['demo','sec']='demo',as_of: date|None=None,lookback: int=Query(90,ge=1,le=365),ticker: str|None=Query(None,max_length=20)):
    with closing(connect()) as db: rows=purchases(db,source,as_of or date.today(),lookback,ticker)
    fields=['ticker','company','insider','role','transaction_date','filing_date','shares','price','value','source_url']
    out=io.StringIO(); writer=csv.DictWriter(out,fieldnames=fields);writer.writeheader()
    for r in rows:
        data=dict(r,value=str(amount(r)))
        # Protect spreadsheet users against formula injection from filing text.
        writer.writerow({k:("'"+data[k] if data[k].lstrip().startswith(('=','+','-','@')) else data[k]) for k in fields})
    return Response(out.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="insiderpulse-transactions.csv"'})

from pydantic import BaseModel, Field
from app.analytics import parse_prices, backtest

class ResearchRequest(BaseModel):
    source: Literal['demo','sec']='demo'
    start: date
    end: date
    window: int=Field(7,ge=1,le=90)
    min_insiders: int=Field(3,ge=2,le=20)
    min_value: Decimal=Field(Decimal('0'),ge=0,le=1000000000000)
    ticker: str|None=Field(None,max_length=20)
    benchmark: str=Field('SPY',min_length=1,max_length=20)
    horizon: int=Field(20,ge=1,le=252)
    prices_csv: str=Field(max_length=5000000)

@app.post('/api/backtest')
def backtest_api(request: ResearchRequest):
    try:
        prices=parse_prices(io.StringIO(request.prices_csv.lstrip('\ufeff')))
        with closing(connect()) as db:
            signals=replay(db,request.source,request.start,request.end,request.window,request.min_insiders,request.min_value,request.ticker)
        return dict(backtest(signals,prices,request.benchmark,request.horizon),source=request.source)
    except (ValueError, csv.Error) as e: raise HTTPException(422,str(e)) from e


@app.get('/api/alerts')
def alert_history(source: Literal['demo','sec']='sec', limit: int=Query(50,ge=1,le=200)):
    """Read existing alert history without creating records or sending mail."""
    with closing(connect()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cluster_alerts'").fetchone():
            return {'alerts':[], 'total':0, 'sent':0, 'pending':0}
        count = db.execute('SELECT COUNT(*) n, COUNT(sent_at) sent FROM cluster_alerts WHERE source=?',(source,)).fetchone()
        rows = db.execute('SELECT signal_date,payload,created_at,sent_at FROM cluster_alerts WHERE source=? ORDER BY created_at DESC,alert_id LIMIT ?', (source,limit)).fetchall()
    items = []
    for row in rows:
        payload = json.loads(row['payload'])
        items.append({**{k:row[k] for k in ('signal_date','created_at','sent_at')}, **{k:payload[k] for k in ('ticker','company','insider_count','purchase_value','score')}})
    return {'alerts':items,'total':count['n'],'sent':count['sent'],'pending':count['n']-count['sent']}
