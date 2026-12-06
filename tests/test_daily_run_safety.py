import builtins
import json
import logging
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

# Keep imports hermetic: the copied source can be imported without dotenv or
# creating a filesystem logger, and no ambient credentials are used.
dotenv = types.ModuleType("dotenv")
dotenv.load_dotenv = lambda *args, **kwargs: False
sys.modules["dotenv"] = dotenv

logger_module = types.ModuleType("douyin_spark.utils.logger")
logger_module.setup_logger = lambda *args, **kwargs: logging.getLogger(
    "remediation-tests"
)
sys.modules["douyin_spark.utils.logger"] = logger_module

with patch.dict(os.environ, {}, clear=True):
    from douyin_spark import daily_run  # noqa: E402



class _RecordingLogger:
    def __init__(self):
        self.messages = []

    def info(self, message):
        self.messages.append(("info", message))

    def warning(self, message):
        self.messages.append(("warning", message))

    def error(self, message):
        self.messages.append(("error", message))


class _RequestTrap:
    calls = 0

    @classmethod
    def get(cls, *args, **kwargs):
        cls.calls += 1
        raise AssertionError("network must not be attempted")


class TryCheckMessagesSafetyTests(unittest.TestCase):
    def test_detection_is_unavailable_without_importing_or_calling_requests(self):
        request_imports = []
        _RequestTrap.calls = 0
        original_import = builtins.__import__

        def track_requests_import(name, globals=None, locals=None, fromlist=(), level=0):
            if name == "requests":
                request_imports.append(name)
                return _RequestTrap
            return original_import(name, globals, locals, fromlist, level)

        with patch("builtins.__import__", new=track_requests_import):
            self.assertIsNone(daily_run.try_check_messages())

        self.assertEqual(request_imports, [])
        self.assertEqual(_RequestTrap.calls, 0)

    def test_state_write_uses_atomic_replace(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            state_file = Path(temp_dir) / "state.json"
            replace_calls = []
            original_replace = os.replace

            def record_replace(source, destination):
                replace_calls.append((Path(source), Path(destination)))
                original_replace(source, destination)

            with (
                patch.object(daily_run, "STATE_FILE", str(state_file)),
                patch.object(daily_run.os, "replace", side_effect=record_replace),
            ):
                daily_run.save_state({"date": "2026-07-18", "sent": True})

            self.assertEqual(len(replace_calls), 1)
            self.assertEqual(replace_calls[0][1], state_file)
            self.assertEqual(
                json.loads(state_file.read_text(encoding="utf-8")),
                {"date": "2026-07-18", "sent": True},
            )

    def test_random_delay_stays_within_remaining_window(self):
        # 22:30 窗口：22:29 启动时只剩 60 秒，随机延迟必须被钳制在 60 秒内。
        fake_now = datetime(2026, 7, 18, 22, 29, tzinfo=daily_run.BEIJING_TZ)

        class FakeDateTime:
            @classmethod
            def now(cls, tz=None):
                return fake_now

        with (
            patch.object(daily_run, "datetime", FakeDateTime),
            patch.object(daily_run.random, "randint", side_effect=lambda start, end: end) as randint,
            patch.object(daily_run.time, "sleep") as sleep,
        ):
            self.assertTrue(daily_run.random_night_delay())

        self.assertEqual(randint.call_args.args, (0, 60))
        sleep.assert_called_once_with(60)

    def test_main_does_not_mark_uncertain_delivery_as_confirmed(self):
        with (
            patch.object(daily_run, "get_state", return_value={}),
            patch.object(daily_run, "already_sent_today", return_value=False),
            patch.object(daily_run, "try_check_messages", return_value=None),
            patch.object(daily_run, "random_night_delay", return_value=True),
            patch.object(
                daily_run,
                "runTasks",
                return_value=daily_run.DeliveryResult(
                    status="unknown-after-dispatch",
                    reason="synthetic",
                ),
            ),
            patch.object(daily_run, "mark_sent") as mark_sent,
            patch.object(daily_run, "mark_unknown") as mark_unknown,
            patch.object(daily_run, "logger", _RecordingLogger()),
        ):
            daily_run.main()

        mark_sent.assert_not_called()
        mark_unknown.assert_called_once()

    def test_main_persists_uncertain_delivery_to_block_retry(self):
        state = {}
        with (
            patch.object(daily_run, "get_state", return_value=state),
            patch.object(daily_run, "already_sent_today", return_value=False),
            patch.object(daily_run, "has_unresolved_unknown", return_value=False),
            patch.object(daily_run, "try_check_messages", return_value=None),
            patch.object(daily_run, "random_night_delay", return_value=True),
            patch.object(
                daily_run,
                "runTasks",
                return_value=daily_run.DeliveryResult(
                    status="unknown-after-dispatch",
                    reason="synthetic",
                ),
            ),
            patch.object(daily_run, "mark_sent") as mark_sent,
            patch.object(daily_run, "mark_unknown") as mark_unknown,
            patch.object(daily_run, "logger", _RecordingLogger()),
        ):
            daily_run.main()

        mark_sent.assert_not_called()
        mark_unknown.assert_called_once()

    def test_main_blocks_retry_when_unknown_is_unresolved(self):
        state = {"date": "2026-07-18", "unknown_target": "target"}
        with (
            patch.object(daily_run, "get_state", return_value=state),
            patch.object(daily_run, "already_sent_today", return_value=False),
            patch.object(daily_run, "has_unresolved_unknown", return_value=True),
            patch.object(daily_run, "runTasks") as run_tasks,
            patch.object(daily_run, "logger", _RecordingLogger()),
        ):
            daily_run.main()

        run_tasks.assert_not_called()

    def test_existing_raw_target_state_remains_compatible(self):
        target = "LEGACY_TARGET_SENTINEL"
        today = daily_run.datetime.now(daily_run.BEIJING_TZ).strftime("%Y-%m-%d")
        state = {"date": today, target: True}

        self.assertTrue(daily_run.already_sent_today(state, target))

    def test_unknown_state_does_not_store_raw_target_identifier(self):
        target = "RAW_TARGET_SENTINEL"
        state = {}

        with patch.object(daily_run, "save_state"):
            daily_run.mark_unknown(state, target, "synthetic")

        self.assertNotIn(target, repr(state))
        self.assertEqual(
            state["unknown_target"],
            daily_run.target_state_key(target),
        )

    def test_corrupt_state_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            state_file = Path(temp_dir) / "state.json"
            state_file.write_text("{not-json", encoding="utf-8")

            with patch.object(daily_run, "STATE_FILE", str(state_file)):
                with self.assertRaises(daily_run.StateFileError):
                    daily_run.get_state()


if __name__ == "__main__":
    unittest.main()
