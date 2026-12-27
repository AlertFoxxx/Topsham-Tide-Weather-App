# ICON monitoring
# NAME Topsham Weather & Tides
# DESC Weather & Tides App for Topsham on the Exe Estuary

from presto import Presto

# Start the display first and blank it, so boot-up noise is not left showing
presto = Presto(full_res=True)
display = presto.display
presto.set_backlight(0)
display.set_pen(display.create_pen(0, 0, 0))
display.clear()
presto.update()

import gc
import json
import math
import os
import time
import network
import ntptime
import requests
from machine import I2C, SPI, Pin

# Built-in Pimoroni sensor drivers
try:
    from breakout_bme280 import BreakoutBME280
except ImportError:
    BreakoutBME280 = None

try:
    from breakout_ltr559 import BreakoutLTR559
except ImportError:
    BreakoutLTR559 = None

try:
    from lsm6ds3 import LSM6DS3
except ImportError:
    LSM6DS3 = None

try:
    from qwstpad import QwSTPad
except ImportError:
    QwSTPad = None

try:
    import sdcard
except ImportError:
    sdcard = None

# --- CONFIGURATION ---
LAT = 50.6803
LON = -3.4646
EXMOUTH_MEASURE_ID = "45127-level-tidal_level-i-15_min-mAOD"  # Exmouth Gauge
TOPSHAM_MEASURE_ID = "45180-level-stage-i-15_min-mAOD"        # River Exe at Topsham
TOPSHAM_LAG_MINS = 25          # +25 min river lag from Exmouth to Topsham
EXMOUTH_CD_OFFSET = 1.98       # +1.98 m ODN to Exmouth Chart Datum
TOPSHAM_CD_OFFSET = 1.83       # +1.83 m ODN to Topsham Chart Datum
TOPSHAM_MIN_CD = 2.72          # 45180 bottoms out here; ignore readings this low
TIDAL_CYCLE_SECS = 44714       # Mean semi-diurnal tidal period (12h 25m 14s)
HALF_CYCLE_SECS = 22357        # Mean flood/ebb duration (~6h 12m 37s)
SLACK_WINDOW_SECS = 20 * 60    # +/- 20 minutes around HW and LW
STALE_GAUGE_SECS = 45 * 60     # Treat 45180 as offline if reading > 45m old
UPDATE_INTERVAL_MS = 15 * 60 * 1000  # Refresh web APIs every 15 minutes
FETCH_TIMEOUT_SECS = 10        # Per request; raise if the EA API often times out
TURN_WINDOW = 4                # Readings each side (1h) needed to confirm HW/LW
TURN_MIN_M = 0.05              # Minimum rise/fall within that window
MAX_EXTRAPOLATE_SECS = 24 * 3600  # No countdown from readings older than this
SENSOR_INTERVAL_MS = 2000            # Poll BME280 & IMU every 2 seconds
MOTION_INTERVAL_MS = 1000            # Faster while the Sensors page is showing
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
# Some MicroPython builds count time from 2000 instead of 1970
UNIX_OFFSET = 946684800 if time.gmtime(0)[0] == 2000 else 0

# --- HAND-WAVE, SWIPE & NIGHT-VISION SETTINGS ---
PROX_WAKE_DELTA = 15           # Rise above the resting reading that counts as a wave
NIGHT_LUX_ON = 0.2             # Red night mode below this (complete darkness)
NIGHT_LUX_OFF = 1.0            # Back to day colours above this
FULL_LIGHT_LUX = 200.0         # Full brightness at or above this
MIN_BACKLIGHT = 0.06           # Darkness, or dimmed by a hand wave
NIGHT_WAKE_BACKLIGHT = 0.35
NIGHT_WAKE_TIMEOUT_MS = 30000
SWIPE_MIN_PX = 65              # Minimum horizontal drag in pixels to change page

PAGES = ["EXMOUTH MARINA", "TOPSHAM", "WEATHER", "FORECAST", "WATER QUALITY", "SENSORS"]
PAGE_WEATHER, PAGE_FORECAST, PAGE_WATER, PAGE_SENSORS = 2, 3, 4, 5
# Point at sea off Exmouth used for the inshore forecast
SEA_LAT = 50.56
SEA_LON = -3.34
WIND_UNITS = ("kt", "mph", "kph", "Bft")

# --- HARDWARE INIT ---
touch = presto.touch
WIDTH, HEIGHT = display.get_bounds()  # 480 x 480

# --- MULTI-SENSOR STICK INIT (Qw/ST I2C) ---
i2c = I2C()
bme = None
ltr = None
lsm = None

if BreakoutBME280:
    try:
        bme = BreakoutBME280(i2c)
    except Exception:
        bme = None

if BreakoutLTR559:
    try:
        ltr = BreakoutLTR559(i2c)
        ltr.proximity_led(100, 100, 100, 15)   # 100mA, 100% duty, 100Hz, 15 pulses
        ltr.proximity_measurement_rate(50)
    except Exception:
        ltr = None

if LSM6DS3:
    try:
        lsm = LSM6DS3(i2c)
    except Exception:
        lsm = None

# --- DAYTIME COLOUR PALETTE ---
DAY_PALETTE = {
    "red_dark": display.create_pen(190, 20, 20),
    "red_light": display.create_pen(255, 160, 160),
    "bg": display.create_pen(12, 18, 28),
    "card": display.create_pen(24, 34, 48),
    "card_alt": display.create_pen(32, 46, 64),
    "primary": display.create_pen(245, 248, 252),
    "muted": display.create_pen(140, 160, 185),
    "accent": display.create_pen(56, 189, 248),     # Blue for live tide data
    "yellow": display.create_pen(250, 204, 21),     # Yellow for Exmouth-predicted tide
    "amber": display.create_pen(245, 158, 11),
    "green": display.create_pen(34, 197, 94),
    "purple": display.create_pen(192, 132, 252),
    "purple_bg": display.create_pen(54, 24, 88),
    "alert": display.create_pen(239, 68, 68),
}

# --- SLACK WATER PURPLE PALETTE (DAYLIGHT) ---
SLACK_PALETTE = {
    "red_dark": display.create_pen(190, 20, 20),
    "red_light": display.create_pen(255, 160, 160),
    "bg": display.create_pen(22, 12, 38),
    "card": display.create_pen(38, 20, 64),
    "card_alt": display.create_pen(58, 30, 96),
    "primary": display.create_pen(248, 244, 255),
    "muted": display.create_pen(186, 160, 224),
    "accent": display.create_pen(56, 189, 248),     # Keep live Topsham 45180 blue
    "yellow": display.create_pen(250, 204, 21),     # Keep predicted tide yellow
    "amber": display.create_pen(216, 180, 254),
    "green": display.create_pen(192, 132, 252),
    "purple": display.create_pen(216, 180, 254),
    "purple_bg": display.create_pen(76, 36, 124),
    "alert": display.create_pen(244, 114, 182),
}

# --- MARINE RED NIGHT-VISION PALETTE ---
NIGHT_PALETTE = {
    "red_dark": display.create_pen(125, 8, 8),
    "red_light": display.create_pen(255, 140, 130),
    "bg": display.create_pen(0, 0, 0),
    "card": display.create_pen(18, 2, 2),
    "card_alt": display.create_pen(36, 4, 4),
    "primary": display.create_pen(235, 35, 35),
    "muted": display.create_pen(145, 22, 22),
    "accent": display.create_pen(255, 65, 45),
    "yellow": display.create_pen(210, 95, 20),      # Dim amber-red in night vision
    "amber": display.create_pen(210, 45, 20),
    "green": display.create_pen(195, 30, 30),
    "purple": display.create_pen(255, 50, 90),
    "purple_bg": display.create_pen(42, 4, 14),
    "alert": display.create_pen(255, 80, 50),
}

# --- TOUCH AREAS (x, y, w, h) ---
AREA_CALIBRATE = (320, 66, 130, 34)    # Sensors page
AREA_WIND = (20, 156, 215, 104)      # Weather page: tap to change units
AREA_PREV = (0, 424, 155, 56)
AREA_NEXT = (325, 424, 155, 56)


# --- TIDE GAUGE STATIONS ---
class Station:
    def __init__(self, measure_id, cd_offset, number, min_cd=None):
        self.measure_id = measure_id
        self.cd_offset = cd_offset
        self.min_cd = min_cd
        self.number = number
        self.label = "EA Station %s (+%.2fm CD)" % (number, cd_offset)
        self.odn = None
        self.cd = None
        self.trend = "STEADY"
        self.latest_ep = None
        self.hist_cd = []       # List of (epoch, chart_datum_m)
        self.hw_epoch = None
        self.lw_epoch = None
        self.status = "Syncing %s..." % number

    def age_secs(self):
        return age_of(self.latest_ep)

    def is_fresh(self):
        age = self.age_secs()
        return self.cd is not None and age is not None and age <= STALE_GAUGE_SECS

    def usable(self, cd):
        """False for readings at the gauge's minimum (with rounding margin)."""
        return self.min_cd is None or cd > self.min_cd + 0.005

    def is_live(self):
        """Recent and above the minimum, so safe to show as current height."""
        return self.is_fresh() and self.usable(self.cd)


ex = Station(EXMOUTH_MEASURE_ID, EXMOUTH_CD_OFFSET, "45127")
tq = Station(TOPSHAM_MEASURE_ID, TOPSHAM_CD_OFFSET, "45180", TOPSHAM_MIN_CD)

# --- APP STATE ---
state = {
    "page_idx": 0,  # See PAGES
    # Weather
    "temp_c": None,
    "wind_kts": None,
    "gust_kts": None,
    "wind_dir": 0,
    "weather_desc": "Loading...",
    "pressure": None,
    # Sensors
    "in_temp": None,
    "in_pres": None,
    "in_hum": None,
    "lux": None,
    "prox": 0,
    "prox_base": None,   # Resting proximity reading
    "hand_since": 0,
    "acc": (0.0, 0.0, 1.0),
    "gyro": (0.0, 0.0, 0.0),
    "cal": [0.0, 0.0, 0.0],   # Heel, pitch and yaw-rate readings treated as zero
    "gravity": None,          # Smoothed acceleration, to separate out movement
    "motion": (0.0, 0.0, 0.0),
    "pitch": 0.0,
    "roll": 0.0,
    # System
    "night_mode": False,
    "auto_night": False,      # What the light sensor says
    "night_override": None,   # Set by pad B until the room light changes
    "screen_dimmed": False,
    "last_wave_ms": 0,
    "hand_present": False,
    "backlight": 0.8,
    "wind_unit": "kt",
    # Inshore forecast rows: [epoch, knots, deg, gust, code, visibility_m, wave_m]
    "inshore": [],
    "inshore_checked": None,
    "leds_on": True,
    "syncing": False,
    "clock_ok": False,
    "slack": False,
    # Storm overflows
    "so_total": 0,
    "so_offline": 0,
    "so_active": [],    # List of (start_epoch, watercourse, distance, side)
    "so_recent": [],    # List of (end_epoch, watercourse, distance, side)
    "so_checked": None,
    "so_history": [],   # Past 7 days: [monitor_id, start, end, name, distance]
    "so_scroll": 0,
    "wx_checked": None,
    "baro": [],         # Past 24h: [epoch, sea-level hPa]
    "cabin_baro": [],   # Past 24h: [epoch, sensor hPa]
    "logged": {},       # Newest gauge reading written to the log, per station
    "so_status": "Syncing overflows...",
}

