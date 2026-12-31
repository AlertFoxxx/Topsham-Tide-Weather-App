# Refactoring plan: Topsham Tides & Weather

Agreed 30 December 2026. The main file keeps the name `topsham_tides_weather.py` and is saved as `main.py` on the Presto. Modules go in `/lib`.

## Progress
1. `lib/config.py`: done, working on the Presto.
2. `lib/storage.py`: done, working on the Presto (app 1.1.1).
3. `lib/tides.py`: done, working on the Presto (app 1.1.4).
4. `boat.py`: self-contained geometry.
5. Reassess whether to split further.

## Version 1.2.0 (working on the Presto, 31 December 2026)
The 25 minute lag is gone. HW fallback: measured flood range, then the last good one (up to 25 hours), then 3.07 m. Topsham page shows Exmouth's LW, labelled. `FLAT_MAX_CD` lowered from 3.5 to 3.2.

## Version 1.1.3 (working on the Presto)
Failed sensors are reported and not logged; missing weather code and wind direction show as unknown; more weather codes; future-dated overflow end times are not counted as recent (15 minutes allowed); one damaged line in cabin.csv no longer stops the history restore.

## Rules
- Pass objects to functions rather than importing mutable globals from the main file.
- Keep a copy of the working version before each step; one small change at a time.
- No bug fixes or speed-ups in a refactoring step.
- Check each step on the actual Presto.
- `boat_timing.py` expects the boat code in the main file, so update it at step 4.
