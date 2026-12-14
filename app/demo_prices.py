"""Generate entirely fictional prices to exercise the demo's backtest UI."""
import csv
from datetime import date,timedelta

def main():
    today=date.today()
    with open('demo_prices.csv','w',newline='',encoding='utf8') as f:
        writer=csv.writer(f);writer.writerow(['ticker','date','adjusted_close'])
        for i in range(1,70):
            d=today+timedelta(days=i)
            if d.weekday()<5:
                for ticker,base,step in [('SPY',100,0.1),('DEMO',50,0.12)]:
                    writer.writerow([ticker,d.isoformat(),f'{base+step*i:.2f}'])
    print('Created fictional demo_prices.csv (not actual market prices).')
if __name__=='__main__':main()
