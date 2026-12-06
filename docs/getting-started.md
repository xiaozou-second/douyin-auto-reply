# 从零开始

这份指南按顺序覆盖：安装、配置账号、配置目标、填写凭据、准备私有资产、首次只读验证、首次发送和 cron。第一次部署建议从头看到尾；只改目标时直接看[配置目标](#2-配置目标)。

## 0. 前置条件

| 依赖 | 要求 |
|---|---|
| Python | 3.10+ |
| Java | 17（JAR 或 v2 发送路径需要） |
| 系统 | Linux 服务器 + cron；本地 macOS / WSL 也可以调试 |
| 账号 | 你有权操作的抖音账号 |
| 目标 | 你明确授权自动化的一个私信会话 |
| 私有资产 | JAR 或 v2 资产，见 [private-assets.md](private-assets.md) |

不要用真实好友做第一次发送测试。先用测试账号或测试会话跑通，再切到正式目标。

## 1. 安装

```bash
git clone https://github.com/xiaozou-second/douyin-auto-reply.git
cd douyin-auto-reply

python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cp .env.example .env
chmod 600 .env
```

安装完成后会得到四个命令：

```text
douyin-spark-check
douyin-spark-verify
douyin-spark-update-sessionid
douyin-spark-daily
```

## 2. 配置目标

目标不是用昵称配置的，而是用两个会话 ID：

| 配置项 | 作用 |
|---|---|
| `TASKS[].targets[].conversation_id` | 实际发送时使用的完整会话 ID |
| `TASKS[].targets[].conversation_short_id` | 发送接口需要的短会话 ID |
| `DOUYIN_TARGET_ID` | 每天去重状态使用的稳定键，不参与发送寻址 |

### 2.1 最小示例

先在 `.env` 里填写账号和目标：

```env
# 你的数字账号 ID
DOUYIN_USER_ID=1234567890123456789

# 仅用于每日去重状态；建议直接用 conversation_short_id
DOUYIN_TARGET_ID=9876543210987654321

# 任务列表：user_id 必须和 DOUYIN_USER_ID 一致
TASKS=[{"user_id":"1234567890123456789","username":"my-account","targets":[{"conversation_id":"0:1:1234567890123456789:9876543210987654321","conversation_short_id":"9876543210987654321","is_group":false}]}]
```

字段说明：

| 字段 | 必填 | 说明 |
|---|---|---|
| `user_id` | 是 | 你的数字账号 ID，必须与 `DOUYIN_USER_ID` 相同 |
| `username` | 否 | 仅用于日志展示，随便填一个标签 |
| `targets` | 是 | 目标会话数组；当前版本只建议放一个目标 |
| `conversation_id` | 是 | 完整会话 ID，通常以 `0:1:` 开头；以实际抓到的值为准 |
| `conversation_short_id` | 是 | 数字短会话 ID，字符串或数字都可以 |
| `is_group` | 否 | 群聊填 `true`，默认 `false` |

> **重要：** `DOUYIN_TARGET_ID` 只是一个去重键，不是实际发送地址。真正决定“发给谁”的是 `TASKS[].targets`。

### 2.2 怎么找到这两个 ID

1. 在 Edge / Chrome 登录抖音网页版，打开目标私信会话。
2. 按 F12 打开开发者工具，切到 **Network**，筛选 `imapi` 或 `message`。
3. 点击目标会话，或触发一次会话数据请求；查看请求 payload / response 中的
   `conversation_id` 和 `conversation_short_id`。
4. 把两个值填进 `TASKS`；`conversation_short_id` 同时可以作为 `DOUYIN_TARGET_ID`。

如果你之前使用过私有的 `hook.js` 或浏览器导出工具，可以直接复用那套流程；公开仓库不包含浏览器抓包工具。

不要把这两个 ID、目标昵称或会话截图提交到仓库。

### 2.3 只配置一个目标

当前版本的每日状态是“整批一个标记”：所有目标都确认成功后才写已发送。
如果一次配置多个目标，其中一个失败，下一次运行可能重试整批并重复发给已经成功的目标。

因此：

```text
一个 .env -> 一个账号 -> 一个目标会话
```

## 3. 配置凭据

同一个账号需要两个键，后缀必须是 `DOUYIN_USER_ID` 的数字值：

```env
SESSIONID_1234567890123456789=...
COOKIES_1234567890123456789=ms_token=...; s_v_web_id=...; UIFID=...; bd_ticket_guard_tssign=...; bd_ticket_guard_ticket=...; bd_ticket_guard_pubKey=...
```

| 值 | 从哪来 |
|---|---|
| `SESSIONID_<uid>` | 浏览器 DevTools → Application → Cookies → `https://www.douyin.com` 的 `sessionid`（HttpOnly，需在 Application 面板看） |
| `ms_token` | 页面 localStorage 的 `xmst`，不一定是 Cookie |
| `s_v_web_id` / `UIFID` | 同一浏览器会话的 Cookie |
| `bd_ticket_guard_*` | 同一登录会话的 ticket-guard Cookie |

规则：

- 所有值必须来自**同一次登录会话**，不要混用旧备份。
- `COOKIES_<uid>` 至少包含 `ms_token`、`s_v_web_id`、`UIFID`；v2 发送还需要
  `bd_ticket_guard_tssign`、`bd_ticket_guard_ticket`、`bd_ticket_guard_pubKey`。
- `.env` 权限设为 `600`，永远不要提交。
- 凭据失效后重新登录并整体替换，不要只改 `SESSIONID`。

只读验证（不会发消息）：

```bash
.venv/bin/douyin-spark-check
NEW_SESSIONID="<new-sessionid>" .venv/bin/douyin-spark-verify
```

`douyin-spark-check` 期望输出 `verdict=valid`；`invalid` 时先更新凭据，不要继续发送。

## 4. 选择技能和图片

默认技能是 `random_dynamic_emoji`；发图片请显式改成 `send_image`：

```env
SKILL=send_image
SKILL_SEND_IMAGE={"image_paths":["assets/images/spark.png"]}
```

- 图片路径相对启动目录解析；cron 里先 `cd /opt/douyin-spark`，或直接写绝对路径。
- 把实际图片放到 `assets/images/`，该目录默认被 Git 忽略。
- 图片缺失时 skill 会返回失败，不会误发。

其他可用技能见 `src/douyin_spark/skills/`；使用 `hitokoto`、`random_hot_video` 等需要
`pip install -e ".[skills]"`。

## 5. 准备私有发送资产

二选一：

1. **JAR**：`assets/res/kol_dy_msg-1.0.4-SNAPSHOT-private-message-cli.jar`
2. **v2**：`assets/v2/` 下的 `template.bin`、`jarx/`、`classes/`

v2 存在时优先使用；否则回落到 JAR。完整布局见 [private-assets.md](private-assets.md)。

## 6. 第一次只读检查

先不要直接跑 `douyin-spark-daily`：

```bash
.venv/bin/douyin-spark-check
```

确认：

- 退出码 0，日志出现 `verdict=valid`；
- `logs/session-check.log` 写入正常；
- 没有出现 `DOUYIN_USER_ID missing`、`SESSIONID_... missing`。

## 7. 第一次发送

第一次发送必须使用测试账号 / 测试会话，不要用正式好友。

把窗口临时改到当前时间附近：

```env
SEND_WINDOW_START=14:00
SEND_WINDOW_END=14:20
```

然后启动：

```bash
.venv/bin/douyin-spark-daily
```

观察：

- `logs/app.log` 中的 `Task outcome`；
- 成功后会写 `.send_state.json`；
- 成功当天不会重复发送；
- 如果出现 `unknown-after-dispatch`，不要立刻重试，先看日志确认是否已投递。

确认测试目标收到消息后，再把窗口和 `TASKS` 改回正式目标。

## 8. 安装 cron

```bash
crontab -e
```

参考 `deploy/cron.example`：

```cron
30 21 * * * cd /opt/douyin-spark && .venv/bin/douyin-spark-check
0 22 * * * cd /opt/douyin-spark && .venv/bin/douyin-spark-daily >> logs/cron.log 2>&1
```

`SEND_WINDOW_START` 必须与 22:00 的触发时刻在同一天；两者相差超过 6 小时会被
`window-misconfigured` 拒绝发送。

## 9. 常见错误

| 现象 | 原因 | 处理 |
|---|---|---|
| `DOUYIN_USER_ID missing` | 没加载 `.env` 或键名写错 | 确认在项目根目录启动，检查 `.env` |
| `SESSIONID_... missing` | 键后缀与账号 ID 不一致 | 键名改成 `SESSIONID_<DOUYIN_USER_ID>` |
| `COOKIES_... missing` | 同上 | 键名改成 `COOKIES_<DOUYIN_USER_ID>` |
| `missing-target-id` | 没填 `DOUYIN_TARGET_ID` | 填一个稳定字符串，建议用 short id |
| `no-targets` | `TASKS` 为空或 JSON 写错 | 检查 JSON 引号和 `targets` 数组 |
| `图片文件不存在` | 相对路径对不上 | 用绝对路径，或从项目根目录启动 |
| `window-misconfigured` | cron 与窗口起点相差超过 6 小时 | 同步修改 cron 或 `SEND_WINDOW_START` |
| `用户未登录` | sessionid 失效 | 重新登录、更新凭据、重跑 `douyin-spark-check` |
| `unknown-after-dispatch` | 请求可能已到达但结果未知 | 查日志确认；当天不要自动重试 |

## 10. 上线检查清单

- [ ] `.env` 权限 600，且没有被 Git 跟踪
- [ ] `DOUYIN_USER_ID`、`TASKS.user_id`、`SESSIONID_<uid>` 三处账号 ID 一致
- [ ] `conversation_id` / `conversation_short_id` 来自同一会话
- [ ] 只配置了一个正式目标
- [ ] 私有 JAR 或 v2 资产已放置
- [ ] `douyin-spark-check` 返回 `verdict=valid`
- [ ] 测试账号首次发送成功
- [ ] cron 触发时刻与 `SEND_WINDOW_START` 一致
- [ ] 告警邮箱可收信（或明确关闭）
- [ ] 图片路径存在且可读
