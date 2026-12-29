# Topsham Tides & Weather

A tide and weather display for sailors on the Exe Estuary, written in MicroPython for the Pimoroni Presto.

> **Not for navigation.** This is a hobby app that estimates some values. Check official tide tables, charts and forecasts before going afloat. It has been tested in simulation only, not yet verified on hardware.

## Screens

Simulated with sample data, not photographed from a Presto.

| Exmouth | Topsham |
|---|---|
| ![Exmouth page](screen_exmouth.png) | ![Topsham page](screen_topsham.png) |

| Weather | Forecast |
|---|---|
| ![Weather page](screen_weather.png) | ![Forecast page](screen_forecast.png) |

| Water Quality | Sensors |
|---|---|
| ![Water Quality page](screen_water.png) | ![Sensors page](screen_sensors.png) |

## Hardware

- [Pimoroni Presto](https://shop.pimoroni.com/products/presto) (480 x 480 touchscreen)

Optional extras from the Presto Starter Kit (the app runs without them):

- Multi-Sensor Stick: BME280 (cabin temperature, humidity, pressure), LTR-559 (light), LSM6DS3 (motion)
- Qw/ST Pad
- microSD card (a 4GB FAT32 card is known to work)

## Setup

1. Install the Presto MicroPython firmware from [pimoroni/presto](https://github.com/pimoroni/presto).
2. Put your Wi-Fi details in `secrets.py` on the Presto, preferred network first:
   ```python
   WIFI_NETWORKS = {
       "home network": "password",
       "boat or phone hotspot": "password",
   }

   # Keep these too: Pimoroni's built-in apps use them
   WIFI_SSID = "home network"
   WIFI_PASSWORD = "password"
   ```
   The app scans and joins the first saved network in range. Only 2.4 GHz networks work, and hidden networks are not found. With no `WIFI_NETWORKS`, it uses `WIFI_SSID`.
3. Copy `topsham_tides_weather.py` to the Presto.
4. Run it from the launcher or [Thonny, Python IDE for beginners](https://thonny.org/). To start it at power-on, save it as `main.py`.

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

The warning line follows the Inshore Waters Forecast threshold of force 6 and above, for the next 24 hours:

| Force | Warning |
|---|---|
| 6 | STRONG BREEZE |
| 7 | NEAR GALE |
| 8 | GALE |
| 9 | SEVERE GALE |
| 10 | STORM |
| 11 | VIOLENT STORM |
| 12 | HURRICANE |

It names the strongest force expected. The time shown is when force 8 is first reached, or force 6 if there is no gale. It is not an official warning. Check the [Met Office coast and sea forecasts](https://weather.metoffice.gov.uk/guides/coast-and-sea).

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

Every page has two lines under its title: the first says where the data comes from, the second how current it is. On the Topsham page, **45127 +25m** means Exmouth readings are being used, shifted by 25 minutes.

The tide box is headed **FLOODING TIDE**, **EBBING TIDE** or **SLACK TIDE**, above the current height.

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
- **The graph's height labels** match the HW and LW figures in the tide box.
- **The right of the tide box** shows springs/neaps, then the closest high or low water and the one after it. Each has the time to go (**-**) or since (**+**), then its height and clock time.
- **HW / LW heights:** a plain figure was seen on the gauge. **~** marks an estimate: the last high or low water seen, adjusted towards springs or neaps. Wind, pressure and river flow can move the real height by several tenths of a metre.
- **SPRINGS / NEAPS** counts days to or from the nearest one, worked out from the Moon. **-2d** means two days away and **+2d** two days ago. It assumes spring tides come 1.5 days after new and full Moon.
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
- With an SD card, the app also keeps logs: `cabin.csv`, `levels.csv`, `overflows.csv` and `sync.csv`.
- `sync.csv` records when each new gauge reading was first seen, and when the app last checked before that. Use it to see how often each gauge really sends data.

## How often data is updated

| Data | Update |
|---|---|
| Tide gauges | Checked every 15 minutes; a full day of readings is downloaded only when there is something new |
| Weather and storm overflows | Every 15 minutes |
| Inshore forecast | Hourly |

Starting the app or pressing **A** fetches everything.

## Settings you can change

These are near the top of the script.

| Setting | Default | Purpose |
|---|---|---|
| `TOPSHAM_LAG_MINS` | 25 | Delay from Exmouth to Topsham |
| `EXMOUTH_CD_OFFSET` | 1.83 | Converts the Exmouth gauge to Chart Datum (m) |
| `TOPSHAM_CD_OFFSET` | 1.75 | Converts the Topsham gauge to Chart Datum (m) |
| `CABIN_PRES_OFFSET` | 0.0 | Pressure sensor calibration (hPa) |
| `UPDATE_INTERVAL_MS` | 15 minutes | How often online data is checked |
| `INSHORE_INTERVAL_SECS` | 1 hour | How often the inshore forecast is fetched |
| `NIGHT_LUX_ON` / `NIGHT_LUX_OFF` | 0.2 / 1.0 | Light levels for night mode |
| `MIN_BACKLIGHT` | 0.15 | Lowest daytime brightness |

The Chart Datum offsets come from reports quoting Admiralty Tide Tables. They have not been checked against the tables directly.

## Data sources

- [Environment Agency flood-monitoring API](https://environment.data.gov.uk/flood-monitoring/doc/reference): tide gauges 45127 (Exmouth) and 45180 (Topsham)
- [Open-Meteo](https://open-meteo.com/): weather and marine forecasts
- [South West Water](https://www.southwestwater.co.uk/) open data: storm overflows (CC BY 4.0)

This project is not affiliated with or endorsed by any of these organisations.
