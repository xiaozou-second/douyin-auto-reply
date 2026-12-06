"""Project paths shared by every module.

The project is a source checkout, not a wheel: runtime files (.env, logs,
state) and private assets live next to pyproject.toml. Set DOUYIN_SPARK_HOME
only when the package is installed outside the checkout.
"""

import os
from pathlib import Path

PROJECT_ROOT = Path(
    os.getenv("DOUYIN_SPARK_HOME", Path(__file__).resolve().parents[2])
).resolve()

ENV_FILE = PROJECT_ROOT / ".env"
STATE_FILE = PROJECT_ROOT / ".send_state.json"
CHECK_STATE_FILE = PROJECT_ROOT / ".session_check_state.json"
LOGS_DIR = PROJECT_ROOT / "logs"
ASSETS_DIR = PROJECT_ROOT / "assets"
IMAGES_DIR = ASSETS_DIR / "images"
RES_DIR = ASSETS_DIR / "res"
V2_ASSETS_DIR = ASSETS_DIR / "v2"

V2_SCRIPT = Path(__file__).resolve().parent / "sender" / "v2.py"
V2_STAGE_FILE = V2_ASSETS_DIR / ".send_stage"
DEFAULT_JAR = RES_DIR / "kol_dy_msg-1.0.4-SNAPSHOT-private-message-cli.jar"
