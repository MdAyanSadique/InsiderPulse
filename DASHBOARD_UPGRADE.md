# InsiderPulse dashboard upgrade

Stop the FastAPI server in terminal 1 with Ctrl+C. Leave the monitor in terminal 2 running. Back up app/main.py and app/static if desired. Merge the included app and tests folders into the existing InsiderPulse_Pro project folder, accepting replacement of the four existing files. This adds app/static/premium.js and tests/test_dashboard_upgrade.py. Do not delete the existing app folder. No database, environment variables or alert/monitor modules are included or replaced.

Restart from the existing project folder:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000 and press Ctrl+F5. Select SEC filings and Apply filters. Review Purchase activity and Alert history. The chart uses all matching rows, not just the first 200 displayed in the transactions table. Alert history is source-specific, not filtered by historical cutoff. Submitted means a local SMTP submission was recorded, not guaranteed delivery. The latest recorded ingestion run is not a live heartbeat.

Optional tests in a separate terminal:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Scope: local dashboard only; no new dependencies or migration. Do not expose the unauthenticated service publicly yet. SEC coverage can be partial; amended filings are not reconciled. Existing alert and monitor implementations are unchanged.
