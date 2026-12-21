# MyWellife

MyWellife 是一套个人事务管理应用。你可以用今日计划安排任务和项目，记录目标与每日总结，在股票账本中维护交易、持仓、分红和历史行情。后端使用 Python 标准库，前端使用 Vue 3、TypeScript 和 Arco Design Vue。仓库包含构建好的静态资源，本地运行只需要 Python 3.10 或更高版本。

## 在本机启动

在项目根目录打开 PowerShell 7，输入以下命令。用户名和密码只在当前终端进程中设置。请使用专门为本应用设置的密码。

```powershell
$env:MYWELLIFE_USERNAME = Read-Host '用户名'
$env:MYWELLIFE_PASSWORD = Read-Host '密码' -MaskInput
python -m mywellife --host 127.0.0.1 --port 8000 --base-path mywellife
```

在 Linux 或 macOS 的 Bash 中可以这样启动。

```bash
read -r -p '用户名 ' MYWELLIFE_USERNAME
read -r -s -p '密码 ' MYWELLIFE_PASSWORD
export MYWELLIFE_USERNAME MYWELLIFE_PASSWORD
python3 -m mywellife --host 127.0.0.1 --port 8000 --base-path mywellife
```

打开 [本机工作台](http://127.0.0.1:8000/mywellife/app/)，使用刚设置的账户登录。按 Ctrl+C 停止服务，使用完毕后关闭终端。参阅[使用说明](docs/user-guide.md)和[领域词汇表](GLOSSARY.md)。

## 数据和可选集成

- 默认数据目录是 `data/`。可以将环境变量 `MYWELLIFE_DATA_FILE` 指向仓库外的私有 JSON 文件。相关 SQLite 文件也在数据文件旁生成。保护整个数据目录、备份和模型配置，提交前检查暂存内容。
- 股票账本的备份、校验和恢复命令见 `python scripts/stock_sqlite.py --help`。该命令只处理股票 SQLite。主业务数据和集成配置需要单独备份。
- AI 模型按需配置。启用前请了解哪些内容会发送给模型服务。飞书接入参见 [OpenClaw 集成说明](integrations/openclaw/README.md)。本地启动无需连接飞书或外部模型。
- 上面的命令只监听本机。对外提供服务前请单独配置 HTTPS、访问控制、数据保护和安全 Cookie。

## 开发和测试

从[项目导航](docs/agents/index.md)查找开发源、页面规格、工单和当前版本的核对方法。验收归档、敏感信息脱敏检查及上线验证见[交付流程](docs/delivery.md)。

从仓库根目录运行 `python -B scripts/quality.py` 进行整体验证。首次运行请先阅读[前端质量检查](docs/quality.md)。[需求与验收追踪矩阵](docs/quality-matrix.md)列出每条关键行为对应的实际用例。

从项目根目录运行 Python 测试。前端构建和集成测试建议使用 Node.js 24。

```bash
python -m unittest discover -s test
npm test --prefix integrations/openclaw
npm ci --prefix frontend --no-audit --no-fund
npm run build --prefix frontend
```

[前端说明](frontend/README.md)介绍开发代理和构建过程。提交前核对源码、锁文件、构建资源及第三方许可声明。请使用虚构测试数据，不要提交账号、凭据、真实账本、内部日志或含个人信息的截图。

## 许可证

项目采用 [MIT 许可证](LICENSE)。前端依赖适用各自的[第三方许可声明](mywellife/static/frontend/THIRD-PARTY-LICENSES.txt)。
