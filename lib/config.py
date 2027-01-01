# Settings for Topsham Tides & Weather. Version 1.3.0
# Copy this file into the lib folder on the Presto.
# Only fixed settings belong here, not anything the app changes while running.

# --- LOCATION, GAUGES, TIDES, TIMINGS ---
LAT = 50.6803
LON = -3.4646
EXMOUTH_MEASURE_ID = "45127-level-tidal_level-i-15_min-mAOD"  # Exmouth Gauge
TOPSHAM_MEASURE_ID = "45180-level-stage-i-15_min-mAOD"        # River Exe at Topsham
# High water only: minutes after Exmouth = BASE - PER_M x Exmouth flood range (m).
# Fitted to 2026 gauge data; outside these ranges the fixed lag above is used.
HW_LAG_BASE_MIN = 18.585
HW_LAG_PER_M = 4.767
HW_RANGE_MIN_M = 1.0
HW_RANGE_MAX_M = 4.5
# Used when no flood range can be measured. First the last good one, if recent:
HW_RANGE_KEEP_SECS = 25 * 3600     # About two tides; older is no better than below
# ...otherwise the median of 554 Exmouth flood ranges, 1 January to 27 December
# 2026 (EA gauge 45127). Gives a lag of about 4 minutes.
HW_FALLBACK_RANGE_M = 3.07
EXMOUTH_CD_OFFSET = 1.83       # Exmouth: AECOM (2024), quoting ATT 2023
TOPSHAM_CD_OFFSET = 1.75       # Topsham: Admiralty Chart 2290 tidal levels table
FLAT_READINGS = 4              # 45180 unchanged over this many readings (45 min)...
FLAT_SPREAD_M = 0.015          # ...to within 1cm...
FLAT_EXM_MOVE_M = 0.25         # ...while Exmouth moves, or is well above or below
FLAT_MAX_CD = 3.2              # Never treat a level above this as cut off
TIDAL_CYCLE_SECS = 44714       # Mean semi-diurnal tidal period (12h 25m 14s)
HALF_CYCLE_SECS = 22357        # Mean flood/ebb duration (~6h 12m 37s)

# Predicted Exmouth HW times (lib/hw_table.py)
HARMONIC_ANCHOR_TIDES = 2          # An observed HW corrects this many tides after it
HARMONIC_MATCH_SECS = 90 * 60      # Further than this from a prediction: not used
STALE_GAUGE_SECS = 45 * 60     # Treat 45180 as offline if reading > 45m old
UPDATE_INTERVAL_MS = 15 * 60 * 1000  # Check web APIs every 15 minutes
INSHORE_INTERVAL_SECS = 60 * 60      # ...but the inshore forecast only hourly
FETCH_TIMEOUT_SECS = 10        # Per request; raise if the EA API often times out
EA_HTTPS_TIMEOUT_SECS = 4      # Gauges only: give up on https sooner, then try http
WIFI_COUNTRY = "GB"
WIFI_TIMEOUT_SECS = 15         # Per saved network
TURN_WINDOW = 4                # Readings each side (1h) needed to confirm HW/LW
TURN_MIN_M = 0.05              # Minimum rise/fall within that window
MAX_EXTRAPOLATE_SECS = 24 * 3600  # No countdown from readings older than this
SPRING_LAG_DAYS = 1.5          # Spring tides follow new and full Moon by about this
# Half the difference between mean spring and mean neap heights (4.6/3.4m HW,
# 1.7/0.5m LW): how far HW and LW heights move over the spring-neap cycle
SPRING_SWING_M = 0.6
SENSOR_INTERVAL_MS = 2000            # Poll BME280 & IMU every 2 seconds
MOTION_INTERVAL_MS = 1000            # Faster while the Sensors page is showing
PAD_RETRY_MS = 2000                # How soon to reconnect a joypad that dropped out
BOAT_INTERVAL_MS = 150             # ...and faster still for the moving boat
BOAT_PARTIAL_UPDATE = True         # Send only the boat card; False if it tears
HEEL_SIGN = -1                     # Swap (1 or -1) if Port and Starboard are reversed
PITCH_SIGN = 1                     # Swap (1 or -1) if bow up and down are reversed
ACCEL_LSB_PER_G = 16384.0            # LSM6DS3 raw counts (driver default +/-2g)
GYRO_DPS_PER_LSB = 0.00875           # (driver default +/-245 deg/s)

# --- STORM OVERFLOWS (South West Water open data, CC BY 4.0) ---
SWW_URL = ("https://services-eu1.arcgis.com/OMdMOtfhATJPcHe3/arcgis/rest/services/"
           "NEH_outlets_PROD/FeatureServer/0/query")
SWW_AREA = "-3.56,50.59,-3.36,50.73"  # West,South,East,North: Exeter to Exmouth
# Only count overflows into these waters (whole words in the watercourse name)
SWW_WATERS = ("EXE", "CLYST", "KENN")  # Exe & estuary, plus tributaries joining it
TOPSHAM_QUAY_LAT = 50.6809
TOPSHAM_QUAY_LON = -3.4647
SWW_RECENT_SECS = 48 * 3600
SWW_HISTORY_SECS = 7 * 24 * 3600      # Discharge history kept on the SD card
ROWS_PER_PAGE = 5
CABIN_LOG_SECS = 10 * 60       # How often the BME280 pressure is recorded
CABIN_PRES_OFFSET = 0.0        # hPa added to the sensor, to calibrate it
SWW_STALE_SECS = 60 * 60              # Flag our copy if not refreshed for an hour

# --- SWIPE & NIGHT-VISION SETTINGS ---
NIGHT_LUX_ON = 0.2             # Red night mode below this (complete darkness)
NIGHT_LUX_OFF = 1.0            # Back to day colours above this
FULL_LIGHT_LUX = 200.0         # Full brightness at or above this
MIN_BACKLIGHT = 0.15           # Darkness (screen asleep at night)
NIGHT_WAKE_BACKLIGHT = 0.35
NIGHT_WAKE_TIMEOUT_MS = 30000
SWIPE_MIN_PX = 65              # Minimum horizontal drag in pixels to change page

# Point at sea off Exmouth used for the inshore forecast
SEA_LAT = 50.56
SEA_LON = -3.34
WIND_UNITS = ("kt", "mph", "kph", "Bft")

# --- BOAT MODEL ---
SAIL_NUMBER = "273"              # Digits only, shown halfway up the mainsail
