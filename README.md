# 向阳AI工作台 V3.0

运行在 Windows 本机的自媒体工作台。管理小红书、抖音与微信公众号，支持平台数据同步、截图录入、热点选题、AI 内容复盘，以及从 Obsidian 觉察记录创作公众号草稿。

## 快速开始

需要 Windows 10/11、Git、Python 3.11 和 Node.js 20 或更新的 LTS 版本。公开克隆无需 GitHub 账号。

```powershell
git clone https://github.com/bestwangjing/xiangyang-workspace.git
cd xiangyang-workspace
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install-workspace.ps1 -DesktopShortcut
```

安装脚本创建 Python 环境，安装锁定依赖，构建前端并启动浏览器。默认地址是 [http://127.0.0.1:8766](http://127.0.0.1:8766)。后续可通过桌面快捷方式或 `scripts/start-workspace.ps1` 启动。

也可以把 [AI 安装指南](INSTALL-PROMPT.md) 交给能操作本机终端的助手。需要自行配置的功能见 [本机配置](docs/configuration.md)，首次使用见 [使用指南](docs/usage.md)。

## 支持的流程

- **首页与我的创作**：查看已记录的账号指标、创作列表和公众号公开文章。配置账号与 TikHub 后可更新三平台列表。
- **截图更新**：配置腾讯云 OCR 后，可从账号或作品截图识别指标；手机上传是可选功能。
- **选题、创作与复盘**：采集热点、生成选题、查看创作预览、分析作品表现，并将复盘结论沉淀为经验。
- **公众号管理**：选择最新灵感，以蓝色编辑版预览生成的文案，使用自然语言改稿，配置封面与章节配图。确认后可发送到自己的微信公众号草稿箱，回读确认结果。

| 全新安装首页 | 公众号管理 |
| --- | --- |
| ![空数据首页](docs/screenshots/home.png) | ![公众号管理入口](docs/screenshots/wechat-management.png) |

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
