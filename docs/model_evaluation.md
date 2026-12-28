# Model evaluation

Reproduce with `scripts/evaluate_models.py` and `scripts/evaluate_real_homes.py`. Raw output is in `data/evaluation/`.

Settings were chosen on development homes and then frozen. The homes and days scored here were not used for choosing them, except where noted.

## Leaks in hourly readings, real homes

18,804 days from the Intra-Domestic Water Leaks dataset, marked by an expert.

| Marked as | Days | Water never stopped | Including the drip check |
|---|---|---|---|
| No leak | 13,935 | 0.3% | 1.0% |
| Small, up to 1 L an hour | 1,796 | 19.3% | 34.4% |
| Medium, 1 to 10 L an hour | 2,760 | 95.8% | 98.9% |
| Large, 10 L an hour or more | 313 | 100% | 100% |

When the app said water never stopped, 98.6% of days had a leak mark.

- The expert also judged from the flow pattern, so some agreement is built in. The marks were not confirmed by inspection.
- The same leak can cover many days, and days of one leak may appear in both the development and the test half.
- Each day is scored alone. The app shows the drip message only after two such days.

## Warnings from daily totals, real homes

33 homes from DAIAD trial A with a median use of 259 L a day. Leaks were added to their real totals. *Flagged anyway* is how often the same days were flagged with nothing added.

| Leak added | Found (balanced) | Flagged anyway |
|---|---|---|
| 60 L a day, 14 days | 58% | 36% |
| 120 L a day, 14 days | 94% | 27% |
| 200 L a day, 14 days | 82% | 15% |
| 400 L, one day | 82% | 0% |

| Sensitivity | Warnings per 100 days, nothing added |
|---|---|
| Fewer warnings | 4.1 |
| Balanced | 4.7 |
| More warnings | 8.5 |
| *First version of AquaWatch* | *7.0* |

Each leak was added at a different random date, which is why 200 L does not score above 120 L with only 33 homes. DAIAD has no record of leaks, so some of the warnings with nothing added may be real ones.

**Small leaks are barely visible in daily totals.** The overnight meter test is the answer to that, not a more sensitive setting.

## Forecasts, one to seven days ahead

### 33 real homes, last fifth of each home's year

| Method | Mean WAPE | Mean MAE (L) |
|---|---|---|
| Averages and models blended | **37.6%** | 87.3 |
| **Chosen by the app** | **37.9%** | 89.3 |
| Linear Regression | 38.2% | 89.1 |
| Combined average (default) | 39.1% | 91.3 |
| Moving average, 28 days | 40.1% | 93.0 |
| Moving average, 7 days | 40.5% | 95.3 |
| Same weekday average | 40.8% | 95.6 |
| Gradient Boosting | 41.2% | 94.8 |
| Random Forest | 41.6% | 94.7 |
| Historical average | 41.8% | 95.9 |

The first version of the app scored 38.5% on the same homes, so the gain is small. Daily use in real homes is hard to predict. **Weekly totals are steadier: 19.7% off on average** (32 homes; one used no water in the test weeks).

### Example data in the app

| Data | Method used | MAE | RMSE | WAPE | Best simple average, MAE |
|---|---|---|---|---|---|
| Real flat, Naples, 69 days | Averages and models blended | 44.3 L | 56.3 L | 47.7% | **39.3 L** |
| Synthetic family, 66 days | Gradient Boosting | **47.9 L** | 74.7 L | 12.1% | 50.9 L |

The first version used Random Forest on the Naples flat, with an MAE of 47.6 L. These test days had been seen before the selection rule changed, so treat that improvement with care. A seven-day average is still better there.

### 40 synthetic homes

The app's choices averaged 8.0% WAPE. The best single method, the same-weekday average, had 7.1%. These homes have a fixed weekly routine, which favours it.

## Leaks added to 40 synthetic homes

| Leak | Homes where it was found | Leak days flagged |
|---|---|---|
| About 60 L a day, 14 days | 60% | 30% |
| About 120 L a day, 14 days | 98% | 79% |
| About 200 L a day, 14 days | 100% | 98% |
| About 400 L or 900 L once | 100% | 100% |

The same homes without leaks gave 0.3 false warnings per 100 days. The real homes above show how optimistic that figure is.

## What is still not known

- How the daily check does against leaks confirmed by a plumber. The app lets users record what they found, and their exported files could answer this, with consent.
- How well any of this carries over to Indian homes with overhead tanks and intermittent supply. The real test homes are in Europe.
