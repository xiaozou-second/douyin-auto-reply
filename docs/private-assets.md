# Private assets

The public repository contains source only. Two private paths can provide the
actual send implementation; `core/web_api.py` prefers the v2 path when it
exists and falls back to the JAR otherwise.

## Option A: private CLI JAR

```text
assets/res/kol_dy_msg-1.0.4-SNAPSHOT-private-message-cli.jar
```

## Option B: v2 self-signed sender (preferred)

```text
assets/v2/
├── template.bin          # captured request body template
├── jarx/
│   └── BOOT-INF/
│       ├── classes/
│       └── lib/
└── classes/              # ABogusMain, UploadOnly, GuardGen
```

The sender derives the project root from its own location and reads
`assets/v2/` and the root `.env`. Runtime files `.send_stage` and
`upload-cfg.txt` are written under `assets/v2/` and are ignored by Git.

These assets originate from the deployment environment and are not
distributed. Without them the send path fails safely before dispatch.
