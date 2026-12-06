# Architecture

## Runtime flow

```text
cron 21:30
  └─ douyin-spark-check
       └─ check_sessionid.py
            └─ GET upload-auth config (read-only)

cron 22:00
  └─ douyin-spark-daily
       └─ daily_run.py
            ├─ load .env
            ├─ check .send_state.json
            ├─ random delay inside SEND_WINDOW
            └─ core/tasks.py::runTasks()
                 └─ skills/send_image.py
                      └─ core/web_api.py::DouyinPmCliClient.send_image_upload()
                           ├─ sender/v2.py   (preferred)
                           └─ res/*.jar      (fallback)
```

## Layers

| Layer | Module | Responsibility |
|---|---|---|
| Entry | `daily_run.py` | schedule window, daily state, failure alert |
| Entry | `check_sessionid.py` | read-only credential probe + email alert |
| Entry | `update_sessionid.py` | atomic `SESSIONID_<uid>` replacement |
| Entry | `verify_sessionid.py` | one-off read-only credential check |
| Domain | `core/tasks.py` | task batch and delivery outcome state machine |
| Domain | `core/web_api.py` | JAR/v2 subprocess wrapper, diagnostics, retries |
| Skills | `skills/` | pluggable message/image actions |
| Support | `utils/` | config, logging, SMTP, text data |
| Sender | `sender/v2.py` | self-signed image-message path |

## Delivery outcomes

- `confirmed` — server returned a success envelope; write state and stop.
- `failed-before-dispatch` — safe to retry; v2 retries once inside `web_api.py`.
- `unknown-after-dispatch` — request may have reached the server; persist the
  unknown marker and block automatic retries for the rest of the day.

## File layout at runtime

Generated files stay outside version control:

| Path | Purpose |
|---|---|
| `.env` | credentials and runtime configuration |
| `.send_state.json` | daily deduplication / unknown marker / alert date |
| `.session_check_state.json` | credential probe history |
| `logs/` | rotating application log and cron logs |
| `assets/images/` | image(s) to send |
| `assets/res/` | private CLI JAR |
| `assets/v2/` | private v2 jar, helper classes and template |
