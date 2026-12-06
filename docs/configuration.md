# Configuration

完整上手流程（含目标 ID 的获取和首次验证）见
[getting-started.md](getting-started.md)。

Copy `.env.example` to `.env` and replace every placeholder. `.env` is
ignored by Git.

## Core values

| Key | Required | Meaning |
|---|---|---|
| `DOUYIN_USER_ID` | yes | numeric account id |
| `DOUYIN_TARGET_ID` | yes | stable key for daily dedup state |
| `SESSIONID_<uid>` | yes | session credential; suffix must equal `DOUYIN_USER_ID` |
| `COOKIES_<uid>` | yes | full cookie header (ms_token, s_v_web_id, UIFID, ticket-guard fields) |
| `TASKS` | yes | JSON array of user/target tasks |
| `SKILL` | no | active skill, default `random_dynamic_emoji` |
| `SKILL_<NAME>` | no | JSON config for the selected skill |
| `SEND_WINDOW_START` / `SEND_WINDOW_END` | no | default `22:00` / `22:30` |
| `ALERT_EMAIL_*` | no | SMTP alert channel; leave empty to disable |
| `PROXY_ADDRESS` | no | proxy for skill HTTP calls |
| `LOG_LEVEL` | no | `DEBUG`, `INFO`, `WARNING`, `ERROR` |

## Task example

```env
TASKS=[{"user_id":"USER_ID","username":"account-label","targets":[{"conversation_id":"CONVERSATION_ID","conversation_short_id":"SHORT_ID"}]}]
SKILL=send_image
SKILL_SEND_IMAGE={"image_paths":["assets/images/spark.png"]}
```

The key suffix `USER_ID` in `SESSIONID_USER_ID` / `COOKIES_USER_ID` must be
replaced with the numeric value, for example `SESSIONID_1234567890123456789`.

## Commands

```bash
# after: pip install -e .
douyin-spark-check          # read-only credential probe
douyin-spark-verify         # NEW_SESSIONID=... one-off check
douyin-spark-update-sessionid  # NEW_SESSIONID=... atomic .env update
douyin-spark-daily          # one scheduled send attempt
```

`SEND_WINDOW_START` and the cron trigger must be on the same day. The script
refuses to run when the gap is larger than six hours.
