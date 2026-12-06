# Kiro Power：graviton-workload-migration

这是把工作负载从 x86 迁移到 AWS Graviton 时使用的 Kiro Power，分为三步：

1. **graviton-readiness**：检查容器镜像、软件包和代码是否支持 arm64（使用 Arm MCP Server 和 `check_images.sh`）。
2. **graviton-ab-test**：用本仓库的 `common/launch.sh` 和 `common/fleet.py`，在 Graviton 与 x86 机型上做多台、多轮的对比测试。
3. **graviton-report**：按本仓库的报告结构输出统计结果、每查询成本、建议和局限。

## 安装

1. 安装 Docker（Arm MCP Server 以容器方式运行），并设置要扫描的代码目录：`export ARM_MCP_WORKSPACE=/path/to/your/code`。
2. 在 Kiro 的 Powers 面板选择 **Add Custom Power**，再选择 **Import power from a folder**，选中本目录；或者选择 **Import power from GitHub**，填写本仓库地址。
3. 在对话中提到“graviton”“迁移到 arm64”等关键词，Power 会自动加载。

其他支持 Agent Skills 的工具（例如 Claude Code）也可以直接使用 `skills/` 下的三个技能：把目录复制到对应工具的 skills 目录即可。

## 组成

```text
graviton-workload-migration/
├── plugin.json                    # Power 清单（Agent Plugins 格式）
├── mcp.json                       # Arm MCP Server（armlimited/arm-mcp）
├── dev.kiro/
│   ├── INSTRUCTIONS.md            # Power 启用时给 Kiro 的总说明
│   └── steering/graviton-test-rules.md   # 测试和发布规则
└── skills/
    ├── graviton-readiness/        # SKILL.md + scripts/check_images.sh
    ├── graviton-ab-test/
    └── graviton-report/
```

## 参考

- Kiro Powers 文档：<https://kiro.dev/docs/powers/create/>
- Arm MCP Server：<https://github.com/arm/mcp>
- AWS Transform 的 Java x86 → Graviton 迁移：<https://aws.amazon.com/blogs/compute/migrating-your-java-applications-to-aws-graviton-using-aws-transform-custom/>