WMO_CODES = {
    0: "Clear Sky", 1: "Mainly Clear", 2: "Partly Cloudy", 3: "Overcast",
    45: "Fog", 48: "Rime Fog", 51: "Light Drizzle", 53: "Drizzle",
    55: "Heavy Drizzle", 61: "Light Rain", 63: "Rain", 65: "Heavy Rain",
    71: "Light Snow", 73: "Snow", 75: "Heavy Snow", 80: "Rain Showers",
    81: "Mod. Showers", 82: "Heavy Showers", 95: "Thunderstorm",
}


def shifted(ep, secs):
    return None if ep is None else ep + secs


def topsham_turning_points():
    """HW from 45180 if recent; LW from Exmouth, as 45180 bottoms out."""
    lag = TOPSHAM_LAG_MINS * 60
    hw = shifted(ex.hw_epoch, lag)
    if tq.is_fresh() and tq.hw_epoch is not None:
        hw = tq.hw_epoch
    return hw, shifted(ex.lw_epoch, lag)


def topsham_trend():
    if tq.is_live() and tq.trend is not None:
        return tq.trend
    return ex.trend if ex.is_fresh() else "STEADY"


def topsham_predicted():
    """Exmouth 45127 readings shifted +25m onto Topsham Chart Datum."""
    lag = TOPSHAM_LAG_MINS * 60
    adjust = TOPSHAM_CD_OFFSET - EXMOUTH_CD_OFFSET
    return [(ep + lag, cd + adjust) for (ep, cd) in ex.hist_cd]


def is_ex_slack():
    age = ex.age_secs()
    if age is None or age > MAX_EXTRAPOLATE_SECS:
        return False
    return check_slack_window(ex.hw_epoch, ex.lw_epoch)


def is_tq_slack():
    age = ex.age_secs()
    if not tq.is_fresh() and (age is None or age > MAX_EXTRAPOLATE_SECS):
        return False
    return check_slack_window(*topsham_turning_points())


def is_currently_slack():
    if state["page_idx"] == 1:
        return is_tq_slack()
    return is_ex_slack() or is_tq_slack()


def get_pal():
    if state["night_mode"]:
        return NIGHT_PALETTE
    if state["page_idx"] in (0, 1) and is_currently_slack():
        return SLACK_PALETTE
    return DAY_PALETTE


def iso_to_epoch(iso_str):
    try:
        return time.mktime((
            int(iso_str[0:4]), int(iso_str[5:7]), int(iso_str[8:10]),
            int(iso_str[11:13]), int(iso_str[14:16]), int(iso_str[17:19]), 0, 0
        ))
    except Exception:
        return None


def _last_sunday_0100_utc(year, month):
    # Find last day of month (March=31, October=31), walk back to Sunday (tm_wday == 6)
    for day in range(31, 24, -1):
        ep = time.mktime((year, month, day, 1, 0, 0, 0, 0))
        if time.gmtime(ep)[6] == 6:
            return ep
    return time.mktime((year, month, 31, 1, 0, 0, 0, 0))


def uk_tz_offset_and_label(utc_ep):
    """Returns (offset_secs, 'BST' or 'Z') for a given UTC epoch."""
    year = time.gmtime(int(utc_ep))[0]
    bst_start = _last_sunday_0100_utc(year, 3)
    bst_end = _last_sunday_0100_utc(year, 10)
    if bst_start <= utc_ep < bst_end:
        return 3600, "BST"
    return 0, "Z"


def epoch_to_uk_time_str(ep):
    """Formats a UTC epoch as 'HH:MM BST' in summer or 'HH:MM Z' in winter."""
    if ep is None:
        return "--:-- Z"
    offset_secs, tz_lbl = uk_tz_offset_and_label(ep)
    t = time.gmtime(int(ep + offset_secs))
    return f"{t[3]:02d}:{t[4]:02d} {tz_lbl}"


