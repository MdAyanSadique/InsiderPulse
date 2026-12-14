# InsiderPulse Pro

**See the signal. Not the noise.**

An explainable financial intelligence platform for detecting clusters of publicly disclosed U.S. corporate insider purchases, replaying historical signals and delivering email alerts. A cinematic, scroll-driven landing page leads to a practical research terminal.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white) ![SQLite](https://img.shields.io/badge/SQLite-Database-003B57?logo=sqlite&logoColor=white) ![JavaScript](https://img.shields.io/badge/JavaScript-Canvas-F7DF1E?logo=javascript&logoColor=black) ![Docker](https://img.shields.io/badge/Docker-Configured-2496ED?logo=docker&logoColor=white)

> Educational research software, not investment advice, a stock recommendation or a predictive trading model.

## Overview

SEC Form 4 disclosures contain ownership changes, but individual filings are difficult to monitor at scale. InsiderPulse ingests selected public disclosures, groups qualifying purchases by issuer and distinct insider, calculates an interpretable activity score and sends alerts for newly identified transaction sets. Historical replay and forward-return event studies help examine the signals without assuming that insider buying predicts gains.

## Interface

![Cinematic landing page](docs/images/landing.png)

![Research terminal](docs/images/terminal.png)

*Development screenshots with illustrative/demo content; not a live market feed. The landing page uses procedural Canvas artwork, not actual market visualizations.*

## Capabilities

| Component | Implementation |
|---|---|
| Data ingestion | Rate-limited SEC daily-index discovery, Form 4 XML parsing, validation, filing audit and incremental processing |
| Cluster detection | Configurable rolling calendar-day window; distinct reporting owners per issuer |
| Explainability | Score breakdown, reported purchase value and direct SEC filing links |
| Research | Day-level historical signal replay and benchmark-relative forward-return event study |
| Notifications | Persistent SHA-256 alert identities, duplicate suppression in sequential runs, SMTP email delivery |
| Monitoring | Local scheduled loop, configurable import budget, stops on errors rather than hammering SEC |
| Interface | Cinematic Canvas landing page, responsive terminal, interactive activity chart, filters, coverage, alert history and CSV export |
| Engineering | FastAPI, indexed SQLite, Decimal money calculations, pytest, Docker and GitHub Actions configuration |

## Architecture

```mermaid
flowchart TD
    A[SEC daily indexes and Form 4 filings] --> B[Rate-limited ingestion and XML validation]
    M[Scheduled monitor] --> B
    B --> D[(SQLite transactions and filing audit)]
    D --> C[Sliding-window cluster detection]
    C --> S[Explainable activity score]
    D --> R[Historical signal replay]
    R --> E[Forward-return event study]
    P[Adjusted-close price CSV] --> E
    R --> N[Alert engine]
    N --> H[(Persistent alert history)]
    N --> G[Gmail SMTP]
    D --> API[FastAPI REST endpoints]
    S --> API
    R --> API
    E --> API
    H --> API
    API --> U[Cinematic landing and research terminal]
```

## Quick start

Requires Python 3.10+ (3.12 recommended). Run commands from the repository root. Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install tzdata
.\.venv\Scripts\python.exe -m app.ingest demo
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) and select **Open Terminal** (direct route: `/static/terminal.html`). Keep **Fictional demo** selected for the demo. Interactive API documentation: `/docs`.

For Linux/macOS, use `.venv/bin/python` instead of `.\.venv\Scripts\python.exe` and adapt environment-variable syntax to your shell.

### Import public SEC filings

In a separate PowerShell terminal, identify yourself with a valid contact email:

```powershell
$env:SEC_USER_AGENT = "Your Name your-real-email@example.com"
.\.venv\Scripts\python.exe -m app.ingest daily --date 2026-12-04 --limit 25
```

The date is a historical example used during local testing. Use a published index date. Switch to **SEC filings** in the terminal and select an appropriate historical cutoff. Small import limits yield partial coverage. Respect [SEC fair-access guidance](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data); stop on access errors and investigate before retrying. The client spaces requests at least 0.4 seconds apart. Run only one ingestion/monitor worker at a time.

### Historical research

Choose an appropriate date range and run historical replay. The event-study form accepts a CSV with `ticker,date,adjusted_close` columns. Select a benchmark (e.g. SPY) and an available number of trading sessions. Supply legitimately sourced adjusted prices with complete entry and exit coverage.

For a fictional demonstration only, generate artificial prices with:

```powershell
.\.venv\Scripts\python.exe -m app.demo_prices
```

Upload `demo_prices.csv` while using the fictional source. Never combine artificial prices with real signals. The optional local `download_prices.py` helper uses yfinance and pandas; install them separately (`python -m pip install yfinance pandas` in the activated environment) and adjust symbols and dates before running it. Check the market-data provider's terms before redistribution. Price CSVs are intentionally excluded from the repository.

### Alert scanning and monitoring

A scan without email submission can be tested against imported data:

```powershell
.\.venv\Scripts\python.exe -m app.alerts --source sec --start 2026-12-01 --end 2026-12-04 --min-insiders 3
```

To enable Gmail delivery, use a valid app password from an eligible Google account with 2-Step Verification. Never place credentials in source code, screenshots or committed files.

```powershell
$env:ALERT_SMTP_USER = "your-email@gmail.com"
$env:ALERT_EMAIL_TO = $env:ALERT_SMTP_USER
$env:ALERT_SMTP_PORT = "587"
$env:ALERT_SMTP_PASSWORD = [System.Net.NetworkCredential]::new("", (Read-Host "Enter App Password" -AsSecureString)).Password.Replace(" ", "")
$env:SEC_USER_AGENT = "Your Name $env:ALERT_SMTP_USER"
```

