# gamedoro

A gamified pomodoro for Steam on Linux. You may play for X minutes; then every
running Steam game is frozen (`SIGSTOP`) for Y minutes. The game stays open,
it just stops until the block ends, then resumes where it left off.

Python 3.11+, stdlib only for the core. The overlay additionally needs GTK 3 and
gtk-layer-shell bindings (Debian/Ubuntu: `sudo apt install gir1.2-gtk-3.0
gir1.2-gtklayershell-0.1`) and a compositor with wlr-layer-shell, like sway.
Without them gamedoro warns and runs with no overlay. `notify-send` is used for
notifications if present.

## Usage

    gamedoro --play 30 --block 5   # save settings to the config file
    gamedoro --mode always         # count time even when no game is open
    gamedoro --mode game           # count only while a configured game runs
    gamedoro --overlay-style corner  # transparent, info in a corner; for games you can't pause
    gamedoro --launch-bonus 5      # (also --overlay/--no-overlay, --freeze/--no-freeze, --sound FILE)
    gamedoro --start               # start the background service (restarts it if running)
    gamedoro --stop                # stop it (it comes back at the next login)
    gamedoro --run                 # run the daemon in the foreground (what the service does)

Run `gamedoro` alone to see whether it's running, how long until the next break
(or until you can play again), and the current settings.

`./install.sh` links the `gamedoro` command into `~/.local/bin`. The setting
flags edit `~/.config/gamedoro/config.toml` in place, keeping your comments, and
refuse invalid values. The running daemon picks the change up from the next
cycle; add `--start` to apply it right away (a restart keeps your progress).

### Settings

`~/.config/gamedoro/config.toml` (see `config.example.toml`):

    play = 50         # minutes of play per cycle
    block = 10        # minutes games stay frozen
    mode = "game"     # "game" = only while a game runs; "always" = whenever daemon runs
    launch_bonus = 10 # extra minutes each time a game launches (loading screens)
    overlay = true    # countdown screen + wait for Enter; false = blocks just end
    overlay_style = "full"  # "corner" = transparent overlay, info in a corner, nothing frozen, Enter still dismisses it
    freeze = true     # stop the game during a block; false = overlay only
    pulse_every_seconds = 30  # thaw the frozen game briefly this often (0 = off)
    pulse_for_seconds = 1     # ...for this long   (note: seconds, not minutes)
    pause_key = "Escape"      # pressed in the game just before freezing it ("" = off)
    pause_wait_seconds = 4    # wait this long after the key, then freeze
    sound = "default"         # played when the block ends ("" = off, or a file path)
    programs = ["pcsx2-qt"]   # non-Steam programs to treat as games, by executable name

Precedence: built-in defaults < config file. `--config FILE` uses another file.
`first_bonus` / `--first-bonus` are the old names and still work.

While the daemon runs, edits to the file are picked up within a few seconds
and you get a notification. They apply **from the next cycle**: a play budget or
block already in progress keeps the length it started with, so you can't
shorten a block by editing the file. A broken edit is reported and the old
settings stay. (`overlay` and flags need a restart. `launch_bonus` applies immediately.)

### Run on login

    ./install.sh          # install + enable; starts at your next login
    ./install.sh --now    # ...and start it right away
    ./install.sh uninstall

This writes a systemd **user** service with absolute paths, so it doesn't matter
where the repo lives. The service finds sway's Wayland sockets itself, so no
sway config changes are needed. Useful commands:

    systemctl --user status gamedoro
    systemctl --user restart gamedoro      # e.g. after changing flags
    journalctl --user -u gamedoro -f       # logs

A config error at startup makes the service stop (and show as failed) instead of
restart-looping; fix the file and `systemctl --user start gamedoro`.

### Behaviour

- In `mode = "game"` (the default), the play budget only drains **while a
  configured game is running**. In `mode = "always"`, it drains whenever the
  daemon is running, whether or not any program is open. It does not count while
  the daemon itself is stopped. Switch modes with `gamedoro --mode game` or
  `gamedoro --mode always`; the choice applies to the next play cycle.
- Launch bonuses apply only in `game` mode; `always` mode counts elapsed daemon
  time directly.
- **Launch bonus:** every time a game launches (none was running before), your
  budget is topped up by `launch_bonus` minutes, since loading isn't play time.
  It's capped at `play + launch_bonus`, so relaunching can't stack bonuses. A game
  already running when the daemon starts, or launched during a block, gets none.
