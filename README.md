# codexhub

一个本地小工具，用来记录 Codex 会话信息，主打“够用就行”。

记录内容以 SQLite 存在本机：
- 会话ID（`session id`）
- 标题
- 时间（开始/结束）
- 常用指令记录（可多行）
- 程序路径（工程根目录/你想记录的工作目录）
- GitHub 地址（仓库 URL）

工程表也会记录：
- 类型（例如：前端/后端/脚本/数据）
- 工程常用指令（用于列表快速复制）

## 1) 初始化

```powershell
Set-Location D:\Project\codexhub
python -m codexhub init
```

默认数据库: `D:\Project\codexhub\data\codexhub.sqlite3`

可用 `--db ...` 或环境变量 `CODEXHUB_DB` 指定。

## 2) Web 操作页面

```powershell
Set-Location D:\Project\codexhub
python -m codexhub web --host 127.0.0.1 --port 8787 --open
```

打开 `http://127.0.0.1:8787/` 后，默认以“工程列表”为主展示，直接看到每个工程的基本信息与常用指令。
筛选只保留：类型、名称、时间（按最近会话时间）。

## 3) 常用 CLI

PowerShell 提示：如果 `--commands` 里包含双引号 `"`，建议用单引号包住整个参数。

```powershell
Set-Location D:\Project\codexhub

# 手动添加（单行）
python -m codexhub session add --id sess_123 --title "修复计时器" --path "D:\\Project\\Frontend\\MyGymApp" --github "https://github.com/user/repo" --commands 'rg -n "TODO" -S .'

# 手动添加（多行，here-string）
python -m codexhub session add --id sess_124 --title "冒烟测试" --commands @"
rg -n "TODO" -S .
python -m unittest discover -s tests -p "test_*.py" -q
"@

# 从环境变量捕获 session id
$env:CODEX_SESSION_ID="sess_456"
python -m codexhub session capture --title "重构存储" --commands 'npx tsc --noEmit'

# 列表/详情
python -m codexhub session list --limit 50
python -m codexhub session show --id sess_456

# 结束
python -m codexhub session end --id sess_456

# 导出 JSON
python -m codexhub export --out .\exports\codexhub-export.json
```

## 4) 可选: 工程

如果你确实需要把会话关联到工程（路径等），可以使用 `project add/list`，但 Web 页默认不强调这块。
