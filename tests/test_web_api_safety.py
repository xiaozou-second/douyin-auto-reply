import os
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from douyin_spark.core import web_api  # noqa: E402


ARG_SECRET = "ARGV_SECRET_SENTINEL"
STDOUT_SECRET = "STDOUT_SECRET_SENTINEL"
STDERR_SECRET = "STDERR_SECRET_SENTINEL"


class DouyinPmCliClientFailureSafetyTests(unittest.TestCase):
    def setUp(self):
        self.client = object.__new__(web_api.DouyinPmCliClient)
        self.client.session_id = ARG_SECRET
        self.client.user_id = ARG_SECRET
        self.client.ms_token = ARG_SECRET
        self.client.verify_fp = ARG_SECRET
        self.client.fp = ARG_SECRET
        self.client.uifid = ARG_SECRET
        self.client._java_path = Path("java")
        self.client._jar_path = Path("client.jar")
        self.client.timeout_sec = 7

    def assert_redacted_failure(self, completed_process):
        with patch.object(web_api.subprocess, "run", return_value=completed_process) as run:
            with self.assertRaises(web_api.JarCallError) as raised:
                self.client._call("text", params={"content": ARG_SECRET})

        self.assertEqual(run.call_count, 1)
        error = raised.exception
        self.assertEqual(error.outcome, "unknown-after-dispatch")
        rendered = str(error)
        for sentinel in (ARG_SECRET, STDOUT_SECRET, STDERR_SECRET):
            self.assertNotIn(sentinel, rendered)
        self.assertIn("reason=", rendered)
        self.assertIn("returncode=", rendered)
        self.assertIn("stdout_bytes=", rendered)
        self.assertIn("stderr_bytes=", rendered)

    def test_nonzero_exit_is_redacted_and_uncertain_after_dispatch(self):
        self.assert_redacted_failure(
            subprocess.CompletedProcess(
                args=[],
                returncode=9,
                stdout=STDOUT_SECRET.encode(),
                stderr=STDERR_SECRET.encode(),
            )
        )

    def test_invalid_json_is_redacted_and_uncertain_after_dispatch(self):
        self.assert_redacted_failure(
            subprocess.CompletedProcess(
                args=[],
                returncode=0,
                stdout=STDOUT_SECRET.encode(),
                stderr=STDERR_SECRET.encode(),
            )
        )

    def test_explicit_false_is_redacted_and_uncertain_after_dispatch(self):
        self.assert_redacted_failure(
            subprocess.CompletedProcess(
                args=[],
                returncode=0,
                stdout=(
                    '{"success": false, "message": "' + STDOUT_SECRET + '"}'
                ).encode(),
                stderr=STDERR_SECRET.encode(),
            )
        )

    def test_success_result_is_preserved(self):
        completed_process = subprocess.CompletedProcess(
            args=[], returncode=0, stdout=b'{"success": true, "data": {"id": 1}}', stderr=b""
        )
        with patch.object(web_api.subprocess, "run", return_value=completed_process) as run:
            result = self.client._call("text")

        self.assertEqual(run.call_count, 1)
        self.assertTrue(result.success)
        self.assertEqual(result.data, {"success": True, "data": {"id": 1}})

    def test_timeout_is_redacted_and_uncertain_after_dispatch(self):
        timeout = subprocess.TimeoutExpired(
            cmd=["java", "-jar", "client.jar", ARG_SECRET],
            timeout=7,
            output=STDOUT_SECRET.encode(),
            stderr=STDERR_SECRET.encode(),
        )
        with patch.object(web_api.subprocess, "run", side_effect=timeout) as run:
            with self.assertRaises(web_api.JarCallError) as raised:
                self.client._call("text", params={"content": ARG_SECRET})

        self.assertEqual(run.call_count, 1)
        self.assertEqual(raised.exception.reason, "timeout")
        self.assertEqual(raised.exception.outcome, "unknown-after-dispatch")
        retained = repr(raised.exception.__dict__) + str(raised.exception)
        for sentinel in (ARG_SECRET, STDOUT_SECRET, STDERR_SECRET):
            self.assertNotIn(sentinel, retained)

    def test_non_boolean_success_is_treated_as_uncertain_failure(self):
        completed_process = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=b'{"success": "false"}',
            stderr=b"",
        )
        with patch.object(web_api.subprocess, "run", return_value=completed_process):
            with self.assertRaises(web_api.JarCallError) as raised:
                self.client._call("text")

        self.assertEqual(raised.exception.reason, "invalid-success")
        self.assertEqual(raised.exception.outcome, "unknown-after-dispatch")

    def test_failure_result_object_does_not_retain_secrets(self):
        completed_process = subprocess.CompletedProcess(
            args=[],
            returncode=7,
            stdout=STDOUT_SECRET.encode(),
            stderr=STDERR_SECRET.encode(),
        )
        with patch.object(web_api.subprocess, "run", return_value=completed_process):
            with self.assertRaises(web_api.JarCallError) as raised:
                self.client._call("text", params={"content": ARG_SECRET})

        retained = repr(raised.exception.__dict__)
        for sentinel in (ARG_SECRET, STDOUT_SECRET, STDERR_SECRET):
            self.assertNotIn(sentinel, retained)

    def test_check_false_result_preserves_existing_diagnostics_contract(self):
        completed_process = subprocess.CompletedProcess(
            args=[],
            returncode=4,
            stdout=b'{"success": false, "message": "diagnostic"}',
            stderr=b"stderr diagnostic",
        )
        with patch.object(web_api.subprocess, "run", return_value=completed_process):
            result = self.client._call("text", check=False)

        self.assertEqual(result.returncode, 4)
        self.assertEqual(result.command[0:3], ["java", "-jar", "client.jar"])
        self.assertIn("diagnostic", result.stdout)
        self.assertIn("stderr diagnostic", result.stderr)
        self.assertFalse(result.success)


