import io
import unittest
from contextlib import redirect_stderr

import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from gamedoro import ctl
from gamedoro.__main__ import build_overlay, main
from gamedoro.overlay import Overlay


class BuildOverlayTest(unittest.TestCase):
    def test_disabled_gives_no_overlay(self):
        self.assertIsNone(build_overlay(False, check=lambda: (True, "")))

    def test_available_bindings_give_an_overlay(self):
        self.assertIsInstance(build_overlay(True, check=lambda: (True, "")), Overlay)

    def test_missing_bindings_warn_and_give_none(self):
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertIsNone(build_overlay(True, check=lambda: (False, "no gi")))
        self.assertIn("no gi", err.getvalue())

    def test_never_asks_about_the_live_compositor(self):
        # Regression: at login the display doesn't exist yet. The startup check
        # must only look at bindings, never at layer-shell support.
        import gamedoro.__main__ as m
        import gamedoro.overlay_ui as ui
        self.assertIs(m.bindings_available, ui.bindings_available)
        self.assertFalse(hasattr(m, "supported"))


class CliTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.cfg = Path(d.name) / "config.toml"
        self.cfg.write_text("play = 10\nblock = 5\n")

    def cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(ctl, "is_running", return_value=True), \
                mock.patch.object(ctl, "progress", return_value="playing: 01:00 until the next break"), \
                mock.patch.object(ctl, "service", return_value=(True, "")) as svc:
            code = main(["--config", str(self.cfg), *args])
        return code, out.getvalue(), svc

    def test_flags_save_to_the_config_file(self):
        code, out, svc = self.cli("--play", "30", "--block", "7")
        self.assertEqual(code, 0)
        self.assertEqual(self.cfg.read_text(), "play = 30\nblock = 7\n")
        svc.assert_not_called()
        self.assertIn("next cycle", out)

    def test_mode_flag_saves_the_selected_mode(self):
        code, out, svc = self.cli("--mode", "always")
        self.assertEqual(code, 0)
        self.assertIn('mode = "always"', self.cfg.read_text())
        self.assertIn("mode", out)
        self.assertIn("always", out)
        svc.assert_not_called()

    def test_start_restarts_the_service_after_saving(self):
        code, out, svc = self.cli("--play", "20", "--start")
        self.assertEqual(code, 0)
        self.assertEqual(self.cfg.read_text(), "play = 20\nblock = 5\n")
        svc.assert_called_once_with("restart")

    def test_stop_stops_the_service(self):
        code, _, svc = self.cli("--stop")
        self.assertEqual(code, 0)
        svc.assert_called_once_with("stop")

    def test_start_and_stop_conflict(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.cli("--start", "--stop")

    def test_bad_value_is_refused_and_nothing_changes(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.cli("--block", "0")
        self.assertEqual(self.cfg.read_text(), "play = 10\nblock = 5\n")

    def test_failing_service_gives_a_nonzero_exit(self):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()), \
                mock.patch.object(ctl, "is_running", return_value=False), \
                mock.patch.object(ctl, "progress", return_value=""), \
                mock.patch.object(ctl, "service", return_value=(False, "boom")):
            self.assertEqual(main(["--config", str(self.cfg), "--stop"]), 1)

    def test_no_arguments_shows_help_and_runs_nothing(self):
        code, out, svc = self.cli()
        self.assertEqual(code, 0)
        self.assertIn("--start", out)
        svc.assert_not_called()

    def test_shows_the_current_values_with_no_arguments(self):
        _, out, _ = self.cli()
        self.assertIn("gamedoro is running", out)
        self.assertIn("until the next break", out)
        self.assertIn("play", out)
        self.assertIn("10 min", out)
        self.assertIn("5 min", out)

    def test_shows_the_new_values_after_a_change(self):
        _, out, _ = self.cli("--play", "30")
        self.assertIn("30 min", out)

    def test_boolean_flags(self):
        self.cli("--no-freeze", "--overlay")
        self.assertIn("freeze = false", self.cfg.read_text())
        self.assertIn("overlay = true", self.cfg.read_text())


if __name__ == "__main__":
    unittest.main()
