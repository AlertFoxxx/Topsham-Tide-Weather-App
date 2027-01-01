# Tide calculations for Topsham Tides & Weather. Version 1.4.3
# Copy this file into the lib folder on the Presto.
# Calculations only: no downloading, drawing or app settings that change.
# Gauges and the time are passed in, so these can be tested with any data.
# A gauge (ex: Exmouth 45127, tq: Topsham 45180) is any object with the
# attributes and methods of Station in the main file.
import math
import time

from config import (EXMOUTH_CD_OFFSET, HARMONIC_ANCHOR_TIDES, HARMONIC_MATCH_SECS,
                    FLAT_EXM_MOVE_M, FLAT_MAX_CD, FLAT_READINGS,
                    FLAT_SPREAD_M, HALF_CYCLE_SECS, HW_LAG_BASE_MIN, HW_LAG_PER_M,
                    HW_FALLBACK_RANGE_M, HW_RANGE_KEEP_SECS, HW_RANGE_MAX_M, HW_RANGE_MIN_M, MAX_EXTRAPOLATE_SECS,
                    SPRING_LAG_DAYS, SPRING_SWING_M, TIDAL_CYCLE_SECS,
                    TOPSHAM_CD_OFFSET, TURN_MIN_M, TURN_WINDOW)


def shifted(ep, secs):
    return None if ep is None else ep + secs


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


def get_nearest_and_next_turning_points(hw_ep, lw_ep, now_ep):
    """
    Finds:
      1) Nearest turning point (HW or LW) for the +/- countdown pill
      2) Next upcoming turning point (HW or LW) for the 'NEXT HW/LW ~HH:MM BST/Z' line
    """
    candidates = []
    if isinstance(hw_ep, list):         # Predicted HW times, used as they are
        candidates = [("HW", ep) for ep in hw_ep]
        hw_ep = None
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


def tide_events(turns, now_ep):
    """The HW or LW shown by the countdown, then the one that follows it."""
    label, ep = get_nearest_and_next_turning_points(turns[0], turns[1], now_ep)[:2]
    if ep is None:
        return []
    other, base = ("LW", turns[1]) if label == "HW" else ("HW", turns[0])
    if base is None:
        return [(label, ep)]
    if isinstance(base, list):
        later = [t for t in base if t > ep]
        return [(label, ep), (other, later[0])] if later else [(label, ep)]
    while base > ep:
        base -= TIDAL_CYCLE_SECS
    while base <= ep:
        base += TIDAL_CYCLE_SECS
    return [(label, ep), (other, base)]


def topsham_predicted(ex):
    """An estimate of the Topsham curve: Exmouth 45127 readings, at Exmouth's
    times, on Topsham Chart Datum."""
    adjust = TOPSHAM_CD_OFFSET - EXMOUTH_CD_OFFSET
    return [(ep, cd + adjust) for (ep, cd) in ex.hist_cd]


def shift_series(pts, secs):
    """The curve moved secs later, read off at the same times as pts, so it
    lines up with another gauge's readings."""
    moved = [(t + secs, v) for t, v in pts]
    out = []
    i = 0
    for t, _ in pts:
        while i + 1 < len(moved) and moved[i + 1][0] <= t:
            i += 1
        t0, v0 = moved[i]
        if t == t0:
            out.append((t, v0))
        elif i + 1 < len(moved) and t0 < t:
            t1, v1 = moved[i + 1]
            if t <= t1 and t1 - t0 <= 1800:     # Not across a gap
                out.append((t, v0 + (v1 - v0) * ((t - t0) / (t1 - t0))))
    return out


def find_cutoffs(chron, ex):
    """Times when 45180 sat at low water while the tide carried on without it.

    There is no fixed minimum: the level it sticks at can differ from tide to
    tide, so a flat line is spotted by comparing with Exmouth.
    """
    cut = set()
    exm = topsham_predicted(ex)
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


def gauge_trend(chron, cut):
    """"FLOODING", "EBBING", "SLACK" or None, from the last three readings."""
    if len(chron) >= 3 and all(t not in cut for t, _ in chron[-3:]):
        delta = chron[-1][1] - chron[-3][1]
        if delta > 0.03:
            return "FLOODING"
        elif delta < -0.03:
            return "EBBING"
        return "SLACK"
    return None


