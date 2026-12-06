# 抖音续火花自动发图服务

单账号、单目标、每天最多发送一次的图片/私信自动化服务。仓库包含线上运行版本的 Python 源码：定时调度、凭据巡检、失败告警、技能框架，以及 JAR CLI 和 v2 自签名发送两条发送路径。

> 仓库不包含任何真实凭据、账号 ID、目标昵称、Cookie、日志、状态文件、图片、JAR 或 v2 二进制资产。运行前需要自行准备这些私有资产。

## 架构

```text
cron 21:30  check_sessionid.py        凭据巡检，只读探测，失效发邮件
cron 22:00  daily_run.py              当日发送入口
              └─ core/tasks.py::runTasks()
                   ├─ utils/config.py          解析 TASKS / SKILL / .env
                   └─ skills/send_image.py     图片发送技能
                        └─ core/web_api.py::DouyinPmCliClient
                             ├─ v2/send_v2.py   存在时走浏览器等价签名发送
                             └─ res/*.jar       否则走私有 CLI JAR
```

发送窗口默认 22:00–22:30，在窗口内随机延迟；当天确认发送成功后写状态文件跳过，未确认成功则发失败告警并阻止自动重试。

## 目录

```text
check_sessionid.py        只读凭据巡检 + 邮件告警
daily_run.py              每日发送入口（窗口、状态、告警）
verify_sessionid.py       只读凭据验证
update_sessionid.py       原子替换 .env 中的 SESSIONID_<uid>
core/                     JAR/v2 调用封装、任务编排
skills/                   发送技能（图片、文本、表情等）
utils/                    配置、日志、邮件、文案库
v2/send_v2.py             v2 自签名发送实现
tests/                    离线测试（合成响应，不访问抖音）
deploy/cron.example       cron 示例
```

## 环境要求

- Python 3.10+
- Java 17（JAR 或 v2 helper classes 需要）
- Linux 服务器 + cron（本地调试也可以手动运行）

## 部署

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
# 编辑 .env：填入账号、目标、SESSIONID_/COOKIES_、发送窗口等
```

准备私有运行资产（二选一）：

1. **JAR 路径**：把私有 CLI JAR 放到 `res/kol_dy_msg-1.0.4-SNAPSHOT-private-message-cli.jar`。
2. **v2 路径（优先）**：保留 `v2/send_v2.py`，并准备：
   - `v2/jarx/BOOT-INF/classes/`
   - `v2/jarx/BOOT-INF/lib/*`
   - `v2/classes/`（包含 `ABogusMain`、`UploadOnly`、`GuardGen` 等 helper）
   - `v2/template.bin`

这些二进制/模板资产属于原部署环境，未提交到仓库。缺失时发送会安全失败，不会误发。

检查凭据（只读，不发消息）：

```bash
NEW_SESSIONID=<32位 sessionid> .venv/bin/python3 verify_sessionid.py
.venv/bin/python3 check_sessionid.py
```

安装 cron：

```bash
crontab -e
# 参考 deploy/cron.example；确保 cron 触发时刻与 SEND_WINDOW_START 同一天
```

## 关键配置

| 键 | 说明 |
|---|---|
| `DOUYIN_USER_ID` | 数字账号 ID |
| `DOUYIN_TARGET_ID` | 仅用于每日去重状态的稳定目标键 |
| `SESSIONID_<uid>` | 授权接口唯一认的会话凭据 |
| `COOKIES_<uid>` | 完整 Cookie 串，必须含 `ms_token`、`s_v_web_id`、`UIFID` 及 ticket guard 字段 |
| `TASKS` | JSON 数组，包含 user_id、targets 和会话 ID |
| `SKILL` / `SKILL_SEND_IMAGE` | 当前技能与图片路径 |
| `SEND_WINDOW_START` / `SEND_WINDOW_END` | 发送窗口，默认 22:00–22:30 |
| `ALERT_EMAIL_*` | 失败告警 SMTP 配置，留空则关闭邮件 |

`.env`、`logs/`、`.send_state.json`、`.session_check_state.json`、图片、JAR 和 v2 资产均已加入 `.gitignore`，不要提交。

## 安全约束

- `check_sessionid.py` 只做 GET 授权探测，不发送消息。
- `daily_run.py` 当天已确认成功时跳过；出现 `unknown-after-dispatch` 时阻止自动重试，避免重复发送。
- 不要在真实目标上做测试发送；需要验证时使用本人或明确授权的测试账号。
- 凭据有效期有限，失效后按告警邮件提示重新登录并更新 `.env`。

## 测试

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

测试全部离线，使用合成响应和合成目标 ID，不访问抖音接口。

## 免责声明

本项目仅用于个人账号的授权自动化。请遵守目标平台的服务条款和当地法律；因误用、账号风控或数据泄露造成的后果由使用者自行承担。
