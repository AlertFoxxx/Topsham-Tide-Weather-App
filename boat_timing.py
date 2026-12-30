# Times the Boat page on the Presto. Changes nothing in the app.
# Put this next to topsham_tides_weather.py, open it in Thonny and press Run.

import gc
import time

FRAMES = 40

source = None
for name in ("topsham_tides_weather.py", "main.py"):
    try:
        with open(name) as f:
            source = f.read().rstrip()
    except OSError:
        continue
    if "def draw_boat(" in source and source.endswith("main()"):
        break
    source = None
if source is None:
    raise SystemExit("Could not find the app with a Boat page on the Presto")

print("App file:", name)
# Load everything in the app except the final main(), so it doesn't start
app = {"__name__": "boat_timing"}
exec(source[:-len("main()")], app)
source = None
gc.collect()

spent = {}


def add(part, start):
    spent[part] = spent.get(part, 0) + time.ticks_diff(time.ticks_us(), start)


class Screen:
    """The display, with the time spent drawing the model added up."""

    def __init__(self, real):
        self.real = real
        self.in_boat = False

    def __getattr__(self, attr):
        return getattr(self.real, attr)

    def outside(self, part, method, args):
        start = time.ticks_us()
        result = method(*args)
        if not self.in_boat:
            add(part, start)
        return result

    def clear(self):
        return self.outside("clear", self.real.clear, ())

    def rectangle(self, *args):
        return self.outside("boxes", self.real.rectangle, args)

    def text(self, *args):
        return self.outside("text", self.real.text, args)

    def measure_text(self, *args):
        return self.outside("measure", self.real.measure_text, args)

    def triangle(self, *args):
        start = time.ticks_us()
        self.real.triangle(*args)
        if self.in_boat:
            add("shapes", start)

    def line(self, *args):
        start = time.ticks_us()
        self.real.line(*args)
        if self.in_boat:
            add("shapes", start)


class Board:
    """The Presto, with the screen update timed."""

    def __init__(self, real):
        self.real = real

    def __getattr__(self, attr):
        return getattr(self.real, attr)

    def update(self):
        start = time.ticks_us()
        self.real.update()
        add("update", start)


screen = Screen(app["display"])
app["display"] = screen
app["presto"] = Board(app["presto"])

real_view, real_boat = app["boat_view"], app["draw_boat"]


def timed_view(points, heel, pitch):
    start = time.ticks_us()
    result = real_view(points, heel, pitch)
    add("geometry", start)
    return result


def timed_boat(heel, pitch, pens):
    screen.in_boat = True
    start = time.ticks_us()
    real_boat(heel, pitch, pens)
    add("boat", start)
    screen.in_boat = False


def timed(part, function):
    def run(*args):
        start = time.ticks_us()
        result = function(*args)
        add(part, start)
        return result
    return run


app["get_pal"] = timed("palette", app["get_pal"])
app["set_tide_leds"] = timed("leds", app["set_tide_leds"])
app["boat_view"] = timed_view
app["draw_boat"] = timed_boat

app["sd_ok"] = False                        # Settings come from internal memory
app["load_saved"]()
state = app["state"]
state["page_idx"] = app["PAGE_BOAT"]
if app["lsm"] is None:
    print("Note: motion sensor not found, so its read time will be zero")

ROWS = (("sensor", "Sensor read"),
        ("geometry", "Boat geometry (Python)"),
        ("loops", "Other boat drawing (Python)"),
        ("shapes", "Triangles and lines (compiled)"),
        ("page", "Rest of the page"),
        ("update", "Screen update"),
        ("total", "WHOLE FRAME"))
PAGE_ROWS = (("clear", "Clearing the screen"),
             ("boxes", "Boxes (rectangles)"),
             ("text", "Writing text"),
             ("measure", "Measuring text"),
             ("palette", "Choosing colours"),
             ("leds", "Rear LEDs"),
             ("other", "Everything else"))
totals = {key: 0 for key, _ in ROWS + PAGE_ROWS}
worst = dict(totals)

print("Timing", FRAMES, "frames...")
for frame in range(FRAMES):
    spent.clear()
    start = time.ticks_us()
    app["read_imu"]()
    add("sensor", start)
    # Swing the model through a range of angles, as if under sail
    swing = abs((frame % 20) - 10) - 5          # -5 to +5
    state["roll"], state["pitch"] = swing * 5, swing * 1.5

    begin = time.ticks_us()
    app["render_ui"]()
    render = time.ticks_diff(time.ticks_us(), begin)

    boat = spent.get("boat", 0)
    spent["loops"] = boat - spent.get("geometry", 0) - spent.get("shapes", 0)
    spent["page"] = render - boat - spent.get("update", 0)
    spent["other"] = spent["page"] - sum(spent.get(key, 0) for key, _ in PAGE_ROWS[:-1])
    spent["total"] = time.ticks_diff(time.ticks_us(), start)
    for key in totals:
        value = spent.get(key, 0)
        totals[key] += value
        worst[key] = max(worst[key], value)

print()
print("%-32s %8s %8s" % ("Boat page, ms per frame", "average", "worst"))
for key, label in ROWS:
    print("%-32s %8.1f %8.1f" % (label, totals[key] / FRAMES / 1000, worst[key] / 1000))

total = totals["total"] / FRAMES / 1000
python = (totals["geometry"] + totals["loops"]) / FRAMES / 1000
print()
print("Boat's own Python: %.1f ms, %d%% of the frame" % (python, round(100 * python / total)))
print("Frame if that took no time at all: %.1f ms" % (total - python))
print()
print("%-32s %8s %8s" % ("Inside 'Rest of the page'", "average", "worst"))
for key, label in PAGE_ROWS:
    print("%-32s %8.1f %8.1f" % (label, totals[key] / FRAMES / 1000, worst[key] / 1000))

def time_card_only(partial):
    """Whole frames of the quicker, boat-card-only redraw."""
    app["BOAT_PARTIAL_UPDATE"] = partial
    app["render_ui"]()
    total = slowest = 0
    for frame in range(FRAMES):
        swing = abs((frame % 20) - 10) - 5
        start = time.ticks_us()
        app["read_imu"]()
        state["roll"], state["pitch"] = swing * 5, swing * 1.5
        app["redraw_boat"]()
        took = time.ticks_diff(time.ticks_us(), start)
        total += took
        slowest = max(slowest, took)
    return total / FRAMES / 1000, slowest / 1000


if "redraw_boat" in app:
    print()
    print("%-32s %8s %8s" % ("Boat card only, ms per frame", "average", "worst"))
    for partial, label in ((True, "Sending the card only"), (False, "Sending the whole screen")):
        print("%-32s %8.1f %8.1f" % ((label,) + time_card_only(partial)))
    print("Finished")
else:
    print()
    print("This app file has no card-only redraw: copy the latest version to it")