def latest_flood(pts):
    """[rise, time of HW] for the latest complete flood (low to high water), or
    None. Until the flood in progress has peaked, this is the one before."""
    for i in range(len(pts) - 1 - TURN_WINDOW, TURN_WINDOW - 1, -1):
        top_ep, top = pts[i]
        near = [h for _, h in pts[i - TURN_WINDOW:i + TURN_WINDOW + 1]]
        if top < max(near) or top - min(near) <= TURN_MIN_M:
            continue                    # Not a high water
        low = None
        for k in range(i - 1, -1, -1):
            if top_ep - pts[k][0] > 8.5 * 3600:
                break
            if low is None or pts[k][1] < pts[low][1]:
                low = k
        if low is None or low < TURN_WINDOW or top_ep - pts[low][0] < 3 * 3600:
            continue
        if pts[low][1] > min(h for _, h in pts[low - TURN_WINDOW:low]):
            continue                    # The data starts after the low water
        rise = top - pts[low][1]
        if rise >= HW_RANGE_MIN_M:
            return [rise, top_ep]
    return None


def usable_range(flood, now_ep):
    """True if this [rise, time of HW] is recent and believable enough to use."""
    return (flood is not None and flood[0] <= HW_RANGE_MAX_M
            and now_ep - flood[1] <= HW_RANGE_KEEP_SECS)


def range_to_remember(pts, saved):
    """The newest good [rise, time of HW], to keep for when none can be measured."""
    flood = latest_flood(pts)
    if (flood is None or flood[0] > HW_RANGE_MAX_M
            or (saved is not None and saved[1] > flood[1])):
        return saved
    return flood


def hw_range(pts, saved, now_ep):
    """(rise, source) for the HW formula. Source is "measured", "saved" (the
    last good one, up to 25 hours old) or "median" (2026 gauge data)."""
    flood = latest_flood(pts)
    if usable_range(flood, now_ep):
        return flood[0], "measured"
    if usable_range(saved, now_ep):
        return saved[0], "saved"
    return HW_FALLBACK_RANGE_M, "median"


def peak_adjust(pts, hw_ep):
    """Seconds from the highest 15-minute reading to the true peak, found by
    fitting a curve to the hour either side. hw_ep may be whole tides later."""
    for tides in range(4):
        seen = hw_ep - tides * TIDAL_CYCLE_SECS
        for i in range(TURN_WINDOW, len(pts) - TURN_WINDOW):
            if pts[i][0] != seen:
                continue
            h = [p[1] for p in pts[i - 4:i + 5]]
            slope = sum((k - 4) * h[k] for k in range(9)) / 60
            curve = (9 * sum((k - 4) ** 2 * h[k] for k in range(9))
                     - 60 * sum(h)) / 2772
            if curve >= 0:
                return 0
            return int(max(-4, min(4, -slope / (2 * curve))) * 900)
    return 0


def nearest_index(times, ep):
    """Index of the time in a sorted list closest to ep."""
    low, high = 0, len(times) - 1
    while low < high:
        mid = (low + high) // 2
        if times[mid] < ep:
            low = mid + 1
        else:
            high = mid
    if low and ep - times[low - 1] <= times[low] - ep:
        low -= 1
    return low


def observed_hw(pts):
    """Time of the latest HW the readings show (fitted to the peak), or None."""
    flood = latest_flood(pts)
    return None if flood is None else flood[1] + peak_adjust(pts, flood[1])


def hw_schedule(table, pts, now_ep):
    """[(time, source)] for the Exmouth HWs around now, or None if the table is
    missing or does not cover now. The latest observed HW corrects the table for
    the next HARMONIC_ANCHOR_TIDES tides. Source: "observed", "anchored",
    "predicted" or "extrapolated" (12h25m past the end of the table)."""
    if not table or not table[0] <= now_ep <= table[-1]:
        return None
    seen = observed_hw(pts)
    anchor = None
    if seen is not None:
        i = nearest_index(table, seen)
        if abs(seen - table[i]) <= HARMONIC_MATCH_SECS:
            anchor, offset = i, seen - table[i]
    centre = nearest_index(table, now_ep)
    schedule = []
    for j in range(max(0, centre - 3), min(len(table), centre + 5)):
        if anchor is not None and 0 <= j - anchor <= HARMONIC_ANCHOR_TIDES:
            schedule.append((table[j] + offset, "observed" if j == anchor else "anchored"))
        else:
            schedule.append((table[j], "predicted"))
    if centre + 5 > len(table):
        schedule.append((schedule[-1][0] + TIDAL_CYCLE_SECS, "extrapolated"))
    return schedule


