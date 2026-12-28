# Architecture

AquaWatch is a single Streamlit process. Analysis lives in `src/`, which never imports Streamlit, so it can be tested and reused in notebooks. Pages live in `views/`.

```mermaid
flowchart LR
  A[Manual entry] --> V[Checks]
  B[Meter readings] --> V
  C[CSV upload] --> D[data_loader + data_validation] --> V
  V --> R[(Daily records in the session)]
  R --> T[consumption_tracker]
  R --> N[anomaly_detection]
  R --> F[forecasting]
  F --> L[billing]
  H[household_estimator] --> G[conservation_advisor]
  N --> G
  R --> G
  T & N & F & L & G --> P[views + visualizations]
```

## The record table

Every module works on one table with one row per calendar day: `date`, `litres`, `meter_reading_kl`, `occupants`, `property_type`, `notes`, `leak_check`. Units are converted once, on the way in.

## Modules

| Module | Role |
|---|---|
| `src/data_loader.py` | Reads CSV files, exports records, loads samples, optional SQLite storage |
| `src/data_validation.py` | Checks each row and reports every issue |
| `src/preprocessing.py` | Aggregates the raw research data and generates the synthetic home |
| `src/consumption_tracker.py` | Add, edit, delete, merge; daily, weekly and monthly summaries |
| `src/anomaly_detection.py` | Daily warnings and the hourly continuous-flow check |
| `src/forecasting.py` | Features, time-ordered evaluation, forecast, month estimate |
| `src/billing.py` | Flat and slab tariffs |
| `src/household_estimator.py` | Water needs from habits |
| `src/conservation_advisor.py` | Advice with the evidence behind it |
| `src/meter_test.py` | Overnight meter test |
| `src/backup.py` | Packs records and settings for the browser copy, and checks them on return |
| `src/visualizations.py` | Plotly charts and the meter register |
| `views/state.py` | Session state and shared page elements |
| `views/device.py` | Saves to and loads from the visitor's browser |

## Decisions

- **Records live in the visitor's browser.** The public site has no accounts, so storing records on the server would mix or expose them. The saved text goes through the same checks as an upload when it comes back. Setting `AQUAWATCH_DB_PATH` turns on SQLite for one person on their own computer.
- **No shared cache for results.** `st.cache_data` is shared by all visitors, so results are kept in the visitor's session instead.
- **Models are trained on request.** Every home is different and training takes about a second, so there is no saved model file.
