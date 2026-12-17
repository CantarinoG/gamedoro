"""Fullscreen countdown shown over everything while games are frozen.

Standalone on purpose: the daemon runs it as a subprocess,
`python3 overlay_ui.py --until EPOCH --confirm-file F [--area X,Y,W,H ...]`, so a
crash here can't take the daemon down. With --area it covers only the screens
with that geometry (all screens if none are given or none match).

It is a wlr-layer-shell surface on the OVERLAY layer, which sway draws above
fullscreen windows without touching them (unlike a normal window, which would
make sway un-fullscreen the game). The keyboard is left alone during the
countdown and grabbed only once Enter is being asked for, because an exclusive
grab would otherwise stop you typing in anything else.

Shows the time left until EPOCH. At zero it asks for Enter, then creates the
confirm file and exits 0. Enter is ignored during the countdown.
"""

import argparse
import sys
import time

CSS = b"""
window { background-color: rgba(10, 10, 20, 0.96); }
.title { color: #cdd6f4; font-size: 36px; }
.clock { color: #f5e0dc; font-size: 160px; font-weight: bold; }
.hint  { color: #a6adc8; font-size: 28px; }
.ready { color: #a6e3a1; }
window.corner { background-color: transparent; }
.corner .title { font-size: 20px; text-shadow: 0 1px 3px #000; }
.corner .clock { font-size: 56px; text-shadow: 0 2px 4px #000; }
.corner .hint  { font-size: 18px; text-shadow: 0 1px 3px #000; }
"""


