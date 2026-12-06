"""测试级隔离：把目标标识符替换为合成值。

`main()` 从 DOUYIN_TARGET_ID 读取目标，但用 os.environ 注入不可靠——
`test_tasks_safety.py` 在 import 时执行 `os.environ.clear()`，pytest 单进程
收集所有文件，结果取决于导入顺序。直接 patch `get_target_key()` 消除这个
时序依赖。
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from douyin_spark import daily_run  # noqa: E402

SYNTHETIC_TARGET_ID = "9990000000000000001"


@pytest.fixture(autouse=True)
def _synthetic_target_id(monkeypatch):
    monkeypatch.setattr(daily_run, "get_target_key", lambda: SYNTHETIC_TARGET_ID)
