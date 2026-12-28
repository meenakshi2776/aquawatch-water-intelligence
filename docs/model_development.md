# Model development

## Possible leak indicators

Each day is compared with up to 28 recent normal days, never including the day itself or later days.

1. **Rolling average and deviation:** above the mean by more than 2.5 standard deviations.
2. **Interquartile range:** above the third quartile by more than 1.5 times the range.
3. **Isolation Forest**, from 60 days: uses the ratio to the local median, the change from the previous day and the three-day ratio. It is fitted on the whole history, so it is a look-back check and never decides alone.
4. **Seven-day average:** the last week is at least 18% above the weeks before it, by more than three standard errors, with at least six high days. This catches slow leaks.

A day is flagged when two of the first three agree and the rise is at least 20% and 20 litres, or when the seven-day check fires.

- **Flagged days are kept out of the baseline**, so a leak cannot hide itself. After 21 flagged days in a row the new level becomes normal.
- **Occupants matter.** When every day has a number of occupants, use per person is compared, so recorded guests do not trigger warnings.
- **At least 14 normal days** are needed before any day is judged.

Risk is *High* at 80% above expected, at 40% for three days, or after seven flagged days in a row. It is *Elevated* at 40%, after three days, or when three checks agree. Otherwise it is *Watch*.

**Hourly data:** water flowing in every hour for 24 hours or more is reported as continuous flow.

## Forecasting

| History | What happens |
|---|---|
| Under 7 days | No forecast |
| 7 to 27 days | Average of recorded days, with no accuracy claim |
| 28 to 89 days | Four simple averages compared |
| 90 days or more | Linear Regression, Random Forest and Gradient Boosting join |

Each training row is a pair: the day a forecast is made, and a step of 1 to 7 days ahead. One model covers all steps, so predictions are never fed back in. Features are the last value, 7 and 28 day averages, 28 day deviation, the average of the last four same weekdays, the step, and the weekday.

**Preventing data leakage:** features use only days up to the forecast date. A test changes all later values and confirms the features stay the same. Training rows are dropped if their target falls in the period being scored.

**Choosing a method:** the last 20% of days is the test period and the 20% before it is for validation. The method with the lowest validation MAE is used, and a trained model must beat the best simple average by 2%. The final model is then refitted on all data.

**Range:** the shaded band is the size that 80% of test errors stayed within.
