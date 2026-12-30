# Exmouth to Topsham high-water calibration, 1.0.0

30 December 2026. Data: Environment Agency archive, 1 January to 27 December 2026 (25 July, 16 August and 20 August missing). 554 matched high waters, Exmouth flood range 1.29 to 4.06 m. High-water time taken from a curve fitted to the readings either side of the peak.

## Findings
- Median Topsham lag is 3.7 minutes, not the app's 25.
- `lag = 18.58477 - 4.76666 * range` (minutes, range in metres): median error 1.8 min, 90% within 6.3 min. A fixed 25 minutes has a median error of 21 min.
- A higher river level at Trews Weir shortens the lag (median 4.6 min when low, 1.0 min when high). Adding it barely improves predictions.
- Topsham high water is about 0.09 m higher than Exmouth in mAOD.
- The peak test in `topsham_hw_update.py` finds 87% of high waters at 0.20 m prominence (53% below 2.5 m range) and 100% at 0.05 m.
- The app's next Exmouth high water (last + 12h25m) has a median error of 11 min, 90% within 25 min.

## Limits
One year of data; no independent year tested. Covers high water only. Not for navigation.

## Status
Not yet in the app.
