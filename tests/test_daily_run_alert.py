"""验证"当天未确认发送成功即发告警邮件"的行为。

所有测试都不触碰网络与抖音接口：send_mail 与 runTasks 全部被替换。
"""
import logging
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

dotenv = types.ModuleType("dotenv")
dotenv.load_dotenv = lambda *args, **kwargs: False
sys.modules["dotenv"] = dotenv

logger_module = types.ModuleType("douyin_spark.utils.logger")
logger_module.setup_logger = lambda *args, **kwargs: logging.getLogger(
    "remediation-alert-tests"
)
sys.modules["douyin_spark.utils.logger"] = logger_module

from douyin_spark import daily_run  # noqa: E402

# 合成目标 ID，与真实生产值无关；真实值由 .env 的 DOUYIN_TARGET_ID 提供。
TARGET_ID = "9990000000000000001"


class _RecordingLogger:
    def debug(self, message):
        pass

    def info(self, message):
        pass

    def warning(self, message):
        pass

    def error(self, message):
        pass


def _today() -> str:
    return daily_run.datetime.now(daily_run.BEIJING_TZ).strftime("%Y-%m-%d")


class AlertFailureUnitTests(unittest.TestCase):
    def setUp(self):
        self.send_mail = patch.object(daily_run, "send_mail", return_value=True).start()
        self.addCleanup(patch.stopall)

    def test_same_day_alert_is_not_repeated(self):
        state = {"last_alert_date": _today()}

        with patch.object(daily_run, "save_state") as save_state:
            daily_run.alert_failure(state, "unknown-after-dispatch", "synthetic")

        self.send_mail.assert_not_called()
        save_state.assert_not_called()

    def test_alert_records_sent_date_to_block_duplicates(self):
        state = {}

        with patch.object(daily_run, "save_state") as save_state:
            daily_run.alert_failure(state, "unknown-after-dispatch", "synthetic")

        self.send_mail.assert_called_once()
        self.assertEqual(state["last_alert_date"], _today())
        save_state.assert_called_once_with(state)

    def test_failed_smtp_does_not_record_alert_date(self):
        """邮件没发出去就不该记 last_alert_date，否则当天再也不会重试告警。"""
        self.send_mail.return_value = False
        state = {}

        with patch.object(daily_run, "save_state") as save_state:
            daily_run.alert_failure(state, "unknown-after-dispatch", "synthetic")

        self.assertNotIn("last_alert_date", state)
        save_state.assert_not_called()

    def test_unreadable_state_sends_mail_without_writing_state(self):
        with patch.object(daily_run, "save_state") as save_state:
            daily_run.alert_failure(None, "state-file-corrupt", "synthetic")

        self.send_mail.assert_called_once()
        save_state.assert_not_called()

    def test_alert_body_carries_status_and_detail(self):
        with patch.object(daily_run, "save_state"):
            daily_run.alert_failure(
                {}, "failed-before-dispatch", "reason-sentinel"
            )

        subject, body = self.send_mail.call_args.args
        self.assertIn("failed-before-dispatch", subject)
        self.assertIn("reason-sentinel", body)

    def test_alert_body_does_not_leak_target_identifier(self):
        with patch.object(daily_run, "save_state"):
            daily_run.alert_failure({}, "unknown-after-dispatch", "synthetic")

        subject, body = self.send_mail.call_args.args
        self.assertNotIn(TARGET_ID, subject + body)


