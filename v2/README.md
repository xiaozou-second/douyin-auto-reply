# v2 self-signed send path

`send_v2.py` signs and posts the image message directly. It is selected
automatically by `core/web_api.py` when this file exists.

Required runtime assets (not committed):

- `v2/jarx/BOOT-INF/classes/`
- `v2/jarx/BOOT-INF/lib/*`
- `v2/classes/` with `ABogusMain`, `UploadOnly`, `GuardGen`
- `v2/template.bin`

The script derives `ROOT` from its own location, so the repository can be
cloned anywhere. It reads `SESSIONID_<uid>` / `COOKIES_<uid>` from
`<repo>/.env` and writes `.send_stage` / `upload-cfg.txt` at runtime; both
are ignored by git.
