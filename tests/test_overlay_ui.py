import unittest

from gamedoro.overlay_ui import clock, parse_area, pick_monitors, supported, texts


class ClockTest(unittest.TestCase):
    def test_formats_minutes_and_seconds(self):
        self.assertEqual(clock(0), "00:00")
        self.assertEqual(clock(65), "01:05")
        self.assertEqual(clock(600), "10:00")

    def test_rounds_up_so_zero_means_done(self):
        self.assertEqual(clock(0.2), "00:01")
        self.assertEqual(clock(-3), "00:00")

    def test_blocks_over_an_hour_keep_counting_minutes(self):
        self.assertEqual(clock(75 * 60), "75:00")


class TextsTest(unittest.TestCase):
    def test_countdown_has_no_enter_prompt(self):
        title, clk, hint = texts(90)
        self.assertEqual(clk, "01:30")
        self.assertEqual(hint, "")

    def test_finished_prompts_for_enter(self):
        title, clk, hint = texts(0)
        self.assertEqual(clk, "00:00")
        self.assertEqual(hint, "Press Enter to continue.")


class PickMonitorsTest(unittest.TestCase):
    screens = [(0, 0, 1920, 1080), (1920, 0, 2560, 1440)]

    def test_no_areas_covers_everything(self):
        self.assertEqual(pick_monitors(self.screens, []), [0, 1])

    def test_picks_matching_screens_only(self):
        self.assertEqual(pick_monitors(self.screens, [(1920, 0, 2560, 1440)]), [1])

    def test_unmatched_areas_fall_back_to_everything(self):
        self.assertEqual(pick_monitors(self.screens, [(5, 5, 5, 5)]), [0, 1])

    def test_parse_area(self):
        self.assertEqual(parse_area("0,0,1920,1080"), (0, 0, 1920, 1080))


class SupportedTest(unittest.TestCase):
    def test_reports_a_reason_when_unsupported(self):
        ok, reason = supported()
        self.assertEqual(ok, reason == "")


if __name__ == "__main__":
    unittest.main()


class DimAlphaTests(unittest.TestCase):
    def test_ramps_from_clear_to_max(self):
        from gamedoro.overlay_ui import CORNER_MAX_DIM, dim_alpha
        self.assertEqual(dim_alpha(100, 100, 200), 0.0)
        self.assertAlmostEqual(dim_alpha(150, 100, 200), CORNER_MAX_DIM / 2)
        self.assertEqual(dim_alpha(200, 100, 200), CORNER_MAX_DIM)
        self.assertEqual(dim_alpha(999, 100, 200), CORNER_MAX_DIM)

    def test_already_expired_is_max(self):
        from gamedoro.overlay_ui import CORNER_MAX_DIM, dim_alpha
        self.assertEqual(dim_alpha(100, 100, 50), CORNER_MAX_DIM)