def clock(seconds: float) -> str:
    """mm:ss, rounding up so the display hits 00:00 exactly when time is up."""
    total = max(0, int(-(-seconds // 1)))
    return f"{total // 60:02d}:{total % 60:02d}"


CORNER_MAX_DIM = 0.60  # how dark the corner style's background ends up


def dim_alpha(now: float, start: float, until: float) -> float:
    """Background opacity for the corner style: 0 when the overlay appears,
    growing linearly to CORNER_MAX_DIM when the countdown ends, so ignoring it
    gets steadily harder."""
    span = until - start
    if span <= 0:
        return CORNER_MAX_DIM
    return CORNER_MAX_DIM * min(1.0, max(0.0, (now - start) / span))


def texts(remaining: float) -> tuple[str, str, str]:
    """(title, clock, hint) for the given time left."""
    if remaining > 0:
        return "Time for a break", clock(remaining), ""
    return "Break's over", clock(0), "Press Enter to continue."


def corner_texts(remaining: float) -> tuple[str, str, str]:
    """Like texts(), with shorter wording for the corner style."""
    if remaining > 0:
        return "Break: stop playing", clock(remaining), ""
    return "Break's over", clock(0), "Press Enter to continue."


def bindings_available() -> tuple[bool, str]:
    """Are the GTK + layer-shell Python bindings installed? Returns (ok, reason).

    This is the part that can't change while we run. Whether the compositor
    supports layer-shell is checked by the overlay process itself each time it
    launches, because at login the display may not exist yet.
    """
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import GtkLayerShell  # noqa: F401
    except (ImportError, ValueError) as e:
        return False, (f"{e}. On Debian/Ubuntu: "
                       "sudo apt install gir1.2-gtk-3.0 gir1.2-gtklayershell-0.1")
    return True, ""


def supported() -> tuple[bool, str]:
    """Can this process show the overlay right now? (bindings + live compositor)"""
    ok, reason = bindings_available()
    if not ok:
        return ok, reason
    from gi.repository import GtkLayerShell
    if not GtkLayerShell.is_supported():
        return False, "compositor doesn't support wlr-layer-shell"
    return True, ""


def parse_area(text: str) -> tuple[int, int, int, int]:
    x, y, w, h = (int(v) for v in text.split(","))
    return x, y, w, h


def pick_monitors(geometries: list, areas: list) -> list[int]:
    """Indexes of the monitors to cover. Falls back to all if nothing matches
    (better a too-big overlay than none: the game is already frozen)."""
    if not areas:
        return list(range(len(geometries)))
    picked = [i for i, g in enumerate(geometries) if g in areas]
    return picked or list(range(len(geometries)))


def run(until: float, confirm_file: str, areas: list, corner: bool = False) -> int:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import Gdk, GLib, Gtk, GtkLayerShell

    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    start = time.time()
    dim = Gtk.CssProvider()
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), dim, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)

    labels = []  # (title, clock, hint) label triples, one per monitor
    windows = []

    def build(monitor):
        win = Gtk.Window()
        GtkLayerShell.init_for_window(win)
        GtkLayerShell.set_namespace(win, "gamedoro")
        GtkLayerShell.set_layer(win, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_monitor(win, monitor)
        for edge in (GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM,
                     GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT):
            GtkLayerShell.set_anchor(win, edge, True)
        GtkLayerShell.set_exclusive_zone(win, -1)  # cover bars too
        GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.NONE)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                      spacing=4 if corner else 24,
                      halign=Gtk.Align.END if corner else Gtk.Align.CENTER,
                      valign=Gtk.Align.START if corner else Gtk.Align.CENTER,
                      margin=24 if corner else 0)
        if corner:
            win.get_style_context().add_class("corner")
            win.set_visual(win.get_screen().get_rgba_visual())
            win.set_app_paintable(True)
        trio = []
        for css in ("title", "clock", "hint"):
            lbl = Gtk.Label()
            lbl.get_style_context().add_class(css)
            box.pack_start(lbl, False, False, 0)
            trio.append(lbl)
        win.add(box)
        win.connect("key-press-event", on_key)
        win.show_all()

        windows.append(win)
        labels.append(trio)  # tick() shows/hides the hint as needed

    def on_key(_win, event):
        if until - time.time() <= 0 and event.keyval in (
                Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter):
            with open(confirm_file, "w"):
                pass
            Gtk.main_quit()
        return True  # swallow every key; nothing else should reach the game

    def tick():
        title, clk, hint = (corner_texts if corner else texts)(until - time.time())
        done = until - time.time() <= 0
        if done and not grabbed:
            # Now (and only now) we need Enter, so take the keyboard.
            grabbed.append(True)
            GtkLayerShell.set_keyboard_mode(
                windows[0], GtkLayerShell.KeyboardMode.EXCLUSIVE)
        if corner:
            a = dim_alpha(time.time(), start, until)
            dim.load_from_data(
                f"window.corner {{ background-color: rgba(10, 10, 20, {a:.3f}); }}".encode())
        for t, c, h in labels:
            t.set_text(title)
            c.set_text(clk)
            h.set_text(hint)
            h.set_visible(bool(hint))
            for lbl in (t, h):
                ctx = lbl.get_style_context()
                (ctx.add_class if done else ctx.remove_class)("ready")
        return True

    grabbed = []
    display = Gdk.Display.get_default()
    monitors = [display.get_monitor(i) for i in range(display.get_n_monitors())]
    geometries = [(m.get_geometry().x, m.get_geometry().y,
                   m.get_geometry().width, m.get_geometry().height) for m in monitors]
    for i in pick_monitors(geometries, areas):
        build(monitors[i])
    tick()
    GLib.timeout_add(250, tick)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, 15, Gtk.main_quit)  # SIGTERM
    Gtk.main()
    return 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--until", type=float, required=True, help="epoch seconds")
    ap.add_argument("--confirm-file", required=True)
    ap.add_argument("--area", action="append", default=[], type=parse_area,
                    metavar="X,Y,W,H", help="cover only this screen (repeatable)")
    ap.add_argument("--corner", action="store_true",
                    help="small timer in the top-right corner instead of a full screen")
    args = ap.parse_args()
    ok, reason = supported()
    if not ok:
        print(f"gamedoro overlay: {reason}", file=sys.stderr)
        sys.exit(2)
    sys.exit(run(args.until, args.confirm_file, args.area, args.corner))


if __name__ == "__main__":
    main()
