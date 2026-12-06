# 抖音续火花自动发图服务

![Tests](https://img.shields.io/badge/tests-59%20passed-brightgreen)
![Python](https://img.shields.io/badge/python-3.10%2B-3776AB)
![Runtime](https://img.shields.io/badge/runtime-source--only-lightgrey)

单账号、单目标、每天最多发送一次的抖音私信自动化服务。仓库是生产运行版本的源码快照：定时调度、凭据巡检、失败告警、技能框架，以及 JAR CLI 与 v2 自签名两条发送路径。

> 不包含真实凭据、账号 ID、目标昵称、Cookie、日志、状态文件、图片、JAR 或 v2 二进制资产。

## 特性

- **每日去重**：确认发送成功后写状态，当天不会重复发送。
- **安全失败**：`unknown-after-dispatch` 会阻止自动重试，避免重复投递。
- **失败告警**：凭据失效、窗口错过、状态损坏等都会通过邮件通知。
- **两条发送路径**：优先 v2 自签名；缺失时回落到私有 JAR CLI。
- **可插拔技能**：图片、文本、表情、热评等技能独立注册。
- **离线测试**：59 个测试，全部使用合成响应，不访问抖音接口。

## 目录结构

```text
.
├── src/douyin_spark/          # 应用包
│   ├── daily_run.py           # 每日发送入口
│   ├── check_sessionid.py     # 只读凭据巡检
│   ├── update_sessionid.py    # 原子更新 SESSIONID
│   ├── verify_sessionid.py    # 单次只读验证
│   ├── core/                  # 任务编排与 JAR/v2 调用封装
│   ├── skills/                # 可插拔发送技能
│   ├── utils/                 # 配置、日志、邮件、文案
│   └── sender/v2.py           # v2 自签名发送
├── tests/                     # 离线测试
├── docs/                      # 架构、配置、私有资产说明
├── deploy/                    # cron 示例
├── assets/                    # 运行时私有资产（不提交）
├── .env.example
├── pyproject.toml
└── README.md
```

## 快速开始

完整的安装、目标配置和首次发送步骤见 **[docs/getting-started.md](docs/getting-started.md)**。

```bash
git clone https://github.com/xiaozou-second/douyin-auto-reply.git
cd douyin-auto-reply
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cp .env.example .env
```

编辑 `.env`，至少填写：

```env
DOUYIN_USER_ID=<numeric-user-id>
DOUYIN_TARGET_ID=<stable-target-key>

# 把 USER_ID 替换成上面的数字账号 ID
SESSIONID_USER_ID=<sessionid>
COOKIES_USER_ID=<full-cookie-header>

TASKS=[{"user_id":"USER_ID","username":"account-label","targets":[{"conversation_id":"CONVERSATION_ID","conversation_short_id":"SHORT_ID"}]}]
```

### 配置目标

真正决定“发给谁”的是 `TASKS[].targets` 里的 `conversation_id` 和
`conversation_short_id`；`DOUYIN_TARGET_ID` 只是一个用于每日去重的稳定键，
不参与发送寻址。当前版本只建议配置一个目标，多目标没有逐目标去重。

完整的目标 ID 获取步骤见 [docs/getting-started.md#2-配置目标](docs/getting-started.md#2-配置目标)。

然后准备私有发送资产（见下一节），再执行：

```bash
.venv/bin/douyin-spark-check      # 只读巡检，不发消息
.venv/bin/douyin-spark-verify     # 需要 NEW_SESSIONID=...
```

## 私有资产

仓库只含源码。发送实现需要二选一：

1. **JAR**：`assets/res/kol_dy_msg-1.0.4-SNAPSHOT-private-message-cli.jar`
2. **v2**：`assets/v2/` 下的 `template.bin`、`jarx/`、`classes/`

v2 路径存在时会优先使用；缺失时会回落到 JAR。完整布局见
[docs/private-assets.md](docs/private-assets.md)。

## 安装 cron

```bash
crontab -e
# 参考 deploy/cron.example
```

示例（安装到 `.venv/bin` 后）：

```cron
30 21 * * * cd /opt/douyin-spark && .venv/bin/douyin-spark-check
0 22 * * * cd /opt/douyin-spark && .venv/bin/douyin-spark-daily >> logs/cron.log 2>&1
```

`SEND_WINDOW_START` 必须与 22:00 的触发时刻落在同一天，否则脚本会拒绝发送并告警。

## 常用命令

| 命令 | 作用 |
|---|---|
| `douyin-spark-check` | 调用上传授权接口做只读探测，失效时发邮件 |
| `douyin-spark-verify` | 用 `NEW_SESSIONID` 做一次只读验证 |
| `douyin-spark-update-sessionid` | 原子替换 `.env` 中的 `SESSIONID_<uid>` |
| `douyin-spark-daily` | 在发送窗口内随机延迟后执行一次任务 |

开发时也可以不安装：

```bash
PYTHONPATH=src python -m douyin_spark.daily_run
PYTHONPATH=src python -m douyin_spark.check_sessionid
```

## 测试

```bash
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest -q
```

测试覆盖凭据脱敏、失败状态机、发送窗口、重复发送保护和 v2 回退行为，全部离线运行。

## 文档

- [从零开始：安装、目标与首次发送](docs/getting-started.md)
- [架构与投递状态机](docs/architecture.md)
- [环境变量与任务配置](docs/configuration.md)
- [私有 JAR / v2 资产布局](docs/private-assets.md)
- [安全策略](SECURITY.md)

## 安全约束

- 不要在真实目标上做测试发送；验证请使用本人或明确授权的测试账号。
- `.env`、`logs/`、状态文件、图片、JAR 和 v2 资产都已加入 `.gitignore`。
- 凭据有效期有限，失效后按告警邮件提示重新登录并更新 `.env`。
- 本项目仅用于个人账号的授权自动化。请遵守目标平台的服务条款和当地法律。
