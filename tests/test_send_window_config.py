"""发送窗口从 .env 读取的行为验证。

窗口不再是硬编码魔数：改 cron 触发时刻时只需同步 SEND_WINDOW_START/END。
所有测试不触碰网络与发送路径。
"""
import logging
import os
import sys
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

dotenv = types.ModuleType("dotenv")
dotenv.load_dotenv = lambda *args, **kwargs: False
sys.modules["dotenv"] = dotenv

logger_module = types.ModuleType("douyin_spark.utils.logger")
logger_module.setup_logger = lambda *args, **kwargs: logging.getLogger(
    "remediation-window-tests"
)
sys.modules["douyin_spark.utils.logger"] = logger_module

from douyin_spark import daily_run  # noqa: E402



class _SilentLogger:
    def debug(self, message):
        pass

    def info(self, message):
        pass

    def warning(self, message):
        pass

    def error(self, message):
        pass


def _frozen_now(moment):
    class FakeDateTime:
        @classmethod
        def now(cls, tz=None):
            return moment

    return FakeDateTime


class ParseWindowTimeTests(unittest.TestCase):
    def test_missing_value_falls_back_to_default(self):
        self.assertEqual(
            daily_run.parse_window_time(None, "SEND_WINDOW_START"), (22, 0)
        )
        self.assertEqual(
            daily_run.parse_window_time("", "SEND_WINDOW_END"), (22, 30)
        )

    def test_valid_value_is_parsed(self):
        self.assertEqual(
            daily_run.parse_window_time("21:45", "SEND_WINDOW_START"), (21, 45)
        )

    def test_malformed_values_are_rejected(self):
        for bad in ("2200", "22:", "abc", "22:0a", "22:30:00", "22:30:"):
            with self.subTest(value=bad):
                with self.assertRaises(daily_run.WindowConfigError):
                    daily_run.parse_window_time(bad, "SEND_WINDOW_START")

    def test_surrounding_whitespace_is_tolerated(self):
        """.env 里手写的时间常带空格，宽容处理比报错更实用。"""
        self.assertEqual(
            daily_run.parse_window_time(" 22 : 30 ", "SEND_WINDOW_END"), (22, 30)
        )

    def test_out_of_range_values_are_rejected(self):
        for bad in ("24:00", "22:60", "-1:00"):
            with self.subTest(value=bad):
                with self.assertRaises(daily_run.WindowConfigError):
                    daily_run.parse_window_time(bad, "SEND_WINDOW_START")


class SendWindowTests(unittest.TestCase):
    def _window_at(self, moment, start=None, end=None):
        env = {}
        if start is not None:
            env["SEND_WINDOW_START"] = start
        if end is not None:
            env["SEND_WINDOW_END"] = end
        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(daily_run, "datetime", _frozen_now(moment)),
        ):
            return daily_run.send_window()

    def test_default_window_is_22_00_to_22_30(self):
        start, end = self._window_at(datetime(2026, 7, 18, 22, 5))
        self.assertEqual((start.hour, start.minute), (22, 0))
        self.assertEqual((end.hour, end.minute), (22, 30))
        self.assertEqual((end - start).total_seconds(), 1800)

    def test_window_follows_env_configuration(self):
        start, end = self._window_at(
            datetime(2026, 7, 18, 21, 50), start="21:45", end="22:15"
        )
        self.assertEqual((start.hour, start.minute), (21, 45))
        self.assertEqual((end.hour, end.minute), (22, 15))
        self.assertEqual((end - start).total_seconds(), 1800)

    def test_window_shorter_than_default_is_allowed(self):
        start, end = self._window_at(
            datetime(2026, 7, 18, 22, 0), start="22:00", end="22:05"
        )
        self.assertEqual((end - start).total_seconds(), 300)

    def test_end_before_start_rolls_over_midnight(self):
        start, end = self._window_at(
            datetime(2026, 7, 18, 23, 50), start="23:45", end="00:15"
        )
        self.assertEqual((start.hour, start.minute), (23, 45))
        self.assertEqual((end.day, end.hour, end.minute), (19, 0, 15))

    def test_window_label_never_raises_on_bad_config(self):
        with patch.dict(
            os.environ, {"SEND_WINDOW_START": "garbage"}, clear=True
        ):
            label = daily_run.window_label()

        self.assertEqual(label, "garbage-22:30")


