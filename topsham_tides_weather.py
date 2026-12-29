# ICON monitoring
# NAME Topsham Tides & Weather
# DESC Tides & Weather App for Topsham on the Exe Estuary

from presto import Presto

# Start the display first and put up the splash screen straight away. The
# backlight is only off while it is drawn, to hide boot-up noise.
presto = Presto(full_res=True)
display = presto.display
presto.set_backlight(0)
display.set_pen(display.create_pen(0, 0, 0))
display.clear()
display.set_font("bitmap8")
display.set_pen(display.create_pen(255, 255, 255))
display.text("Topsham Tides & Weather", 20, 200, 440, 3)
display.text("Starting...", 20, 240, 440, 2)
presto.update()
presto.set_backlight(0.8)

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
EXMOUTH_CD_OFFSET = 1.83       # Exmouth: AECOM (2024), quoting ATT 2023
TOPSHAM_CD_OFFSET = 1.75       # Topsham: Admiralty Chart 2290 tidal levels table
FLAT_READINGS = 4              # 45180 unchanged over this many readings (45 min)...
FLAT_SPREAD_M = 0.015          # ...to within 1cm...
FLAT_EXM_MOVE_M = 0.25         # ...while Exmouth moves, or is well above or below
FLAT_MAX_CD = 3.5              # Never treat a level above this as cut off
TIDAL_CYCLE_SECS = 44714       # Mean semi-diurnal tidal period (12h 25m 14s)
HALF_CYCLE_SECS = 22357        # Mean flood/ebb duration (~6h 12m 37s)
STALE_GAUGE_SECS = 45 * 60     # Treat 45180 as offline if reading > 45m old
UPDATE_INTERVAL_MS = 15 * 60 * 1000  # Check web APIs every 15 minutes
INSHORE_INTERVAL_SECS = 60 * 60      # ...but the inshore forecast only hourly
FETCH_TIMEOUT_SECS = 10        # Per request; raise if the EA API often times out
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
BOAT_INTERVAL_MS = 250             # ...and faster still for the moving boat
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
# Some MicroPython builds count time from 2000 instead of 1970
UNIX_OFFSET = 946684800 if time.gmtime(0)[0] == 2000 else 0

# --- SWIPE & NIGHT-VISION SETTINGS ---
NIGHT_LUX_ON = 0.2             # Red night mode below this (complete darkness)
NIGHT_LUX_OFF = 1.0            # Back to day colours above this
FULL_LIGHT_LUX = 200.0         # Full brightness at or above this
MIN_BACKLIGHT = 0.15           # Darkness (screen asleep at night)
NIGHT_WAKE_BACKLIGHT = 0.35
NIGHT_WAKE_TIMEOUT_MS = 30000
SWIPE_MIN_PX = 65              # Minimum horizontal drag in pixels to change page

PAGES = ["EXMOUTH", "TOPSHAM", "WEATHER", "FORECAST", "WATER QUALITY", "BOAT", "WIND", "SENSORS"]
PAGE_WEATHER, PAGE_FORECAST, PAGE_WATER, PAGE_BOAT, PAGE_WIND, PAGE_SENSORS = 2, 3, 4, 5, 6, 7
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
    "btn_prev": display.create_pen(235, 135, 135),
    "btn_next": display.create_pen(125, 205, 150),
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

