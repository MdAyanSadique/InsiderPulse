"""Local research CLI; optional historical adjusted-close CSV, no market API needed."""
import argparse,json
from contextlib import closing
from datetime import date
from decimal import Decimal
from app.core import connect
from app.analytics import replay,load_prices,backtest

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',choices=['demo','sec'],default='sec');p.add_argument('--start',type=date.fromisoformat,required=True);p.add_argument('--end',type=date.fromisoformat,required=True)
    p.add_argument('--window',type=int,default=7);p.add_argument('--min-insiders',type=int,default=3);p.add_argument('--min-value',type=Decimal,default=Decimal('0'))
    p.add_argument('--prices');p.add_argument('--benchmark',default='SPY');p.add_argument('--horizon',type=int,default=20);p.add_argument('--output')
    a=p.parse_args()
    with closing(connect()) as db: signals=replay(db,a.source,a.start,a.end,a.window,a.min_insiders,a.min_value)
    result={'source':a.source,'signals':signals,'backtest':backtest(signals,load_prices(a.prices),a.benchmark,a.horizon) if a.prices else None}
    payload=json.dumps(result,indent=2)
    if a.output:
        with open(a.output,'w',encoding='utf8') as f:f.write(payload+'\n')
    else: print(payload)
if __name__=='__main__':main()
