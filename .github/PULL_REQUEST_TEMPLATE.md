## 变更说明

<!-- 这个 PR 解决什么问题？为什么这样改？ -->

关联 Issue：<!-- Fixes #123 -->

## 变更类型

- [ ] Bug 修复
- [ ] 新功能（观测域 / 运维能力 / 集成）
- [ ] 安全加固
- [ ] 性能优化
- [ ] 文档 / 工程化 / 重构（无行为变化）

## 如何验证

<!-- 复现步骤 / 新增或修改的测试 / 截图 -->

## 自检清单

- [ ] `python -m ruff check .` 通过
- [ ] `python manage.py test` 全量通过（新增行为有回归测试）
- [ ] 涉及模型变更已提交迁移（`python manage.py makemigrations --check` 无输出）
- [ ] 涉及配置/部署/安全变更已同步更新 `README.md` / `.env.example` / `SECURITY.md`
- [ ] 未引入明文密钥、真实令牌或生产数据
- [ ] 破坏性变更已在 CHANGELOG 中标注（如有）
