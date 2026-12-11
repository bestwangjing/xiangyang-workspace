# 向阳AI工作台 V3.0

运行在 Windows 本机的自媒体工作台。集中管理小红书、抖音和微信公众号的账号数据与作品，从热点选题、图文创作到数据复盘，也可以把 Obsidian 里的灵感整理成微信公众号草稿。

[快速开始](#快速开始) · [界面截图](#界面截图) · [主要功能](#主要功能) · [首次配置](#首次配置) · [使用指南](docs/usage.md)

## 快速开始

需要 Windows 10/11、Git、Python 3.11 和 Node.js 20 或更新的 LTS 版本。公开克隆无需 GitHub 账号。

```powershell
git clone https://github.com/bestwangjing/xiangyang-workspace.git
cd xiangyang-workspace
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install-workspace.ps1 -DesktopShortcut
```

安装脚本创建 Python 环境，安装锁定依赖，构建前端并启动浏览器。默认地址是 [http://127.0.0.1:8766](http://127.0.0.1:8766)。后续可通过桌面快捷方式或 `scripts/start-workspace.ps1` 启动。

也可以把 [AI 安装指南](INSTALL-PROMPT.md) 交给能操作本机终端的助手。需要自行配置的功能见 [本机配置](docs/configuration.md)，首次使用见 [使用指南](docs/usage.md)。

## 界面截图

以下为新版工作台的界面截图。账号、文章和指标均为示例，点击图片可查看原图。

**首页**汇总小红书、抖音和公众号数据，可查看粉丝趋势、近期作品及公众号最新文章。

[![首页的三平台概览、粉丝趋势和公众号文章](docs/screenshots/home.png)](docs/screenshots/home.png)

| 我的创作 | 公众号管理 · 选择灵感 |
| --- | --- |
| [![我的创作中的公众号文章列表](docs/screenshots/creation.png)](docs/screenshots/creation.png) | [![公众号管理中的最新灵感和大纲](docs/screenshots/wechat-management.png)](docs/screenshots/wechat-management.png) |
| 按平台查看作品，一键同步三个已配置的账号。 | 查看近期灵感的时间、标题和大纲，选定后生成文章。 |

| 公众号管理 · 输入修改意见 | 公众号管理 · 最终预览 |
| --- | --- |
| [![左侧文案预览和右侧修改意见](docs/screenshots/wechat-revision.png)](docs/screenshots/wechat-revision.png) | [![带封面和章节配图的文章预览](docs/screenshots/wechat-preview.png)](docs/screenshots/wechat-preview.png) |
| 左侧读稿，右侧输入自然语言修改意见，应用后刷新预览。 | 核对封面、正文和配图，确认后发送到微信公众号草稿箱。 |

## 主要功能

| 功能 | 能做什么 |
| --- | --- |
| 首页与账号概览 | 查看近期作品和已记录的粉丝趋势。公众号总用户数可通过本人后台截图录入，按记录日期形成趋势。 |
| 我的创作 | 分别查看小红书、抖音和公众号的已收录作品。配置账号与 TikHub 后可一键更新三平台列表，并在任务记录里查看各平台结果。 |
| 截图录入 | 配置腾讯云 OCR 后，从账号或作品后台截图识别指标。作品截图可按标题匹配，也可指定单篇核对。 |
| 热点与选题 | 从热点或手动收集内容建立选题，生成创作方案并在 PC 端查看预览。 |
| 作品复盘 | 分析有数据和来源的作品，保存可复用的创作经验。 |
| 公众号管理 | 从本地灵感生成并修改文案，为封面及章节配图，预览完整排版后发送微信草稿。 |

### 从灵感到公众号草稿

1. **选择灵感**　读取本地觉察档案，列出最新 10 条可用记录，选择一条生成初稿。
2. **预览与改稿**　左侧预览文案，右侧输入修改意见。应用意见后刷新预览，保留原稿和改稿版本。
3. **设置配图**　封面与各章节均可手动配图。按需启用自动配图，可从指定目录选图或生成插画。
4. **核对并发送**　查看蓝色编辑版最终排版。账号具备权限时，确认后发送到公众号草稿箱，结果以微信接口回读为准。

## 首次配置

首次启动可直接进入空工作台，按实际需求开启以下功能。

| 你想做什么 | 配置位置 | 你需要准备什么 |
| --- | --- | --- |
| 同步公开作品 | 「账号画像与偏好」「数据源设置」 | 自己的平台账号信息、公众号 `gh_` 原始 ID 和 TikHub API Key。 |
| 从后台截图识别数据 | 「数据源设置」 | 有 OCR 权限的腾讯云凭据。 |
| 使用 AI 选题、改稿和复盘 | 「模型配置」 | 本机自己的 Codex 登录，或工作台支持的其他文本模型。 |
| 导入灵感或自动配图 | 仓库根目录 `.env.local` | 个人觉察目录路径。调用图片服务时，另填自己的服务地址、模型和密钥。 |
| 发送微信草稿 | `.env.local` 与微信公众号后台 | 自己的公众号 AppID、AppSecret，以及公众号后台的 IP 白名单和素材、草稿接口权限。 |

需要编辑 `.env.local` 时，从 [`.env.example`](.env.example) 复制一份。各配置项和灵感目录示例见 [本机配置](docs/configuration.md)。

### 常见问题

- **首次打开为什么没有作品？** 数据库从空白开始。保存自己的平台账号和数据源后，到「我的创作」发起同步。
- **如何记录公众号粉丝趋势？** 配置自己的公众号名称，将显示总用户数的后台截图录入工作台，按日期持续补充记录。
- **更新版本或启动失败怎么办？** 升级前先备份。启动失败可查看 `runtime-logs/server.err.log`。升级、备份和端口配置见 [使用指南](docs/usage.md#常用维护)。

## 数据与凭据

首次启动初始化空 SQLite，不需要任何 API Key。实际使用付费或外部功能时，请配置自己的账号和凭据。业务数据保留在本机，调用第三方接口时会传送相应请求所需的数据。工作台管理端默认只监听本机回环地址。

[.env.example](.env.example) 只有空配置项。个人配置、数据目录、运行日志、备份和真实内容均由用户在本机管理。

## 开发与验证

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install-workspace.ps1 -SkipStart
.\.venv\Scripts\python.exe -m pytest tests -q
npm.cmd run build
```

前端使用 React 和 TypeScript。后端使用 FastAPI 和 SQLite。`web-dist/` 由构建生成，开发和测试均可使用独立数据目录。

## 许可

[MIT License](LICENSE)。平台数据采集及相关 API 的使用须遵守服务方条款与计费规则。