def age_str(secs):
    if secs < 3600:
        return "%dm" % (secs // 60)
    if secs < 48 * 3600:
        return "%dh%02dm" % (secs // 3600, (secs % 3600) // 60)
    return "%dd" % (secs // 86400)


def clock_valid():
    """False after a power cut until the time has been fetched."""
    return state["clock_ok"] or time.gmtime()[0] >= 2026


def sun_times(now_ep):
    """Sunrise and sunset (UTC epochs) at Topsham Quay for today's UK date.

    NOAA's short solar formula, good to a minute or two, with no network needed.
    """
    local = time.gmtime(int(now_ep + uk_tz_offset_and_label(now_ep)[0]))
    midnight = time.mktime((local[0], local[1], local[2], 0, 0, 0, 0, 0))
    g = 2 * math.pi / 365 * (local[7] - 1)
    eq_mins = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                        - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g)
            - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
            - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    lat = math.radians(TOPSHAM_QUAY_LAT)
    hour_angle = math.degrees(math.acos(
        math.cos(math.radians(90.833)) / (math.cos(lat) * math.cos(decl))
        - math.tan(lat) * math.tan(decl)))
    return tuple(midnight + int((720 - 4 * (TOPSHAM_QUAY_LON + angle) - eq_mins) * 60)
                 for angle in (hour_angle, -hour_angle))


def deg_to_compass(deg):
    dirs = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
            "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    return dirs[int((deg + 11.25) / 22.5) % 16]


def check_slack_window(hw_ep, lw_ep):
    now_ep = time.time()
    for target_ep in (hw_ep, lw_ep):
        if target_ep is not None:
            for shift in (-TIDAL_CYCLE_SECS, 0, TIDAL_CYCLE_SECS):
                if abs((target_ep + shift) - now_ep) <= SLACK_WINDOW_SECS:
                    return True
    return False


def refresh_slack_flags():
    now_slack = is_ex_slack() or is_tq_slack()
    if state["slack"] != now_slack:
        state["slack"] = now_slack
        set_tide_leds()


def set_tide_leds():
    if not state["leds_on"]:
        for i in range(7):
            presto.set_led_rgb(i, 0, 0, 0)
        return

    if state["night_mode"]:
        red_val = 10 if state["screen_dimmed"] else 45
        for i in range(7):
            presto.set_led_rgb(i, red_val, 0, 0)
        return

    scale = 0.08 if state["screen_dimmed"] else 1.0
    if is_currently_slack():
        r, g, b = 175, 55, 255  # Purple for Slack Water (+/- 20m HW & LW)
    else:
        if state["page_idx"] == 1:
            trend = topsham_trend()
        else:
            trend = ex.trend if ex.is_fresh() else "STEADY"
        if trend == "FLOODING":
            r, g, b = 0, 140, 255
        elif trend == "EBBING":
            r, g, b = 255, 130, 0
        else:
            r, g, b = 0, 200, 110

    r = int(r * scale)
    g = int(g * scale)
    b = int(b * scale)
    for i in range(7):
        presto.set_led_rgb(i, r, g, b)


def update_night_and_backlight(now_ms):
    lux = state["lux"]
    prev_night = state["night_mode"]

    if lux is not None:
        dark = state["auto_night"]
        if not dark and lux < NIGHT_LUX_ON:
            dark = True
        elif dark and lux > NIGHT_LUX_OFF:
            dark = False
        if dark != state["auto_night"]:
            state["auto_night"] = dark
            state["night_override"] = None   # Light changed: back to automatic
            state["screen_dimmed"] = dark    # At night start dimmed

    override = state["night_override"]
    state["night_mode"] = state["auto_night"] if override is None else override

    is_night = state["night_mode"]

    if is_night and not state["screen_dimmed"] and state["last_wave_ms"] > 0:
        if elapsed_over(now_ms, state["last_wave_ms"], NIGHT_WAKE_TIMEOUT_MS):
            state["screen_dimmed"] = True
            set_tide_leds()

    if state["screen_dimmed"]:
        target = MIN_BACKLIGHT
    elif is_night:
        target = NIGHT_WAKE_BACKLIGHT
    elif lux is not None:
        # Square-root curve keeps the screen readable in ordinary room light
        level = math.sqrt(min(1.0, max(0.0, lux / FULL_LIGHT_LUX)))
        target = MIN_BACKLIGHT + (1.0 - MIN_BACKLIGHT) * level
    else:
        target = 0.85

    if state["night_override"] is False and not state["screen_dimmed"]:
        target = max(target, 0.5)    # Day mode chosen in the dark: stay readable

    if abs(target - state["backlight"]) > 0.005:
        state["backlight"] = target
        presto.set_backlight(target)

    if prev_night != state["night_mode"]:
        set_tide_leds()
        return True
    return False


def wake_screen(now_ms):
    was_dimmed = state["screen_dimmed"]
    state["screen_dimmed"] = False
    state["last_wave_ms"] = now_ms
    update_night_and_backlight(now_ms)
    if was_dimmed:
        set_tide_leds()


def elapsed_over(now_ms, then_ms, limit_ms):
    """True once limit_ms has passed; safe when ticks_ms() wraps."""
    return not 0 <= time.ticks_diff(now_ms, then_ms) <= limit_ms


def poll_proximity_wave(now_ms):
    """Wake the screen when something comes near the sensor. Never dims it."""
    if not ltr:
        return False
    try:
        reading = ltr.get_reading()
        if reading is None:
            return False
        state["lux"] = reading[BreakoutLTR559.LUX]
        prox = state["prox"] = reading[BreakoutLTR559.PROXIMITY]
    except Exception:
        return False

    base = state["prox_base"]
    if base is None or prox < base:
        state["prox_base"] = prox
        state["hand_present"] = False
        return False

    rise = prox - base
    if not state["hand_present"]:
        if rise >= PROX_WAKE_DELTA:
            state["hand_present"] = True
            state["hand_since"] = now_ms
            was_dimmed = state["screen_dimmed"]
            wake_screen(now_ms)
            return was_dimmed
        state["prox_base"] = base + rise * 0.02     # Follow slow drift
    elif rise < PROX_WAKE_DELTA / 2:
        state["hand_present"] = False
    elif elapsed_over(now_ms, state["hand_since"], 10000):
        state["prox_base"] = prox                   # Something left in front
        state["hand_present"] = False
    return False


def draw_status(msg):
    pal = get_pal()
    display.set_pen(pal["bg"])
    display.clear()
    display.set_pen(pal["primary"])
    display.set_font("bitmap8")
    display.text("Topsham Tides & Weather", 20, 200, WIDTH - 40, 3)
    display.set_pen(pal["accent"])
    display.text(msg, 20, 240, WIDTH - 40, 2)
    presto.update()


def read_sensor_stick():
    if bme:
        try:
            t, p, h = bme.read()
            state["in_temp"] = t
            state["in_pres"] = p / 100.0
            state["in_hum"] = h
        except Exception:
            pass

    if ltr:
        try:
            reading = ltr.get_reading()
            if reading is not None:
                state["lux"] = reading[BreakoutLTR559.LUX]
                state["prox"] = reading[BreakoutLTR559.PROXIMITY]
        except Exception:
            pass

    if lsm:
        try:
            raw = lsm.get_readings()
            ax, ay, az = [v / ACCEL_LSB_PER_G for v in raw[:3]]
            gx, gy, gz = [v * GYRO_DPS_PER_LSB for v in raw[3:]]
            g = state["gravity"] or (ax, ay, az)
            state["motion"] = (ax - g[0], ay - g[1], az - g[2])
            state["gravity"] = tuple(old + 0.2 * (new - old)
                                     for old, new in zip(g, (ax, ay, az)))
            state["acc"] = (ax, ay, az)
            state["gyro"] = (gx, gy, gz)
            pitch = math.degrees(math.atan2(ax, math.sqrt(ay * ay + az * az)))
            roll = math.degrees(math.atan2(ay, math.sqrt(ax * ax + az * az)))
            state["pitch"] = pitch
            state["roll"] = roll
        except Exception:
            pass


def find_turning_points(chronological_pts, lag_secs=0):
    if len(chronological_pts) < 2 * TURN_WINDOW + 1:
        return None, None

    latest_ep, latest_h = chronological_pts[-1]
    hw_ep = None
    lw_ep = None

    # A turning point must be the extreme of the hour either side of it
    for i in range(len(chronological_pts) - 1 - TURN_WINDOW, TURN_WINDOW - 1, -1):
        ep_curr, h_curr = chronological_pts[i]
        window = [h for _, h in chronological_pts[i - TURN_WINDOW:i + TURN_WINDOW + 1]]
        low, high = min(window), max(window)

        if hw_ep is None and h_curr >= high and h_curr - low > TURN_MIN_M:
            hw_ep = ep_curr + lag_secs
        if lw_ep is None and h_curr <= low and high - h_curr > TURN_MIN_M:
            lw_ep = ep_curr + lag_secs

        if hw_ep is not None and lw_ep is not None:
            break

    if hw_ep is not None:
        while (latest_ep + lag_secs) - hw_ep > (HALF_CYCLE_SECS * 0.55):
            hw_ep += TIDAL_CYCLE_SECS
    elif lw_ep is not None:
        hw_ep = lw_ep + HALF_CYCLE_SECS
    else:
        if latest_h > chronological_pts[0][1]:
            hw_ep = latest_ep + lag_secs + int(HALF_CYCLE_SECS * 0.5)
        else:
            hw_ep = latest_ep + lag_secs - int(HALF_CYCLE_SECS * 0.5)

    if lw_ep is None and hw_ep is not None:
        lw_ep = hw_ep - HALF_CYCLE_SECS

    return hw_ep, lw_ep


def get_nearest_and_next_turning_points(hw_ep, lw_ep):
    """
    Finds:
      1) Nearest turning point (HW or LW) for the +/- countdown pill
      2) Next upcoming turning point (HW or LW) for the 'NEXT HW/LW ~HH:MM BST/Z' line
    """
    now_ep = time.time()
    candidates = []
    for label, base_ep in (("HW", hw_ep), ("LW", lw_ep)):
        if base_ep is not None:
            for shift in (-TIDAL_CYCLE_SECS, 0, TIDAL_CYCLE_SECS, 2 * TIDAL_CYCLE_SECS):
                candidates.append((label, base_ep + shift))

    if not candidates:
        return None, None, None, None

    nearest_lbl, nearest_ep = min(candidates, key=lambda item: abs(item[1] - now_ep))
    upcoming = [c for c in candidates if c[1] >= now_ep]
    if upcoming:
        next_lbl, next_ep = min(upcoming, key=lambda item: item[1] - now_ep)
    else:
        next_lbl, next_ep = nearest_lbl, nearest_ep

    return nearest_lbl, nearest_ep, next_lbl, next_ep


def format_nearest_tide_countdown(hw_ep, lw_ep, is_slack, pal):
    nearest_lbl, nearest_ep, next_lbl, next_ep = get_nearest_and_next_turning_points(hw_ep, lw_ep)
    if nearest_ep is None:
        return "HW --h --m", pal["muted"], "NEXT HW ~--:-- Z"

    now_ep = time.time()
    diff = int(nearest_ep - now_ep)
    abs_s = abs(diff)
    hrs = abs_s // 3600
    mins = (abs_s % 3600) // 60

    col = pal["purple"] if is_slack else (pal["accent"] if diff > 0 else pal["amber"])
    sign = "-" if diff >= 0 else "+"
    pill_txt = f"{nearest_lbl} {sign}{hrs}h {mins:02d}m"
    next_txt = f"NEXT {next_lbl} ~{epoch_to_uk_time_str(next_ep)}"
    return pill_txt, col, next_txt


def ensure_wifi():
    try:
        wlan = network.WLAN(network.STA_IF)
        if not wlan.isconnected():
            draw_status("Reconnecting Wi-Fi...")
            presto.connect()
            wlan = network.WLAN(network.STA_IF)
        if wlan.isconnected():
            cfg = list(wlan.ifconfig())
            if cfg[3] in ("0.0.0.0", ""):
                cfg[3] = "8.8.8.8"
                wlan.ifconfig(tuple(cfg))
            return True
    except Exception as e:
        print("Wi-Fi error:", e)
    return False


def sync_clock():
    try:
        ntptime.settime()
        state["clock_ok"] = True
    except Exception as e:
        print("NTP error:", e)


def fetch_ea_station(station):
    gc.collect()
    ea_host = "environment" + ".data.gov.uk"
    ea_path = f"/flood-monitoring/id/measures/{station.measure_id}/readings?_sorted&_limit=96"
    resp = None
    last_err = None
    for scheme in ("https://", "http://"):
        try:
            resp = requests.get(scheme + ea_host + ea_path, timeout=FETCH_TIMEOUT_SECS)
            if resp.status_code != 200:
                last_err = f"HTTP {resp.status_code}"
                continue

            chron = []
            for x in reversed(resp.json().get("items", [])):
                if "value" in x and "dateTime" in x:
                    ep = iso_to_epoch(x["dateTime"])
                    if ep is not None:
                        chron.append((ep, float(x["value"]) + station.cd_offset))
            if not chron:
                last_err = "Empty items"
                continue

            station.latest_ep, station.cd = chron[-1]
            log_levels(station, chron)
            station.odn = station.cd - station.cd_offset
            station.hist_cd = [pt for pt in chron if station.usable(pt[1])]

            station.trend = None
            if len(chron) >= 3 and all(station.usable(h) for _, h in chron[-3:]):
                delta = chron[-1][1] - chron[-3][1]
                if delta > 0.03:
                    station.trend = "FLOODING"
                elif delta < -0.03:
                    station.trend = "EBBING"
                else:
                    station.trend = "STEADY"

            station.hw_epoch, station.lw_epoch = find_turning_points(station.hist_cd)
            station.status = station.label
            last_err = None
            break
        except Exception as e:
            last_err = str(e)
        finally:
            if resp:
                resp.close()
                resp = None
            gc.collect()

    if last_err:
        station.status = f"Err: {last_err}"[:27]


def fetch_weather_data():
    gc.collect()
    wx_host = "api" + ".open-meteo.com"
    wx_path = (
        f"/v1/forecast?latitude={LAT}&longitude={LON}"
        f"&current=temperature_2m,weather_code,pressure_msl,"
        f"wind_speed_10m,wind_direction_10m,wind_gusts_10m"
        f"&wind_speed_unit=kn"
        f"&hourly=pressure_msl&past_hours=24&forecast_hours=1&timeformat=unixtime"
    )
    url = "https://" + wx_host + wx_path
    resp = None
    try:
        resp = requests.get(url, timeout=FETCH_TIMEOUT_SECS)
        if resp.status_code == 200:
            data = resp.json()
            cur = data.get("current", {})
            hourly = data.get("hourly", {})
            state["baro"] = [[ep - UNIX_OFFSET, hpa] for ep, hpa in
                             zip(hourly.get("time", []), hourly.get("pressure_msl", []))
                             if hpa is not None and ep <= cur.get("time", ep)]
            state["temp_c"] = cur.get("temperature_2m")
            state["wind_kts"] = cur.get("wind_speed_10m")
            state["gust_kts"] = cur.get("wind_gusts_10m")
            state["wind_dir"] = cur.get("wind_direction_10m") or 0
            state["pressure"] = cur.get("pressure_msl")
            code = cur.get("weather_code", 0)
            state["weather_desc"] = WMO_CODES.get(code, "Mixed")
            state["wx_checked"] = time.time()
        else:
            state["weather_desc"] = f"HTTP {resp.status_code}"
    except Exception:
        state["weather_desc"] = "Wx Error"
    finally:
        if resp:
            resp.close()
        gc.collect()


def ms_to_epoch(ms):
    return None if ms is None else int(ms) // 1000 - UNIX_OFFSET


def water_name(raw):
    """'EXE ESTUARY (E)' -> 'Exe Estuary'."""
    words = str(raw or "").split("(")[0].split()
    return " ".join(w[0].upper() + w[1:].lower() for w in words) or "Unnamed water"


def is_exe_water(raw):
    text = str(raw or "").upper()
    for mark in "(),.-/":
        text = text.replace(mark, " ")
    words = text.split()
    return any(name in words for name in SWW_WATERS)


def from_quay(lat, lon, watercourse):
    """Straight-line distance from Topsham Quay and which side of it."""
    if lat is None or lon is None:
        return "Position unknown", None
    north = (float(lat) - TOPSHAM_QUAY_LAT) * 111.2
    east = (float(lon) - TOPSHAM_QUAY_LON) * 111.2 * math.cos(math.radians(TOPSHAM_QUAY_LAT))
    km = math.sqrt(north * north + east * east)
    words = str(watercourse or "").upper().split()
    if "CLYST" in words:
        text, side = "via R. Clyst", "down"   # Joins just below the Quay
    elif "KENN" in words:
        text, side = "downstream", "down"
    elif km < 0.3:
        text, side = "at the Quay", "quay"
    elif north > 0:
        text, side = "upstream", "up"         # Exe flows south
    else:
        text, side = "downstream", "down"
    return "%.1f km  %s" % (km, text), side


def tide_direction():
    """"RISING", "FALLING", "SLACK" or None, from the estimated HW/LW times."""
    age = ex.age_secs()
    if age is None or age > MAX_EXTRAPOLATE_SECS:
        return None
    hw, lw = topsham_turning_points()
    next_lbl = get_nearest_and_next_turning_points(hw, lw)[2]
    if next_lbl is None:
        return None
    if check_slack_window(hw, lw):
        return "SLACK"
    return "RISING" if next_lbl == "HW" else "FALLING"


def discharge_colour(side, tide):
    """Light red only when the tide is carrying it away from the Quay."""
    away = ((side == "up" and tide == "RISING") or
            (side == "down" and tide == "FALLING"))
    return "red_light" if away else "red_dark"


def fetch_overflows():
    gc.collect()
    url = (SWW_URL + "?where=1%3D1&geometry=" + SWW_AREA +
           "&geometryType=esriGeometryEnvelope&inSR=4326"
           "&spatialRel=esriSpatialRelIntersects&returnGeometry=false"
           "&outFields=Id,latitude,longitude,receivingWaterCourse,status,statusStart,latestEventStart,latestEventEnd"
           "&resultRecordCount=300&f=json")
    resp = None
    try:
        resp = requests.get(url, timeout=FETCH_TIMEOUT_SECS)
        if resp.status_code != 200:
            state["so_status"] = f"Err: HTTP {resp.status_code}"
            return
        features = resp.json().get("features")
        if not features:
            state["so_status"] = "Err: no overflow data"
            return
        # Names are printed so the filter can be checked over USB
        names = set(str(f["attributes"].get("receivingWaterCourse")) for f in features)
        print("Included:", sorted(n for n in names if is_exe_water(n)))
        print("Left out:", sorted(n for n in names if not is_exe_water(n)))
        features = [f for f in features
                    if is_exe_water(f["attributes"].get("receivingWaterCourse"))]
        if not features:
            state["so_status"] = "Err: no Exe monitors"
            return
        now_ep = time.time()
        active, recent, offline = [], [], 0
        events = []
        for feature in features:
            a = feature["attributes"]
            name = water_name(a.get("receivingWaterCourse"))
            where, side = from_quay(a.get("latitude"), a.get("longitude"),
                              a.get("receivingWaterCourse"))
            status = a.get("status")
            if status in (0, 1):
                began = ms_to_epoch(a.get("latestEventStart"))
                ended = None if status == 1 else ms_to_epoch(a.get("latestEventEnd"))
                if status == 1 or (ended is not None and began is not None and ended >= began):
                    events.append((a.get("Id"), began, ended, name, where))
            if status == 1:
                start = ms_to_epoch(a.get("latestEventStart") or a.get("statusStart"))
                active.append((start, name, where, side))
            elif status == 0:
                end = ms_to_epoch(a.get("latestEventEnd"))
                if end is not None and now_ep - end <= SWW_RECENT_SECS:
                    recent.append((end, name, where, side))
            else:
                offline += 1    # -1 or unknown: never count as not discharging
        active.sort(key=lambda item: item[0] or 0, reverse=True)
        recent.sort(key=lambda item: item[0], reverse=True)
        state["so_active"] = active
        state["so_recent"] = recent
        state["so_offline"] = offline
        state["so_total"] = len(features)
        state["so_checked"] = now_ep
        state["so_status"] = "South West Water Overflow Alerts"
        update_history(events)
    except Exception as e:
        state["so_status"] = f"Err: {e}"[:27]
    finally:
        if resp:
            resp.close()
        gc.collect()


def draw_water_screen(pal):
    draw_header_and_footer(pal, "TOPSHAM WATER QUALITY", state["so_status"])
    checked = state["so_checked"]

    display.set_pen(pal["card"])
    display.rectangle(20, 62, 440, 100)
    if checked is None:
        display.set_pen(pal["muted"])
        display.text("No overflow data yet", 34, 100, 415, 3)
        return

    active, recent = state["so_active"], state["so_recent"]
    age = age_of(checked)
    old = age is None or age > SWW_STALE_SECS
    colour = "alert" if active or old else ("amber" if recent or state["so_offline"] else "green")
    display.set_pen(pal[colour])
    display.text(f"{len(active)} DISCHARGING NOW", 34, 88, 415, 3)
    display.set_pen(pal["primary"])
    display.text(f"{len(recent)} ended in last 48h", 34, 116, 415, 2)
    tide = tide_direction()
    display.text(f"Tide {tide.lower() if tide else '?'}", 290, 116, 160, 2)
    display.set_pen(pal["muted"])
    display.text(f"{state['so_offline']} offline of {state['so_total']} monitors", 34, 140, 415, 2)

    stamp = ("OLD: " if old else "") + "Checked " + epoch_to_uk_time_str(checked)
    display.set_pen(pal["alert"] if old else pal["muted"])
    display.text(stamp, 450 - display.measure_text(stamp, 2), 68, 440, 2)

    display.set_pen(pal["card"])
    display.rectangle(20, 170, 440, 208)
    rows = water_rows(tide)
    first = state["so_scroll"] if state["so_scroll"] < len(rows) else 0
    y = 176
    for colour, ep, name, where, word in rows[first:first + ROWS_PER_PAGE]:
        display.set_pen(pal[colour])
        display.text(name[:20], 34, y, 270, 2)
        seconds = age_of(ep)
        display.text(word + ("?" if seconds is None else age_str(seconds)), 300, y, 160, 2)
        display.set_pen(pal["muted"])
        display.text(where, 34, y + 17, 415, 2)
        y += 37
    display.set_pen(pal["muted"])
    if not rows:
        display.text("No discharges reported", 34, 182, 415, 2)
    elif len(rows) > ROWS_PER_PAGE:
        last = min(first + ROWS_PER_PAGE, len(rows))
        display.text(f"{first + 1}-{last} of {len(rows)} (pad up/down)", 34, 361, 415, 2)


def mount_sd(attempts=1):
    global sd_ok, sd_error
    if sdcard is None:
        sd_error = "no sdcard driver"
        return
    for attempt in range(attempts):     # A failed attempt can take several seconds
        try:
            spi = SPI(0, sck=Pin(34, Pin.OUT), mosi=Pin(35, Pin.OUT), miso=Pin(36, Pin.OUT))
            os.mount(sdcard.SDCard(spi, Pin(39)), "/sd")
            sd_ok = True
            return
        except Exception as e:
            if isinstance(e, OSError) and e.args and e.args[0] == 1:
                sd_ok = True     # EPERM: still mounted from an earlier run
                return
            sd_error = "%s: %s" % (type(e).__name__, e)
            print("SD mount failed:", sd_error)
            time.sleep(0.5)


def restore_cabin_history():
    """Rebuild the blue line from the end of cabin.csv, the full sensor log."""
    if not sd_ok:
        return
    points = {int(ep): hpa for ep, hpa in state["cabin_baro"]}
    try:
        size = os.stat("/sd/cabin.csv")[6]
        with open("/sd/cabin.csv") as f:
            f.seek(max(0, size - 8000))     # A little over 24 hours of lines
            for line in f:
                parts = line.strip().split(",")
                if len(parts) != 4 or len(parts[0]) != 17:
                    continue                # Header or part of a line
                ep = iso_to_epoch(parts[0][:16] + ":00")
                if ep is not None:
                    points[int(ep)] = float(parts[3])
    except (OSError, ValueError) as e:
        print("No cabin log:", e)
    state["cabin_baro"] = [[ep, points[ep]] for ep in sorted(points)][-145:]


FLASH_DIR = "/appdata"      # Internal memory: always holds the latest 24h of data


def write_json(folder, name, data):
    """Write to a temporary file first, so a power cut can't lose both copies."""
    path = folder + "/" + name
    try:
        if folder == FLASH_DIR:
            try:
                os.mkdir(folder)
            except OSError:
                pass        # Already there
        with open(path + ".tmp", "w") as f:
            json.dump(data, f)
        try:
            os.remove(path)
        except OSError:
            pass
        os.rename(path + ".tmp", path)
        return True
    except Exception as e:
        print("Save failed:", path, e)
        return False


def save_json(name, data):
    """Save to internal memory, and to the SD card as well when there is one."""
    global sd_ok, sd_error
    saved = write_json(FLASH_DIR, name, data)
    if sd_ok:
        if write_json("/sd", name, data):
            return True
        sd_ok = False       # Card removed or faulty: remount at the next refresh
        sd_error = "card stopped working"
        try:
            os.umount("/sd")
        except OSError:
            pass
    return saved


def load_json(folder, name):
    for path in (folder + "/" + name, folder + "/" + name + ".tmp"):
        try:
            with open(path) as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    return None


def append_lines(name, header, lines):
    """Add lines to a CSV log. Returns True if they were written."""
    if not sd_ok or not lines:
        return False
    path = "/sd/" + name
    try:
        try:
            os.stat(path)
            new = False
        except OSError:
            new = True
        with open(path, "a") as f:
            if new:
                f.write(header + "\n")
            for line in lines:
                f.write(line + "\n")
        return True
    except Exception as e:
        print("SD log failed:", e)
        return False


def utc_str(ep):
    if ep is None:
        return ""
    t = time.gmtime(int(ep))
    return "%04d-%02d-%02dT%02d:%02dZ" % (t[0], t[1], t[2], t[3], t[4])


def log_levels(station, readings):
    """Log every new raw reading, including those at the gauge minimum."""
    last = state["logged"].get(station.number, 0)
    new = [(ep, cd) for ep, cd in readings if ep > last]
    lines = ["%s,%s,%.2f" % (station.number, utc_str(ep), cd) for ep, cd in new]
    if append_lines("levels.csv", "station,time_utc,chart_datum_m", lines):
        state["logged"][station.number] = new[-1][0]


def update_history(events):
    """events: (monitor_id, start, end, name, distance) from the latest feed."""
    cutoff = time.time() - SWW_HISTORY_SECS
    history = {(h[0], h[1]): h for h in state["so_history"]}
    lines = []
    for ident, start, end, name, where in events:
        if start is None or (end is not None and end < cutoff):
            continue
        old = history.get((ident, start))
        if old is None:
            lines.append("%s,%s,%s,%s,%s" % (ident, utc_str(start), utc_str(end), name, where))
        elif old[2] is None and end is not None:
            lines.append("%s,%s,%s,%s,%s" % (ident, utc_str(start), utc_str(end), name, where))
        else:
            continue
        history[(ident, start)] = [ident, start, end, name, where]
    kept = [h for h in history.values() if (h[2] or h[1]) >= cutoff]
    kept.sort(key=lambda h: h[1], reverse=True)
    state["so_history"] = kept[:100]
    append_lines("overflows.csv", "monitor,start_utc,end_utc,water,from_quay", lines)


STATION_FIELDS = ("odn", "cd", "trend", "latest_ep", "hist_cd", "hw_epoch", "lw_epoch")
CACHE_FIELDS = ("temp_c", "wind_kts", "gust_kts", "wind_dir", "weather_desc", "pressure",
                "wx_checked", "baro", "cabin_baro", "so_total", "so_offline", "so_active", "so_recent",
                "so_checked", "so_history", "inshore", "inshore_checked", "logged")


def save_cache():
    data = {"state": {key: state[key] for key in CACHE_FIELDS}}
    for st in (ex, tq):
        data[st.number] = {key: getattr(st, key) for key in STATION_FIELDS}
    return save_json("cache.json", data)


def save_settings():
    return save_json("settings.json",
                     {"wind_unit": state["wind_unit"], "leds_on": state["leds_on"],
                      "cal": state["cal"]})


def merge_history(saved):
    """Add a saved copy's 24h pressure and 7-day overflow history to ours."""
    old = saved.get("state", {})
    points = {ep: hpa for ep, hpa in old.get("cabin_baro", [])}
    points.update({ep: hpa for ep, hpa in state["cabin_baro"]})
    state["cabin_baro"] = [[ep, points[ep]] for ep in sorted(points)][-145:]

    events = {(h[0], h[1]): h for h in old.get("so_history", [])}
    for h in state["so_history"]:
        if h[2] is not None or (h[0], h[1]) not in events:
            events[(h[0], h[1])] = h
    state["so_history"] = sorted(events.values(), key=lambda h: h[1], reverse=True)[:100]


def apply_cache(data):
    try:
        merge_history(data)
        for key in CACHE_FIELDS:
            if key in data["state"] and key not in ("cabin_baro", "so_history"):
                state[key] = data["state"][key]
        for st in (ex, tq):
            for key in STATION_FIELDS:
                setattr(st, key, data[st.number][key])
            st.status = "Saved data"
        if state["so_checked"] is not None:
            state["so_status"] = "Saved data"
    except Exception as e:
        print("Ignoring saved data:", e)


def load_saved():
    # Internal memory is written at every save, so it is read last and wins
    for folder in (["/sd", FLASH_DIR] if sd_ok else [FLASH_DIR]):
        settings = load_json(folder, "settings.json")
        data = load_json(folder, "cache.json")
        for key in ("wind_unit", "leds_on", "cal"):
            if settings and key in settings:
                state[key] = settings[key]
        if data:
            apply_cache(data)


def card_inserted():
    """A card appeared while running: keep its history, then move ours onto it."""
    saved = load_json("/sd", "cache.json")
    if saved:
        try:
            merge_history(saved)
        except Exception as e:
            print("Ignoring card history:", e)
    restore_cabin_history()
    save_cache()
    save_settings()


def age_of(ep):
    """Seconds since ep, or None if unknown or the clock has not been set."""
    if ep is None or time.time() < ep - 900:
        return None
    return max(0, int(time.time() - ep))


# --- SETTINGS & CONTROLS ---
def calibrate():
    """Take the present position, held still, as level and at rest."""
    if lsm is None:
        return
    totals = [0.0, 0.0, 0.0]
    for _ in range(10):
        read_sensor_stick()
        for i, value in enumerate((state["roll"], state["pitch"], state["gyro"][2])):
            totals[i] += value
        time.sleep(0.02)
    state["cal"] = [total / 10 for total in totals]
    state["gravity"] = state["acc"]
    state["motion"] = (0.0, 0.0, 0.0)
    save_settings()


def toggle_units():
    i = WIND_UNITS.index(state["wind_unit"])
    state["wind_unit"] = WIND_UNITS[(i + 1) % len(WIND_UNITS)]
    save_settings()


def toggle_leds():
    state["leds_on"] = not state["leds_on"]
    set_tide_leds()
    save_settings()


def water_rows(tide):
    """(colour, time, name, distance, word) for every row on the water page."""
    rows = [(discharge_colour(i[3], tide), i[0], i[1], i[2], "for ") for i in state["so_active"]]
    rows += [("amber", i[0], i[1], i[2], "ended ") for i in state["so_recent"]]
    older = time.time() - SWW_RECENT_SECS
    week = time.time() - SWW_HISTORY_SECS
    past = [h for h in state["so_history"] if h[2] is not None and week <= h[2] < older]
    past.sort(key=lambda h: h[2], reverse=True)
    rows += [("muted", h[2], h[3], h[4], "ended ") for h in past]
    return rows


def scroll_water(step):
    last = max(0, len(water_rows(None)) - 1) // ROWS_PER_PAGE
    page = state["so_scroll"] // ROWS_PER_PAGE + step
    state["so_scroll"] = max(0, min(last, page)) * ROWS_PER_PAGE


# --- Qw/ST PAD ---
pad = None
pad_held = set()


def connect_pad():
    global pad
    if QwSTPad is None:
        return
    try:
        pad = QwSTPad(i2c)
        pad.clear_leds()
    except Exception:
        pad = None      # Not plugged in; tried again at the next refresh


def toggle_night(now_ms):
    target = not state["night_mode"]
    state["night_override"] = None if target == state["auto_night"] else target
    state["screen_dimmed"] = False
    state["last_wave_ms"] = now_ms
    update_night_and_backlight(now_ms)
    set_tide_leds()


def poll_pad(now_ms):
    """Act once per press. Returns True if the screen needs redrawing."""
    global pad, pad_held
    if pad is None:
        return False
    try:
        down = {key for key, on in pad.read_buttons().items() if on}
    except OSError:
        pad = None
        return False
    pressed = down - pad_held
    pad_held = down
    if not pressed:
        return False
    if "B" in pressed:          # Day / night mode
        toggle_night(now_ms)
        return True
    wake_screen(now_ms)
    if "L" in pressed:
        change_page(-1)
    elif "R" in pressed:
        change_page(1)
    elif "A" in pressed:
        queue_refresh()
    elif "X" in pressed:
        toggle_units()
    elif "Y" in pressed:
        toggle_leds()
    elif "U" in pressed and state["page_idx"] == PAGE_WATER:
        scroll_water(-1)
    elif "D" in pressed and state["page_idx"] == PAGE_WATER:
        scroll_water(1)
    return True


# --- INSHORE FORECAST (our own estimate, in shipping forecast language) ---
BEAUFORT_KT = (1, 4, 7, 11, 17, 22, 28, 34, 41, 48, 56, 64)   # Lowest speed, F1-F12
POINTS = ("North", "Northeast", "East", "Southeast",
          "South", "Southwest", "West", "Northwest")
SEA_STATES = ((0.5, "Smooth"), (1.25, "Slight"), (2.5, "Moderate"), (4, "Rough"),
              (6, "Very rough"), (9, "High"), (99, "Very high"))
VIS_NAMES = ("Very poor", "Poor", "Moderate", "Good")


def beaufort(kts):
    return sum(1 for low in BEAUFORT_KT if round(kts) >= low)


def wind_value(kts, unit):
    factor = {"kt": 1, "mph": 1.15078, "kph": 1.852}.get(unit)
    return beaufort(kts) if factor is None else int(round(kts * factor))


def wind_text(kts):
    """A speed in the selected unit, e.g. '12 mph' or 'F4'."""
    unit = state["wind_unit"]
    if unit == "Bft":
        return "F%d" % beaufort(kts)
    return "%d %s" % (wind_value(kts, unit), unit)


def visibility_class(metres):
    if metres < 1000:
        return 0
    if metres < 3704:       # 2 nautical miles
        return 1
    if metres <= 9260:      # 5 nautical miles
        return 2
    return 3


def sea_name(height):
    for limit, name in SEA_STATES:
        if height < limit:
            return name


def mean_direction(rows):
    x = sum(r[1] * math.sin(math.radians(r[2])) for r in rows)
    y = sum(r[1] * math.cos(math.radians(r[2])) for r in rows)
    return math.degrees(math.atan2(x, y)) % 360


def point_name(deg):
    return POINTS[int((deg + 22.5) // 45) % 8]


def wind_range(rows):
    unit = state["wind_unit"]
    low = wind_value(min(r[1] for r in rows), unit)
    high = wind_value(max(r[1] for r in rows), unit)
    if low == high:
        text = str(low)
    elif unit == "Bft" and high - low == 1:
        text = "%d or %d" % (low, high)
    else:
        text = "%d to %d" % (low, high)
    return text if unit == "Bft" else text + " " + unit


def wind_words(first, later):
    d1, d2 = mean_direction(first), mean_direction(later)
    text = "%s %s" % (point_name(d1), wind_range(first))
    turn = (d2 - d1 + 180) % 360 - 180
    if abs(turn) >= 45:
        word = "veering" if turn > 0 else "backing"
        return text + ", %s %s %s later." % (word, point_name(d2), wind_range(later))
    if wind_range(later) != wind_range(first):
        return text + ", %s later." % wind_range(later)
    return text + "."


def sea_words(first, later):
    def describe(rows):
        waves = [r[6] for r in rows if r[6] is not None]
        if not waves:
            return None
        low, high = sea_name(min(waves)), sea_name(max(waves))
        return low if low == high else "%s or %s" % (low, high.lower())
    now, then = describe(first), describe(later)
    if now is None:
        return "Not available."
    if then is None or then == now:
        return now + "."
    return "%s, becoming %s later." % (now, then.lower())


def weather_words(first, later):
    def describe(rows):
        codes = [r[4] for r in rows if r[4] is not None]
        found = []
        for name, low, high in (("thundery showers", 95, 99), ("snow", 71, 77),
                                ("snow", 85, 86), ("rain", 61, 67), ("showers", 80, 82),
                                ("drizzle", 51, 57), ("fog", 45, 48)):
            if name not in found and any(low <= c <= high for c in codes):
                found.append(name)
        return " and ".join(found[:2]) or "fair"
    now, then = describe(first), describe(later)
    text = now[0].upper() + now[1:]
    return text + "." if now == then else "%s, %s later." % (text, then)


def visibility_words(first, later):
    def describe(rows):
        seen = [visibility_class(r[5]) for r in rows if r[5] is not None]
        if not seen:
            return None
        worst, usual = min(seen), sorted(seen)[len(seen) // 2]
        text = VIS_NAMES[usual]
        if worst < usual:
            text += ", occasionally " + VIS_NAMES[worst].lower()
        return text
    now, then = describe(first), describe(later)
    if now is None:
        return "Not available."
    if then is None or then == now:
        return now + "."
    return "%s, becoming %s later." % (now, then.lower())


def forecast_rows():
    """Forecast hours from now to 24h ahead, or [] if it can't be trusted."""
    age = age_of(state["inshore_checked"])
    if age is None or age > 3 * 3600 or not clock_valid():
        return []
    now_ep = time.time()
    return [r for r in state["inshore"] if now_ep - 3600 < r[0] <= now_ep + 24 * 3600]


def wind_alert(rows):
    """(colour, message) for gales (F8+) or strong winds (F6+) in the next 24h."""
    if not rows:
        return "muted", "No current forecast"
    peak = max(beaufort(r[1]) for r in rows)
    if peak < 6:
        return "green", "No F6+ forecast in 24h"
    level = 8 if peak >= 8 else 6
    start = next(r[0] for r in rows if beaufort(r[1]) >= level)
    when = "now" if start <= time.time() else "from " + epoch_to_uk_time_str(start)
    label = "GALE" if level == 8 else "STRONG WIND"
    return "alert", "%s F%d %s" % (label, peak, when)


def fetch_inshore():
    gc.collect()
    where = f"?latitude={SEA_LAT}&longitude={SEA_LON}&forecast_hours=25&timeformat=unixtime"
    urls = ("https://api" + ".open-meteo.com/v1/forecast" + where +
            "&hourly=wind_speed_10m,wind_direction_10m,wind_gusts_10m,weather_code,visibility"
            "&wind_speed_unit=kn",
            "https://marine-api" + ".open-meteo.com/v1/marine" + where + "&hourly=wave_height")
    replies = []
    for url in urls:
        resp = None
        try:
            resp = requests.get(url, timeout=FETCH_TIMEOUT_SECS)
            replies.append(resp.json()["hourly"] if resp.status_code == 200 else None)
        except Exception as e:
            print("Forecast error:", e)
            replies.append(None)
        finally:
            if resp:
                resp.close()
            gc.collect()

    wind, sea = replies
    if not wind:
        return              # Keep the last forecast; its age is checked
    waves = dict(zip(sea.get("time", []), sea.get("wave_height", []))) if sea else {}
    rows = []
    fields = ("time", "wind_speed_10m", "wind_direction_10m",
              "wind_gusts_10m", "weather_code", "visibility")
    for ep, kts, deg, gust, code, vis in zip(*[wind.get(f, []) for f in fields]):
        if kts is not None and deg is not None:
            rows.append([ep - UNIX_OFFSET, kts, deg, gust, code, vis, waves.get(ep)])
    if rows:
        state["inshore"] = rows
        state["inshore_checked"] = time.time()


def draw_forecast_screen(pal):
    rows = forecast_rows()
    draw_header_and_footer(pal, "INSHORE FORECAST", "Off Exmouth: our 24h estimate")

    colour, message = wind_alert(rows)
    display.set_pen(pal["card"])
    display.rectangle(20, 62, 440, 44)
    display.set_pen(pal[colour])
    display.text(message, 34, 76, 420, 2)

    if len(rows) < 2:
        display.set_pen(pal["muted"])
        display.text("Waiting for an up to date forecast...", 34, 130, 415, 2)
        return

    half = max(1, len(rows) // 2)
    first, later = rows[:half], rows[half:]
    gusts = [r[3] for r in rows if r[3] is not None]
    sections = (("WIND", wind_words(first, later),
                 "Gusts to " + wind_text(max(gusts)) if gusts else ""),
                ("SEA STATE", sea_words(first, later), ""),
                ("WEATHER", weather_words(first, later), ""),
                ("VISIBILITY", visibility_words(first, later), ""))
    for i, (title, words, extra) in enumerate(sections):
        y = 112 + i * 78
        display.set_pen(pal["card"])
        display.rectangle(20, y, 440, 74)
        display.set_pen(pal["accent"])
        display.text(title, 34, y + 6, 200, 2)
        display.set_pen(pal["muted"])
        if extra:
            display.text(extra, 446 - display.measure_text(extra, 2), y + 6, 440, 2)
        display.set_pen(pal["primary"])
        display.text(words, 34, y + 26, 415, 2)


def draw_header_and_footer(pal, title, subtitle, sub_colour="muted"):
    display.set_pen(pal["primary"])
    title_scale = 3 if display.measure_text(title, 3) <= 330 else 2
    display.text(title, 20, 12, 330, title_scale)
    display.set_pen(pal[sub_colour])
    sub_scale = 2 if display.measure_text(subtitle, 2) <= 395 else 1
    display.text(subtitle, 20, 38, 395, sub_scale)

    # Local time, right-aligned
    now_str = epoch_to_uk_time_str(time.time()) if clock_valid() else "--:--"
    display.set_pen(pal["primary"])
    display.text(now_str, 470 - display.measure_text(now_str, 2), 14, 140, 2)
    if state["syncing"]:
        display.set_pen(pal["accent"])
        display.text("SYNC", 470 - display.measure_text("SYNC", 2), 36, 100, 2)

    # Bottom Navigation Bar (Previous Button | Page Dots | Next Button)
    display.set_pen(pal["card"])
    display.rectangle(0, 428, 480, 52)

    # Left 'Previous' Button Pill
    display.set_pen(pal["card_alt"])
    display.rectangle(10, 434, 140, 40)
    display.set_pen(pal["accent"])
    display.text("< Previous", 20, 446, 125, 2)

    # Right 'Next' Button Pill
    display.set_pen(pal["card_alt"])
    display.rectangle(330, 434, 140, 40)
    display.set_pen(pal["accent"])
    display.text("Next >", 364, 446, 100, 2)

    page_idx = state["page_idx"]
    page_name = PAGES[page_idx]

    dot_xs = [165, 195, 225, 255, 285, 315]
    for i, dx in enumerate(dot_xs):
        display.set_pen(pal["accent"] if i == page_idx else pal["card_alt"])
        display.circle(dx, 440, 6 if i == page_idx else 4)

    display.set_pen(pal["primary"])
    text_w = display.measure_text(page_name, 2)
    lbl_x = (WIDTH - text_w) // 2
    display.text(page_name, lbl_x, 454, WIDTH, 2)


def draw_24h_curve_card(x, y, w, h, title, primary_pts, pal, pred_pts=None):
    display.set_pen(pal["card"])
    display.rectangle(x, y, w, h)

    display.set_pen(pal["muted"])
    display.text(title, x + 14, y + 8, w - 28, 2)

    if pred_pts is not None:
        display.set_pen(pal["accent"])
        display.rectangle(x + 258, y + 11, 12, 6)
        display.set_pen(pal["primary"])
        display.text("45180", x + 274, y + 8, 65, 2)

        display.set_pen(pal["yellow"])
        display.rectangle(x + 345, y + 11, 12, 6)
        display.set_pen(pal["yellow"])
        display.text("EXM", x + 361, y + 8, 65, 2)

    # The right-hand edge is now; drop shifted readings that fall after it
    if clock_valid():
        now_ep = time.time()
        primary_pts = [p for p in primary_pts if p[0] <= now_ep]
        if pred_pts:
            pred_pts = [p for p in pred_pts if p[0] <= now_ep]

    all_pts = []
    if primary_pts:
        all_pts.extend(primary_pts)
    if pred_pts:
        all_pts.extend(pred_pts)

    if len(all_pts) < 2:
        display.set_pen(pal["primary"])
        display.text("Waiting for 24h gauge readings...", x + 14, y + 68, w - 28, 2)
        return

    all_vals = [p[1] for p in all_pts]
    all_eps = [p[0] for p in all_pts]

    min_v = min(all_vals) - 0.1
    max_v = max(all_vals) + 0.1
    span_v = max(max_v - min_v, 0.2)

    min_ep = min(all_eps)
    max_ep = time.time() if clock_valid() else max(all_eps)
    span_ep = max(max_ep - min_ep, 900)

    pad_l, pad_r, pad_t, pad_b = 64, 16, 32, 24
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b

    display.set_pen(pal["card_alt"])
    display.line(x + pad_l, y + pad_t, x + w - pad_r, y + pad_t)
    display.line(x + pad_l, y + pad_t + plot_h // 2, x + w - pad_r, y + pad_t + plot_h // 2)
    display.line(x + pad_l, y + pad_t + plot_h, x + w - pad_r, y + pad_t + plot_h)

    display.set_pen(pal["muted"])
    display.text(f"{max_v:.1f}m", x + 8, y + pad_t - 6, 54, 2)
    display.text(f"{min_v:.1f}m", x + 8, y + pad_t + plot_h - 10, 54, 2)

    hrs_span = max(1, int(round(span_ep / 3600.0)))
    display.text(f"-{hrs_span}h", x + pad_l, y + h - 18, 60, 2)
    display.text(f"-{hrs_span // 2}h", x + pad_l + (plot_w // 2) - 18, y + h - 18, 60, 2)
    display.text("NOW", x + w - pad_r - 34, y + h - 18, 45, 2)

    def plot_series(pts, pen_col):
        xy = []
        for ep, val in pts:
            px = int(x + pad_l + ((ep - min_ep) / span_ep) * plot_w)
            py = int(y + pad_t + plot_h - ((val - min_v) / span_v) * plot_h)
            xy.append((px, py))

        display.set_pen(pen_col)
        for i in range(len(xy) - 1):
            x0, y0 = xy[i]
            x1, y1 = xy[i + 1]
            if pts[i + 1][0] - pts[i][0] > 1800:
                continue    # Gap: readings left out
            display.line(x0, y0, x1, y1)
            display.line(x0, y0 + 1, x1, y1 + 1)

        return pts[-1][0], xy[-1], pen_col if xy else None

    ends = []
    if pred_pts:
        ends.append(plot_series(pred_pts, pal["yellow"]))
    if primary_pts:
        ends.append(plot_series(primary_pts, pal["accent"]))

    # One dot only, on whichever line has the newest reading
    if ends:
        newest = ends[0]
        for end in ends[1:]:
            if end[0] >= newest[0]:
                newest = end
        display.set_pen(newest[2])
        display.circle(newest[1][0], newest[1][1], 5)


def draw_tide_card(pal, heading, cd, colour, trend, is_slack, turns, source_age):
    display.set_pen(pal["card"])
    display.rectangle(20, 62, 440, 174)

    display.set_pen(pal["muted"] if colour == pal["primary"] else colour)
    display.text(heading, 34, 72, 230, 2)
    if cd is None:
        cd_str = "--.--m"
    else:
        cd_str = cd if isinstance(cd, str) else f"{cd:.2f}m"
    display.set_pen(colour if colour == pal["yellow"] else pal["primary"])
    display.text(cd_str, 34, 98, 240, 5)

    if source_age is None or source_age > MAX_EXTRAPOLATE_SECS:
        turns = (None, None)
    pill_txt, pill_col, next_txt = format_nearest_tide_countdown(turns[0], turns[1], is_slack, pal)
    display.set_pen(pal["purple_bg"] if is_slack else pal["card_alt"])
    display.rectangle(244, 74, 200, 62)
    display.set_pen(pill_col)
    display.text(pill_txt, 256, 94, 184, 3)

    if is_slack:
        display.set_pen(pal["purple_bg"])
        display.rectangle(34, 156, 410, 28)
        display.set_pen(pal["purple"])
        display.text(f"SLACK (+/-20m) | {next_txt}", 42, 162, 396, 2)
    else:
        if trend == "FLOODING":
            t_col = pal["accent"]
        elif trend == "EBBING":
            t_col = pal["amber"]
        elif trend == "OLD DATA":
            t_col = pal["alert"]
        else:
            t_col = pal["green"]
        display.set_pen(t_col)
        display.text(f"{trend}  |  {next_txt}", 34, 162, 415, 2)


def draw_reading_line(pal, prefix, station, time_shift=0):
    age = station.age_secs()
    if age is None:
        display.set_pen(pal["muted"])
        note = "no readings" if station.latest_ep is None else "saved, clock not set"
        display.text(f"{prefix}: {note}", 34, 194, 415, 2)
        return
    fresh = station.is_fresh()
    display.set_pen(pal["muted"] if fresh else pal["alert"])
    when = epoch_to_uk_time_str(station.latest_ep + time_shift)
    flag = "" if fresh else " OLD"
    display.text(f"{prefix} @{when} ({age_str(age)} ago){flag}", 34, 194, 415, 2)


def draw_exmouth_screen(pal):
    draw_header_and_footer(pal, "EXMOUTH MARINA", ex.status)

    trend = ex.trend or "STEADY"
    if ex.cd is not None and not ex.is_fresh():
        trend = "OLD DATA"
    draw_tide_card(pal, "CHART DATUM HEIGHT", ex.cd, pal["primary"],
                   trend, is_ex_slack(), (ex.hw_epoch, ex.lw_epoch), ex.age_secs())
    odn_str = f"ODN {ex.odn:.2f}m" if ex.odn is not None else "ODN"
    draw_reading_line(pal, odn_str, ex)

    draw_24h_curve_card(20, 248, 440, 166, "EXMOUTH 45127 CD CURVE (24H)",
                        ex.hist_cd, pal, pred_pts=None)


def draw_topsham_screen(pal):
    live_ok = tq.is_live()
    exm = topsham_predicted()
    # With any 45180 data from the past 24h, the curve only uses Exmouth at or
    # below the gauge minimum. All of it is shown if 45180 is completely offline.
    age = tq.age_secs()
    stored = tq.latest_ep is not None and (age is None or age <= 24 * 3600)
    pred = [pt for pt in exm if not tq.usable(pt[1])] if stored else exm

    if live_ok:
        subtitle = "Blue: 45180  Yellow: Exmouth"
    elif tq.is_fresh():
        subtitle = "45180 LOW: Exmouth +25m"
    else:
        subtitle = "45180 OFFLINE: Exmouth +25m"
    draw_header_and_footer(pal, "TOPSHAM QUAY", subtitle)

    source = tq if live_ok else ex
    trend = topsham_trend() if source.is_fresh() or source.cd is None else "OLD DATA"
    if live_ok:
        heading, cd, colour = "45180 LIVE HEIGHT (CD)", tq.cd, pal["accent"]
    else:
        heading, colour = "FROM EXMOUTH (CD)", pal["yellow"]
        cd = exm[-1][1] if exm else None
        if tq.is_fresh() and (cd is None or tq.usable(cd)):
            cd = "<=%.2fm" % TOPSHAM_MIN_CD    # 45180 says it is at minimum
    draw_tide_card(pal, heading, cd, colour, trend, is_tq_slack(),
                   topsham_turning_points(), source.age_secs())

    if live_ok:
        draw_reading_line(pal, f"ODN {tq.odn:.2f}m", tq)
    else:
        draw_reading_line(pal, "Exm+25m", ex, TOPSHAM_LAG_MINS * 60)

    draw_24h_curve_card(20, 248, 440, 166, "TOPSHAM 24H CURVE",
                        tq.hist_cd, pal, pred_pts=pred)


def draw_weather_screen(pal):
    checked = state["wx_checked"]
    age = age_of(checked)
    if checked is None:
        note = "Open-Meteo forecast"
    elif age is not None and age < SWW_STALE_SECS:
        note = "Live Open-Meteo forecast"
    else:
        note = f"OLD: saved {epoch_to_uk_time_str(checked)}"
    rows = forecast_rows()
    colour, message = wind_alert(rows)
    if colour == "alert":
        draw_header_and_footer(pal, "EXE ESTUARY WX", message, "alert")
    else:
        draw_header_and_footer(pal, "EXE ESTUARY WX", note)

    display.set_pen(pal["card"])
    display.rectangle(20, 62, 215, 86)
    display.rectangle(245, 62, 215, 86)
    display.set_pen(pal["muted"])
    display.text("AIR TEMP & SKY", 32, 70, 200, 2)
    display.text("CABIN TEMP & RH", 257, 70, 200, 2)

    temp = state["temp_c"]
    temp_str = f"{temp:.1f}\u00b0C" if temp is not None else "--.-\u00b0C"
    display.set_pen(pal["primary"])
    display.text(temp_str, 32, 92, 200, 4)
    in_temp, in_hum = state["in_temp"], state["in_hum"]
    display.text(f"{in_temp:.1f}\u00b0C" if in_temp is not None else "--.-\u00b0C", 257, 92, 200, 4)
    display.set_pen(pal["accent"])
    display.text(state["weather_desc"], 32, 128, 200, 2)
    display.text(f"{in_hum:.0f}% RH" if in_hum is not None else "No sensor", 257, 128, 200, 2)

    display.set_pen(pal["card"])
    display.rectangle(20, 156, 215, 104)
    display.rectangle(245, 156, 215, 104)
    display.set_pen(pal["muted"])
    display.text("WIND", 32, 164, 200, 2)
    display.text("SUNRISE & SUNSET", 257, 164, 200, 2)

    w_kts = state["wind_kts"]
    g_kts = state["gust_kts"]
    if w_kts is not None:
        c_dir = deg_to_compass(state["wind_dir"])
        gust = "--" if g_kts is None else wind_text(g_kts)
        main = wind_text(w_kts)
        if state["wind_unit"] == "Bft":
            main = "Force %d" % beaufort(w_kts)
        display.set_pen(pal["primary"])
        display.text(f"{c_dir} {main}", 32, 188, 200, 3 if len(c_dir + main) < 11 else 2)
        display.set_pen(pal["amber"])
        display.text(f"Gusts {gust}", 32, 220, 200, 2)
        seen = rows[0][5] if rows else None
        vis = "--" if seen is None else VIS_NAMES[visibility_class(seen)].replace("Very ", "V.")
        display.text(f"F{beaufort(w_kts)}  Vis {vis}", 32, 240, 200, 2)
    else:
        display.set_pen(pal["muted"])
        display.text("Waiting...", 32, 192, 200, 3)

    rise, sunset = sun_times(time.time()) if clock_valid() else (None, None)
    for label, ep, y in (("Rise", rise, 190), ("Set", sunset, 228)):
        display.set_pen(pal["muted"])
        display.text(label, 257, y + 4, 50, 2)
        text = "--:--" if ep is None else epoch_to_uk_time_str(ep)
        display.set_pen(pal["yellow"] if label == "Rise" else pal["amber"])
        scale = 3 if display.measure_text(text, 3) <= 145 else 2
        display.text(text, 308, y, 150, scale)

    draw_barometer_card(20, 268, 440, 156, pal)


def cabin_pressure():
    """Calibrated BME280 pressure, or None if missing or implausible."""
    pres = state["in_pres"]
    if pres is None or not 850 < pres < 1100:
        return None
    return pres + CABIN_PRES_OFFSET


def log_cabin():
    """Keep 24h of sensor pressure, and add each sample to the SD card log."""
    pres = cabin_pressure()
    if pres is None or not state["clock_ok"]:
        return      # Without the correct time the history would be wrong
    now_ep = int(time.time())
    history = state["cabin_baro"]
    if history and 0 <= now_ep - history[-1][0] < CABIN_LOG_SECS:
        return
    history = [pt for pt in history if 0 < now_ep - pt[0] <= 24 * 3600]
    history.append([now_ep, pres])
    state["cabin_baro"] = history
    append_lines("cabin.csv", "time_utc,temp_c,humidity_pct,pressure_hpa",
                 ["%s,%.1f,%.0f,%.1f" % (utc_str(now_ep), state["in_temp"], state["in_hum"], pres)])
    save_cache()


def pressure_tendency(pts):
    """Met Office wording for the change over the past 3 hours (hourly points)."""
    change = round(pts[-1][1] - pts[-4][1], 1)
    earlier = round(pts[-2][1] - pts[-4][1], 1)
    last_hour = round(pts[-1][1] - pts[-2][1], 1)
    if last_hour > 0 and earlier <= 0:
        return "Now rising"
    if last_hour < 0 and earlier >= 0:
        return "Now falling"
    size = abs(change)
    if size < 0.1:
        return "Steady"
    word = "Rising" if change > 0 else "Falling"
    if size <= 1.5:
        return word + " slowly"
    if size <= 3.5:
        return word
    if size <= 6.0:
        return word + " quickly"
    return word + " very rapidly"


def draw_barometer_card(x, y, w, h, pal):
    display.set_pen(pal["card"])
    display.rectangle(x, y, w, h)
    display.set_pen(pal["muted"])
    display.text("BAROMETER 24H", x + 14, y + 8, 200, 2)

    est = state["baro"]
    cabin = state["cabin_baro"]
    live = cabin_pressure()
    if live is not None and state["clock_ok"]:
        cabin = cabin + [[time.time(), live]]

    pres = state["pressure"]
    display.set_pen(pal["yellow"])
    display.text("Est " + (f"{pres:.1f}" if pres is not None else "--"), x + 14, y + 28, 200, 2)
    display.set_pen(pal["accent"])
    display.text("Cabin " + (f"{live:.1f}" if live is not None else "--"), x + 210, y + 28, 200, 2)

    if len(est) >= 4:
        words = pressure_tendency(est)
        falling_fast = "alling" in words and est[-4][1] - est[-1][1] > 1.5
        display.set_pen(pal["amber"] if falling_fast else pal["primary"])
        display.text(words, x + w - 14 - display.measure_text(words, 2), y + 8, w, 2)

    ends = [series[-1][0] for series in (est, cabin) if series]
    if not ends:
        display.set_pen(pal["muted"])
        display.text("Waiting for pressure history...", x + 14, y + 80, w - 28, 2)
        return
    end = max(ends)
    start = end - 24 * 3600
    est = [pt for pt in est if pt[0] >= start]
    cabin = [pt for pt in cabin if pt[0] >= start]

    values = [pt[1] for pt in est + cabin]
    low, high = min(values), max(values)
    spare = max(0, 4 - (high - low)) / 2    # At least 4 hPa, so calm looks calm
    low -= spare
    high += spare

    left, top = x + 70, y + 54
    plot_w, plot_h = w - 86, h - 80
    display.set_pen(pal["card_alt"])
    for line_y in (top, top + plot_h // 2, top + plot_h):
        display.line(left, line_y, left + plot_w, line_y)

    display.set_pen(pal["muted"])
    display.text(f"{high:.0f}", x + 10, top - 6, 56, 2)
    display.text(f"{low:.0f}", x + 10, top + plot_h - 10, 56, 2)
    display.text("-24h", left, y + h - 18, 60, 2)
    display.text("-12h", left + plot_w // 2 - 18, y + h - 18, 60, 2)
    display.text("NOW", left + plot_w - 34, y + h - 18, 45, 2)

    def plot(series, colour, max_gap):
        display.set_pen(colour)
        last = None
        for ep, hpa in series:
            px = int(left + (ep - start) / (24 * 3600) * plot_w)
            py = int(top + plot_h - (hpa - low) / (high - low) * plot_h)
            if last and ep - last[0] <= max_gap:
                display.line(last[1], last[2], px, py)
                display.line(last[1], last[2] + 1, px, py + 1)
            last = (ep, px, py)
        if last:
            display.circle(last[1], last[2], 4)

    plot(est, pal["yellow"], 2 * 3600)
    plot(cabin, pal["accent"], 3 * CABIN_LOG_SECS)   # Break when switched off


def draw_sensors_screen(pal):
    draw_header_and_footer(pal, "CABIN & BOAT IMU", "")

    display.set_pen(pal["card"])
    display.rectangle(20, 62, 440, 230)
    display.set_pen(pal["accent"])
    display.text("ATTITUDE & MOTION", 34, 74, 270, 2)

    if lsm is not None:
        display.set_pen(pal["card_alt"])
        display.rectangle(*AREA_CALIBRATE)
        display.set_pen(pal["accent"])
        display.text("CALIBRATE", 331, 75, 120, 2)

        mx, my, mz = state["motion"]
        level_roll, level_pitch, level_yaw = state["cal"]
        heel = -(state["roll"] - level_roll)        # + is Starboard, - is Port
        if abs(heel) < 0.05:
            heel_text, heel_colour = "0.0\u00b0", "green"
        elif heel > 0:
            heel_text, heel_colour = f"{heel:.1f}\u00b0Stbd", "green"
        else:
            heel_text, heel_colour = f"{-heel:.1f}\u00b0Port", "alert"
        pitch = state["pitch"] - level_pitch
        yaw = state["gyro"][2] - level_yaw
        rows = (("Heel/Roll", heel, 45, heel_text, heel_colour),
                ("Pitch", pitch, 45, f"{pitch:+.1f}\u00b0", "green"),
                ("Yaw /s", yaw, 45, f"{yaw:+.1f}", "green"),
                ("Move X", mx, 0.5, f"{mx:+.2f}g", "green"),
                ("Move Y", my, 0.5, f"{my:+.2f}g", "green"),
                ("Move Z", mz, 0.5, f"{mz:+.2f}g", "green"))
        bar_x, bar_w = 148, 180
        center = bar_x + bar_w // 2
        for i, (label, value, limit, text, colour) in enumerate(rows):
            y = 104 + i * 31
            display.set_pen(pal["primary"])
            display.text(label, 30, y, 114, 2)
            display.text(text, 340, y, 120, 2)
            display.set_pen(pal["card_alt"])
            display.rectangle(bar_x, y + 2, bar_w, 12)
            display.set_pen(pal["muted"])
            display.line(center, y - 1, center, y + 17)
            share = max(-1.0, min(1.0, value / limit))
            display.set_pen(pal[colour])
            display.circle(int(center + share * (bar_w // 2 - 7)), y + 8, 6)
    else:
        display.set_pen(pal["muted"])
        display.text("LSM6DS3 IMU not detected", 34, 130, 410, 2)

    mode = "NIGHT MODE" if state["night_mode"] else "DAY MODE"
    lines = [f"{mode} | Backlight {int(state['backlight'] * 100)}%"]
    if state["lux"] is not None:
        base = state["prox_base"] or 0
        lines.append(f"Light: {state['lux']:.1f} lux")
        lines.append(f"Prox: {state['prox']}  (wakes at {base + PROX_WAKE_DELTA:.0f})")
    else:
        lines.append("Light sensor not detected")
    if lsm is not None:
        ax, ay, az = state["acc"]
        gx, gy, gz = state["gyro"]
        lines.append(f"G: {ax:+.2f}, {ay:+.2f}, {az:+.2f}")
        lines.append(f"Gyro: {gx:+.0f}, {gy:+.0f}, {gz:+.0f} deg/s")
    lines.append(f"Rear LEDs: {'ON' if state['leds_on'] else 'OFF'} (pad Y)")
    lines.append("SD card: OK" if sd_ok else "No SD: using internal memory")

    display.set_pen(pal["muted"])
    for i, line in enumerate(lines):
        display.text(line, 34, 300 + i * 18, 415, 2)


def render_ui():
    pal = get_pal()
    display.set_pen(pal["bg"])
    display.clear()
    display.set_font("bitmap8")

    page_idx = state["page_idx"]
    if page_idx == 0:
        draw_exmouth_screen(pal)
    elif page_idx == 1:
        draw_topsham_screen(pal)
    elif page_idx == 2:
        draw_weather_screen(pal)
    elif page_idx == PAGE_FORECAST:
        draw_forecast_screen(pal)
    elif page_idx == PAGE_WATER:
        draw_water_screen(pal)
    else:
        draw_sensors_screen(pal)

    presto.update()


# Network jobs run one per loop pass so touch is handled in between
jobs = []


def queue_refresh():
    if jobs:
        return
    read_sensor_stick()
    update_night_and_backlight(time.ticks_ms())
    if pad is None:
        connect_pad()
    if not sd_ok:
        mount_sd()
        if sd_ok:
            card_inserted()
    if not ensure_wifi():
        ex.status = tq.status = "Wi-Fi down: see secrets.py"
        return
    if not state["clock_ok"]:
        jobs.append(sync_clock)
    jobs.append(lambda: fetch_ea_station(ex))
    jobs.append(lambda: fetch_ea_station(tq))
    jobs.append(fetch_weather_data)
    jobs.append(fetch_inshore)
    jobs.append(fetch_overflows)
    state["syncing"] = True


def run_next_job():
    job = jobs.pop(0)
    try:
        job()
    finally:
        state["syncing"] = bool(jobs)
        if not jobs:
            save_cache()
    refresh_slack_flags()
    set_tide_leds()
    render_ui()


def change_page(step):
    state["page_idx"] = (state["page_idx"] + step) % len(PAGES)
    state["so_scroll"] = 0
    set_tide_leds()


def inside(area, x, y):
    ax, ay, aw, ah = area
    return ax <= x < ax + aw and ay <= y < ay + ah


def handle_tap(x, y, now_ms):
    if inside(AREA_PREV, x, y):
        change_page(-1)
    elif inside(AREA_NEXT, x, y):
        change_page(1)
    elif state["page_idx"] == PAGE_SENSORS and inside(AREA_CALIBRATE, x, y):
        calibrate()
    elif state["page_idx"] == PAGE_WEATHER and inside(AREA_WIND, x, y):
        toggle_units()
    else:
        return
    render_ui()


# --- MAIN LOOP ---
def main():
    draw_status("Starting...")
    presto.set_backlight(state["backlight"])
    mount_sd(2)
    load_saved()
    restore_cabin_history()
    connect_pad()
    read_sensor_stick()
    update_night_and_backlight(time.ticks_ms())
    draw_status("Connecting to Wi-Fi...")
    try:
        queue_refresh()     # Connects Wi-Fi if needed
    except Exception as e:
        print("Startup error:", e)
    render_ui()

    last_update = last_sensor_tick = time.ticks_ms()
    last_touch = time.ticks_add(last_update, -1000)
    touch_active = False
    start_x = start_y = last_x = 0

    while True:
        try:
            touch.poll()
            now = time.ticks_ms()

            if poll_proximity_wave(now):
                render_ui()

            if poll_pad(now):
                render_ui()

            # Act on release, so a swipe never also presses a button
            if touch.state:
                if not touch_active:
                    touch_active = True
                    start_x, start_y = touch.x, touch.y
                last_x = touch.x
            elif touch_active:
                touch_active = False
                if elapsed_over(now, last_touch, 300):
                    last_touch = now
                    dx = last_x - start_x
                    # At night the first touch only wakes the screen
                    waking = state["night_mode"] and state["screen_dimmed"]
                    if state["night_mode"]:
                        wake_screen(now)    # Also restarts the 30s timeout
                    if waking:
                        render_ui()
                    elif abs(dx) >= SWIPE_MIN_PX:
                        change_page(1 if dx < 0 else -1)
                        render_ui()
                    else:
                        handle_tap(start_x, start_y, now)

            interval = MOTION_INTERVAL_MS if state["page_idx"] == PAGE_SENSORS else SENSOR_INTERVAL_MS
            if elapsed_over(now, last_sensor_tick, interval - 1):
                last_sensor_tick = now
                read_sensor_stick()
                log_cabin()
                update_night_and_backlight(now)
                refresh_slack_flags()
                render_ui()

            # After a power cut Wi-Fi may be slow: retry every minute for the time
            if not state["clock_ok"] and not jobs and elapsed_over(now, last_update, 60000):
                last_update = now
                queue_refresh()

            if elapsed_over(now, last_update, UPDATE_INTERVAL_MS - 1):
                last_update = now
                queue_refresh()

            if jobs and not touch_active:
                run_next_job()

            time.sleep(0.05)
        except Exception as e:
            print("Loop error:", e)
            time.sleep(1)


main()
