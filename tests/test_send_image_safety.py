import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from douyin_spark.skills import send_image as send_image_module  # noqa: E402
from douyin_spark.core.web_api import JarCallResult  # noqa: E402


class _FakeClient:
    def __init__(self, result):
        self._result = result

    def send_image_upload(self, **kwargs):
        return self._result


def _result(data, success=False):
    return JarCallResult(
        returncode=1, command=[], stdout="", stderr="", data=data, success=success
    )


class SendImageSkillSafetyTests(unittest.TestCase):
    def _execute(self, result):
        skill = send_image_module.SendImageSkill(_FakeClient(result))
        with (
            patch.object(send_image_module.random, "choice", return_value="/tmp/x.png"),
            patch.object(send_image_module.os.path, "isfile", return_value=True),
        ):
            return skill.execute(
                conversation_id="CONVERSATION_SENTINEL",
                conversation_short_id="SHORT_ID_SENTINEL",
                is_group=False,
            )

    def test_none_data_does_not_raise_or_leak(self):
        response = self._execute(_result(None))

        self.assertFalse(response["success"])
        self.assertIn("未知错误", response["message"])
        self.assertIsNone(response.get("outcome"))

    def test_unknown_outcome_is_preserved_for_retry_suppression(self):
        response = self._execute(
            _result(
                {
                    "success": False,
                    "message": "boom",
                    "outcome": "unknown-after-dispatch",
                }
            )
        )

        self.assertFalse(response["success"])
        self.assertEqual(response["outcome"], "unknown-after-dispatch")


if __name__ == "__main__":
    unittest.main()
