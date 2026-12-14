
import yfinance as yf
import pandas as pd

tickers = ["CWBC", "KWY", "UVV", "ATLO", "SPY"]
records = []

for ticker in tickers:
    print(f"Downloading {ticker}...")

    data = yf.download(
        ticker,
        start="2026-11-01",
        end="2026-12-13",
        auto_adjust=True,
        multi_level_index=False,
        progress=False
    )

    if data.empty:
        print(f"No data available for {ticker}")
        continue

    for date, row in data.dropna(subset=["Close"]).iterrows():
        records.append({
            "ticker": ticker,
            "date": date.strftime("%Y-%m-%d"),
            "adjusted_close": float(row["Close"])
        })

df = pd.DataFrame(
    records,
    columns=["ticker", "date", "adjusted_close"]
)

df.to_csv("stock_prices.csv", index=False)

print(f"Saved {len(df)} price records.")
