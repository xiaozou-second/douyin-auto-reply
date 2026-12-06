import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.clear()

logger_module = types.ModuleType("douyin_spark.utils.logger")
logger_module.setup_logger = lambda *args, **kwargs: __import__("logging").getLogger(
    "remediation-tests"
)
sys.modules["douyin_spark.utils.logger"] = logger_module

from douyin_spark.core import tasks  # noqa: E402
from douyin_spark.core.web_api import JarCallError, JarCallResult  # noqa: E402


class _RecordingLogger:
    def __init__(self):
        self.messages = []

    def debug(self, message):
        self.messages.append(("debug", message))

    def info(self, message):
        self.messages.append(("info", message))

    def error(self, message):
        self.messages.append(("error", message))


class DoUserTaskSafetyTests(unittest.TestCase):
    def test_only_literal_true_success_counts_as_success(self):
        targets = [
            {"remark": "TARGET_SENTINEL", "conversation_id": "c1", "conversation_short_id": "s1"},
            {"remark": "TARGET_SENTINEL", "conversation_id": "c2", "conversation_short_id": "s2"},
            {"remark": "TARGET_SENTINEL", "conversation_id": "c3", "conversation_short_id": "s3"},
            {"remark": "TARGET_SENTINEL", "conversation_id": "c4", "conversation_short_id": "s4"},
        ]
        outcomes = iter([
            {"success": True, "secret": "RESULT_SECRET_SENTINEL"},
            {"success": False, "secret": "RESULT_SECRET_SENTINEL"},
            {},
            "RESULT_SECRET_SENTINEL",
        ])
        logger = _RecordingLogger()

        with (
            patch.object(tasks, "execute_skill", side_effect=lambda **kwargs: next(outcomes)),
            patch.object(tasks.time, "sleep") as sleep,
            patch.object(tasks, "logger", logger),
        ):
            result = tasks.do_user_task(
                client=object(),
                username="ACCOUNT_SENTINEL",
                targets=targets,
                skill_name="test-skill",
                skill_config={},
            )

        self.assertEqual(result.status, "failed-before-dispatch")

        self.assertEqual(sleep.call_count, 4)
        rendered_logs = "\n".join(message for _, message in logger.messages)
        for sentinel in ("TARGET_SENTINEL", "ACCOUNT_SENTINEL", "RESULT_SECRET_SENTINEL"):
            self.assertNotIn(sentinel, rendered_logs)

    def test_jar_failure_propagates_unknown_delivery_status(self):
        targets = [
            {
                "conversation_id": "CONVERSATION_SENTINEL",
                "conversation_short_id": "SHORT_ID_SENTINEL",
            }
        ]
        jar_error = JarCallError(
            JarCallResult(
                returncode=2,
                command=[],
                stdout="",
                stderr="",
                data=None,
                success=None,
            ),
            reason="nonzero-exit",
        )

        with (
            patch.object(tasks, "execute_skill", side_effect=jar_error),
            patch.object(tasks.time, "sleep"),
            patch.object(tasks, "logger", _RecordingLogger()),
        ):
            result = tasks.do_user_task(
                client=object(),
                username="ACCOUNT_SENTINEL",
                targets=targets,
                skill_name="test-skill",
                skill_config={},
            )

        self.assertEqual(result.status, "unknown-after-dispatch")

    def test_empty_target_list_counts_as_failure(self):
        with patch.object(tasks.time, "sleep"):
            result = tasks.do_user_task(
                client=object(),
                username="ACCOUNT_SENTINEL",
                targets=[],
                skill_name="test-skill",
                skill_config={},
            )

        self.assertEqual(result.status, "failed-before-dispatch")

    def test_exception_is_redacted_and_counts_as_failure(self):
        targets = [
            {
                "remark": "TARGET_SENTINEL",
                "conversation_id": "CONVERSATION_SENTINEL",
                "conversation_short_id": "SHORT_ID_SENTINEL",
            }
        ]
        logger = _RecordingLogger()

        with (
            patch.object(
                tasks,
                "execute_skill",
                side_effect=RuntimeError("EXCEPTION_SECRET_SENTINEL"),
            ),
            patch.object(tasks.time, "sleep"),
            patch.object(tasks, "logger", logger),
        ):
            result = tasks.do_user_task(
                client=object(),
                username="ACCOUNT_SENTINEL",
                targets=targets,
                skill_name="test-skill",
                skill_config={},
            )

        self.assertEqual(result.status, "failed-before-dispatch")

        rendered_logs = "\n".join(message for _, message in logger.messages)
        for sentinel in (
            "TARGET_SENTINEL",
            "ACCOUNT_SENTINEL",
            "CONVERSATION_SENTINEL",
            "SHORT_ID_SENTINEL",
            "EXCEPTION_SECRET_SENTINEL",
        ):
            self.assertNotIn(sentinel, rendered_logs)

    def test_run_tasks_fails_when_no_target_is_dispatched(self):
        tasks.config = {
            "logLevel": "INFO",
            "skill": {"name": "test-skill", "config": {}},
        }
        tasks.userData = []
        logger = _RecordingLogger()

        with patch.object(tasks, "logger", logger):
            result = tasks.runTasks()

        self.assertEqual(result.status, "failed-before-dispatch")

    def test_run_tasks_logs_no_account_target_or_skill_config_details(self):
        tasks.config = {
            "logLevel": "DEBUG",
            "skill": {
                "name": "test-skill",
                "config": {"secret": "CONFIG_SECRET_SENTINEL"},
            },
        }
        tasks.userData = [
            {
                "username": "ACCOUNT_SENTINEL",
                "cookies": {
                    "ms_token": "MS_TOKEN_SENTINEL",
                    "s_v_web_id": "FP_SENTINEL",
                    "UIFID": "UIFID_SENTINEL",
                },
                "session_id": "SESSION_SENTINEL",
                "user_id": "USER_ID_SENTINEL",
                "targets": [
                    {
                        "remark": "TARGET_SENTINEL",
                        "conversation_id": "CONVERSATION_SENTINEL",
                        "conversation_short_id": "SHORT_ID_SENTINEL",
                    }
                ],
            }
        ]
        logger = _RecordingLogger()

        with (
            patch.object(tasks, "DouyinPmCliClient", return_value=object()),
            patch.object(tasks, "do_user_task", return_value=tasks.CONFIRMED),
            patch.object(tasks, "logger", logger),
        ):
            result = tasks.runTasks()

        self.assertTrue(result.confirmed)

        rendered_logs = "\n".join(message for _, message in logger.messages)
        for sentinel in (
            "CONFIG_SECRET_SENTINEL",
            "ACCOUNT_SENTINEL",
            "TARGET_SENTINEL",
            "MS_TOKEN_SENTINEL",
            "FP_SENTINEL",
            "UIFID_SENTINEL",
            "SESSION_SENTINEL",
            "USER_ID_SENTINEL",
            "CONVERSATION_SENTINEL",
            "SHORT_ID_SENTINEL",
        ):
            self.assertNotIn(sentinel, rendered_logs)

    def test_skill_unknown_outcome_propagates_unknown_delivery_status(self):
        targets = [
            {
                "conversation_id": "CONVERSATION_SENTINEL",
                "conversation_short_id": "SHORT_ID_SENTINEL",
            }
        ]

        with (
            patch.object(
                tasks,
                "execute_skill",
                return_value={
                    "success": False,
                    "message": "RESULT_SECRET_SENTINEL",
                    "data": {"outcome": "unknown-after-dispatch"},
                    "outcome": "unknown-after-dispatch",
                },
            ),
            patch.object(tasks.time, "sleep"),
            patch.object(tasks, "logger", _RecordingLogger()),
        ):
            result = tasks.do_user_task(
                client=object(),
                username="ACCOUNT_SENTINEL",
                targets=targets,
                skill_name="test-skill",
                skill_config={},
            )

        self.assertEqual(result.status, "unknown-after-dispatch")


if __name__ == "__main__":
    unittest.main()