class V2SendPathSafetyTests(unittest.TestCase):
    def setUp(self):
        self.client = object.__new__(web_api.DouyinPmCliClient)
        self.client._timeout_sec = 60

    @staticmethod
    def _completed(returncode, stdout="", stderr=""):
        return subprocess.CompletedProcess(
            args=[], returncode=returncode, stdout=stdout, stderr=stderr
        )

    def _send(self):
        return self.client.send_image_upload(
            conversation_id="CONVERSATION_SENTINEL",
            conversation_short_id=1,
            image_path="image.png",
        )

    def test_pre_dispatch_crash_retries_then_returns_json_failure(self):
        crash = self._completed(1, "", "Traceback: boom")
        rejected = self._completed(
            1, '{"success": false, "stage": "env", "message": "bad env"}', ""
        )
        with (
            patch.object(web_api.Path, "exists", return_value=True),
            patch.object(
                web_api.DouyinPmCliClient,
                "_v2_read_stage",
                classmethod(lambda cls: "env"),
            ),
            patch.object(web_api.subprocess, "run", side_effect=[crash, rejected]) as run,
            patch.object(web_api.time, "sleep"),
        ):
            result = self._send()

        self.assertEqual(run.call_count, 2)
        self.assertFalse(result.success)
        self.assertIsInstance(result.data, dict)
        self.assertEqual(result.data.get("stage"), "env")
        self.assertEqual(result.data.get("outcome"), "failed-before-dispatch")

    def test_missing_json_never_returns_none_data(self):
        crash = self._completed(137, "", "Killed")
        with (
            patch.object(web_api.Path, "exists", return_value=True),
            patch.object(
                web_api.DouyinPmCliClient,
                "_v2_read_stage",
                classmethod(lambda cls: "send"),
            ),
            patch.object(web_api.subprocess, "run", return_value=crash) as run,
            patch.object(web_api.time, "sleep"),
        ):
            result = self._send()

        self.assertEqual(run.call_count, 1)
        self.assertFalse(result.success)
        self.assertIsInstance(result.data, dict)
        self.assertEqual(result.data.get("outcome"), "unknown-after-dispatch")

    def test_post_dispatch_unknown_is_not_retried(self):
        rejected = self._completed(
            0,
            '{"success": false, "stage": "send", "outcome": "unknown-after-dispatch", "message": "network"}',
            "",
        )
        with (
            patch.object(web_api.Path, "exists", return_value=True),
            patch.object(
                web_api.DouyinPmCliClient,
                "_v2_read_stage",
                classmethod(lambda cls: "send"),
            ),
            patch.object(web_api.subprocess, "run", return_value=rejected) as run,
            patch.object(web_api.time, "sleep"),
        ):
            result = self._send()

        self.assertEqual(run.call_count, 1)
        self.assertFalse(result.success)
        self.assertEqual(result.data.get("outcome"), "unknown-after-dispatch")


if __name__ == "__main__":
    unittest.main()
