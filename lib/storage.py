# Saving and loading for Topsham Tides & Weather. Version 1.4.1
# Copy this file into the lib folder on the Presto.
# Internal memory and SD card: saved data, settings and CSV logs. The app passes
# in its own data; this file keeps only the state of the card.
import json
import os
import time
from machine import SPI, Pin

from config import SWW_HISTORY_SECS

try:
    import sdcard
except ImportError:
    sdcard = None

sd_ok = False       # An SD card is mounted and working
sd_error = ""


def iso_to_epoch(iso_str):
    try:
        return time.mktime((
            int(iso_str[0:4]), int(iso_str[5:7]), int(iso_str[8:10]),
            int(iso_str[11:13]), int(iso_str[14:16]), int(iso_str[17:19]), 0, 0
        ))
    except Exception:
        return None


def utc_str(ep):
    if ep is None:
        return ""
    t = time.gmtime(int(ep))
    return "%04d-%02d-%02dT%02d:%02dZ" % (t[0], t[1], t[2], t[3], t[4])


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


def tidy_cabin(samples):
    """24h of [epoch, hPa], oldest first, one per minute. cabin.csv only keeps
    minutes, so without this each sample restored from it would count twice."""
    by_minute = {int(ep) // 60: hpa for ep, hpa in samples}
    if not by_minute:
        return []
    oldest = max(by_minute) - 24 * 60
    return [[m * 60, by_minute[m]] for m in sorted(by_minute) if m >= oldest]


def restore_cabin_history(state):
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
                try:
                    hpa = float(parts[3])
                except ValueError:
                    continue            # Damaged line: skip just this one
                if ep is not None:
                    points.append([ep, hpa])
    except (OSError, ValueError) as e:
        print("No cabin log:", e)
    state["cabin_baro"] = tidy_cabin(points)


def log_levels(state, station, readings):
    """Log every new raw reading, including those at the gauge minimum."""
    last = state["logged"].get(station.number, 0)
    new = [(ep, cd) for ep, cd in readings if ep > last]
    lines = ["%s,%s,%.2f" % (station.number, utc_str(ep), cd) for ep, cd in new]
    if append_lines("levels.csv", "station,time_utc,chart_datum_m", lines):
        state["logged"][station.number] = new[-1][0]


def update_history(state, events):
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
                "so_checked", "so_history", "inshore", "inshore_checked", "logged",
                "hw_range", "heights")


def save_cache(state, stations):
    data = {"state": {key: state[key] for key in CACHE_FIELDS}}
    for st in stations:
        data[st.number] = {key: getattr(st, key) for key in STATION_FIELDS}
        data[st.number]["offset"] = st.cd_offset
        data[st.number]["cut"] = st.cut
    return save_json("cache.json", data)


def save_settings(state):
    return save_json("settings.json",
                     {"wind_unit": state["wind_unit"], "leds_on": state["leds_on"],
                      "cal": state["cal"]})


def merge_history(state, saved):
    """Add a saved copy's 24h pressure and 7-day overflow history to ours."""
    old = saved.get("state", {})
    state["cabin_baro"] = tidy_cabin(old.get("cabin_baro", []) + state["cabin_baro"])

    events = {(h[0], h[1]): h for h in old.get("so_history", [])}
    for h in state["so_history"]:
        if h[2] is not None or (h[0], h[1]) not in events:
            events[(h[0], h[1])] = h
    state["so_history"] = sorted(events.values(), key=lambda h: h[1], reverse=True)[:100]


def apply_cache(state, stations, data):
    try:
        merge_history(state, data)
        for key in CACHE_FIELDS:
            if key in data["state"] and key not in ("cabin_baro", "so_history"):
                state[key] = data["state"][key]
        for st in stations:
            for key in STATION_FIELDS:
                setattr(st, key, data[st.number][key])
            st.cut = data[st.number].get("cut", [])
            old = 1.98 if st is stations[0] else 1.83    # Saves made before "offset"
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


def load_saved(state, stations):
    # Internal memory is written at every save, so it is read last and wins
    for folder in (["/sd", FLASH_DIR] if sd_ok else [FLASH_DIR]):
        settings = load_json(folder, "settings.json")
        data = load_json(folder, "cache.json")
        for key in ("wind_unit", "leds_on", "cal"):
            if settings and key in settings:
                state[key] = settings[key]
        if data:
            apply_cache(state, stations, data)


def card_inserted(state, stations):
    """A card appeared while running: keep its history, then move ours onto it."""
    saved = load_json("/sd", "cache.json")
    if saved:
        try:
            merge_history(state, saved)
        except Exception as e:
            print("Ignoring card history:", e)
    restore_cabin_history(state)
    save_cache(state, stations)
    save_settings(state)
