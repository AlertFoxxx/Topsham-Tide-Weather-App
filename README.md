# Topsham Tides & Weather

A tide and weather display for sailors on the Exe Estuary, written in MicroPython for the Pimoroni Presto.

> **Not for navigation.** This is a hobby app that estimates some values. Check official tide tables, charts and forecasts before going afloat.

## Screens

Simulated with sample data, not photographed from a Presto.

| Exmouth | Topsham |
|---|---|
| ![Exmouth page](screen_exmouth.png) | ![Topsham page](screen_topsham.png) |

| Weather | Forecast |
|---|---|
| ![Weather page](screen_weather.png) | ![Forecast page](screen_forecast.png) |

| Water Quality | Boat |
|---|---|
| ![Water Quality page](screen_water.png) | ![Boat page](screen_boat.png) |

| Wind | Sensors |
|---|---|
| ![Wind page](screen_wind.png) | ![Sensors page](screen_sensors.png) |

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
3. Create a folder called `lib` on the Presto, if there isn't one, and copy `config.py`, `storage.py`, `tides.py` and `hw_table.py` into it (all from the same version).
4. Copy `topsham_tides_weather.py` to the Presto. To start it at power-on, save it as `main.py`.
5. Run it from [Thonny, Python IDE for beginners](https://thonny.org/) or the launcher. `ImportError: no module named 'config'` (or `'storage'` or `'tides'`) means step 3 was missed.

## Pages

| Page | Shows |
|---|---|
| Exmouth | Exmouth Marina tide height, state, nearest high/low water, 24h curve |
| Topsham | The same for Topsham Quay |
| Weather | Air and cabin temperature, wind, sunrise/sunset, 24h barometer |
| Forecast | Next 24h off Exmouth: wind, sea state, weather, visibility |
| Water Quality | South West Water storm overflow alerts near the estuary |
| Boat | A 3D Sadler 25 Mk III that heels and pitches with the sensor stick |
| Wind | Wind speed, direction, gusts, force and visibility, with a wind barb |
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

**Touch:** swipe, or tap **< Previous** / **Next >**, to change page. Tap the wind box (Weather page) or either box on the Wind page to change units. Tap **CALIBRATE** on the Boat or Sensors page to zero the motion readings. At night, the first touch only wakes the screen.

If the joypad stops answering after a communication error, the app retries every 2 seconds and reports it in Thonny. A short press made while the app is downloading can still be missed.

**Qw/ST Pad:**

| Button | Action |
|---|---|
| Left / Right | Previous / next page |
| Up / Down | Scroll the water quality list |
| A | Refresh data |
| B | Day / night mode |
| X | Wind units (kt, mph, kph, Beaufort) |
| Y | Rear LEDs on / off |

## The Boat page

![Boat page](screen_boat.png)

The model is a Sadler 25 Mk III with twin bilge keels and sail number 273, seen from astern, a little to starboard. Starboard topsides are green and port red (not the boat's own colours).

It uses 7.42 m length, 2.67 m beam, 0.91 m draft and 12.10 m air draft. The hull lines, coachroof and sail shapes are estimates, so it is a likeness, not a scale drawing. Between full page refreshes (every 2 seconds) only the boat card is redrawn, which is quicker.

- Fix the Presto where it will stay, then tap **CALIBRATE** with the boat level.
- Heel and pitch come from gravity, so waves and sharp turns make the boat jump a little.
- If Port and Starboard are reversed, change `HEEL_SIGN`; if bow up and down are reversed, change `PITCH_SIGN`. Both pages follow these.
- Heel and pitch are shown to the nearest 0.5°; level reads 0.0° in yellow. The Sensors page does the same.
- The model stops at 60° of heel and 40° of pitch; the figures carry on.

## The Wind page

![Wind page](screen_wind.png)

The top box repeats the Weather page's wind box. Below it is a wind barb on a compass:

- The line points to where the wind is coming **from**.
- The feathers show speed, rounded to the nearest 5 knots: short line 5, long line 10, filled flag 50. Add them up.
- A double circle means calm (under 2.5 knots).
- The barb always uses knots, whichever units you pick for the figures.
- Feathers sit clockwise of the line, the northern hemisphere convention ([US National Weather Service guide](https://www.weather.gov/hfo/windbarbinfo)).

## Reading the tide pages

Every page has two lines under its title: the first says where the data comes from, the second how current it is. On the Topsham page, **Estimated from Exmouth gauge 45127** means Exmouth readings are being used, at Exmouth's times. If data is out of date, the second line ends in **Old** and turns red. Until the Presto has the time from the internet, the tide box says **Clock not set** and shows HW and LW as dashes. A sensor that stops answering is shown as **Not responding** on the Sensors page, and its readings are blanked and not logged.

The tide box is headed **FLOODING TIDE**, **EBBING TIDE** or **SLACK TIDE**, above the current height.

Heights are in metres above Chart Datum. To get depth of water, add the tide height to the charted depth. Over a drying height, subtract the drying height from the tide height.

The text in the tide box and the rear LEDs share a colour:

| State | Meaning | Colour |
|---|---|---|
| Flooding | Rising | Green |
| Ebbing | Falling | Orange |
| Slack | Within 3 cm over the last 30 minutes | Purple |
| No trend | Not enough readings | Grey |

When a reading is out of date, the box keeps the last heading and colour, the height turns grey and the LEDs turn red.

In night mode everything is red.

- **HW / LW times** are the app's own estimates, not tide table predictions.
- **Exmouth high water times** come from a table of predictions (`lib/hw_table.py`, to the end of 2027). Once the gauge has shown a high water, the next two are corrected by how early or late that one was. The table is a harmonic fit to Exmouth Marina readings from the [Southwest Regional Coastal Monitoring Programme](https://coastalmonitoring.org). Tested on 2026 gauge data, the typical error was about 4 minutes with a correction and 7 without (9 in 10 within about 20). Weather and river flow are not predicted. Without the table, or after it ends, high water is the last one plus 12h25m.
- **Topsham high water** is the gauge's own measurement once it has seen that tide. Before then it is Exmouth's high water plus `18.6 - 4.8 x range` minutes, where range is the rise in metres of an Exmouth flood (2026 gauge data). The range used is the latest complete flood; if none can be measured, the last good one up to 25 hours old; otherwise 3.07 m, the 2026 median.
- **Low water on the Topsham page is Exmouth's**, labelled **EXMOUTH LW**: its time and height at Exmouth, with nothing added. The Topsham gauge cannot see low water.
- **Graph lines:** a solid line at each whole metre, and labelled dashed lines at the HW and LW heights in the tide box. On the Topsham page the LW is Exmouth's. The yellow line is Exmouth's readings moved later by the minutes in its key: the same delay used for Topsham's HW time. It is an assumption away from high water.
- **Last known heights:** if a HW or LW height is not available, the last one shown is kept, marked **~**.
- **The right of the tide box** shows springs/neaps, then the closest high or low water and the one after it, with **HW** always on top. Each has the time to go (**-**) or since (**+**), then its height and clock time.
- **HW / LW heights:** a plain figure was seen on the gauge. **~** marks an estimate: the last high or low water seen, adjusted towards springs or neaps. Wind, pressure and river flow can move the real height by several tenths of a metre.
- **SPRINGS / NEAPS** counts days to or from the nearest one, worked out from the Moon. **-2d** means two days away and **+2d** two days ago. It assumes spring tides come 1.5 days after new and full Moon.
- **Old** means the latest reading is more than 45 minutes old. Gauge data does not always arrive every 15 minutes.
- **OFFLINE** means the named gauge has no recent reading.

## How the Topsham high water estimates were worked out

Both are used until the Topsham gauge has seen the high water itself.

### Time

    Topsham HW = Exmouth HW + (18.585 - 4.767 x range) minutes

**range** is how far the water rose at Exmouth, in metres, from low to high water. A range of 2.29 m gives about 8 minutes.

- **Data:** Environment Agency readings from both gauges, 1 January to 27 December 2026, giving 554 matched high waters with Exmouth ranges of 1.29 to 4.06 m.
- **Method:** each high water time was taken from a curve fitted to the readings either side of the peak. A straight line was then fitted to the Topsham delay against the Exmouth range.
- **Accuracy of the delay:** median error 1.8 minutes, 9 in 10 within about 6. A separate re-check gave 1.8 and 6.5. This does not include any error in predicting Exmouth's high water.
- **Limits:** one year of data, tested on the same year. The exact numbers depend on how the line is fitted and how peaks are picked.

### Height

    next HW = last Topsham HW + 0.6 x (spring factor now - spring factor then)

The **spring factor** runs from -1 at neaps to +1 at springs, worked out from the Moon, with spring tides taken to be 1.5 days after new and full Moon.

- **The 0.6 m** is half the difference between a mean spring high water (4.6 m) and a mean neap one (3.4 m). The source of those two figures was not recorded.
- **Check on 2026 Topsham readings,** predicting each high water from the one before: median error 0.18 m, 9 in 10 within 0.33 m. Without the adjustment, 9 in 10 were within 0.39 m. The best-fitting figure was 0.51 m, which did no better in practice.
- Weather and river flow are not included.

## When the Topsham gauge "bottoms out"

Near low water the Topsham gauge (45180) can stop following the tide and hold one level. The app detects this when:

- four readings in a row (45 minutes) stay within 1 cm,
- the level is no higher than 3.2 m, and
- Exmouth is still moving, or sits clearly above or below that level.

The page then says it is **Estimated from Exmouth gauge 45127**, and marks the figure **Estimated height**. The estimate is Exmouth's readings moved later by the HW delay, on Topsham's Chart Datum. The large figure is where the yellow line ends.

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

These are in `config.py`, in the Presto's `lib` folder.

| Setting | Default | Purpose |
|---|---|---|
| `HW_FALLBACK_RANGE_M` | 3.07 | Flood range used when none can be measured |
| `HARMONIC_ANCHOR_TIDES` | 2 | Tides after an observed high water that it corrects |
| `HW_RANGE_KEEP_SECS` | 90000 | How long the last good flood range is reused (25 hours) |
| `HW_LAG_BASE_MIN` / `HW_LAG_PER_M` | 18.585 / 4.767 | Topsham high-water delay formula |
| `EXMOUTH_CD_OFFSET` | 1.83 | Converts the Exmouth gauge to Chart Datum (m) |
| `TOPSHAM_CD_OFFSET` | 1.75 | Converts the Topsham gauge to Chart Datum (m) |
| `SAIL_NUMBER` | "273" | Number on the model's mainsail |
| `HEEL_SIGN` | -1 | Which way round Port and Starboard read |
| `PITCH_SIGN` | 1 | Which way round bow up and down read |
| `BOAT_INTERVAL_MS` | 150 | Shortest time between boat redraws (ms) |
| `BOAT_PARTIAL_UPDATE` | True | Send only the boat card to the screen; set False if the picture tears |
| `CABIN_PRES_OFFSET` | 0.0 | Pressure sensor calibration (hPa) |
| `EA_HTTPS_TIMEOUT_SECS` | 4 | Seconds to wait for the gauge's `https` connection before trying `http` |
| `UPDATE_INTERVAL_MS` | 15 minutes | How often online data is checked |
| `INSHORE_INTERVAL_SECS` | 1 hour | How often the inshore forecast is fetched |
| `NIGHT_LUX_ON` / `NIGHT_LUX_OFF` | 0.2 / 1.0 | Light levels for night mode |
| `MIN_BACKLIGHT` | 0.15 | Lowest daytime brightness |

## Chart Datum and Ordnance Datum

- **Ordnance Datum Newlyn (ODN)** is mean sea level measured at Newlyn, Cornwall, from 1915 to 1921. It is the national zero for land heights on mainland Britain, such as those on Ordnance Survey maps.
- **Chart Datum (CD)** is the zero for charted depths and tide tables. It is set locally, at about the lowest astronomical tide, so it is nearly always below ODN and the gap differs from place to place.

The Environment Agency gauges report levels relative to Ordnance Datum, so the app adds an offset to give heights above Chart Datum. At Exmouth, `height above CD = height above ODN + 1.83 m`.

### Where the offsets come from

| Gauge | Offset | Source |
|---|---|---|
| Exmouth | 1.83 m | AECOM for East Devon District Council, [*Exmouth Beach Management Plan Update: Coastal Processes Report*](https://swfloodandcoastal.org.uk/wp-content/uploads/2026/05/2025-Exmouth-BMP-Appendix-E-Coastal-Processes.pdf) (March 2024), Table 2-1, quoting Admiralty TotalTide (2023) |
| Topsham | 1.75 m | Admiralty Chart 2290, [*River Exe and Approaches including Exeter Canal* (extract)](https://www.exmouthgigclub.com/wp-content/uploads/2020/10/2290-0-1.pdf), table *Tidal Levels referred to Datum of Soundings*: Topsham is 1.75 m below Ordnance Datum (Newlyn) |

The chart extract is an older copy hosted by Exmouth Gig Club, so check a current, corrected chart before relying on it. Other coastal monitoring reports are listed by the [National Network of Regional Coastal Monitoring Programmes](https://coastalmonitoring.org/reports/admin/index.php).

## Data sources

- [Environment Agency flood-monitoring API](https://environment.data.gov.uk/flood-monitoring/doc/reference): tide gauges 45127 (Exmouth) and 45180 (Topsham)
- [Open-Meteo](https://open-meteo.com/): weather and marine forecasts
- [South West Water](https://www.southwestwater.co.uk/) open data: storm overflows (CC BY 4.0)

This project is not affiliated with or endorsed by any of these organisations.

## Data attribution

Exmouth high water predictions are derived from Exmouth Marina observations. Data courtesy of the Southwest Regional Coastal Monitoring Programme, © Teignbridge District Council, under the [Open Government Licence](https://coastalmonitoring.org/CCO_OGL.pdf). They are unofficial estimates, not endorsed by the data provider. **Not for navigation.**
