# CHANGELOG

## v1.1.0（2026-12-23）
广搜 2026 竞品（Arcane/Komodo/Dockhand/Dozzle/Cockpit-podman/CasaOS/Coolify/
Dokploy/OrbStack/Rancher Desktop/Finch/Colima/nerdctl/dry/oxker 等，见 RESEARCH.md
追加节），只学优点全部自写。补 v1.0 短板：

- 卷/网络列表（JSON+表格解析，GUI 新增页签；只列不删）。
- 磁盘占用 system df 解析 + 一屏总览 summary（运行/退出/悬空镜像/可回收估算）。
- 清理预览 cleanup-preview（只看不删，风险分级，卷标高风险）+ prune 分类别
  （container/image/network/builder/volume/system，--until 过滤）：默认只预览，
  --execute --yes 才执行，volume 与 system --volumes/-a 另需
  --i-understand-data-loss，未确认绝不执行（测试断言零调用）。
- 搜索过滤 containers/images --search/--state/--json、images --sort-size、
  logs --search（学 Dozzle 日志搜索）、GUI 搜索过滤。
- compose-preview：run 参数生成 compose.yaml 文本（学 Dockge 文件不绑架，
  只生成不写文件）；GUI 同步按钮。
- inspect 摘要补健康检查/重启策略/所属网络。
- 测试 23→32 全过；GUI Xvfb 冒烟（4 页签/过滤/总览/清理预览/compose/主题）。

短板：仍不内置引擎、无 Compose 栈启停/编排、无构建拉取推送、无 exec 终端、
日志/stats 快照非实时流、无远程/多用户、GUI 未真机验证、真引擎未实测。

## v1.0.0（2026-12-22）
首版。调研 Portainer / lazydocker / Docker Desktop / Podman Desktop /
Dockge / Yacht / ctop / Dive（见 RESEARCH.md），只学优点全部自写。

- 引擎检测：docker/podman 命令与版本；无则诚实提示分平台安装方法，不假装。
- 镜像列表：`images --format '{{json .}}'` 解析，兼容 podman JSON 数组与表格兜底。
- 容器列表：`ps -a` 状态/端口/名称解析（JSON + 表格 + podman 数组）。
- 启停/重启/删除：停止与删除必须确认；容器名校验防命令注入，一律参数数组不用 shell。
- 日志（logs --tail）、inspect 摘要（环境变量只给键名）、资源占用（stats --no-stream）。
- run 命令拼装预览：只生成不自动执行，执行需确认；端口/环境/卷校验。
- CLI：doctor/images/containers/logs/demo + stats/inspect/start/stop/restart/rm/run-preview。
- GUI：tkinter 分组布局（容器/镜像页签、动作按钮、日志/详情/资源、run 拼装），深浅主题一致。
- demo：录制样例假数据演示解析逻辑并明说。
- 纯标准库，零依赖；无广告/会员/账号。

短板：不内置引擎、无编排（Compose/K8s）、无构建/拉取、无卷/网络管理、
无 exec 终端、日志与 stats 为快照非实时流。详见 README。
