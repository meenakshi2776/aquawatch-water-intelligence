# Model evaluation

Reproduce with `python scripts/evaluate_models.py`. Raw output: `data/evaluation/results.json`.

## Forecasts, one to seven days ahead

### Real flat (WEUSEDTO), test 19 Aug to 2 Nov 2020, 69 recorded days

| Method | MAE (L) | RMSE (L) | WAPE |
|---|---|---|---|
| Moving average, 7 days | **39.3** | 52.0 | 42.3% |
| Moving average, 28 days | 44.1 | 56.3 | 47.4% |
| Gradient Boosting | 46.4 | 59.1 | 49.8% |
| Linear Regression | 46.5 | 57.0 | 49.9% |
| Same weekday average | 46.8 | 60.7 | 50.3% |
| Historical average | 47.5 | 56.8 | 51.1% |
| Random Forest (chosen on validation) | 47.6 | 60.3 | 51.2% |

**The trained models did not help on the real data.** The method picked on validation data did worse on the test days than a seven-day average. One person's daily use is erratic, and there is an eight-month gap between the training and test campaigns. MAPE is not reported because some days are close to zero.

### Synthetic family of four, test 22 Sep to 26 Nov 2026, 66 days

| Method | MAE (L) | RMSE (L) | WAPE | MAPE |
|---|---|---|---|---|
| Random Forest | **44.8** | 72.0 | 11.3% | 10.8% |
| Linear Regression | 46.4 | 71.7 | 11.7% | 11.2% |
| Gradient Boosting (chosen on validation) | 47.9 | 74.7 | 12.1% | 11.8% |
| Same weekday average | 52.1 | 86.5 | 13.2% | 12.6% |
| Moving average, 28 days | 58.9 | 81.2 | 14.9% | 14.8% |
| Moving average, 7 days | 69.3 | 95.3 | 17.5% | 17.2% |
| Historical average | 70.4 | 88.7 | 17.8% | 18.7% |

### Forty other synthetic homes, mean WAPE

| Same weekday | Linear Regression | Gradient Boosting | Random Forest | 7-day average | 28-day average | Historical | Chosen by the app |
|---|---|---|---|---|---|---|---|
| 6.8% | 7.4% | 8.7% | 9.3% | 11.6% | 11.8% | 12.5% | 7.2% |

The same-weekday average wins here, partly because these homes were generated with a fixed weekly routine. The app chose it for 24 of the 40 homes. This is why simple methods always compete with the trained ones.

## Possible leak indicators

Leaks were added at random dates to 40 **synthetic** homes of two to six people, none used in the sample.

| Leak | Length | Homes where it was found | Leak days flagged | Median days to first warning |
|---|---|---|---|---|
| About 60 L a day | 14 days | 70% | 13% | 4 |
| About 120 L a day | 14 days | 95% | 67% | 2 |
| About 200 L a day | 14 days | 100% | 97% | 1 |
| About 400 L once | 1 day | 100% | 100% | 1 |
| About 900 L once | 1 day | 100% | 100% | 1 |

False warnings per 100 days on the same homes without leaks:

| Combined rule | Rolling average alone | Interquartile range alone | Isolation Forest alone |
|---|---|---|---|
| **1.3** | 5.0 | 3.8 | 1.1 |

At 1.3 false warnings per 100 days, roughly one home in six would get a chance warning in any 14 days, so part of the 70% for small leaks is luck.

On the real flat, a 300 L loss added to one day at a time was flagged in all 60 trials. That is a large loss for a home that uses 79 L a day. Without any added loss, 17 of 317 judged days were flagged. The dataset has no leak records, so it is not known whether any were real.

## What this does not show

- No test used confirmed leaks in real homes.
- The real data covers one person in one flat in Italy.
- Synthetic homes are tidier than real ones, so real false warning rates are likely to be higher.
