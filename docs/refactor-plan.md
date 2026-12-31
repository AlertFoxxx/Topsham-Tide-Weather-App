# Refactoring plan: Topsham Tides & Weather

Agreed 30 December 2026. The main file keeps the name `topsham_tides_weather.py` and is saved as `main.py` on the Presto. Modules go in `/lib`.

## Progress
1. `lib/config.py`: done, working on the Presto.
2. `lib/storage.py`: done, working on the Presto (app 1.1.1).
3. `tides.py`: next. Calculations only, no HTTP, testable with supplied data.
4. `boat.py`: self-contained geometry.
5. Reassess whether to split further.

## Version 1.1.3 (awaiting a test on the Presto)
Failed sensors are reported and not logged; missing weather code and wind direction show as unknown; more weather codes; future-dated overflow end times are not counted as recent (15 minutes allowed); one damaged line in cabin.csv no longer stops the history restore.

## Rules
- Pass objects to functions rather than importing mutable globals from the main file.
- Keep a copy of the working version before each step; one small change at a time.
- No bug fixes or speed-ups in a refactoring step.
- Check each step on the actual Presto.
- `boat_timing.py` expects the boat code in the main file, so update it at step 4.
