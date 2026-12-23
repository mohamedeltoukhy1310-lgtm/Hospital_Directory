# Schedule and retry plan

The directory changes slowly (hospitals open and close, phone numbers change), so a **monthly refresh** is enough.

## Monthly refresh (1st of each month, 03:00 Cairo time)
1. `python pipeline.py --online --fetch-wikipedia` - downloads new dated OpenStreetMap, GeoNames and Wikipedia snapshots into `data/raw/` and records them in `MANIFEST.csv` (old snapshots are kept).
2. `python pipeline.py` - rebuilds everything from the saved raw files offline; read `reports/validation_report.md`. Publishing is blocked if any validation check fails.

**cron (Linux/macOS)**, UTC server time (03:00 Cairo = 01:00 UTC in winter, 00:00 UTC in summer; use 01:00):
```
0 1 1 * * cd /path/to/team_XX_hospital_directory && python pipeline.py --online --fetch-wikipedia >> logs/cron.log 2>&1 && python pipeline.py >> logs/cron.log 2>&1
```
**Windows Task Scheduler:** monthly trigger; run `python.exe pipeline.py --online --fetch-wikipedia` from the project folder, followed by `python.exe pipeline.py` as a second action.

## Retry plan
- API calls (Overpass, GeoNames download) already retry up to 5 times with increasing waits (`config.yaml`: `max_retries`, `backoff_seconds`).
- If the online run still fails, the pipeline stops before touching the saved data; the previous raw snapshots and `data/final/` stay valid. Retry the job after 1 hour, then after 24 hours; after 3 failed days, check the source status page or switch to an equivalent source and note it in `reports/source_evaluation.md`.
- A run never overwrites a raw snapshot: the manifest hash check fails loudly if a raw file changed.
