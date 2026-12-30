# 树莓派成长仪表盘

[English](README.md) | **简体中文**

面向 480 × 320 小屏的本地练习日志。主页展示当天行动、技术面试准备和贝斯演奏，轻触横条可打开明细。六维图可在题型掌握和个人成长间切换。界面为简体中文，以下图片来自隔离测试库。

| 今日进度 | 个人成长 |
| :---: | :---: |
| ![三个进度条](docs/growth-progress.png) | ![六维图与目标](docs/growth-filled.png) |

## 本地体验

使用 Python 3.11 及以上版本。系统没有 IANA 时区数据库时，在当前 Python 环境安装 `tzdata`。

```sh
python server.py --demo
```

打开[演示页](http://127.0.0.1:8789)。数据只保存在内存，进程结束即清空。运行 `python server.py` 后访问[个人版](http://127.0.0.1:8787)，首次启动为空白。个人日志默认位于 `~/.local/share/growth-dashboard`。浏览器保存最近一次快照及未提交队列，不要使用共享浏览器配置。

## 计分与记录

- 当日进度：刷题 25 分钟、贝斯 10 分钟和出门各占三分之一，超过目标照记时长。上海时间零点切换日期，不惩罚休息日。
- 技术面试：首道无提示独立通过贡献 `45 × 0.7 / 250 = 0.1260` 个百分点，重做不叠加，隔天独立复测通过后为 `0.1800`。其余模块包括准备清单、模拟演练及概念自测。不预测录取概率。
- 贝斯：教材 25%、确认的目标曲 35%、五项实奏能力 40%。加入目标不代表练过或达标，练习时长不会自动提升等级。
- 题型六维图按不同已练题的最高阶段计算均值，覆盖率单列；未测与零分分开显示。个人成长另含运动、日语和行动日。

公开版的 [bank.json](bank.json) 按六个主题提供 21 道示例题，250 是独立的长期目标。权重及目标变更保留历史版本。

## 个人数据留在本机

请勿直接修改 Git 跟踪的示例题库。个人题库沿用六组数组的格式，保存为 `bank.private.json`，放在仓库外、与 `journal.sqlite3` 同一目录。本地首次配置：

```sh
install -d -m 700 ~/.local/share/growth-dashboard
bank=~/.local/share/growth-dashboard/bank.private.json
if [ ! -e "$bank" ]; then install -m 600 bank.json "$bank"; fi
```

首次使用前只编辑个人副本。指定 `--data` 时改用指定目录；派端系统服务使用 `/var/lib/growth-dashboard`，文件仅限服务用户读取。改完后重启。稳定编号取决于规范化题名，请将原题库与日志一起私下备份。演示和自动测试使用示例数据，不读取个人题库。

可选收件服务在派端按题号匹配。不要提交导出文件、真实截图、密钥或练习日志。忽略规则不能代替访问控制，发布前请检查暂存区。

## 结构与同步

[服务端](server.py) 核对事件编号、练习编号和提交版本后写入 SQLite。[计分模块](model.py) 根据事件重放更正与撤销。[网页](static/app.js) 每五秒检查版本，恢复连接后重试，只有服务返回回执才算确认。

### 手机没收到回执，会重复计时吗？

手机登记了 12 分钟，数据库已写入，但回执在断网时丢失。服务重启后，另一台设备又登记了出门。手机按旧版本重试时，服务端先核对事件和练习编号，再检查版本。相同请求会拿到原编号和当前版本号 2，出门记录保留，时间仍是 12 分钟。如果沿用原编号却把时长改成 20 分钟，服务端会提示冲突。

[回归测试](test_growth.py)覆盖了这次重启和同一事件的五路并发提交。服务端缓存当前视图，每次写入或切换日期后按完整记录重算。这样方便撤销，代价是重算耗时随历史记录增长。

### 其他客户端

- 电脑：已有可信 SSH 连接时，用 `python client.py --host USER@HOST status` 查询。命令包括 `practice`、`send`、`pending`、`flush`。重试沿用练习编号，核对重复后再使用 `resolve`。
- 手机：从当日进度进入同步和配对。先核对派端及手机的证书指纹，再输入一次性配对码。有效期 180 秒，配对会话持续 30 天。已配对设备可读写完整日志。
- 可选收件箱：使用单独的私有 `growth-inbox` 仓库，以只读方式拉取小型 JSON 事件。参见[收件箱配置](docs/inbox.md)。公开源码仓库不接收练习事件，不包含聊天服务授权。

## 树莓派安装

先配置触屏、`wlan0` 和支持 XDG 自动启动的图形桌面。需要 systemd、Python 3.11+、OpenSSL、curl、iproute2、`/usr/bin/chromium`、xset 和中文字体。安装器启动本地服务和私有 Wi-Fi 地址上的配对 HTTPS 接口。仅在可信网络使用，不要做公网端口映射。

```sh
sudo bash deploy/install.sh
# 用桌面用户执行，下一次图形登录时自动启动：
install -Dm644 deploy/growth.desktop ~/.config/autostart/growth.desktop
```

可在图形桌面中执行 `bash deploy/kiosk.sh` 立即启动。只有小屏启动地址隐藏鼠标，普通浏览器保留指针。系统服务的数据及自签名 TLS 密钥在 `/var/lib/growth-dashboard`。

## 验证

```sh
python -m unittest -v
# 可选：使用 Node.js 和 Playwright 检查触控、离线重连和布局
npm install --no-save --package-lock=false playwright
npx playwright install chromium
PYTHON=python node test_ui.cjs
```

测试使用隔离数据库。设置 `CAPTURES` 可输出测试截图。浏览器模拟不替代实机触屏检查。[图标许可说明](static/LICENSE-lucide.txt)。