Verify discovery and ingestion without email first:

```powershell
.\.venv\Scripts\python.exe -m app.monitor --once --max-filings 25
```

Then enable periodic scanning and email submission if desired:

```powershell
.\.venv\Scripts\python.exe -m app.monitor --interval-minutes 60 --send-email
```

The default lookback is 14 calendar days and the budget is 250 new filings per cycle. Initial monitoring may discover historical signals. Keep the process and computer running; stop with Ctrl+C. Errors stop the monitor and require investigation. SMTP submission is recorded after a successful send; delivery is not guaranteed, and a crash between submission and recording can cause a repeat. This is not a concurrent or exactly-once notification service.

## Detection and scoring

The parser accepts original single-reporting-owner Form 4 disclosures for officers/directors with non-derivative acquisitions coded P (open-market **or private** purchases), valid dates and positive shares and prices. Other cases are excluded or flagged. Transactions are deduplicated by source, accession and row number. Distinct insider IDs, not individual trades, count toward the cluster threshold.

For each issuer, sorting and a sliding window identify the latest qualifying historical window. Sorting is O(n log n); window scanning is O(n) apart from result materialization and other processing. This is an algorithmic complexity statement, not a measured throughput claim.

| Score component | Rule | Maximum |
|---|---|---:|
| Distinct insiders | 8 points each | 40 |
| Reported purchase value | 1 point per complete $100,000 | 30 |
| Role diversity | 5 points per distinct reported role string | 20 |
| Disclosure timeliness | 10 minus 2 per day of maximum disclosure delay, floored at zero | 10 |

The score is an uncalibrated activity heuristic, not a probability of future returns. Historical replay uses day-level filing availability as a proxy and a per-issuer cooldown. Event studies enter at the next benchmark session close and exit after the chosen number of additional sessions; missing prices are flagged.

## Demonstrated results

Observed in local application testing in December 2026; not full-market statistics or independently audited investment results.

| Check | Observed result |
|---|---|
| Automated regression suite | 14 passed, 1 deprecation warning, 0.67 s on the development laptop |
| Imported records as of Dec 2 | 24 purchases across 14 companies; $3,945,361.80 reported value |
| Seven-day window, two-insider threshold | 4 qualifying clusters in the imported records |
| Three-insider threshold | 1 qualifying cluster; $77,111.25 reported value; activity score 42/100 |
| Email integration | CWBC historical alert received in Gmail; subsequent scan reported 0 new alerts / 0 emails |
| Automated monitor | One cycle inspected 250 filings and imported 72 new eligible rows; coverage remained partial |
| Five-session event study | One evaluated signal: stock −4.02%, SPY −1.91%, excess −2.11 percentage points |

The negative event-study result is retained intentionally. A single observation does not establish predictive power or strategy profitability. These results demonstrate integration and functionality, not detection accuracy, scale or alpha.

## REST API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | Service health |
| GET | `/api/dashboard` | Totals, clusters, transactions and activity series |
| GET | `/api/coverage` | Import and filing audit |
| GET | `/api/replay` | Historical signals |
| POST | `/api/backtest` | Forward-return event study |
| GET | `/api/export.csv` | Filtered transaction export |
| GET | `/api/alerts` | Stored alert history and submission status |

## Repository structure

```text
app/
  core.py          # SQLite, XML parsing and cluster detection
  ingest.py        # SEC client and daily ingestion
  audit.py         # Filing and coverage audit
  analytics.py     # Scoring, replay and event study
  research.py      # Research CLI
  alerts.py        # Alert persistence and SMTP submission
  monitor.py       # Scheduled incremental ingestion and scanning
  main.py          # FastAPI application
  demo_prices.py   # Fictional price generation
  static/          # Landing page, terminal, styles and JS
tests/            # Regression suite
docs/images/      # Development screenshots
```

## Tests and container configuration

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Tests cover core parsing, duplicate ingestion, cluster detection, historical visibility, replay, missing data, API behavior and dashboard endpoints. The suite does not prove live-service availability, browser correctness or long-running monitor reliability. A GitHub Actions workflow is supplied; hosted CI success is not claimed until it runs.

Optional local Docker configuration:

```bash
docker compose up --build -d
docker compose exec app python -m app.ingest demo
```

Compose binds the web service to localhost and uses a persistent database volume. Docker build/runtime and scheduled monitoring in containers need separate verification. The Compose file does not automatically start the monitor.

## Limitations and roadmap

- SEC coverage is partial; amended filings are flagged but not reconciled. Joint owners, security classes, ticker changes and cross-accession economic duplicates need additional validation.
- Day-level availability is not exact intraday acceptance time. Historical research can be affected by incomplete data, corrections, overlapping events, delistings, costs and price adjustment methodology.
- SQLite and the monitor are intended for a local single-user workflow. Authentication, user watchlists, durable background scheduling, retries, observability and multi-worker coordination remain future work.
- PostgreSQL/Redis migration, historical bulk ingestion, independent real-data benchmarking and public deployment are not implemented or verified.
- Do not expose the current unauthenticated API and alert history publicly. A public demo should use sanitized data, access controls, TLS and operational safeguards.

## Data sources

- [SEC EDGAR](https://www.sec.gov/search-filings) — publicly disclosed ownership filings.
- [SEC insider transactions datasets](https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets) — potential future bulk import source.
- User-supplied adjusted closing prices — for event studies, subject to provider terms.

