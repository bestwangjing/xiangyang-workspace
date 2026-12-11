# 向阳AI工作台 V3.0 · AI 安装指南

把下方内容交给能够操作本机 Windows 终端的助手，也可按同样步骤手动执行。

## 安装任务

请把公开仓库安装到我指定的目录。使用 Windows 10/11、Git、Python 3.11 和 Node.js 20 或更新的 LTS 版本。先检查本机依赖，缺失时按我授权的方式安装。克隆仓库无需 GitHub 登录或 Token。

```powershell
git clone https://github.com/bestwangjing/xiangyang-workspace.git
cd xiangyang-workspace
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install-workspace.ps1 -DesktopShortcut
```

验证 Python 安装、前端构建、桌面快捷方式和本地页面。打开 `http://127.0.0.1:8766`，确认首页及「公众号管理」页面可访问。检测 API 时，先请求 `/api/session` 建立本地会话，再用同一会话请求 `/api/health`，确认 `ok` 和数据路径。

如需安装但暂不启动，可传 `-SkipStart`。遇到端口占用，检查端口所属进程，给工作台换独立端口及数据目录。启动失败请读取 `runtime-logs/server.err.log`。

告诉我安装位置和访问地址，并把 [本机配置指南](docs/configuration.md) 提供给我。首次启动以空数据运行，账号归属、API 凭据和个人档案由我自行配置。不要从其他环境复制凭据或数据，不要把真实配置提交到 Git。
