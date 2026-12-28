# Model development

## Possible leak indicators

Each day is compared with up to 28 recent normal days, never including the day itself or later days. The usual difference between weekdays is learned from the last 56 normal days and removed first, so laundry day is not a warning.

1. **Rolling average and deviation:** above the mean by more than 3.5 standard deviations.
2. **Interquartile range:** above the third quartile by more than 2.5 times the range.
3. **Isolation Forest**, from 60 days: uses the ratio to the local median, the change from the previous day and the three-day ratio. It is fitted on the whole history, so it is a look-back check and never decides alone.
4. **Seven-day average:** the last week is at least 18% above the weeks before it, by more than three standard errors, with at least six high days.
5. **Slow rise:** the last week is at least 8% above the previous 56 normal days, by more than four standard errors, with six of seven days above average. The error allows for one day resembling the next. This is for small constant leaks.

A day is flagged when two of the first three agree and the rise is at least 20% and 20 litres, or when the seven-day or slow-rise check fires.

- **Flagged days are kept out of the baseline**, so a leak cannot hide itself. After 21 flagged days in a row the new level becomes normal.
- **Occupants matter.** When every day has a number of occupants, use per person is compared, so recorded guests do not trigger warnings.
- **What the user finds is used.** Days marked *Not a leak* join the baseline. Days marked *Leak* stay out of it.
- **Sensitivity** has three levels. *Fewer warnings* and *More warnings* move the limits above.
- **At least 14 normal days** are needed before any day is judged.

Risk is *High* at 80% above expected, at 40% for three days, or after seven flagged days in a row. It is *Elevated* at 40%, after three days, or when three checks agree. Otherwise it is *Watch*.

**Hourly data:** water flowing in every hour for 24 hours or more is reported as continuous flow. If water stops for only one hour on two or more full days, the app suggests a possible drip.

**Overnight meter test:** two readings with no use in between give the leak rate directly. After 7 hours, a meter that shows single litres reveals a leak of about 0.14 L an hour.

## How the settings were chosen

The first version was tuned on nothing but judgement and tested on synthetic homes. On real homes it gave far more warnings than the synthetic test suggested. The current settings were chosen on 30 real homes and 24 synthetic ones, then frozen and scored on 33 other real homes and 40 other synthetic ones.

## Forecasting

| History | What happens |
|---|---|
| Under 7 days | No forecast |
| 7 to 27 days | Average of recorded days, with no accuracy claim |
| 28 to 89 days | Five simple averages compared |
| 90 days or more | Linear Regression, Random Forest, Gradient Boosting and a blend join |

Each training row is a pair: the day a forecast is made, and a step of 1 to 7 days ahead. One model covers all steps, so predictions are never fed back in. Features are the last value, 7 and 28 day averages, 28 day deviation, the average of the last four same weekdays, the step, and the weekday.

**Preventing data leakage:** features use only days up to the forecast date. A test changes all later values and confirms the features stay the same. Training rows are dropped if their target falls in the period being scored.

**Choosing a method:** the last 20% of days is the test period and the 20% before it is for validation. The default is the mean of the 28-day and same-weekday averages. The method with the lowest validation MAE replaces it only if it is at least 2% better and the gain, averaged by week, is larger than one standard error. The final model is then refitted on all data.

**Range:** the shaded band is the size that 80% of test errors stayed within.