class _AdvancingClock:
    """模拟真实时钟：sleep 必须推进时间，否则第二次取 now 会拿到旧值，
    剩余窗口会被算多，测不出钳制是否生效。"""

    def __init__(self, moment):
        self.current = moment

    def now(self, tz=None):
        return self.current

    def advance(self, seconds):
        self.current = self.current + timedelta(seconds=seconds)


class RandomNightDelayTests(unittest.TestCase):
    def setUp(self):
        patch.object(daily_run, "logger", _SilentLogger()).start()
        self.addCleanup(patch.stopall)

    def _delay_at(self, moment, **env):
        clock = _AdvancingClock(moment)
        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(daily_run, "datetime", clock),
            patch.object(daily_run.time, "sleep", side_effect=clock.advance) as sleep,
            patch.object(
                daily_run.random, "randint", side_effect=lambda start, end: end
            ) as randint,
        ):
            result = daily_run.random_night_delay()
        return result, sleep, randint

    def test_delay_is_capped_by_configured_window(self):
        # 21:56 启动、窗口 22:00-22:10：先睡 240 秒到起点，再随机 0-600 秒。
        result, sleep, randint = self._delay_at(
            datetime(2026, 7, 18, 21, 56), SEND_WINDOW_START="22:00",
            SEND_WINDOW_END="22:10",
        )

        self.assertTrue(result)
        self.assertEqual(sleep.call_count, 2)
        self.assertEqual(sleep.call_args_list[0].args, (240.0,))
        self.assertEqual(randint.call_args.args, (0, 600))

    def test_startup_after_window_end_skips_sending(self):
        result, sleep, _ = self._delay_at(
            datetime(2026, 7, 18, 22, 31), SEND_WINDOW_START="22:00",
            SEND_WINDOW_END="22:30",
        )

        self.assertFalse(result)
        sleep.assert_not_called()

    def test_startup_far_before_window_is_a_config_error(self):
        """cron 与窗口差了几小时说明配置对不上，绝不能傻等到窗口开始。"""
        with self.assertRaises(daily_run.WindowConfigError):
            self._delay_at(
                datetime(2026, 7, 18, 10, 0), SEND_WINDOW_START="22:00",
                SEND_WINDOW_END="22:30",
            )

    def test_invalid_config_raises_before_sleeping(self):
        with self.assertRaises(daily_run.WindowConfigError):
            self._delay_at(
                datetime(2026, 7, 18, 22, 5), SEND_WINDOW_START="not-a-time"
            )


class MainWindowConfigTests(unittest.TestCase):
    def setUp(self):
        patch.object(daily_run, "logger", _SilentLogger()).start()
        self.alert = patch.object(daily_run, "alert_failure").start()
        self.addCleanup(patch.stopall)

    def test_misconfigured_window_alerts_and_never_dispatches(self):
        with (
            patch.object(daily_run, "get_state", return_value={}),
            patch.object(daily_run, "already_sent_today", return_value=False),
            patch.object(daily_run, "has_unresolved_unknown", return_value=False),
            patch.object(daily_run, "try_check_messages", return_value=None),
            patch.object(
                daily_run,
                "random_night_delay",
                side_effect=daily_run.WindowConfigError("synthetic"),
            ),
            patch.object(daily_run, "runTasks") as run_tasks,
        ):
            daily_run.main()

        run_tasks.assert_not_called()
        self.assertEqual(self.alert.call_args.args[1], "window-misconfigured")


if __name__ == "__main__":
    unittest.main()
