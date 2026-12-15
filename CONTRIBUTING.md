# 贡献指南（Contributing）

欢迎提交 Issue 与 Pull Request！无论是修 Bug、加观测能力、完善文档还是改进部署体验。

## 开发环境

```bash
git clone https://github.com/lianghui32/beacon-tower.git
cd beacon-tower
python -m venv .venv
# Linux/macOS: source .venv/bin/activate；Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python manage.py migrate
python manage.py init_data
python manage.py createsuperuser
python manage.py runserver 8014
```

也可以直接 `bash start.sh` 一键启动。需要 Python 3.10+。

## 提交前检查

```bash
python -m ruff check .                     # 静态检查
python manage.py check                     # Django 系统检查
python manage.py makemigrations --check --dry-run   # 模型变更必须有迁移
python manage.py test                      # 全量测试（SQLite 内存库，无需外部服务）
coverage run manage.py test && coverage report      # 覆盖率（门禁 65%）
python manage.py obs_doctor                # 部署自检（可选）
```

可选安装 pre-commit 钩子：`pip install pre-commit && pre-commit install`。

## 设计原则

1. **保持自包含**：核心功能不引入强制外部服务；新依赖须有充分理由并采用 try-import /
   可选降级，避免破坏 `bash start.sh` 开箱即用。
2. **可观测性优先**：采集失败不静默——记录日志并暴露计数/指标；新后台任务须幂等并接入租约选主。
3. **安全默认收紧**：任何出站请求走 `ops/urlsafe.py`；任何格式化/高亮/JSON 嵌入遵守
   `esc()` / `json_script` 规则；高危动作仅 staff、白名单化并写审计。
4. **算法可解释**：优先纯标准库、可回溯原始数据的实现，给出参数与偏差解释。
5. **测试兜底安全承诺**：修复安全/并发/边界问题时，同时补上能复现原失败的回归测试。
6. **小步提交**：一个 PR 聚焦一个主题；行为变化同步更新文档与 CHANGELOG。

## 分支与提交信息

- 从 `main` 切出功能分支：`feat/...`、`fix/...`、`docs/...`；
- 提交信息建议采用 Conventional Commits 风格（`fix(buffer): ...`、`feat(api): ...`），
  说明"为什么"而不只是"改了什么"；
- PR 描述请填写模板：变更说明、验证方式、影响面与配置/文档同步情况。

## 报告安全漏洞

不要公开开 Issue。请通过 GitHub Security Advisories 私下报告，详见 [SECURITY.md](SECURITY.md)。