# --- MARINE RED NIGHT-VISION PALETTE ---
NIGHT_PALETTE = {
    "btn_prev": display.create_pen(175, 34, 34),
    "btn_next": display.create_pen(120, 22, 22),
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
AREA_CALIBRATE = (332, 88, 130, 32)    # Sensors page
AREA_WIND = (10, 176, 226, 104)      # Weather page: tap to change units
AREA_WIND_PAGE = (10, 82, 460, 338)  # Wind page: tap to change units
AREA_PREV = (0, 424, 155, 56)
AREA_NEXT = (325, 424, 155, 56)


# --- TIDE GAUGE STATIONS ---
class Station:
    def __init__(self, measure_id, cd_offset, number):
        self.measure_id = measure_id
        self.cd_offset = cd_offset
        self.number = number
        self.label = "Environment Agency Gauge %s" % number
        self.odn = None
        self.cd = None
        self.trend = None
        self.latest_ep = None
        self.hist_cd = []       # List of (epoch, chart_datum_m)
        self.cut = []           # Times when the gauge had stopped following the tide
        self.hw_epoch = None
        self.lw_epoch = None
        self.status = "Syncing %s..." % number
        self.analysed = False   # Full set downloaded since start-up
        self.analysed_with = None   # Newest Exmouth reading used in that analysis
        self.checked = None     # When the gauge was last checked successfully

    def age_secs(self):
        return age_of(self.latest_ep)

    def is_fresh(self):
        age = self.age_secs()
        return self.cd is not None and age is not None and age <= STALE_GAUGE_SECS

    def is_cut(self):
        """True if the gauge has flat-lined and stopped following the tide."""
        return self.cd is not None and self.latest_ep in self.cut

    def is_live(self):
        """Recent and following the tide, so safe to show as current height."""
        return self.is_fresh() and not self.is_cut()


ex = Station(EXMOUTH_MEASURE_ID, EXMOUTH_CD_OFFSET, "45127")
tq = Station(TOPSHAM_MEASURE_ID, TOPSHAM_CD_OFFSET, "45180")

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
    "last_wake_ms": 0,
    "backlight": 0.8,
    "wind_unit": "kt",
    # Inshore forecast rows: [epoch, knots, deg, gust, code, visibility_m, wave_m]
    "inshore": [],
    "inshore_checked": None,
    "leds_on": True,
    "syncing": False,
    "clock_ok": False,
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


def find_cutoffs(chron):
    """Times when 45180 sat at low water while the tide carried on without it.

    There is no fixed minimum: the level it sticks at can differ from tide to
    tide, so a flat line is spotted by comparing with Exmouth.
    """
    cut = set()
    exm = topsham_predicted()
    for i in range(len(chron) - FLAT_READINGS + 1):
        window = chron[i:i + FLAT_READINGS]
        levels = [cd for _, cd in window]
        level = max(levels)
        if (level - min(levels) > FLAT_SPREAD_M or level > FLAT_MAX_CD
                or window[-1][0] - window[0][0] > FLAT_READINGS * 900):
            continue
        near = [h for t, h in exm
                if window[0][0] - 480 <= t <= window[-1][0] + 480]
        if len(near) < FLAT_READINGS - 1:
            continue            # Not enough Exmouth data to compare with
        if (max(near) - min(near) > FLAT_EXM_MOVE_M or max(near) < level - 0.1
                or min(near) > level + 0.5):    # Sea well above a stuck reading
            cut.update(ep for ep, _ in window)
    return sorted(cut)


def topsham_turning_points():
    """HW from 45180 if recent; LW from Exmouth, as 45180 goes flat at low water."""
    lag = TOPSHAM_LAG_MINS * 60
    hw = shifted(ex.hw_epoch, lag)
    if tq.is_fresh() and tq.hw_epoch is not None:
        hw = tq.hw_epoch
    return hw, shifted(ex.lw_epoch, lag)


def topsham_trend():
    if tq.is_live() and tq.trend is not None:
        return tq.trend
    return ex.trend if ex.is_fresh() else None


def topsham_predicted():
    """Exmouth 45127 readings shifted +25m onto Topsham Chart Datum."""
    lag = TOPSHAM_LAG_MINS * 60
    adjust = TOPSHAM_CD_OFFSET - EXMOUTH_CD_OFFSET
    return [(ep + lag, cd + adjust) for (ep, cd) in ex.hist_cd]


def get_pal():
    if state["night_mode"]:
        return NIGHT_PALETTE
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
    """Formats a UTC epoch as 'HH:MMBST' in summer or 'HH:MMZ' in winter."""
    if ep is None:
        return "--:--Z"
    offset_secs, tz_lbl = uk_tz_offset_and_label(ep)
    t = time.gmtime(int(ep + offset_secs))
    return f"{t[3]:02d}:{t[4]:02d}{tz_lbl}"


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


NIGHT_LED_LEVEL = 45      # Red level out of 255 at night, screen awake
ASLEEP_LED_LEVEL = 10     # ...and with the screen asleep
DIM_LED_SCALE = 0.08


def led_percent():
    """How bright the rear LEDs are being driven."""
    if not state["leds_on"]:
        return 0
    if state["night_mode"]:
        level = ASLEEP_LED_LEVEL if state["screen_dimmed"] else NIGHT_LED_LEVEL
        return int(level * 100 / 255 + 0.5)
    return int(DIM_LED_SCALE * 100 + 0.5) if state["screen_dimmed"] else 100


TIDE_RGB = {
    "SLACK": (175, 55, 255),     # Purple
    "FLOODING": (0, 200, 110),   # Green
    "EBBING": (255, 130, 0),     # Orange
    "NO TREND": (120, 140, 160), # Grey: not enough readings to tell
    "OLD DATA": (255, 40, 40),   # Red
}
TIDE_PENS = {key: display.create_pen(*rgb) for key, rgb in TIDE_RGB.items()}


def tide_state():
    """What the tide is doing on the page in view; sets both LEDs and text."""
    if state["page_idx"] == 0:
        if ex.cd is not None and not ex.is_fresh():
            return "OLD DATA"
        return ex.trend or "NO TREND"
    if state["page_idx"] == 1:
        source = tq if tq.is_live() else ex
        if source.cd is not None and not source.is_fresh():
            return "OLD DATA"
        return topsham_trend() or "NO TREND"
    return (ex.trend if ex.is_fresh() else None) or "NO TREND"


def tide_pen(pal, key):
    if state["night_mode"]:      # The LEDs are red at night too
        return pal["alert"] if key == "OLD DATA" else pal["primary"]
    return TIDE_PENS.get(key, TIDE_PENS["NO TREND"])


def set_tide_leds():
    if not state["leds_on"]:
        for i in range(7):
            presto.set_led_rgb(i, 0, 0, 0)
        return

    if state["night_mode"]:
        red_val = ASLEEP_LED_LEVEL if state["screen_dimmed"] else NIGHT_LED_LEVEL
        for i in range(7):
            presto.set_led_rgb(i, red_val, 0, 0)
        return

    scale = DIM_LED_SCALE if state["screen_dimmed"] else 1.0
    r, g, b = TIDE_RGB.get(tide_state(), TIDE_RGB["NO TREND"])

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

    if is_night and not state["screen_dimmed"] and state["last_wake_ms"] > 0:
        if elapsed_over(now_ms, state["last_wake_ms"], NIGHT_WAKE_TIMEOUT_MS):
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
    state["last_wake_ms"] = now_ms
    update_night_and_backlight(now_ms)
    if was_dimmed:
        set_tide_leds()


def elapsed_over(now_ms, then_ms, limit_ms):
    """True once limit_ms has passed; safe when ticks_ms() wraps."""
    return not 0 <= time.ticks_diff(now_ms, then_ms) <= limit_ms


def poll_light():
    """Keep the light and proximity readings fresh."""
    if not ltr:
        return
    try:
        reading = ltr.get_reading()
        if reading is not None:
            state["lux"] = reading[BreakoutLTR559.LUX]
            state["prox"] = reading[BreakoutLTR559.PROXIMITY]
    except Exception:
        pass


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

    read_imu()


def read_imu():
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


def format_tide_countdown(label, ep):
    """(countdown, time) for one HW or LW, past or coming."""
    diff = int(ep - time.time())
    abs_s = abs(diff)
    sign = "-" if diff >= 0 else "+"
    countdown = f"{label} {sign}{abs_s // 3600}h{(abs_s % 3600) // 60:02d}m"
    return countdown, f"~{epoch_to_uk_time_str(ep)}"


def saved_networks():
    """(ssid, password) pairs from secrets.py, most preferred first."""
    try:
        import secrets
    except ImportError:
        return []
    networks = list(getattr(secrets, "WIFI_NETWORKS", {}).items())
    ssid = getattr(secrets, "WIFI_SSID", None)
    if ssid and ssid not in [name for name, _ in networks]:
        networks.append((ssid, getattr(secrets, "WIFI_PASSWORD", "")))
    return networks


def connect_best_wifi(wlan):
    """Scan, then try each saved network that is in range."""
    try:
        import rp2
        rp2.country(WIFI_COUNTRY)
    except (ImportError, AttributeError):
        pass
    wlan.active(True)
    draw_status("Scanning for Wi-Fi...")
    visible = [net[0] for net in wlan.scan()]     # Names as bytes
    for ssid, password in saved_networks():
        if ssid.encode() not in visible:
            continue
        draw_status("Connecting to %s..." % ssid)
        wlan.connect(ssid, password)
        start = time.ticks_ms()
        while not wlan.isconnected():
            # A negative status means it has already failed, e.g. wrong password
            if (wlan.status() < 0 or
                    elapsed_over(time.ticks_ms(), start, WIFI_TIMEOUT_SECS * 1000)):
                print("Could not connect to", ssid)
                wlan.disconnect()
                break
            time.sleep(0.5)
        if wlan.isconnected():
            return True
    print("No saved Wi-Fi network connected")
    return False


def ensure_wifi():
    try:
        wlan = network.WLAN(network.STA_IF)
        if not wlan.isconnected():
            connect_best_wifi(wlan)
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


def note_check(station, previous_ep):
    """Record when a new reading was first seen, to learn the gauge's sync pattern."""
    if not state["clock_ok"]:
        return
    now = time.time()
    if (station.checked is not None and previous_ep is not None
            and station.latest_ep > previous_ep):
        append_lines("sync.csv", "station,reading_utc,previous_check_utc,first_seen_utc",
                     ["%s,%s,%s,%s" % (station.number, utc_str(station.latest_ep),
                                       utc_str(station.checked), utc_str(now))])
    station.checked = now


def fetch_ea_station(station, full=True):
    """Download a day of readings. If not full, first ask for just the newest
    one and stop there unless there is something new to work out."""
    steps = []                  # Timing of each step, printed for Thonny
    mark = time.ticks_ms()

    def lap(step):
        nonlocal mark
        now = time.ticks_ms()
        steps.append("%s %d" % (step, time.ticks_diff(now, mark)))
        mark = now

    gc.collect()
    lap("gc")
    previous_ep = station.latest_ep
    # 45180's flat-line check also depends on Exmouth, so redo it if that moved
    quick = (not full and station.analysed
             and (station is not tq or station.analysed_with == ex.latest_ep))
    ea_host = "environment" + ".data.gov.uk"
    ea_path = f"/flood-monitoring/id/measures/{station.measure_id}/readings?_sorted&_limit="
    resp = None
    last_err = None
    schemes = ["https://", "http://"]
    while schemes:
        scheme = schemes[0]
        try:
            resp = requests.get(scheme + ea_host + ea_path + ("1" if quick else "96"),
                                timeout=FETCH_TIMEOUT_SECS)
            lap("request")
            if resp.status_code != 200:
                last_err = f"HTTP {resp.status_code}"
                print("EA", station.number, scheme, last_err)
                schemes.pop(0)
                continue

            chron = []
            for x in reversed(resp.json().get("items", [])):
                if "value" in x and "dateTime" in x:
                    ep = iso_to_epoch(x["dateTime"])
                    if ep is not None:
                        chron.append((ep, float(x["value"]) + station.cd_offset))
            lap("read")
            if not chron:
                last_err = "Empty items"
                schemes.pop(0)
                continue
            if quick:
                if chron[-1][0] > station.latest_ep:
                    quick = False       # New data: now get the full set
                    continue
                station.status = station.label
                last_err = None
                note_check(station, previous_ep)
                break

            station.latest_ep, station.cd = chron[-1]
            log_levels(station, chron)
            lap("sd-log")
            station.odn = station.cd - station.cd_offset
            station.cut = find_cutoffs(chron) if station is tq else []
            lap("cutoffs")
            station.hist_cd = [pt for pt in chron if pt[0] not in station.cut]

            station.trend = None
            if len(chron) >= 3 and all(t not in station.cut for t, _ in chron[-3:]):
                delta = chron[-1][1] - chron[-3][1]
                if delta > 0.03:
                    station.trend = "FLOODING"
                elif delta < -0.03:
                    station.trend = "EBBING"
                else:
                    station.trend = "SLACK"

            station.hw_epoch, station.lw_epoch = find_turning_points(station.hist_cd)
            station.status = station.label
            station.analysed = True
            station.analysed_with = ex.latest_ep
            last_err = None
            lap("turns")
            note_check(station, previous_ep)
            lap("sync-log")
            break
        except Exception as e:
            last_err = str(e)
            lap("failed")
            print("EA", station.number, scheme, "failed:", repr(e))
            schemes.pop(0)
        finally:
            if resp:
                resp.close()
                resp = None
            gc.collect()
            lap("tidy")

    print("EA", station.number, ", ".join(steps), "ms")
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
    """"FLOODING", "EBBING", "SLACK" or None, the same terms as the tide pages."""
    trend = topsham_trend()      # What the gauges are doing now
    if trend and (tq.is_live() or ex.is_fresh()):
        return trend
    age = ex.age_secs()          # Otherwise estimate from the HW/LW times
    if age is None or age > MAX_EXTRAPOLATE_SECS:
        return None
    next_lbl = get_nearest_and_next_turning_points(*topsham_turning_points())[2]
    if next_lbl is None:
        return None
    return "FLOODING" if next_lbl == "HW" else "EBBING"


def discharge_colour(side, tide):
    """Light red only when the tide is carrying it away from the Quay."""
    away = ((side == "up" and tide == "FLOODING") or
            (side == "down" and tide == "EBBING"))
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
    checked = state["so_checked"]
    status = updated_line("Updated", checked, SWW_STALE_SECS)
    if state["so_status"].startswith("Err"):
        status = state["so_status"], "alert"
    draw_header_and_footer(pal, "TOPSHAM WATER QUALITY", "South West Water Overflow Alerts",
                           *status)

    display.set_pen(pal["card"])
    display.rectangle(10, 82, 460, 92)
    if checked is None:
        display.set_pen(pal["muted"])
        display.text("No overflow data yet", 22, 116, 415, 3)
        return

    active, recent = state["so_active"], state["so_recent"]
    age = age_of(checked)
    old = age is None or age > SWW_STALE_SECS
    colour = "alert" if active or old else ("amber" if recent or state["so_offline"] else "green")
    display.set_pen(pal[colour])
    display.text(f"{len(active)} DISCHARGING NOW", 22, 94, 415, 3)
    display.set_pen(pal["primary"])
    display.text(f"{len(recent)} ended in last 48h", 22, 124, 415, 2)
    tide = tide_direction()
    key = tide or "NO TREND"
    heading = tide_heading(key)       # Same form as on the tide pages
    display.set_pen(tide_pen(pal, key))
    display.text(heading, 458 - display.measure_text(heading, 3), 120, WIDTH, 3)
    display.set_pen(pal["muted"])
    display.text(f"{state['so_offline']} offline of {state['so_total']} monitors", 22, 150, 415, 2)

    display.set_pen(pal["card"])
    display.rectangle(10, 182, 460, 238)
    rows = water_rows(tide)
    first = state["so_scroll"] if state["so_scroll"] < len(rows) else 0
    y = 194
    for colour, ep, name, where, word in rows[first:first + ROWS_PER_PAGE]:
        display.set_pen(pal[colour])
        display.text(name[:20], 22, y, 270, 2)
        seconds = age_of(ep)
        display.text(word + ("?" if seconds is None else age_str(seconds)), 310, y, 160, 2)
        display.set_pen(pal["muted"])
        display.text(where, 22, y + 17, 415, 2)
        y += 37
    display.set_pen(pal["muted"])
    if not rows:
        display.text("No discharges reported", 22, 194, 415, 2)
    elif len(rows) > ROWS_PER_PAGE:
        last = min(first + ROWS_PER_PAGE, len(rows))
        display.text(f"{first + 1}-{last} of {len(rows)} (pad up/down)", 22, 394, 415, 2)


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


def tidy_cabin(samples):
    """24h of [epoch, hPa], oldest first, one per minute. cabin.csv only keeps
    minutes, so without this each sample restored from it would count twice."""
    by_minute = {int(ep) // 60: hpa for ep, hpa in samples}
    if not by_minute:
        return []
    oldest = max(by_minute) - 24 * 60
    return [[m * 60, by_minute[m]] for m in sorted(by_minute) if m >= oldest]


def restore_cabin_history():
    """Rebuild the blue line from the end of cabin.csv, the full sensor log."""
    if not sd_ok:
        return
    points = list(state["cabin_baro"])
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
                    points.append([ep, float(parts[3])])
    except (OSError, ValueError) as e:
        print("No cabin log:", e)
    state["cabin_baro"] = tidy_cabin(points)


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
        data[st.number]["offset"] = st.cd_offset
        data[st.number]["cut"] = st.cut
    return save_json("cache.json", data)


def save_settings():
    return save_json("settings.json",
                     {"wind_unit": state["wind_unit"], "leds_on": state["leds_on"],
                      "cal": state["cal"]})


def merge_history(saved):
    """Add a saved copy's 24h pressure and 7-day overflow history to ours."""
    old = saved.get("state", {})
    state["cabin_baro"] = tidy_cabin(old.get("cabin_baro", []) + state["cabin_baro"])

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
            st.cut = data[st.number].get("cut", [])
            old = 1.98 if st is ex else 1.83    # Saves made before "offset"
            shift = st.cd_offset - data[st.number].get("offset", old)
            if shift:
                if st.cd is not None:
                    st.cd += shift
                st.hist_cd = [[ep, cd + shift] for ep, cd in st.hist_cd]
            if st.trend == "STEADY":
                st.trend = None      # Old saves used this for "unknown" too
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


def quay_position(where):
    """Signed distance from the Quay: upstream positive, downstream negative."""
    try:
        km = float(where.split()[0])
    except (ValueError, IndexError):
        return -9999.0      # Position unknown: listed last
    if "Quay" in where:
        return 0.0
    return km if "upstream" in where else -km


def water_rows(tide):
    """(colour, time, name, distance, word) for every row on the water page."""
    rows = [(discharge_colour(i[3], tide), i[0], i[1], i[2], "for ") for i in state["so_active"]]
    rows += [("amber", i[0], i[1], i[2], "ended ") for i in state["so_recent"]]
    older = time.time() - SWW_RECENT_SECS
    week = time.time() - SWW_HISTORY_SECS
    past = [h for h in state["so_history"] if h[2] is not None and week <= h[2] < older]
    # Furthest upstream first, through to furthest downstream
    rows.sort(key=lambda row: quay_position(row[3]), reverse=True)
    older_rows = [("muted", h[2], h[3], h[4], "ended ") for h in past]
    older_rows.sort(key=lambda row: quay_position(row[3]), reverse=True)
    return rows + older_rows


def scroll_water(step):
    last = max(0, len(water_rows(None)) - 1) // ROWS_PER_PAGE
    page = state["so_scroll"] // ROWS_PER_PAGE + step
    state["so_scroll"] = max(0, min(last, page)) * ROWS_PER_PAGE


# --- Qw/ST PAD ---
pad = None
pad_held = set()
pad_retry_ms = None             # When a reconnection was last tried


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
    state["last_wake_ms"] = now_ms
    update_night_and_backlight(now_ms)
    set_tide_leds()


def poll_pad(now_ms):
    """Act once per press. Returns True if the screen needs redrawing."""
    global pad, pad_held, pad_retry_ms
    if pad is None:
        if pad_retry_ms is None or elapsed_over(now_ms, pad_retry_ms, PAD_RETRY_MS):
            pad_retry_ms = now_ms
            connect_pad()
            if pad is not None:
                print("Joypad connected")
        return False
    try:
        down = {key for key, on in pad.read_buttons().items() if on}
    except OSError as e:
        print("Joypad lost (I2C):", e)
        pad = None
        pad_held = set()        # So the next press counts as new
        pad_retry_ms = now_ms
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
SHORT_POINTS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
VIS_NAMES = ("Very poor", "Poor", "Moderate", "Good")
# What the Met Office means by each (NM = nautical miles)
VIS_NOTES = ("under 1000 metres", "1000 m to 2 NM", "2 to 5 NM", "over 5 NM")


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


def point_name(deg, names=POINTS):
    return names[int((deg + 22.5) // 45) % 8]


def wind_range(rows):
    unit = state["wind_unit"]
    low = wind_value(min(r[1] for r in rows), unit)
    high = wind_value(max(r[1] for r in rows), unit)
    if low == high:
        text = str(low)
    else:
        text = "%d-%d" % (low, high)
    return text if unit == "Bft" else text + " " + unit


LINE_W = 435      # Room for one line of text in a forecast box


def fits(text):
    return display.measure_text(text, 2) <= LINE_W


def wind_words(first, later):
    d1, d2 = mean_direction(first), mean_direction(later)
    now, then = wind_range(first), wind_range(later)
    turn = (d2 - d1 + 180) % 360 - 180
    for names in (POINTS, SHORT_POINTS):    # Shorten only if it won't fit
        text = "%s %s" % (point_name(d1, names), now)
        if abs(turn) >= 45:
            word = "veering" if turn > 0 else "backing"
            text += ", %s %s %s later" % (word, point_name(d2, names),
                                          then.split()[0])
        elif then != now:
            text += ", %s later" % then.split()[0]
        if fits(text):
            return text
    return text.replace(" veering", "").replace(" backing", "")


def sea_words(first, later):
    def describe(rows):
        waves = [r[6] for r in rows if r[6] is not None]
        if not waves:
            return None
        low, high = sea_name(min(waves)), sea_name(max(waves))
        return low if low == high else "%s-%s" % (low, high.lower())
    now, then = describe(first), describe(later)
    if now is None:
        return "Not available"
    if then is None or then == now:
        return now
    text = "%s, %s later" % (now, then.lower())
    if fits(text):
        return text
    # Too long for one line: just give the biggest sea expected in each half
    now, then = (sea_name(max(r[6] for r in rows if r[6] is not None))
                 for rows in (first, later))
    return "Up to %s, %s later" % (now.lower(), then.lower())


# (short name, one-line description) for each kind of weather
WEATHER_NOTES = {
    "fair": ("fair", "Fair: dry and settled"),
    "rain": ("rain", "Rain: longer, steady wet spells"),
    "showers": ("showers", "Showers: brief bursts, bright gaps"),
    "drizzle": ("drizzle", "Drizzle: fine rain, poorer view"),
    "thundery showers": ("thunder", "Thundery: sudden gusts, lightning"),
    "snow": ("snow", "Snow: wintry, poor visibility"),
    "fog": ("fog", "Fog: visibility under 1000 metres"),
}


def weather_types(rows):
    """Up to two kinds of weather in these hours, most significant first."""
    codes = [r[4] for r in rows if r[4] is not None]
    found = []
    for name, low, high in (("thundery showers", 95, 99), ("snow", 71, 77),
                            ("snow", 85, 86), ("rain", 61, 67), ("showers", 80, 82),
                            ("drizzle", 51, 57), ("fog", 45, 48)):
        if name not in found and any(low <= c <= high for c in codes):
            found.append(name)
    return found[:2] or ["fair"]


def weather_words(first, later):
    """The description of the main weather now."""
    return WEATHER_NOTES[weather_types(first)[0]][1]


def weather_extra(first, later):
    """Anything else, for the right of the title: 'also rain, fair later'."""
    now, then = weather_types(first), weather_types(later)
    parts = []
    if len(now) > 1:
        parts.append("also " + WEATHER_NOTES[now[1]][0])
    if then[0] != now[0]:
        parts.append(WEATHER_NOTES[then[0]][0] + " later")
    text = ", ".join(parts)
    return text[:1].upper() + text[1:]


def visibility_words(first, later):
    """'Good: over 5 NM', with any dips or change for later."""
    def describe(rows):
        seen = [visibility_class(r[5]) for r in rows if r[5] is not None]
        if not seen:
            return None
        return sorted(seen)[len(seen) // 2], min(seen)
    now, then = describe(first), describe(later)
    if now is None:
        return "Not available"
    usual, worst = now
    text = "%s: %s" % (VIS_NAMES[usual], VIS_NOTES[usual])
    dips = ", at times %s" % VIS_NAMES[worst].lower() if worst < usual else ""
    change = ""
    if then is not None and then[0] != usual:
        change = ". %s later" % VIS_NAMES[then[0]]
    # Keep to one line: drop the dips before the change that is coming
    for tail in (dips + change, change or dips, ""):
        if fits(text + tail):
            return text + tail
    return text


def forecast_rows():
    """Forecast hours from now to 24h ahead, or [] if it can't be trusted."""
    age = age_of(state["inshore_checked"])
    if age is None or age > 3 * 3600 or not clock_valid():
        return []
    now_ep = time.time()
    return [r for r in state["inshore"] if now_ep - 3600 < r[0] <= now_ep + 24 * 3600]


# Warning names by Beaufort force
WARNING_NAMES = {6: "STRONG BREEZE", 7: "NEAR GALE", 8: "GALE", 9: "SEVERE GALE",
                 10: "STORM", 11: "VIOLENT STORM", 12: "HURRICANE"}


def wind_alert(rows):
    """(colour, message) for strong winds (F6+) up to hurricane (F12) in the
    next 24h. Named for the peak force; the time is when F8 (or F6) starts."""
    if not rows:
        return "muted", "No current forecast"
    peak = max(beaufort(r[1]) for r in rows)
    if peak < 6:
        return "green", "No F6+ forecast in 24h"
    level = 8 if peak >= 8 else 6
    start = next(r[0] for r in rows if beaufort(r[1]) >= level)
    when = "now" if start <= time.time() else "from " + epoch_to_uk_time_str(start)
    return "alert", "%s F%d %s" % (WARNING_NAMES[peak], peak, when)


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
    draw_header_and_footer(pal, "INSHORE FORECAST", "Open-Meteo off Exmouth: our 24h estimate",
                           *updated_line("Updated", state["inshore_checked"], 3 * 3600))

    colour, message = wind_alert(rows)
    display.set_pen(pal["card"])
    display.rectangle(10, 82, 460, 42)
    display.set_pen(pal[colour])
    display.text(message, 22, 95, WIDTH, 2)

    if len(rows) < 2:
        display.set_pen(pal["muted"])
        display.text("Waiting for an up to date forecast...", 22, 144, LINE_W, 2)
        return

    half = max(1, len(rows) // 2)
    first, later = rows[:half], rows[half:]
    gusts = [r[3] for r in rows if r[3] is not None]
    sections = (("WIND", wind_words(first, later),
                 "Gusts to " + wind_text(max(gusts)) if gusts else ""),
                ("SEA STATE", sea_words(first, later), ""),
                ("WEATHER", weather_words(first, later), weather_extra(first, later)),
                ("VISIBILITY", visibility_words(first, later), ""))
    for i, (title, words, extra) in enumerate(sections):
        y = 132 + i * 74
        display.set_pen(pal["card"])
        display.rectangle(10, y, 460, 66)
        display.set_pen(pal["accent"])
        display.text(title, 22, y + 10, WIDTH, 2)
        if extra:
            display.set_pen(pal["muted"])
            display.text(extra, 458 - display.measure_text(extra, 2), y + 10, WIDTH, 2)
        display.set_pen(pal["primary"])
        # A very long width stops the text ever wrapping onto a second line
        display.text(words, 22, y + 39, WIDTH * 2, 2 if fits(words) else 1)


def wrap_lines(text, scale, width):
    lines, line = [], ""
    for word in str(text).split():
        trial = (line + " " + word) if line else word
        if line and display.measure_text(trial, scale) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line] if line else lines


def centred(text, x, w, y, scale):
    """Draw text centred between x and x+w, wrapping onto more lines if needed."""
    for i, line in enumerate(wrap_lines(text, scale, w - 8)):
        line_w = display.measure_text(line, scale)
        display.text(line, x + (w - line_w) // 2, y + i * (8 * scale + 2), WIDTH, scale)


def centred_one(text, x, w, y, scale):
    """As centred(), but shrinks the text rather than wrapping it."""
    while scale > 1 and display.measure_text(text, scale) > w - 6:
        scale -= 1
    display.text(text, x + (w - display.measure_text(text, scale)) // 2, y, WIDTH, scale)


def centred_parts(parts, x, w, y, gap=14):
    """Centre several (text, pen, scale) pieces side by side as one group."""
    widths = [display.measure_text(t, sc) for t, _, sc in parts]
    px = x + (w - sum(widths) - gap * (len(parts) - 1)) // 2
    for (text, pen, scale), width in zip(parts, widths):
        display.set_pen(pen)
        display.text(text, px, y, WIDTH, scale)
        px += width + gap


def draw_header_and_footer(pal, title, source, status="", status_colour="muted"):
    display.set_pen(pal["primary"])
    title_scale = 3 if display.measure_text(title, 3) <= 370 else 2
    display.text(title, 10, 12, 370, title_scale)
    for text, colour, y in ((source, "muted", 38), (status, status_colour, 58)):
        display.set_pen(pal[colour])
        scale = 2 if display.measure_text(text, 2) <= 450 else 1
        display.text(text, 10, y, WIDTH * 2, scale)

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
    display.set_pen(pal["btn_prev"])
    centred_one("< Previous", 10, 140, 446, 2)

    # Right 'Next' Button Pill
    display.set_pen(pal["card_alt"])
    display.rectangle(330, 434, 140, 40)
    display.set_pen(pal["btn_next"])
    centred_one("Next >", 330, 140, 446, 2)

    page_idx = state["page_idx"]
    page_name = PAGES[page_idx]

    dot_xs = [163, 185, 207, 229, 251, 273, 295, 317]
    for i, dx in enumerate(dot_xs):
        display.set_pen(pal["accent"] if i == page_idx else pal["card_alt"])
        display.circle(dx, 440, 6 if i == page_idx else 4)

    display.set_pen(pal["primary"])
    text_w = display.measure_text(page_name, 2)
    lbl_x = (WIDTH - text_w) // 2
    display.text(page_name, lbl_x, 454, WIDTH, 2)


def draw_24h_curve_card(x, y, w, h, keys, primary_pts, pal, pred_pts=None, marks=()):
    display.set_pen(pal["card"])
    display.rectangle(x, y, w, h)

    # Colour keys, stacked at the top right: (label, pen name) for each line
    left = x + w - 28 - max(display.measure_text(label, 2) for label, _ in keys)
    for i, (label, pen) in enumerate(keys):
        row = y + 6 + i * 18
        display.set_pen(pal[pen])
        display.rectangle(left, row + 3, 12, 6)
        display.set_pen(pal["muted"])
        display.text(label, left + 16, row, WIDTH, 2)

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
        centred("Waiting for 24h gauge readings...", x, w, y + 68, 2)
        return

    all_vals = [p[1] for p in all_pts]
    all_eps = [p[0] for p in all_pts]

    values = all_vals + [value for value, _ in marks]
    min_v = min(values) - 0.1
    max_v = max(values) + 0.1
    span_v = max(max_v - min_v, 0.2)

    min_ep = min(all_eps)
    max_ep = time.time() if clock_valid() else max(all_eps)
    span_ep = max(max_ep - min_ep, 900)

    widest = max([display.measure_text(label, 2) for _, label in marks] + [0])
    pad_l, pad_r, pad_t, pad_b = max(64, widest + 18), 16, 48, 24
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b

    # Lines at the HW and LW shown above; the data's own range if there are none
    if not marks:
        marks = [(max_v, "%.1fm" % max_v), (min_v, "%.1fm" % min_v)]
    for value, label in marks:
        line_y = int(y + pad_t + plot_h - ((value - min_v) / span_v) * plot_h)
        display.set_pen(pal["card_alt"])
        display.line(x + pad_l, line_y, x + w - pad_r, line_y)
        display.set_pen(pal["muted"])
        display.text(label, x + 12, line_y - 8, WIDTH, 2)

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


def moon_elongation(ep):
    """Angle in degrees from the Sun to the Moon (0 new, 180 full)."""
    days = (ep - time.mktime((2000, 1, 1, 12, 0, 0, 0, 0))) / 86400

    def angle(start, rate):
        return math.radians((start + rate * days) % 360)

    sun_anom = angle(357.529, 0.98560028)
    anom = angle(134.963, 13.064993)
    elong = angle(297.850, 12.190749)
    lat_arg = angle(93.272, 13.229350)
    sun = (280.459 + 0.98564736 * days + 1.915 * math.sin(sun_anom)
           + 0.020 * math.sin(2 * sun_anom))
    moon = (218.316 + 13.176396 * days + 6.289 * math.sin(anom)
            + 1.274 * math.sin(2 * elong - anom) + 0.658 * math.sin(2 * elong)
            + 0.214 * math.sin(2 * anom) - 0.186 * math.sin(sun_anom)
            - 0.114 * math.sin(2 * lat_arg))
    return (moon - sun) % 360


def spring_factor(ep):
    """1 at spring tides, -1 at neaps."""
    return math.cos(math.radians(2 * moon_elongation(ep - SPRING_LAG_DAYS * 86400)))


def spring_neap_text(now_ep):
    """Days to the closest springs or neaps: -2d is 2 days away, +2d 2 days ago."""
    lag = SPRING_LAG_DAYS * 86400
    quarter = int(moon_elongation(now_ep - lag) // 90)
    closest = None
    for target in (quarter, quarter + 1):   # The Moon phases either side
        when = now_ep
        for _ in range(3):
            error = (target * 90 - moon_elongation(when - lag) + 180) % 360 - 180
            when += int(error / 12.19 * 86400)
        if closest is None or abs(when - now_ep) < abs(closest[0] - now_ep):
            closest = (when, "SPRINGS" if target % 2 == 0 else "NEAPS")
    days = int(round((now_ep - closest[0]) / 86400))
    return "%s today" % closest[1] if days == 0 else "%s %+dd" % (closest[1], days)


def observed_extremes(pts, label):
    """(time, height) of each HW or LW that the readings actually show."""
    pick = max if label == "HW" else min
    found = []
    for i in range(TURN_WINDOW, len(pts) - TURN_WINDOW):
        window = pts[i - TURN_WINDOW:i + TURN_WINDOW + 1]
        if window[-1][0] - window[0][0] > 2.5 * TURN_WINDOW * 900:
            continue        # Gap in the readings
        heights = [h for _, h in window]
        if pts[i][1] == pick(heights) and max(heights) - min(heights) > TURN_MIN_M:
            found.append(pts[i])
    return found


def height_at(label, ep, pts):
    """(height, seen) for the HW or LW at ep. Seen on the gauge if possible,
    else the last one seen, adjusted for the move towards springs or neaps."""
    found = observed_extremes(pts, label)
    if not found:
        return None, False
    near = [h for t, h in found if abs(t - ep) <= 2 * 3600]
    if near:
        return (max if label == "HW" else min)(near), True
    then, height = found[-1]
    swing = SPRING_SWING_M if label == "HW" else -SPRING_SWING_M
    return height + swing * (spring_factor(ep) - spring_factor(then)), False


def tide_events(turns):
    """The HW or LW shown by the countdown, then the one that follows it."""
    label, ep = get_nearest_and_next_turning_points(turns[0], turns[1])[:2]
    if ep is None:
        return []
    other, base = ("LW", turns[1]) if label == "HW" else ("HW", turns[0])
    if base is None:
        return [(label, ep)]
    while base > ep:
        base -= TIDAL_CYCLE_SECS
    while base <= ep:
        base += TIDAL_CYCLE_SECS
    return [(label, ep), (other, base)]


def height_text(height, mark=""):
    return "--m" if height is None else "%s%.1fm" % (mark, height)


def exmouth_heights(events):
    """A height for each event. "~" marks an estimate."""
    texts = []
    for label, ep in events:
        height, seen = height_at(label, ep, ex.hist_cd)
        texts.append(height_text(height, "" if seen else "~"))
    return texts


def topsham_heights(events):
    """HW from 45180 where it has one. LW always from Exmouth, as 45180 goes flat."""
    texts = []
    for label, ep in events:
        height, seen = None, False
        if label == "HW":
            height, seen = height_at(label, ep, tq.hist_cd)
        if height is None:
            height, seen = height_at(label, ep, topsham_predicted())[0], False
        mark = "" if seen else "~"
        if (height is not None and label == "LW" and tq.is_fresh() and tq.is_cut()
                and height > tq.cd and abs(ep - time.time()) <= 2 * 3600):
            height, mark = tq.cd, "<="     # 45180 says it is at least this low
        texts.append(height_text(height, mark))
    return texts


def draw_tide_card(pal, cd, turns, source_age, heights_for):
    display.set_pen(pal["card"])
    display.rectangle(10, 82, 460, 158)

    key = tide_state()
    if cd is None:
        cd_str = "--.--m"
    else:
        cd_str = cd if isinstance(cd, str) else f"{cd:.2f}m"
    if source_age is None or source_age > MAX_EXTRAPOLATE_SECS:
        turns = (None, None)
    events = tide_events(turns) if clock_valid() else []

    old = key == "OLD DATA"     # The LEDs stay red; the box keeps the last trend
    if old:
        key = ex.trend or "NO TREND"    # Old data only ever comes from 45127
    display.set_pen(tide_pen(pal, key))     # One colour for everything in the box
    # Right: springs/neaps, then the closest HW or LW and the one after, with HW
    # always on top. Two columns: HW/LW above its height, and time to go above
    # the clock time
    rows = []
    marks = []      # HW and LW heights, to label the graph with
    for (label, ep), height in zip(events, heights_for(events)):
        rows.append(format_tide_countdown(label, ep) + (height,))
        number = height.lstrip("~<=")[:-1]
        if number != "--":
            marks.append((float(number), height))
    if not rows:
        rows = [("HW --h--m", "~--:--Z", "--m")]
    rows.sort(key=lambda r: not r[0].startswith("HW"))
    # The times end 20px inside the box ("Z" or "BST"), heights just left of them
    widest_time = max(display.measure_text(t, 3) for r in rows
                      for t in (r[0].split(" ", 1)[1], r[1]))
    widest_height = max(display.measure_text(r[2], 3) for r in rows)
    times = 450 - (widest_time + 1) // 2            # Centre of the times
    column = times - widest_time // 2 - 12 - widest_height // 2
    if clock_valid():
        left = column - widest_height // 2
        centred_one(spring_neap_text(time.time()), left, 450 - left, 90, 2)
    for i, (countdown, time_txt, height) in enumerate(rows):
        y = 114 + i * 66
        label, to_go = countdown.split(" ", 1)
        centred_one(label, column - 50, 100, y, 3)
        centred_one(height, column - 50, 100, y + 28, 3)
        centred_one(to_go, times - 70, 140, y, 3)
        centred_one(time_txt, times - 70, 140, y + 28, 3)

    # Left: what the tide is doing, with the height as large as will fit, the
    # same 20px in from the box as the times are on the right
    # Sized for the widest usual figure, so both tide pages match,
    # and clear of the HW/LW heights when the clock times are longer (BST)
    room = column - widest_height // 2 - 8 - 30
    scale = largest_scale(("8.88m", cd_str), min(212, room), 10)
    heading = tide_heading(key)
    middle = 30 + display.measure_text(cd_str, scale) // 2
    display.text(heading, max(30, middle - display.measure_text(heading, 3) // 2), 94, WIDTH, 3)
    if old:
        display.set_pen(pal["muted"])
    display.text(cd_str, 30, 180 - 4 * scale, WIDTH, scale)
    display.set_pen(tide_pen(pal, key))
    return marks


def tide_heading(key):
    """'FLOODING TIDE' and so on, as shown on the tide and water pages."""
    return key + " TIDE" if key in ("FLOODING", "EBBING", "SLACK") else key


def largest_scale(texts, width, biggest):
    """The biggest text size at which every one of texts fits the width."""
    scale = biggest
    while scale > 1 and max(display.measure_text(t, scale) for t in texts) > width:
        scale -= 1
    return scale


def updated_line(word, ep, stale_secs):
    """(text, colour) saying when a page's data was last fetched."""
    if ep is None:
        return "Waiting for data", "muted"
    age = age_of(ep)
    old = age is None or age > stale_secs
    ago = "" if age is None else " (%s ago)" % age_str(age)
    return "%s @%s%s%s" % (word, epoch_to_uk_time_str(ep), ago, " Old" if old else ""), \
        "alert" if old else "muted"


def gauge_line(station, shifted=False):
    """First line of a tide page: the gauge the figures come from."""
    return station.label + (" +%dm" % TOPSHAM_LAG_MINS if shifted else "")


def reading_line(station, time_shift=0, problem=""):
    """(text, colour) for the second line: when the gauge was last read."""
    if station.status.startswith(("Wi-Fi", "Syncing")):
        return station.status, "muted"
    age = station.age_secs()
    if age is None:
        note = "No readings" if station.latest_ep is None else "Saved data, clock not set"
        return problem + note, "alert" if problem else "muted"
    fresh = station.is_fresh()
    when = epoch_to_uk_time_str(station.latest_ep + time_shift)
    flag = "" if fresh else " Old"
    text = "%sReading @%s (%s ago)%s" % (problem, when, age_str(age), flag)
    if display.measure_text(text, 2) > 450:     # Keep the text full size
        text = "%s@%s (%s ago)%s" % (problem, when, age_str(age), flag)
    return (text,
            "muted" if fresh and not problem else "alert")


def draw_exmouth_screen(pal):
    problem = "" if ex.is_fresh() else "45127 OFFLINE. "
    draw_header_and_footer(pal, "EXMOUTH MARINA TIDE", gauge_line(ex),
                           *reading_line(ex, problem=problem))

    marks = draw_tide_card(pal, ex.cd, (ex.hw_epoch, ex.lw_epoch), ex.age_secs(),
                           exmouth_heights)

    draw_24h_curve_card(10, 248, 460, 172, (("Exmouth", "accent"),),
                        ex.hist_cd, pal, pred_pts=None, marks=marks)


def draw_topsham_screen(pal):
    live_ok = tq.is_live()
    exm = topsham_predicted()
    # With any 45180 data from the past 24h, the curve only uses Exmouth where
    # 45180 has flat-lined. All of it is shown if 45180 is completely offline.
    age = tq.age_secs()
    stored = tq.latest_ep is not None and (age is None or age <= 24 * 3600)
    if stored:      # Yellow line wherever 45180 has stopped following the tide
        tail = tq.latest_ep in tq.cut
        pred = [pt for pt in exm
                if (tail and pt[0] > tq.latest_ep)
                or any(abs(pt[0] - t) <= 480 for t in tq.cut)]
    else:
        pred = exm

    source = tq if live_ok else ex
    if live_ok:
        first, second = gauge_line(tq), reading_line(tq)
    else:
        gone = [s.label.split()[-1] for s in (tq, ex) if not s.is_fresh()]
        problem = "%s OFFLINE. " % " & ".join(gone) if gone else ""
        first = gauge_line(ex, shifted=True)
        second = reading_line(ex, TOPSHAM_LAG_MINS * 60, problem)
    draw_header_and_footer(pal, "TOPSHAM QUAY TIDE", first, *second)
    if live_ok:
        cd = tq.cd
    else:
        cd = exm[-1][1] if exm else None
        if tq.is_fresh() and tq.is_cut():
            if cd is None or cd > tq.cd:
                cd = "<=%.2fm" % tq.cd    # 45180 says it is at least this low
    marks = draw_tide_card(pal, cd, topsham_turning_points(), source.age_secs(),
                           topsham_heights)

    draw_24h_curve_card(10, 248, 460, 172, (("Topsham", "accent"), ("Exmouth +%dm" % TOPSHAM_LAG_MINS, "yellow")),
                        tq.hist_cd, pal, pred_pts=pred, marks=marks)


def wind_summary(rows):
    """(direction and speed, gusts, force, visibility) text for the wind boxes."""
    w_kts, g_kts = state["wind_kts"], state["gust_kts"]
    main = wind_text(w_kts)
    if state["wind_unit"] == "Bft":
        main = "Force %d" % beaufort(w_kts)
    gust = "--" if g_kts is None else wind_text(g_kts)
    seen = rows[0][5] if rows else None
    vis = "--" if seen is None else VIS_NAMES[visibility_class(seen)].replace("Very ", "V.")
    return (f"{deg_to_compass(state['wind_dir'])} {main}", gust,
            "F%d" % beaufort(w_kts), vis)


def draw_weather_screen(pal):
    rows = forecast_rows()
    colour, message = wind_alert(rows)
    if colour == "alert":
        status = message, "alert"
    else:
        status = updated_line("Updated", state["wx_checked"], SWW_STALE_SECS)
    draw_header_and_footer(pal, "EXE ESTUARY WX", "Open-Meteo forecast & cabin sensor", *status)

    display.set_pen(pal["card"])
    display.rectangle(10, 82, 226, 86)
    display.rectangle(244, 82, 226, 86)
    display.set_pen(pal["muted"])
    centred_one("AIR TEMP & SKY", 10, 226, 90, 2)
    centred_one("CABIN TEMP & RH", 244, 226, 90, 2)

    temp = state["temp_c"]
    temp_str = f"{temp:.1f}\u00b0C" if temp is not None else "--.-\u00b0C"
    display.set_pen(pal["primary"])
    centred_one(temp_str, 10, 226, 112, 4)
    in_temp, in_hum = state["in_temp"], state["in_hum"]
    centred_one(f"{in_temp:.1f}\u00b0C" if in_temp is not None else "--.-\u00b0C", 244, 226, 112, 4)
    display.set_pen(pal["accent"])
    centred_one(state["weather_desc"], 10, 226, 148, 2)
    centred_one(f"{in_hum:.0f}% RH" if in_hum is not None else "No sensor", 244, 226, 148, 2)

    display.set_pen(pal["card"])
    display.rectangle(10, 176, 226, 104)
    display.rectangle(244, 176, 226, 104)
    display.set_pen(pal["muted"])
    centred_one("WIND", 10, 226, 184, 2)
    centred_one("SUNRISE & SUNSET", 244, 226, 184, 2)

    w_kts = state["wind_kts"]
    g_kts = state["gust_kts"]
    if w_kts is not None:
        main, gust, force, vis = wind_summary(rows)
        display.set_pen(pal["primary"])
        centred_one(main, 10, 226, 206, 3)
        display.set_pen(pal["amber"])
        centred_one(f"Gusts {gust}", 10, 226, 236, 2)
        centred_one(f"{force}  Vis {vis}", 10, 226, 256, 2)
    else:
        display.set_pen(pal["muted"])
        centred_one("Waiting...", 10, 226, 212, 3)

    rise, sunset = sun_times(time.time()) if clock_valid() else (None, None)
    for label, ep, y in (("Rise", rise, 212), ("Set", sunset, 248)):
        text = "--:--" if ep is None else epoch_to_uk_time_str(ep)
        scale = 3 if display.measure_text(text, 3) <= 145 else 2
        pen = pal["yellow"] if label == "Rise" else pal["amber"]
        centred_parts(((label, pal["muted"], 2), (text, pen, scale)), 244, 226, y)

    draw_barometer_card(10, 288, 460, 132, pal)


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
    est = state["baro"]
    cabin = state["cabin_baro"]
    live = cabin_pressure()
    if live is not None and state["clock_ok"]:
        cabin = cabin + [[time.time(), live]]

    pres = state["pressure"]
    display.set_pen(pal["muted"])
    display.text("BAROMETER", x + 12, y + 10, WIDTH, 2)
    left_end = x + 12 + display.measure_text("BAROMETER", 2)
    if len(est) >= 4:
        words = pressure_tendency(est)
        falling_fast = "alling" in words and est[-4][1] - est[-1][1] > 1.5
        display.set_pen(pal["amber"] if falling_fast else pal["primary"])
        display.text(words, left_end + 10, y + 10, WIDTH, 2)
        left_end += 10 + display.measure_text(words, 2)

    # Readings on the same line, shortened only if a long tendency needs the room
    room = x + w - 12 - left_end - 12
    for form, scale in (("%.1f", 2), ("%.0f", 2), ("%.0f", 1)):
        est_text = "Est " + (form % pres if pres is not None else "--")
        cabin_text = "Cabin " + (form % live if live is not None else "--")
        cabin_w = display.measure_text(cabin_text, scale)
        total = display.measure_text(est_text, scale) + 10 + cabin_w
        if total <= room:
            break
    display.set_pen(pal["yellow"])
    display.text(est_text, x + w - 12 - total, y + 10, WIDTH, scale)
    display.set_pen(pal["accent"])
    display.text(cabin_text, x + w - 12 - cabin_w, y + 10, WIDTH, scale)

    ends = [series[-1][0] for series in (est, cabin) if series]
    if not ends:
        display.set_pen(pal["muted"])
        centred("Waiting for pressure history...", x, w, y + 80, 2)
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

    left, top = x + 70, y + 38
    plot_w, plot_h = w - 86, h - 64
    display.set_pen(pal["card_alt"])
    for line_y in (top, top + plot_h // 2, top + plot_h):
        display.line(left, line_y, left + plot_w, line_y)

    display.set_pen(pal["muted"])
    display.text(f"{high:.0f}", x + 12, top - 6, 56, 2)
    display.text(f"{low:.0f}", x + 12, top + plot_h - 10, 56, 2)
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


def attitude():
    """(heel, pitch) from the calibrated level. + heel is to Starboard."""
    level_roll, level_pitch, _ = state["cal"]
    return (-HEEL_SIGN * (state["roll"] - level_roll),
            PITCH_SIGN * (state["pitch"] - level_pitch))


def half_degrees(angle):
    """Size of an angle to the nearest 0.5 degree (no sign)."""
    return math.floor(abs(angle) * 2 + 0.5) / 2


def heel_reading(heel):
    """(text, colour) for a heel angle. Level is yellow, like pitch."""
    size = half_degrees(heel)
    if size == 0:
        return "0.0\u00b0", "yellow"
    if heel > 0:
        return f"{size:.1f}\u00b0Stbd", "green"
    return f"{size:.1f}\u00b0Port", "alert"


def pitch_reading(pitch):
    """Signed pitch text for the Sensors page."""
    size = half_degrees(pitch)
    if size == 0:
        return "0.0\u00b0"
    return f"{'+' if pitch > 0 else '-'}{size:.1f}\u00b0"


def draw_calibrate_button(pal):
    display.set_pen(pal["card_alt"])
    display.rectangle(*AREA_CALIBRATE)
    display.set_pen(pal["accent"])
    centred_one("CALIBRATE", AREA_CALIBRATE[0], AREA_CALIBRATE[2], 96, 2)


def draw_sensors_screen(pal):
    found = lsm is not None or state["lux"] is not None or cabin_pressure() is not None
    draw_header_and_footer(pal, "CABIN & BOAT IMU", "Multi-Sensor Stick",
                           "Live readings" if found else "Sensor stick not detected",
                           "muted" if found else "alert")

    display.set_pen(pal["card"])
    display.rectangle(10, 82, 460, 206)
    display.set_pen(pal["accent"])
    display.text("ATTITUDE & MOTION", 22, 96, 270, 2)

    if lsm is not None:
        draw_calibrate_button(pal)

        mx, my, mz = state["motion"]
        heel, pitch = attitude()
        heel_text, heel_colour = heel_reading(heel)
        level_yaw = state["cal"][2]
        yaw = state["gyro"][2] - level_yaw
        rows = (("Heel/Roll", heel, 45, heel_text, heel_colour),
                ("Pitch", pitch, 45, pitch_reading(pitch), "yellow"),
                ("Yaw /s", yaw, 45, f"{yaw:+.1f}", "yellow"),
                ("Move X", mx, 0.5, f"{mx:+.2f}g", "yellow"),
                ("Move Y", my, 0.5, f"{my:+.2f}g", "yellow"),
                ("Move Z", mz, 0.5, f"{mz:+.2f}g", "yellow"))
        bar_x, bar_w = 148, 190
        center = bar_x + bar_w // 2
        for i, (label, value, limit, text, colour) in enumerate(rows):
            y = 130 + i * 27
            display.set_pen(pal["primary"])
            display.text(label, 22, y, 114, 2)
            display.text(text, 352, y, 120, 2)
            display.set_pen(pal["card_alt"])
            display.rectangle(bar_x, y + 2, bar_w, 12)
            display.set_pen(pal["muted"])
            display.line(center, y - 1, center, y + 17)
            share = max(-1.0, min(1.0, value / limit))
            display.set_pen(pal[colour])
            display.circle(int(center + share * (bar_w // 2 - 7)), y + 8, 6)
    else:
        display.set_pen(pal["muted"])
        display.text("LSM6DS3 IMU not detected", 22, 140, 410, 2)

    mode = "NIGHT MODE" if state["night_mode"] else "DAY MODE"
    lines = [f"{mode} | Backlight {int(state['backlight'] * 100)}%"]
    if state["lux"] is not None:
        lines.append(f"Light: {state['lux']:.1f} lux")
        lines.append(f"Prox: {state['prox']}")
    else:
        lines.append("Light sensor not detected")
    if lsm is not None:
        ax, ay, az = state["acc"]
        gx, gy, gz = state["gyro"]
        lines.append(f"G: {ax:+.2f}, {ay:+.2f}, {az:+.2f}")
        lines.append(f"Gyro: {gx:+.0f}, {gy:+.0f}, {gz:+.0f} deg/s")
    lines.append(f"Rear LEDs: {led_percent()}% (pad Y)")
    lines.append("SD card: OK" if sd_ok else "No SD: using internal memory")

    display.set_pen(pal["muted"])
    for i, line in enumerate(lines):
        display.text(line, 10, 296 + i * 18, 450, 2)


# --- 3D SAILING BOAT: Sadler 25 Mk III, twin bilge keels ---
# Metres. x is forward, y to Starboard and z up, with the waterline at z = 0.
# LOA 7.42, waterline about 5.84, beam 2.67, draft 0.91, air draft 12.10.
# The hull lines, coachroof and sail shapes are estimates.
BOAT_POINTS = (
    (3.72, 0, 0.98), (1.9, -0.98, 0.88), (-0.4, -1.335, 0.78), (-3.7, -0.9, 0.82),  # 0-3 deck, Port
    (-3.7, 0.9, 0.82), (-0.4, 1.335, 0.78), (1.9, 0.98, 0.88),                      # 4-6 deck, Stbd
    (2.95, 0, 0), (1.7, -0.68, -0.22), (-0.4, -1.0, -0.33), (-2.95, -0.65, 0),      # 7-10
    (-2.95, 0.65, 0), (-0.4, 1.0, -0.33), (1.7, 0.68, -0.22))                       # 11-13
BOAT_HULL = (
    ("port", (0, 1, 8, 7)), ("port", (1, 2, 9, 8)), ("port", (2, 3, 10, 9)),
    ("stbd", (6, 0, 7, 13)), ("stbd", (5, 6, 13, 12)), ("stbd", (4, 5, 12, 11)),
    ("stern", (3, 4, 11, 10)),
    ("bottom", (7, 8, 13)), ("bottom", (8, 9, 12, 13)), ("bottom", (9, 10, 11, 12)),
    ("deck", (0, 6, 5, 2, 1)), ("deck", (2, 5, 4, 3)))
BOAT_BILGE_KEELS = tuple(      # Splayed out a little, one each side
    ((0.45, side * 0.7, -0.25), (-1.25, side * 0.72, -0.28),
     (-1.15, side * 0.92, -0.91), (0.1, side * 0.92, -0.91)) for side in (-1, 1))
BOAT_SKEG = ((-2.45, 0, -0.1), (-3.0, 0, 0), (-3.15, 0, -0.75), (-2.85, 0, -0.75))
BOAT_RUDDER = ((-3.62, 0, 0.9), (-3.88, 0, 0.9), (-3.45, 0, -0.8), (-3.15, 0, -0.8))  # Transom hung
BOAT_COCKPIT = ((-1.6, -0.55, 0.83), (-3.1, -0.5, 0.84), (-3.1, 0.5, 0.84), (-1.6, 0.55, 0.83))
BOAT_CABIN = (
    (1.75, -0.5, 0.86), (-1.45, -0.85, 0.8), (-1.45, 0.85, 0.8), (1.75, 0.5, 0.86),  # 0-3 foot
    (1.25, -0.42, 1.25), (-1.4, -0.7, 1.32), (-1.4, 0.7, 1.32), (1.25, 0.42, 1.25),  # 4-7 roof
    (0.9, -0.63, 0.99), (-0.9, -0.77, 0.98), (-0.9, -0.73, 1.14), (0.9, -0.59, 1.13),  # windows
    (0.9, 0.63, 0.99), (-0.9, 0.77, 0.98), (-0.9, 0.73, 1.14), (0.9, 0.59, 1.13))
BOAT_CABIN_FACES = (
    ("cabin", (0, 1, 5, 4)), ("cabin", (2, 3, 7, 6)), ("cabin", (1, 2, 6, 5)),
    ("cabin", (3, 0, 4, 7)), ("cabin", (4, 5, 6, 7)),
    ("window", (8, 9, 10, 11)), ("window", (12, 13, 14, 15)))
BOAT_MAIN = ((0.5, 0, 11.75), (0.5, 0, 2.2), (-2.15, 0, 2.2), (-1.9, 0, 7.0))   # Curved leech
SAIL_NUMBER = "273"              # Digits only, shown halfway up the mainsail
BOAT_JIB = ((0.9, 0, 10.9), (3.62, 0, 1.12), (0.45, 0, 1.65))     # Masthead rig
BOAT_RGB = {
    "port": (215, 60, 60), "stbd": (40, 165, 90), "stern": (215, 220, 228),
    "bottom": (45, 75, 130), "deck": (200, 165, 115), "cabin": (235, 238, 242),
    "keel": (120, 132, 150), "window": (40, 52, 70), "cockpit": (135, 110, 80), "main": (245, 242, 225), "jib": (220, 215, 195),
    "mast": (190, 198, 210), "sea": (16, 50, 82),
}
BOAT_SHADES = (0.6, 0.8, 1.0)


def boat_pens(night):
    pens = {}
    for name, (r, g, b) in BOAT_RGB.items():
        if night:       # Keep night vision: brightness only, in red
            lum = (r * 3 + g * 6 + b) // 10
            r, g, b = lum, lum // 8, lum // 10
        pens[name] = [display.create_pen(int(r * k), int(g * k), int(b * k))
                      for k in BOAT_SHADES]
    return pens


BOAT_PENS = (boat_pens(False), boat_pens(True))
SAIL_BLACK = display.create_pen(0, 0, 0)
# Digit strokes on a 1 x 2 grid (across, up), so the number can tilt with the sail
_A, _B, _C = ((0, 2), (1, 2)), ((1, 2), (1, 1)), ((1, 1), (1, 0))
_D, _E, _F, _G = ((0, 0), (1, 0)), ((0, 1), (0, 0)), ((0, 2), (0, 1)), ((0, 1), (1, 1))
DIGIT_STROKES = {
    "0": (_A, _B, _C, _D, _E, _F), "1": (_B, _C), "2": (_A, _B, _G, _E, _D),
    "3": (_A, _B, _G, _C, _D), "4": (_F, _G, _B, _C), "5": (_A, _F, _G, _C, _D),
    "6": (_A, _F, _E, _D, _C, _G), "7": (_A, _B, _C),
    "8": (_A, _B, _C, _D, _E, _F, _G), "9": (_A, _B, _C, _D, _F, _G),
}
CAM_YAW = math.radians(38)      # Seen from astern, a little to Starboard...
CAM_TILT = math.radians(12)     # ...and slightly above
BOAT_SCALE = 20                 # Pixels per metre
BOAT_WATERLINE = 340            # Screen height of the sea


def boat_view(points, heel, pitch):
    """Heel and pitch the points, then give (screen x, screen y, depth) for each."""
    sh, ch = math.sin(math.radians(heel)), math.cos(math.radians(heel))
    sp, cp = math.sin(math.radians(pitch)), math.cos(math.radians(pitch))
    sy, cy = math.sin(CAM_YAW), math.cos(CAM_YAW)
    st, ct = math.sin(CAM_TILT), math.cos(CAM_TILT)
    seen = []
    for x, y, z in points:
        y, z = y * ch + z * sh, z * ch - y * sh             # Heel
        x, z = x * cp - z * sp, x * sp + z * cp             # Pitch
        right, away = y * cy + x * sy, x * cy - y * sy      # Camera
        up, away = z * ct + away * st, away * ct - z * st
        seen.append((240 + right * BOAT_SCALE, BOAT_WATERLINE - up * BOAT_SCALE, away))
    return seen


def fill_face(pts):
    x0, y0 = int(pts[0][0]), int(pts[0][1])
    for i in range(1, len(pts) - 1):
        display.triangle(x0, y0, int(pts[i][0]), int(pts[i][1]),
                         int(pts[i + 1][0]), int(pts[i + 1][1]))


def facing(pts):
    """How squarely a face points at the viewer: 0 (edge on) to 1. Negative if away."""
    (ax, ay, ad), (bx, by, bd), (cx, cy, cd) = pts[0], pts[1], pts[2]
    # Normal in view units: right, up, away
    u = ((bx - ax) / BOAT_SCALE, (ay - by) / BOAT_SCALE, bd - ad)
    v = ((cx - ax) / BOAT_SCALE, (ay - cy) / BOAT_SCALE, cd - ad)
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    size = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
    return n, size


def draw_solid(points, faces, centre, pens, heel, pitch):
    """Draw the faces of a convex shape that point at the viewer."""
    seen = boat_view(points, heel, pitch)
    mid = boat_view((centre,), heel, pitch)[0]
    for name, index in faces:
        pts = [seen[i] for i in index]
        n, size = facing(pts)
        if not size:
            continue
        out = (sum(p[0] for p in pts) / len(pts) - mid[0]) / BOAT_SCALE * n[0] \
            + (mid[1] - sum(p[1] for p in pts) / len(pts)) / BOAT_SCALE * n[1] \
            + (sum(p[2] for p in pts) / len(pts) - mid[2]) * n[2]
        if out < 0:
            n = (-n[0], -n[1], -n[2])
        if n[2] >= 0:
            continue                    # Facing away
        light = -n[2] / size
        display.set_pen(pens[name][2 if light > 0.6 else 1 if light > 0.3 else 0])
        fill_face(pts)


def draw_spar(a, b, width):
    for dx in range(width):
        display.line(int(a[0]) + dx, int(a[1]), int(b[0]) + dx, int(b[1]))


def draw_sail_number(heel, pitch):
    """SAIL_NUMBER in black, upright on the mainsail however the boat lies."""
    centre, low, high = boat_view(((-0.55, 0, 7.0), (-0.55, 0, 6.0), (-0.55, 0, 8.0)),
                                  heel, pitch)
    ux, uy = high[0] - low[0], high[1] - low[1]      # "Up the sail" on screen
    size = math.sqrt(ux * ux + uy * uy) or 1
    ux, uy = ux / size, uy / size
    rx, ry = -uy, ux                                 # ...and "along it"
    width, half_height, step = 6, 6, 9               # Pixels
    start = -(step * len(SAIL_NUMBER) - (step - width)) / 2
    display.set_pen(SAIL_BLACK)
    for i, digit in enumerate(SAIL_NUMBER):
        for stroke in DIGIT_STROKES.get(digit, ()):
            ends = []
            for across, up in stroke:
                along = start + i * step + across * width
                high_up = (up - 1) * half_height
                ends.append((int(round(centre[0] + rx * along + ux * high_up)),
                             int(round(centre[1] + ry * along + uy * high_up))))
            (x1, y1), (x2, y2) = ends
            for dx, dy in ((0, 0), (1, 0), (0, 1)):  # A little bolder
                display.line(x1 + dx, y1 + dy, x2 + dx, y2 + dy)


def draw_boat(heel, pitch, pens):
    display.set_pen(pens["sea"][2])
    display.rectangle(18, BOAT_WATERLINE, 444, 364 - BOAT_WATERLINE)

    def flat(name, shape, shade=1):
        display.set_pen(pens[name][shade])
        fill_face(boat_view(shape, heel, pitch))

    def appendages():
        for keel in BOAT_BILGE_KEELS:
            flat("keel", keel)
        flat("keel", BOAT_SKEG, 0)

    # Keels go behind the hull unless the bottom is turned towards us
    foot, below = boat_view(((0, 0, 0), (0, 0, -1)), heel, pitch)
    under = below[2] < foot[2] - 0.05
    if not under:
        appendages()
    draw_solid(BOAT_POINTS, BOAT_HULL, (0, 0, 0.25), pens, heel, pitch)
    if under:
        appendages()
    else:
        flat("cockpit", BOAT_COCKPIT, 2)
        draw_solid(BOAT_CABIN, BOAT_CABIN_FACES, (0, 0, 1.05), pens, heel, pitch)
    flat("keel", BOAT_RUDDER, 2)        # We look from astern, so it is in front

    (head, gooseneck, boom_end, bow, stern, mast_foot, chain_p, chain_s,
     spread_p, spread_s, hounds, rudder_head, tiller) = boat_view(
        ((0.55, 0, 12.1), (0.55, 0, 2.15), (-2.25, 0, 2.15), (3.72, 0, 1), (-3.7, 0, 0.82),
         (0.55, 0, 1.25), (0.35, -1.25, 0.8), (0.35, 1.25, 0.8),
         (0.45, -0.75, 6.8), (0.45, 0.75, 6.8), (0.55, 0, 6.8),
         (-3.75, 0, 0.95), (-2.4, 0, 1.15)), heel, pitch)
    display.set_pen(pens["mast"][0])
    draw_spar(head, stern, 1)           # Backstay
    for spreader, chain in ((spread_p, chain_p), (spread_s, chain_s)):
        draw_spar(head, spreader, 1)    # Shrouds, over the spreaders
        draw_spar(spreader, chain, 1)
        draw_spar(hounds, spreader, 1)
    flat("main", BOAT_MAIN, 2)
    flat("jib", BOAT_JIB, 2)
    display.set_pen(pens["mast"][2])
    draw_spar(mast_foot, head, 3)
    draw_spar(gooseneck, boom_end, 2)
    draw_spar(head, bow, 1)             # Forestay
    draw_spar(rudder_head, tiller, 2)
    draw_sail_number(heel, pitch)


def draw_boat_screen(pal):
    found = lsm is not None
    draw_header_and_footer(pal, "BOAT ATTITUDE", "Multi-Sensor Stick",
                           "Live readings" if found else "LSM6DS3 IMU not detected",
                           "muted" if found else "alert")
    display.set_pen(pal["card"])
    display.rectangle(10, 82, 460, 338)
    display.set_pen(pal["accent"])
    display.text("SADLER 25", 22, 96, 200, 2)
    display.set_pen(pal["muted"])
    display.text("Mk III", 22, 118, 200, 2)
    display.text("Bilge keels", 22, 136, 200, 2)

    heel, pitch = attitude() if found else (0.0, 0.0)
    # The model stops short of a knockdown so that it stays on the screen
    draw_boat(max(-60, min(60, heel)), max(-40, min(40, pitch)),
              BOAT_PENS[1 if state["night_mode"] else 0])
    if found:
        draw_calibrate_button(pal)

    heel_text, heel_colour = heel_reading(heel)
    size = half_degrees(pitch)
    if size == 0:
        pitch_text = "0.0\u00b0"
    else:
        pitch_text = f"{size:.1f}\u00b0 " + ("Bow up" if pitch > 0 else "Bow dn")
    for title, text, colour, x in (("HEEL", heel_text if found else "--", heel_colour, 10),
                                   ("PITCH", pitch_text if found else "--", "yellow", 240)):
        display.set_pen(pal["muted"])
        centred_one(title, x, 230, 368, 2)
        display.set_pen(pal[colour])
        centred_one(text, x, 230, 390, 3)


def barb_parts(kts):
    """(pennants, full barbs, half barbs) for a speed, to the nearest 5 knots."""
    fives = int(kts / 5 + 0.5)
    pennants, fives = fives // 10, fives % 10
    return pennants, fives // 2, fives % 2


def thick_line(x0, y0, x1, y1):
    """A line 3 pixels wide."""
    x0, y0, x1, y1 = round(x0), round(y0), round(x1), round(y1)
    dx, dy = (1, 0) if abs(y1 - y0) > abs(x1 - x0) else (0, 1)
    for k in (-1, 0, 1):
        display.line(x0 + k * dx, y0 + k * dy, x1 + k * dx, y1 + k * dy)


def draw_wind_barb(cx, cy, kts, degrees, pal):
    """Station circle and barb. The staff points to where the wind comes from."""
    pennants, fulls, halves = barb_parts(kts)
    if not (pennants or fulls or halves):
        display.set_pen(pal["primary"])     # Calm: two rings and no staff
        display.circle(cx, cy, 20)
        display.set_pen(pal["card"])
        display.circle(cx, cy, 17)
        display.set_pen(pal["primary"])
        display.circle(cx, cy, 9)
        display.set_pen(pal["card"])
        display.circle(cx, cy, 6)
        return

    angle = math.radians(degrees)
    ux, uy = math.sin(angle), -math.cos(angle)      # Along the staff
    sx, sy = -uy, ux        # Barbs sit clockwise of the staff (N. Hemisphere)

    def point(along, out=0):
        return cx + ux * along + sx * out, cy + uy * along + sy * out

    tip = 78
    display.set_pen(pal["primary"])
    thick_line(*(point(0) + point(tip)))
    display.circle(cx, cy, 7)

    at = tip
    for _ in range(pennants):
        x0, y0 = point(at)
        x1, y1 = point(at, 28)
        x2, y2 = point(at - 11)
        display.triangle(round(x0), round(y0), round(x1), round(y1),
                         round(x2), round(y2))
        at -= 13
    for _ in range(fulls):
        thick_line(*(point(at) + point(at + 12, 28)))
        at -= 11
    if halves:
        if not (pennants or fulls):
            at -= 11        # A lone half barb sits in from the end
        thick_line(*(point(at) + point(at + 6, 14)))


def draw_wind_screen(pal):
    rows = forecast_rows()
    colour, message = wind_alert(rows)
    if colour == "alert":
        status = message, "alert"
    else:
        status = updated_line("Updated", state["wx_checked"], SWW_STALE_SECS)
    draw_header_and_footer(pal, "EXE ESTUARY WIND", "Open-Meteo forecast", *status)

    display.set_pen(pal["card"])
    display.rectangle(10, 82, 460, 100)
    display.rectangle(10, 190, 460, 230)
    display.set_pen(pal["muted"])
    centred_one("WIND", 10, 460, 90, 2)

    w_kts = state["wind_kts"]
    if w_kts is None:
        centred_one("Waiting...", 10, 460, 120, 3)
        return
    main, gust, force, vis = wind_summary(rows)
    display.set_pen(pal["primary"])
    centred_one(main, 10, 460, 114, 4)
    display.set_pen(pal["amber"])
    centred_one(f"Gusts {gust}", 10, 230, 156, 2)
    centred_one(f"{force}  Vis {vis}", 240, 230, 156, 2)

    degrees = state["wind_dir"]
    cx, cy = 240, 305
    display.set_pen(pal["muted"])
    display.circle(cx, cy, 107)
    display.set_pen(pal["card"])
    display.circle(cx, cy, 105)
    display.set_pen(pal["muted"])
    for name, dx, dy in (("N", 0, -93), ("E", 93, 0), ("S", 0, 93), ("W", -93, 0)):
        width = display.measure_text(name, 2)
        display.text(name, cx + dx - width // 2, cy + dy - 7, WIDTH, 2)

    # Key down the left, what this barb shows down the right
    for i, text in enumerate(("Half 5", "Line 10", "Flag 50", "knots")):
        display.text(text, 22, 200 + i * 22, 110, 2)
    total = sum(n * v for n, v in zip(barb_parts(w_kts), (50, 10, 5)))
    for i, text in enumerate(("From", "%d\u00b0" % (int(degrees + 0.5) % 360),
                              "Barb", "%d kt" % total if total else "Calm")):
        width = display.measure_text(text, 2)
        display.text(text, 458 - width, 200 + i * 22, WIDTH, 2)

    draw_wind_barb(cx, cy, w_kts, degrees, pal)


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
    elif page_idx == PAGE_WIND:
        draw_wind_screen(pal)
    elif page_idx == PAGE_BOAT:
        draw_boat_screen(pal)
    else:
        draw_sensors_screen(pal)

    set_tide_leds()      # Keep the LEDs matched to what is on screen
    presto.update()


# Network jobs run one per loop pass so touch is handled in between
jobs = []


def queue_refresh(full=True):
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
    start = time.ticks_ms()
    online = ensure_wifi()
    print("Wi-Fi check:", time.ticks_diff(time.ticks_ms(), start), "ms",
          "" if online else "(not connected)")
    if not online:
        ex.status = tq.status = "Wi-Fi down: see secrets.py"
        return
    if not state["clock_ok"]:
        jobs.append(sync_clock)

    def refresh_exmouth():      # Named, so the timings say which is which
        fetch_ea_station(ex, full)

    def refresh_topsham():
        fetch_ea_station(tq, full)

    jobs.append(refresh_exmouth)
    jobs.append(refresh_topsham)
    jobs.append(fetch_weather_data)
    # Allow a few minutes' slack so "hourly" doesn't slip to every 75 minutes
    age = age_of(state["inshore_checked"])
    if full or age is None or age >= INSHORE_INTERVAL_SECS - 5 * 60:
        jobs.append(fetch_inshore)
    jobs.append(fetch_overflows)
    state["syncing"] = True


def run_next_job():
    job = jobs.pop(0)
    name = getattr(job, "__name__", "unknown")
    start = time.ticks_ms()
    try:
        job()
    except Exception as e:
        print("Job failed:", name, e)
    print("Job:", name, "Duration:", time.ticks_diff(time.ticks_ms(), start), "ms")
    state["syncing"] = bool(jobs)
    if not jobs:
        save_cache()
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
    elif state["page_idx"] in (PAGE_SENSORS, PAGE_BOAT) and inside(AREA_CALIBRATE, x, y):
        calibrate()
    elif state["page_idx"] == PAGE_WEATHER and inside(AREA_WIND, x, y):
        toggle_units()
    elif state["page_idx"] == PAGE_WIND and inside(AREA_WIND_PAGE, x, y):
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

    last_update = last_sensor_tick = last_boat_tick = time.ticks_ms()
    last_touch = time.ticks_add(last_update, -1000)
    touch_active = False
    start_x = start_y = last_x = 0

    while True:
        try:
            touch.poll()
            now = time.ticks_ms()

            poll_light()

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
                render_ui()

            if state["page_idx"] == PAGE_BOAT and elapsed_over(now, last_boat_tick,
                                                              BOAT_INTERVAL_MS - 1):
                last_boat_tick = now
                read_imu()
                render_ui()

            # After a power cut Wi-Fi may be slow: retry every minute for the time
            if not state["clock_ok"] and not jobs and elapsed_over(now, last_update, 60000):
                last_update = now
                queue_refresh()

            if elapsed_over(now, last_update, UPDATE_INTERVAL_MS - 1):
                last_update = now
                queue_refresh(full=False)

            if jobs and not touch_active:
                run_next_job()

            time.sleep(0.05)
        except Exception as e:
            print("Loop error:", e)
            time.sleep(1)


main()
