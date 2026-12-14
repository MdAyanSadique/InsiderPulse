"""Explainable descriptive scoring, day-level replay, and optional price backtesting."""
import csv
from bisect import bisect_right
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from app.core import clusters, purchases


def enrich(signal):
    rows = signal['transactions']
    roles = {r['role'].strip().lower() for r in rows}
    value = Decimal(signal['purchase_value'])
    lag = max((date.fromisoformat(r['filing_date']) - date.fromisoformat(r['transaction_date'])).days for r in rows)
    parts = {'distinct_insiders': min(40, 8 * signal['insider_count']),
             'reported_value': min(30, int(value / 100000)),
             'role_diversity': min(20, 5 * len(roles)),
             'disclosure_timeliness': max(0, 10 - 2 * lag)}
    return dict(signal, score=sum(parts.values()), score_components=parts,
                max_disclosure_lag_days=lag, score_kind='descriptive activity, not probability')


def replay(db, source, start, end, window=7, min_insiders=3, min_value=Decimal('0'), ticker=None):
    """End-of-day snapshots, first qualifying observation per issuer per cooldown.
    Calendar-day cooldown prevents repetitive overlapping alerts. Date-only inputs
    cannot establish exact intraday publication times.
    """
    if not 0 <= (end-start).days <= 365:
        raise ValueError('Replay range must contain 1–366 days')
    if window < 1 or min_insiders < 2 or min_value < 0:
        raise ValueError('Invalid cluster parameters')
    # Use the full replay span plus warmup, then restrict to what was known each day.
    rows = purchases(db, source, end, (end-start).days + window, ticker)
    by_filing = sorted(rows, key=lambda r:r['filing_date'])
    active=[]; i=0; last={}; signals=[]; day=start
    while day <= end:
        ds=day.isoformat(); floor=(day-timedelta(days=window-1)).isoformat()
        while i<len(by_filing) and by_filing[i]['filing_date']<=ds:
            active.append(by_filing[i]); i+=1
        active=[r for r in active if floor<=r['transaction_date']<=ds]
        for s in clusters(active,window,min_insiders,min_value):
            issuer=s['issuer_id']
            if issuer in last and (day-last[issuer]).days<window:
                continue
            last[issuer]=day
            signals.append(dict(enrich(s), signal_date=ds))
        day+=timedelta(days=1)
    return signals


def load_prices(path):
    """CSV columns ticker,date,adjusted_close; unique positive observations."""
    with open(path, newline='', encoding='utf-8-sig') as f:
        return parse_prices(f)


def parse_prices(f):
    prices=defaultdict(dict)
    reader=csv.DictReader(f)
    if not {'ticker','date','adjusted_close'} <= set(reader.fieldnames or []):
        raise ValueError('Price CSV requires ticker,date,adjusted_close')
    for row in reader:
        if any(row.get(k) is None for k in ('ticker','date','adjusted_close')): raise ValueError('Incomplete price row')
        ticker=row['ticker'].strip().upper(); day=date.fromisoformat(row['date'])
        try: price=Decimal(row['adjusted_close'])
        except InvalidOperation as e: raise ValueError('Invalid adjusted_close') from e
        if not ticker or not price.is_finite() or price<=0 or day in prices[ticker]:
            raise ValueError('Prices must be positive, finite and unique per ticker/day')
        prices[ticker][day]=price
    return prices


def backtest(signals, prices, benchmark='SPY', horizon=20):
    """Event study: enter next benchmark session close, exit after N sessions.
    Require exact matching stock dates; missing data is reported, never imputed.
    No trading cost, slippage, delisting or portfolio-capital model.
    """
    if not 1<=horizon<=252: raise ValueError('Horizon must be 1–252 sessions')
    benchmark=benchmark.upper(); calendar=sorted(prices.get(benchmark,{}))
    if not calendar: raise ValueError('Benchmark price series missing')
    events=[]; skipped=[]
    for s in signals:
        ticker=s['ticker'].upper(); d=date.fromisoformat(s['signal_date']); i=bisect_right(calendar,d)
        if i+horizon>=len(calendar):
            skipped.append({'ticker':ticker,'signal_date':str(d),'reason':'insufficient forward benchmark sessions'}); continue
        entry,exit=calendar[i],calendar[i+horizon]; series=prices.get(ticker,{})
        if entry not in series or exit not in series:
            skipped.append({'ticker':ticker,'signal_date':str(d),'reason':'missing stock price on entry or exit'}); continue
        r=series[exit]/series[entry]-1; b=prices[benchmark][exit]/prices[benchmark][entry]-1
        events.append({'ticker':ticker,'signal_date':str(d),'entry':str(entry),'exit':str(exit),
                       'return_pct':float(r*100),'benchmark_pct':float(b*100),'excess_pct':float((r-b)*100)})
    def mean(k): return sum(e[k] for e in events)/len(events) if events else None
    return {'benchmark':benchmark,'horizon_sessions':horizon,'events':events,'skipped':skipped,
            'summary':{'eligible':len(signals),'evaluated':len(events),'skipped':len(skipped),
            'mean_return_pct':mean('return_pct'),'mean_benchmark_pct':mean('benchmark_pct'),
            'mean_excess_pct':mean('excess_pct'),
            'positive_return_rate_pct':100*sum(e['return_pct']>0 for e in events)/len(events) if events else None},
            'limitations':'Event study only; overlapping events, missing/delisted stocks, coverage, ticker changes, amendments, and costs can bias results.'}
