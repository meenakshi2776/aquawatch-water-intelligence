# Data processing

## Upload checks

Files are read as text, so checks see exactly what was typed. Every issue shows its row number, the problem and what happens.

| Check | Result |
|---|---|
| Missing `date` or `consumption` column, repeated column, empty file | Import stops with an explanation |
| Date missing, impossible, in the future or before 1990 | Row left out |
| Consumption not a number, negative or infinite | Row left out |
| Unit not litres or kilolitres | Row left out |
| Consumption empty | User chooses: leave out, or fill with the median and mark as estimated |
| Same date, same value | One copy kept |
| Same date, different values | User chooses: first, last or sum |
| Bad meter reading or occupants | Row kept, value left blank |
| More than 20 times the typical day | Kept, with a warning about a possible unit mistake |
| Meter reading lower than the day before | Kept, with a warning |
| Dates that could be day-first or month-first | Warning to check the preview |

Nothing is imported until the user has seen the issues and the preview. The cleaned file can be downloaded and imported again without loss.

## Meter readings

When readings are several days apart, the use is spread evenly and each day is noted as an average. Averaged days hide short spikes, and the app says so.

## Gaps

A day with no record stays missing. It is never treated as zero. Averages are per recorded day, and months are compared by average daily use.
