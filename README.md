# 小狗容器 puppy-docker v1.1.0

Docker / Podman 轻量管理：检测引擎、列镜像/容器、启停/重启/删除、看日志、
inspect 摘要、资源占用、run 命令拼装预览、卷/网络列表、磁盘占用、
清理预览（危险清理逐级确认）、搜索过滤、日志搜索、compose.yaml 生成。无广告、无会员、无账号，数据不出本机。

**不内置容器引擎**：通过 subprocess 参数数组（不用 shell）调用本机已装的
`docker` 或 `podman` 命令。没装时会诚实提示并给出分平台安装方法，绝不假装有容器；
没装之前可用 `demo` 看假数据演示解析逻辑（会明说假数据）。

## 用法
```bash
python puppy_docker.py                 # 图形界面（容器/镜像分组、日志/详情/资源、深浅主题）
python puppy_docker.py doctor          # 检测 docker/podman 是否安装及版本
python puppy_docker.py images          # 列镜像（仓库:标签/ID/大小/创建）
python puppy_docker.py containers      # 列容器（ps -a：状态/镜像/端口）
python puppy_docker.py logs web --tail 200
python puppy_docker.py stats [web]     # 资源占用（stats --no-stream）
python puppy_docker.py inspect web     # inspect 摘要（环境变量只显示键名）
python puppy_docker.py start web
python puppy_docker.py stop web --yes  # 停止必须确认
python puppy_docker.py restart web
python puppy_docker.py rm web --yes    # 删除必须确认（-f 强制删运行中）
python puppy_docker.py run-preview nginx:1.27 --name web -p 8080:80 -e TZ=Asia/Shanghai -v /srv/site:/usr/share/nginx/html:ro
                                       # 只生成预览不执行；加 --execute --yes 才真执行
python puppy_docker.py volumes         # 列卷（只列不删）
python puppy_docker.py networks        # 列网络
python puppy_docker.py df              # 磁盘占用与可回收估算（system df）
python puppy_docker.py summary         # 一屏总览
python puppy_docker.py cleanup-preview # 清理预览（只看不删，卷标高风险）
python puppy_docker.py prune container --until 24h            # 默认只预览
python puppy_docker.py prune container --until 24h --execute --yes
python puppy_docker.py prune volume --execute --yes --i-understand-data-loss  # 卷另需数据风险确认
python puppy_docker.py compose-preview nginx:1.27 --name web -p 8080:80  # 生成 compose.yaml 文本
python puppy_docker.py containers --search nginx --state running --json
python puppy_docker.py images --sort-size
python puppy_docker.py logs web --search error
python puppy_docker.py demo            # 假数据演示（明说假数据）
python puppy_docker.py --engine podman containers   # 指定引擎（默认自动检测，docker 优先）
```

## 安全
- 所有命令一律参数数组 + `shell=False`，不用 shell 拼接。
- 容器名/镜像名/端口/环境变量/卷挂载先校验：分号、`$()`、空格、前导横线（冒充选项）等注入一律拒绝。
- 停止、删除、执行 run 命令都必须确认（CLI `--yes` / GUI 弹窗），未确认绝不执行。
- inspect 摘要只显示环境变量键名，不显示值，避免密钥泄到屏幕/日志。

## 没装 docker/podman 怎么办
- Windows：Docker Desktop（需 WSL2）或 Podman Desktop。
- macOS：`brew install --cask docker`，或 `brew install podman && podman machine init && podman machine start`。
- Linux：`sudo apt install docker.io`（或 `podman`，无守护进程免 root）；docker 需把用户加入 docker 组。
装完 `python puppy_docker.py doctor` 验证。引擎装了但守护进程没启动时，列表会报错提示先启动。

## 短板（诚实）
- 不内置引擎：没装 docker/podman 就只能看 demo 假数据。
- 无编排：不做 Compose 栈、Swarm、Kubernetes、Pods。
- 无构建/拉取/推送：不做 docker build/pull/push、镜像层探索、漏洞扫描。
- 卷/网络只列不删（删除走 prune 且卷需双重确认）；无 exec 进容器终端、无远程主机/多用户/权限。
- 日志是 --tail 快照非实时流；stats 是 --no-stream 快照非实时曲线。
- GUI 仅 Xvfb 冒烟，未真机验证；本机开发环境无 docker/podman，
  真实引擎路径靠录制样例输出真测解析，未在真引擎上跑过。
