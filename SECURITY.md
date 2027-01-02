# Y2W 凭据管理

- 新建数据库前通过环境变量或未跟踪的 `backend/.env` 设置 `Y2W_TOP_USERNAME`、`Y2W_TOP_PASSWORD`。使用唯一的随机密码，长度至少 12 个字符，UTF-8 编码不超过 72 字节。缺少有效配置时会停止首次管理员初始化。已有 TOP 账号不会被覆盖，修改初始化变量不会重置密码。
- 将 `Y2W_DB_PASSWORD` 存在服务端。部署前检查本机数据库、应用账号及备份作业的凭据。文档和示例只保留变量名。
- 启用受保护的 Meilisearch 时，请显式设置 `Y2W_SEARCH_API_KEY`。应用不提供共享默认密钥。更新部署前核对搜索服务与客户端配置。
- 需要提交错误报告时只描述文件、版本、配置项名称和错误类别，不要粘贴配置值。

## 提交前检查

安装 Gitleaks 8.30.1 和 Git Bash（Windows），在仓库根目录运行以下命令。每个新克隆都需要单独启用。

```sh
git config --local core.hooksPath .githooks
gitleaks git --config .gitleaks.toml --redact=100 --no-banner --ignore-gitleaks-allow --log-opts="--all" .
```

如 Gitleaks 未加入 PATH，可用 `git config --local security.gitleaksPath "C:/tools/gitleaks.exe"` 指定本机可执行文件。启用后，提交时会检查暂存区，拦截私密目录、凭据文件和疑似密钥。缺少扫描程序时会停止提交。检查只能识别部分风险，提交前仍需核对 `git diff --cached --stat` 和文件内容。

不要提交真实的配置、签名链接或含有凭据的运行日志。发现误提交后应先撤销或轮换仍在使用的凭据，再协调清理历史。历史重写后应重新克隆，避免合并或推送旧分支。不要把历史版本中的配置复制回生产环境。
