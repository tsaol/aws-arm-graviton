# Graviton 上的操作系统

本文汇总常见 Linux 发行版在 AWS Graviton（arm64）实例上的支持情况、内存页大小和维护期限，并给出选型建议。Graviton 支持情况以 AWS 官方的 [Graviton 操作系统支持表](https://github.com/aws/aws-graviton-getting-started/blob/main/os.md) 为准；维护期限取自各发行版的公开生命周期信息（汇总见 [endoflife.date](https://endoflife.date/)），查询日期为 2026-12-09，日期可能变化，使用前请以发行方和 endoflife.date 的最新信息为准。

## 1. 结论

1. **新部署建议选择以下系统**：Amazon Linux 2023、Ubuntu 24.04 / 22.04、RHEL 9 / 10，以及 Rocky Linux 9 / 10、AlmaLinux 9 / 10。这些系统在 arm64 上使用 4KB 内存页，与 x86_64 一致，软件兼容性最好。
2. **CentOS 7 和 RHEL 7 不能用于 Graviton2 及以后的实例。** AWS 官方说明它们只支持第一代 A1 实例。两者也已于 2024-06-30 结束维护（RHEL 7 另有付费的延长支持）。
3. **Amazon Linux 2 已于 2026-06-30 结束支持**，且没有延长支持计划（[AWS 官方说明](https://aws.amazon.com/amazon-linux-2/faqs/)）。Graviton5 不支持 Amazon Linux 2 的 4.14 内核。建议迁移到 Amazon Linux 2023。
4. **RHEL 8、Rocky Linux 8、AlmaLinux 8 在 arm64 上使用 64KB 内存页。** 部分按 4KB 页编译的软件在 64KB 页的系统上无法启动，例如按 4KB 页配置编译的 jemalloc。使用这些系统前，应先确认关键软件支持 64KB 页，或者直接选用 9.x 版本。
5. **Windows 不支持 Graviton。**

## 2. 支持情况一览

| 发行版 | 版本 | Graviton2 及以后 | arm64 内存页 | 维护截止 | 建议 |
| --- | --- | --- | --- | --- | --- |
| Amazon Linux 2023 | 全部 | 支持 | 4KB | 2029-06-30 | 推荐 |
| Amazon Linux 2 | 2.26-35 及以后 | 支持（Graviton5 不支持 4.14 内核） | 4KB | **已于 2026-06-30 结束** | 迁移到 Amazon Linux 2023 |
| Ubuntu | 24.04 LTS | 支持 | 4KB | 2029-05-31（标准支持） | 推荐 |
| Ubuntu | 22.04 LTS | 支持 | 4KB | 2027-06-01（标准支持） | 可用 |
| Ubuntu | 20.04 LTS | 支持（内核 ≥ 5.15.0-1009-aws） | 4KB | **标准支持已于 2025-05-31 结束** | 升级 |
| RHEL | 9、10 | 支持 | 4KB（可选装 `kernel-64k`） | 9：2032-05-31；10：2035-05-31 | 推荐 |
| RHEL | 8.2 及以后 | 支持（内核 ≥ 4.18.0-305.10） | **64KB** | 2029-05-31 | 注意内存页 |
| RHEL | 7.x | **不支持**（仅 A1） | — | 2024-06-30 | 不能用 |
| Rocky Linux、AlmaLinux | 9、10 | 支持 | 4KB（可选装 `kernel-64k`） | 9：2032-05-31；10：2035-05-31 | 推荐，CentOS 的替代 |
| Rocky Linux、AlmaLinux | 8.4 及以后 | 支持 | **64KB** | 2029-05-31 | 注意内存页 |
| CentOS | 7.x | **不支持**（仅 A1） | — | 2024-06-30 | 不能用 |
| CentOS | 8 | — | — | 2021-12-31 | 已停止维护 |
| CentOS Stream | 9 | 支持 | 4KB | 2027-05-31 | 可用 |
| Debian | 12 | 支持 | 4KB | 2028-06-30 | 可用 |
| Debian | 11 | 支持 | 4KB | **已于 2026-08-31 结束** | 升级 |
| SUSE Linux Enterprise Server | 15 SP2 及以后 | 支持 | 4KB | 因 SP 版本而异 | 可用 |
| Windows | 全部 | **不支持** | — | — | — |

- “维护截止”指发行方停止提供安全更新的日期，不含付费的延长支持（如 RHEL ELS、Ubuntu Pro ESM、Debian ELTS）。
- AWS 官方表格中，Rocky Linux 的 AMI 一栏只列了 ISO 下载。Rocky 官方目前在 AWS 上发布了 arm64 的 Rocky 9 AMI（名称以 `Rocky-9-EC2-Base` 开头），可在 EC2 控制台的 AMI 目录中搜索。

## 3. 内存页大小

x86_64 上的 Linux 都使用 4KB 内存页。arm64 内核可以使用 4KB 或 64KB 内存页，由发行版决定：

- 4KB：Amazon Linux、Ubuntu、Debian、SUSE，以及 RHEL / Rocky / AlmaLinux 9 和 10 的默认内核。
- 64KB：RHEL / Rocky / AlmaLinux 8。RHEL / Rocky / AlmaLinux 9.2 起另提供可选的 `kernel-64k` 软件包。

大多数软件与内存页大小无关。但有些软件在编译时固定了页大小（例如 jemalloc 的 `--with-lg-page` 选项），在页大小不同的系统上会无法启动或出现异常。从 x86_64 迁移时，选用 4KB 页的系统可以避免这类问题。

## 4. 从 CentOS 7 迁移

CentOS 7 不能在 Graviton2 及以后的实例上运行，迁移到 Graviton 时必须同时更换操作系统。可选的方向：

| 目标系统 | 适合的情况 |
| --- | --- |
| Rocky Linux 9 或 AlmaLinux 9 | 希望沿用 RHEL 系的软件包管理（dnf/rpm）、目录结构和运维习惯，改动最小 |
| RHEL 9 | 需要 Red Hat 的商业支持 |
| Amazon Linux 2023 | 主要运行在 AWS 上，希望由 AWS 提供支持和安全更新；同样基于 dnf/rpm |
| Ubuntu 22.04 / 24.04 | 软件主要以 deb 包或 Ubuntu 镜像发布 |

CentOS 7 的 glibc 是 2.17，上述系统都在 2.34 以上。在 CentOS 7 上编译的二进制程序通常可以在新系统上运行，反过来则不行。例如 StarRocks 4.1.8 的 `centos-arm64` 二进制包可以在 Rocky Linux 9 上正常运行（见 [StarRocks 常见问题](../starrocks/FAQ.md) 1.2 节）。自行编译的程序和 C 扩展应在目标系统上重新编译。

## 5. 检查命令

在实例上执行：

```bash
uname -m              # aarch64 表示 arm64
getconf PAGESIZE      # 4096 表示 4KB 内存页，65536 表示 64KB
ldd --version | head -1   # glibc 版本
cat /etc/os-release   # 发行版和版本
```

## 6. 参考资料

- [AWS Graviton Getting Started: Operating Systems](https://github.com/aws/aws-graviton-getting-started/blob/main/os.md)
- [Amazon Linux 2 FAQs](https://aws.amazon.com/amazon-linux-2/faqs/)
- [endoflife.date](https://endoflife.date/)：各发行版生命周期汇总
