# Testing

```bash
pip install -r requirements-dev.txt
python -m pytest
```

| File | Covers |
|---|---|
| `test_data_validation.py` | Unit conversion, dates, columns, missing and duplicate values, bad files, export and re-import, SQLite storage |
| `test_consumption_tracker.py` | Add, edit, delete, meter readings, weekly and monthly figures, gaps |
| `test_anomaly_detection.py` | Spikes, slow leaks, steady use, guests, no use of later data, wording, hourly flow |
| `test_forecasting.py` | Metrics, no use of later data, time-ordered split, short histories, month estimate |
| `test_billing.py` | Flat rates, slabs, billing periods, inconsistent tariffs |
| `test_household_and_advice.py` | Household totals worked out by hand, advice that follows the data |
| `test_new_checks.py` | Meter test, slow leaks, weekly routine, marking warnings, sensitivity, browser copy |
| `test_app.py` | Every page with 0, 5, 20 and 300+ days of data, and each form |

GitHub Actions runs the tests on every push.

## Browser check

`scripts/browser_check.py` uses a real browser to add a record, upload and import a CSV, refresh and find the records again, confirm that a spike is flagged, mark it, run the meter test, open each page and check the phone layout. It works on a local or public address and also produces the screenshots.

```bash
pip install playwright
python scripts/browser_check.py http://localhost:8501
```
