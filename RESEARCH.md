# 调研 RESEARCH（2026-12-22，网络 + GitHub）

只学优点、全部自写、守许可证：未复制任何一家代码/文案/图标。无广告、无会员、无账号。

## 1. Portainer（Web 管理面板，CE 社区版 / BE 企业版）
- 搜谁：Portainer Docker 管理界面功能（容器/镜像/日志/仪表盘/Stacks）。
- 抽什么：一屏看清全局（容器数/镜像数/状态）、容器列表含名称/镜像/状态/端口、
  启停重启删除按钮化、日志查看、inspect 详情、stats 资源占用。
- 落地：GUI 左侧容器/镜像分组列表 + 右侧日志/详情/资源；CLI containers/images/logs/inspect/stats。
- 没做：Web 服务、多主机 Agent、Swarm/Kubernetes、用户权限、Stacks/Compose 编排、模板市场。

## 2. lazydocker（GitHub jesseduffield/lazydocker，终端 TUI）
- 搜谁：lazydocker GitHub 终端 UI（面板/日志/stats/env/config 页签）。
- 抽什么：轻量单机、选中容器即看日志与资源、不用记命令、默认只拉有限日志行数防刷屏。
- 落地：选中容器看日志（--tail 默认 200、上限 10000）、stats --no-stream 快照、inspect 摘要。
- 没做：TUI 键盘流、实时流式日志/曲线图、exec 进容器、Compose 项目分组、批量操作。

## 3. Docker Desktop（官方桌面端）
- 搜谁：Docker Desktop 与 Podman Desktop 对比（GUI/引擎/许可）。
- 抽什么：容器/镜像/卷一处管理、状态指示清晰、日志与终端集成、安装引导。
- 落地：引擎检测 + 没装时给分平台安装方法（诚实提示，不假装）；状态列 running/exited。
- 没做：不内置引擎/VM/WSL2、Kubernetes、扩展市场、漏洞扫描、付费订阅相关任何东西。

## 4. Podman Desktop（Red Hat，开源 Apache-2.0）
- 搜谁：同上对比，及 Podman 无守护进程/rootless、CLI 与 Docker 兼容。
- 抽什么：同一界面管多引擎、docker/podman 命令基本通用。
- 落地：自动检测 docker/podman（docker 优先，可 --engine 指定），同一套解析兼容
  docker 每行 JSON 与 podman JSON 数组两种输出。
- 没做：Pods 视图、Kind/Minikube、kube YAML 生成、远程连接、扩展系统。

## 5. Dockge（GitHub louislam/dockge，Compose 栈管理器）
- 搜谁：Dockge/Yacht 对比与 Dockge GitHub 功能（compose.yaml 管理、run 转 compose）。
- 抽什么：不绑架用户文件、命令透明可复制、run 命令拼装要给人看清再执行。
- 落地：run 命令拼装只生成预览（shlex 转义展示），执行必须确认；不存任何私有格式数据。
- 没做：Compose 栈编辑/启停、run→compose 转换、多主机 agent、Web 终端。

## 6. Yacht（GitHub SelfhostedPro/Yacht，模板式 Web UI）
- 搜谁：Dockge vs Yacht、Portainer 替代品盘点。
- 抽什么：简单优先、常用操作直达、资源占用一目了然。
- 落地：GUI 四个动作按钮（启动/停止/重启/删除）+ 日志/详情/资源三按钮，无多余层级。
- 没做：应用模板一键部署、Web UI、账号系统。

## 7. ctop / Dive（GitHub bcicen/ctop、wagoodman/dive）
- 搜谁：awesome-docker 清单中的终端监控与镜像层探索工具。
- 抽什么：ctop 的 top 式资源一览（CPU/内存/网络/磁盘/PIDs）；Dive 的镜像大小意识。
- 落地：stats 解析 CPU%/内存用量与占比/NetIO/BlockIO/PIDs；镜像列表显示大小与创建时间。
- 没做：实时刷新排行、镜像逐层文件探索、浪费空间评分。

## 结论（v1 取舍）
做「本机轻量管理」：检测引擎、列镜像/容器、启停重启删除（危险操作确认）、
日志、inspect 摘要、资源快照、run 拼装预览。纯标准库 + tkinter，
subprocess 参数数组调 docker/podman CLI（shell=False + 名称校验防注入）。
不做引擎、编排、构建、远程、多用户——见 README 短板。

## 追加调研（2026-12-23，v1.1，网络热门 + GitHub）

只学优点、全部自写、守许可证；未复制任何代码/文案/图标。无广告/会员/账号。

- Arcane（BSD-3）：容器/Compose/镜像/网络/卷一处管、实时日志与资源图、漏洞扫描。
  学：卷/网络列表补齐、一屏总览。没做：Web/agent/SSO/扫描。
- Komodo（GPL-3.0）：多服务器 agent、构建、Git 部署、自动化。学：总览与状态分级。
  没做：多机/构建/部署平台。
- Dockhand（BSL 1.1，非 OSI）：精致 UI、文件浏览、备份、更新前扫描。
  学：更新/清理前先预览检查。没做：其代码与商业模式一概不碰。
- Dozzle（MIT）：浏览器实时日志+搜索、多主机。学：logs --search 过滤。没做：实时流/Web。
- Cockpit + cockpit-podman（LGPL）：单机 Web 控制台管 Podman。学：单机优先定位。
- CasaOS（Apache-2.0）/Coolify/Dokploy（Apache-2.0）：应用商店/Git 部署 PaaS。
  学：常用操作直达。没做：商店/部署/HTTPS。
- OrbStack（商业）/Rancher Desktop/Finch/Colima/nerdctl（Apache-2.0/MIT）：
  桌面运行时与 K8s。学：引擎可替换、安装引导。没做：不内置 VM/引擎/K8s。
- dry/oxker（MIT，TUI）、ctop：终端监控。学：资源/状态一览。没做：TUI 键盘流。
- Docker 官方 prune/df 最佳实践（多篇 2026 清理指南）：先 system df 测量、
  按类别清理、until 过滤、-a 删带标签未用镜像、--volumes 删数据卷最危险、
  RECLAIMABLE 是估算（共享层）。学：cleanup-preview 只看不删+风险分级、
  prune 默认预览+--yes、卷/system--volumes 另需 --i-understand-data-loss。
- Dockge 再学：compose 文件不绑架。学：compose-preview 生成标准 compose.yaml 文本。

### v1.1 落地
卷/网络列表、system df、summary 总览、cleanup-preview、prune 分类别逐级确认、
搜索过滤/--json/按大小排序、日志搜索、compose.yaml 生成、inspect 健康/重启策略/网络。
