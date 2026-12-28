# Topsham Tides & Weather

A tide and weather display for sailors on the Exe Estuary, written in MicroPython for the Pimoroni Presto.

> **Not for navigation.** This is a hobby app that estimates some values. Check official tide tables, charts and forecasts before going afloat. It has been tested in simulation only, not yet verified on hardware.

## Hardware

- [Pimoroni Presto](https://shop.pimoroni.com/products/presto) (480 x 480 touchscreen)

Optional extras from the Presto Starter Kit (the app runs without them):

- Multi-Sensor Stick: BME280 (cabin temperature, humidity, pressure), LTR-559 (light), LSM6DS3 (motion)
- Qw/ST Pad
- microSD card (a 4GB FAT32 card is known to work)

## Setup

1. Install the Presto MicroPython firmware from [pimoroni/presto](https://github.com/pimoroni/presto).
2. Put your Wi-Fi details in `secrets.py` on the Presto:
   ```python
   WIFI_SSID = "your network"
   WIFI_PASSWORD = "your password"
   ```
3. Copy `topsham_tides_weather.py` to the Presto.
4. Run it from the launcher or Thonny. To start it at power-on, save it as `main.py`.

## Pages

| Page | Shows |
|---|---|
| Exmouth | Exmouth Marina tide height, state, nearest high/low water, 24h curve |
| Topsham | The same for Topsham Quay |
| Weather | Air and cabin temperature, wind, sunrise/sunset, 24h barometer |
| Forecast | Next 24h off Exmouth: wind, sea state, weather, visibility |
| Water Quality | South West Water storm overflow alerts near the estuary |
| Sensors | Heel, pitch, yaw, movement and device status |

The forecast page is the app's own estimate. It is not the Met Office Shipping or Inshore Waters Forecast.

## Controls

**Touch:** swipe, or tap **< Previous** / **Next >**, to change page. Tap the wind box to change units. Tap **CALIBRATE** on the Sensors page to zero the motion readings. At night, the first touch only wakes the screen.

**Qw/ST Pad:**

| Button | Action |
|---|---|
| Left / Right | Previous / next page |
| Up / Down | Scroll the water quality list |
| A | Refresh data |
| B | Day / night mode |
| X | Wind units (kt, mph, kph, Beaufort) |
| Y | Rear LEDs on / off |

## Reading the tide pages

Heights are in metres above Chart Datum. To get depth of water, add the tide height to the charted depth. Over a drying height, subtract the drying height from the tide height.

The text in the tide box and the rear LEDs share a colour:

| State | Meaning | Colour |
|---|---|---|
| Flooding | Rising | Green |
| Ebbing | Falling | Orange |
| Slack | Within 3 cm over the last 30 minutes | Purple |
| No trend | Not enough readings | Grey |
| Old data | Reading is out of date | Red |

In night mode everything is red.

- **HW / LW times** are the app's own estimates, not tide table predictions.
- **OLD** means the latest reading is more than 45 minutes old. Gauge data does not always arrive every 15 minutes.
- **OFFLINE** means the gauge has no recent reading.

## When the Topsham gauge "bottoms out"

Near low water the Topsham gauge (45180) can stop following the tide and hold one level. The app detects this when:

- four readings in a row (45 minutes) stay within 1 cm,
- the level is no higher than 3.5 m, and
- Exmouth is still moving, or sits clearly above or below that level.

The page then shows **LOW** and estimates Topsham from Exmouth, 25 minutes later. The estimate is drawn in yellow on the graph.

Limits:

- For the first 45 minutes, the flat reading is still shown as live.
- The estimate needs recent Exmouth data.
- **The estimate can overstate the depth.** Allow a good margin at low water.

## Night mode and brightness

- Night mode switches on in complete darkness and off when light returns. Button B overrides it until the light changes.
- By day, brightness follows the ambient light, from 15% to 100%.

## Saved data

- Settings and the latest data are kept in the Presto's internal memory (`/appdata`), and on the SD card if fitted.
- With an SD card, the app also keeps logs: `cabin.csv`, `levels.csv` and `overflows.csv`.

## Settings you can change

These are near the top of the script.

| Setting | Default | Purpose |
|---|---|---|
| `TOPSHAM_LAG_MINS` | 25 | Delay from Exmouth to Topsham |
| `EXMOUTH_CD_OFFSET` | 1.83 | Converts the Exmouth gauge to Chart Datum (m) |
| `TOPSHAM_CD_OFFSET` | 1.75 | Converts the Topsham gauge to Chart Datum (m) |
| `CABIN_PRES_OFFSET` | 0.0 | Pressure sensor calibration (hPa) |
| `UPDATE_INTERVAL_MS` | 15 minutes | How often online data is refreshed |
| `NIGHT_LUX_ON` / `NIGHT_LUX_OFF` | 0.2 / 1.0 | Light levels for night mode |
| `MIN_BACKLIGHT` | 0.15 | Lowest daytime brightness |

The Chart Datum offsets come from reports quoting Admiralty Tide Tables. They have not been checked against the tables directly.

## Data sources

- [Environment Agency flood-monitoring API](https://environment.data.gov.uk/flood-monitoring/doc/reference): tide gauges 45127 (Exmouth) and 45180 (Topsham)
- [Open-Meteo](https://open-meteo.com/): weather and marine forecasts
- [South West Water](https://www.southwestwater.co.uk/) open data: storm overflows (CC BY 4.0)

This project is not affiliated with or endorsed by any of these organisations.