- A warning notification appears with 1 minute of play left.
- **Overlay only (`freeze = false`):** nothing is stopped. The overlay is a dark
  layer you can only just see through (enough to pause the game yourself, not to
  play), the Enter prompt still ends the block, and pulsing doesn't apply. The
  pause key still works if set. Use this if freezing leaves a game hung.
- When the budget is spent, the game is frozen for the block (unless
  `freeze = false`). Games launched
  during a block are frozen too.
- **Pause first:** when the block starts and the game window has the keyboard
  focus, gamedoro presses `pause_key` in it (default Escape) and waits
  `pause_wait_seconds`, so the game pauses itself before being stopped. It sends
  the key via X11's XTEST extension (Proton games run under Xwayland). It is only
  sent if sway says the game window is focused, since the key goes to whatever
  has focus. Pause keys toggle, so a game that was **already paused** would be
  resumed by it; set `pause_key = ""` to turn this off. One key for every game.
- **Non-Steam games (emulators):** list the executable names in `programs`
  (e.g. `["pcsx2-qt"]` for PCSX2, AppImage included; check yours with
  `ls -l /proc/<pid>/exe`). They get the same play budget, overlay and launch bonus
  as Steam games. The AppImage's `comm` is just "AppRun", which is why the
  executable's name is matched too.
- **End-of-block sound:** when the block is over and the overlay asks for Enter,
  `sound` is played once (default: the system's alarm sound; set a file path to
  use your own, or `""` for silence). It uses `pw-play`, `paplay` or `ffplay`,
  whichever is installed.
- **Pulsing:** a game that is stopped for minutes sees its clock jump in a single
  frame and can come back stuck (GTA IV did). So while it is frozen, in the block
  or waiting at the Enter prompt, it's thawed for `pulse_for_seconds` (1 s) every
  `pulse_every_seconds` (30 s), keeping every stall short. The cost is a brief
  blip of game sound/frames each pulse (a pulse is 1 s of game time per 30 s of
  block); set `pulse_every_seconds = 0` to disable it.
- Only the process that owns the game's window is frozen, not its whole process
  tree. A Proton game's tree includes helpers (e.g. Rockstar Social Club's
  embedded Chromium) whose watchdogs and network sessions don't survive a long
  stall, which can leave the game hung after resuming. Without sway, or if no
  window appears within 15 s, the whole tree is frozen instead.
- A fullscreen overlay shows the countdown. When it hits zero the game stays
  frozen until you press **Enter** on the overlay.
- The overlay only covers the screen where the frozen game is visible. Switch
  to another workspace and it disappears, so you can keep using your PC; switch
  back and it returns. It doesn't take the keyboard during the countdown, only
  once it's asking for Enter. In `always` mode, a block can start with no game
  open, so the overlay covers all screens regardless of game visibility and
  waits for Enter even if no game is running. In `game` mode, quitting the game
  mid-block hides the overlay while the block timer keeps running.
- Stopping the daemon (Ctrl-C, SIGTERM, or closing its terminal / SIGHUP)
  thaws everything it froze.
- State lives in `~/.local/state/gamedoro/state.json`. A block keeps counting
  down while the daemon is off, so restarting it doesn't skip the block.

## How it works

| Module | Role |
| --- | --- |
| `cycle.py` | Pure play/block state machine, with game/always timing modes |
| `games.py` | Finds games by scanning `/proc/*/environ` for `SteamAppId` |
| `freezer.py` | `SIGSTOP` / `SIGCONT` |
| `config.py` | Config file, defaults/flags precedence, live reload watcher |
| `env.py` | Finds the Wayland/sway sockets when run as a service |
| `state.py` | Save/restore across restarts |
| `overlay.py` | Launches/respawns the overlay process, reads the Enter confirmation |
| `sway.py` | Asks sway which screens currently show a game window |
| `overlay_ui.py` | The GTK layer-shell countdown screen (runs as a subprocess) |
| `daemon.py` | Glues it together, 1s loop |

## Caveats

- The overlay is a layer-shell surface on purpose: a normal window would make
  sway un-fullscreen the game (resizing it). If the overlay can't stay up (3
  instant failures in a row) gamedoro notifies you and resumes blocks
  automatically instead of leaving the game frozen forever.
- Online games will likely disconnect during a block; anti-cheat may object.
- If the daemon is `SIGKILL`ed mid-block, games stay frozen until it restarts
  (or you run `kill -CONT` on them). Normal stops thaw correctly.
- Nothing stops you from killing the daemon. It's a commitment device.
- Steam keeps counting playtime while a game is frozen.

## Tests

    python3 -m unittest