class MainAlertIntegrationTests(unittest.TestCase):
    """覆盖 main() 的每个出口，确认只有"确认成功"才不发邮件。"""

    def setUp(self):
        patch.object(daily_run, "logger", _RecordingLogger()).start()
        self.alert = patch.object(daily_run, "alert_failure").start()
        self.addCleanup(patch.stopall)

    def _run_main(self, *, run_tasks_result, delay_result=True, state=None):
        with (
            patch.object(daily_run, "get_state", return_value=state if state is not None else {}),
            patch.object(daily_run, "already_sent_today", return_value=False),
            patch.object(daily_run, "has_unresolved_unknown", return_value=False),
            patch.object(daily_run, "try_check_messages", return_value=None),
            patch.object(daily_run, "random_night_delay", return_value=delay_result),
            patch.object(daily_run, "runTasks", return_value=run_tasks_result),
            patch.object(daily_run, "mark_sent"),
            patch.object(daily_run, "mark_unknown"),
            patch.object(daily_run, "save_state"),
        ):
            daily_run.main()

    def test_confirmed_send_sends_no_alert(self):
        self._run_main(run_tasks_result=daily_run.DeliveryResult("confirmed"))
        self.alert.assert_not_called()

    def test_already_sent_today_sends_no_alert(self):
        with (
            patch.object(daily_run, "get_state", return_value={}),
            patch.object(daily_run, "already_sent_today", return_value=True),
            patch.object(daily_run, "runTasks") as run_tasks,
        ):
            daily_run.main()

        run_tasks.assert_not_called()
        self.alert.assert_not_called()

    def test_unknown_after_dispatch_alerts(self):
        self._run_main(
            run_tasks_result=daily_run.DeliveryResult(
                "unknown-after-dispatch", "synthetic"
            )
        )
        self.alert.assert_called_once()
        self.assertEqual(self.alert.call_args.args[1], "unknown-after-dispatch")

    def test_failed_before_dispatch_alerts(self):
        self._run_main(
            run_tasks_result=daily_run.DeliveryResult(
                "failed-before-dispatch", "no-targets"
            )
        )
        self.alert.assert_called_once()
        self.assertEqual(self.alert.call_args.args[1], "failed-before-dispatch")

    def test_window_missed_alerts_without_dispatching(self):
        with (
            patch.object(daily_run, "get_state", return_value={}),
            patch.object(daily_run, "already_sent_today", return_value=False),
            patch.object(daily_run, "has_unresolved_unknown", return_value=False),
            patch.object(daily_run, "try_check_messages", return_value=None),
            patch.object(daily_run, "random_night_delay", return_value=False),
            patch.object(daily_run, "runTasks") as run_tasks,
        ):
            daily_run.main()

        run_tasks.assert_not_called()
        self.assertEqual(self.alert.call_args.args[1], "window-missed")

    def test_unresolved_unknown_from_earlier_run_alerts(self):
        state = {"unknown_reason": "synthetic", "unknown_at": "2026-07-18T22:05:00"}

        with (
            patch.object(daily_run, "get_state", return_value=state),
            patch.object(daily_run, "already_sent_today", return_value=False),
            patch.object(daily_run, "has_unresolved_unknown", return_value=True),
            patch.object(daily_run, "runTasks") as run_tasks,
        ):
            daily_run.main()

        run_tasks.assert_not_called()
        self.assertEqual(self.alert.call_args.args[1], "unknown-after-dispatch")

    def test_corrupt_state_alerts_and_stops(self):
        with (
            patch.object(
                daily_run, "get_state", side_effect=daily_run.StateFileError("synthetic")
            ),
            patch.object(daily_run, "runTasks") as run_tasks,
        ):
            daily_run.main()

        run_tasks.assert_not_called()
        self.assertIsNone(self.alert.call_args.args[0])
        self.assertEqual(self.alert.call_args.args[1], "state-file-corrupt")

    def test_state_write_failure_alerts(self):
        with (
            patch.object(daily_run, "get_state", return_value={}),
            patch.object(daily_run, "already_sent_today", return_value=False),
            patch.object(daily_run, "has_unresolved_unknown", return_value=False),
            patch.object(daily_run, "try_check_messages", return_value=None),
            patch.object(daily_run, "random_night_delay", return_value=True),
            patch.object(
                daily_run, "runTasks", return_value=daily_run.DeliveryResult("confirmed")
            ),
            patch.object(daily_run, "mark_sent", side_effect=OSError("disk full")),
        ):
            daily_run.main()

        self.assertEqual(self.alert.call_args.args[1], "state-write-failed")
        # 状态没落盘时不能写 last_alert_date，否则会覆盖掉"未记录成功"这个事实
        self.assertFalse(self.alert.call_args.kwargs.get("persist", True))

    def test_missing_target_id_alerts_and_stops(self):
        """未配置目标 ID 时不能猜，必须停下并告警。

        直接 patch get_target_key 而不是环境变量：conftest 的 autouse fixture
        会注入合成值，环境变量路径被它覆盖，测不出这个分支。
        """
        with (
            patch.object(daily_run, "get_state", return_value={}),
            patch.object(daily_run, "get_target_key", return_value=""),
            patch.object(daily_run, "runTasks") as run_tasks,
        ):
            daily_run.main()

        run_tasks.assert_not_called()
        self.assertEqual(self.alert.call_args.args[1], "missing-target-id")


if __name__ == "__main__":
    unittest.main()