def schedule_times(schedule):
    return None if schedule is None else [ep for ep, _ in schedule]


def topsham_hw_estimate(ex, saved, now_ep):
    """Topsham HW worked out from Exmouth's, or None without Exmouth data."""
    if ex.hw_epoch is None:
        return None
    rise = hw_range(ex.hist_cd, saved, now_ep)[0]
    lag = HW_LAG_BASE_MIN - HW_LAG_PER_M * rise
    return int(ex.hw_epoch + peak_adjust(ex.hist_cd, ex.hw_epoch) + lag * 60)


def topsham_turning_points(ex, tq, saved, now_ep, schedule=None):
    """HW as measured by 45180 once it has seen this tide, else worked out from
    Exmouth. LW is Exmouth's own, with no offset: 45180 cannot see Topsham's."""
    if schedule is not None:            # Each predicted Exmouth HW, plus the lag
        rise = hw_range(ex.hist_cd, saved, now_ep)[0]
        lag = int((HW_LAG_BASE_MIN - HW_LAG_PER_M * rise) * 60)
        times = [int(ep + lag) for ep, _ in schedule]
        if (tq.is_fresh() and tq.hw_epoch is not None
                and any(t == tq.hw_epoch for t, _ in tq.hist_cd)):
            i = nearest_index(times, tq.hw_epoch)
            if abs(times[i] - tq.hw_epoch) < 3 * 3600:
                times[i] = tq.hw_epoch  # Measured by 45180
        return times, ex.lw_epoch
    hw = topsham_hw_estimate(ex, saved, now_ep)
    if tq.is_fresh() and tq.hw_epoch is not None:
        # A time that matches a reading was measured, not projected forward
        measured = any(t == tq.hw_epoch for t, _ in tq.hist_cd)
        if hw is None or (measured and abs(tq.hw_epoch - hw) < 3 * 3600):
            hw = tq.hw_epoch
    return hw, ex.lw_epoch


def topsham_trend(ex, tq):
    if tq.is_live() and tq.trend is not None:
        return tq.trend
    return ex.trend if ex.is_fresh() else None


def tide_direction(ex, tq, saved, now_ep, schedule=None):
    """"FLOODING", "EBBING", "SLACK" or None, the same terms as the tide pages."""
    trend = topsham_trend(ex, tq)      # What the gauges are doing now
    if trend and (tq.is_live() or ex.is_fresh()):
        return trend
    age = ex.age_secs()          # Otherwise estimate from the HW/LW times
    if age is None or age > MAX_EXTRAPOLATE_SECS:
        return None
    next_lbl = get_nearest_and_next_turning_points(*topsham_turning_points(ex, tq, saved, now_ep, schedule),
                                                  now_ep=now_ep)[2]
    if next_lbl is None:
        return None
    return "FLOODING" if next_lbl == "HW" else "EBBING"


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


def height_text(height, mark=""):
    return "--m" if height is None else "%s%.1fm" % (mark, height)


def exmouth_heights(events, ex):
    """A height for each event. "~" marks an estimate."""
    texts = []
    for label, ep in events:
        height, seen = height_at(label, ep, ex.hist_cd)
        texts.append(height_text(height, "" if seen else "~"))
    return texts


def topsham_heights(events, ex, tq):
    """HW at Topsham, from 45180 where it has one. LW is Exmouth's height at
    Exmouth, to go with its time: Topsham's cannot be measured."""
    texts = []
    for label, ep in events:
        if label == "LW":
            height, seen = height_at(label, ep, ex.hist_cd)
        else:
            height, seen = height_at(label, ep, tq.hist_cd)
            if height is None:
                height, seen = height_at(label, ep, topsham_predicted(ex))[0], False
        texts.append(height_text(height, "" if seen else "~"))
    return texts
