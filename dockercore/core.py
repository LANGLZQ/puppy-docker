"""小狗容器核心：纯标准库，subprocess 参数数组调用 docker/podman CLI。

不内置容器引擎；本机没装 docker/podman 就诚实报告并给出安装方法，
绝不假装有容器。所有外部命令一律 argv 数组 + shell=False，容器名/镜像名
先校验，拒绝命令注入字符。
"""
import json
import platform
import re
import shlex
import shutil
import subprocess

ENGINES = ("docker", "podman")

_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.\-]{0,127}$")
# 镜像引用：[registry[:port]/]path[:tag][@sha256:digest]，小写仓库名
_IMAGE_RE = re.compile(
    r"^[a-z0-9]+(?:[.\-_][a-z0-9]+)*(?::[0-9]{1,5})?"
    r"(?:/[a-z0-9]+(?:[.\-_][a-z0-9]+)*)*"
    r"(?::[A-Za-z0-9_][A-Za-z0-9_.\-]{0,127})?"
    r"(?:@sha256:[a-f0-9]{64})?$")
_PORT_RE = re.compile(r"^(?:(\d{1,3}(?:\.\d{1,3}){3}):)?(\d{1,5}):(\d{1,5})(?:/(tcp|udp|sctp))?$")
_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SHELL_META = set(";&|$`\\'\"<>\n\r\t (){}[]!*?~#")


class DockerError(Exception):
    pass


class ConfirmationRequired(DockerError):
    """停止/删除等危险操作未确认时抛出。"""


# ---------------------------------------------------------------- 校验
def validate_container_name(name):
    """容器名或短 ID。拒绝注入：分号、空格、$()、前导横线（会被当选项）等。"""
    if not isinstance(name, str) or not _NAME_RE.match(name.strip()):
        raise DockerError(f"容器名不合法（已拒绝，防命令注入）: {name!r}")
    return name.strip()


def validate_image_ref(ref):
    if not isinstance(ref, str) or not ref.strip() or ref.strip() != ref:
        raise DockerError(f"镜像名不合法（已拒绝）: {ref!r}")
    if any(c in _SHELL_META for c in ref) or ref.startswith("-"):
        raise DockerError(f"镜像名含危险字符（已拒绝，防命令注入）: {ref!r}")
    if not _IMAGE_RE.match(ref):
        raise DockerError(f"镜像名不合法（已拒绝）: {ref!r}")
    return ref


def validate_port(spec):
    m = _PORT_RE.match(str(spec).strip())
    if not m:
        raise DockerError(f"端口映射不合法，应为 [IP:]主机端口:容器端口[/tcp|udp]: {spec!r}")
    for p in (m.group(2), m.group(3)):
        if not (1 <= int(p) <= 65535):
            raise DockerError(f"端口超出 1-65535: {spec!r}")
    return str(spec).strip()


def validate_env(spec):
    if "=" not in str(spec):
        raise DockerError(f"环境变量应为 KEY=VALUE: {spec!r}")
    key, _, value = str(spec).partition("=")
    if not _ENV_KEY_RE.match(key):
        raise DockerError(f"环境变量名不合法: {key!r}")
    if "\n" in value or "\r" in value or "\x00" in value:
        raise DockerError("环境变量值含换行/空字符，已拒绝")
    return f"{key}={value}"


def validate_volume(spec):
    s = str(spec).strip()
    if not s or "\n" in s or "\x00" in s or s.startswith("-"):
        raise DockerError(f"卷挂载不合法: {spec!r}")
    parts = s.split(":")
    # Windows 路径 C:\data:/data 含冒号，粗略放行 2~4 段
    if len(parts) < 2 or not parts[-1] and len(parts) == 2:
        raise DockerError(f"卷挂载应为 主机路径:容器路径[:ro|rw]: {spec!r}")
    if parts[-1] in ("ro", "rw", "z", "Z"):
        if len(parts) < 3:
            raise DockerError(f"卷挂载应为 主机路径:容器路径[:ro|rw]: {spec!r}")
    return s


def validate_tail(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        raise DockerError(f"日志行数应为整数: {n!r}")
    if not (1 <= n <= 10000):
        raise DockerError("日志行数应在 1-10000 之间")
    return n


# ---------------------------------------------------------------- 执行
def run_cmd(argv, timeout=30, runner=None):
    """argv 必须是 list；永不使用 shell。返回 (returncode, stdout, stderr)。"""
    if not isinstance(argv, (list, tuple)) or not argv or not all(isinstance(a, str) for a in argv):
        raise DockerError("命令必须是字符串参数数组（不用 shell）")
    if runner is not None:
        return runner(list(argv))
    try:
        p = subprocess.run(list(argv), shell=False, capture_output=True,
                           text=True, timeout=timeout)
    except FileNotFoundError:
        raise DockerError(f"找不到命令 {argv[0]}：本机未安装或不在 PATH 中")
    except subprocess.TimeoutExpired:
        raise DockerError(f"命令超时（{timeout}s）: {shlex.join(argv)}")
    return p.returncode, p.stdout, p.stderr


def install_hints(system=None):
    system = (system or platform.system()).lower()
    if "windows" in system:
        return ["Windows：装 Docker Desktop（docker.com/products/docker-desktop，"
                "需 WSL2）或 Podman Desktop（podman-desktop.io），装完重开终端验证 docker --version"]
    if "darwin" in system:
        return ["macOS：brew install --cask docker（Docker Desktop）或 "
                "brew install podman && podman machine init && podman machine start"]
    return ["Linux（Debian/Ubuntu）：sudo apt install docker.io 并 sudo systemctl enable --now docker，"
            "或 sudo apt install podman（无守护进程、免 root）",
            "Linux（Fedora）：sudo dnf install docker 或 sudo dnf install podman",
            "装完验证：docker --version / podman --version；docker 还需当前用户在 docker 组"
            "（sudo usermod -aG docker $USER 后重新登录）"]


def parse_version(text):
    m = re.search(r"(\d+\.\d+(?:\.\d+)?)", text or "")
    return m.group(1) if m else ""


def detect_engines(which=None, runner=None):
    """检测 docker/podman 是否存在及版本。无则 found=False，不假装。"""
    which = which or shutil.which
    result = []
    for eng in ENGINES:
        path = which(eng)
        info = {"engine": eng, "found": bool(path), "path": path or "",
                "version": "", "raw": "", "error": ""}
        if path:
            try:
                rc, out, err = run_cmd([eng, "--version"], timeout=10, runner=runner)
                raw = (out or err or "").strip()
                info["raw"] = raw
                info["version"] = parse_version(raw)
                if rc != 0:
                    info["error"] = raw or f"退出码 {rc}"
            except DockerError as e:
                info["error"] = str(e)
        result.append(info)
    return result


def pick_engine(prefer=None, which=None, runner=None):
    """选一个可用引擎：prefer 优先，否则 docker 优先于 podman。都没有返回 None。"""
    infos = detect_engines(which=which, runner=runner)
    if prefer:
        if prefer not in ENGINES:
            raise DockerError(f"引擎只能是 docker 或 podman: {prefer!r}")
        for i in infos:
            if i["engine"] == prefer:
                return i if i["found"] else None
    for i in infos:
        if i["found"]:
            return i
    return None


def doctor(which=None, runner=None, system=None):
    infos = detect_engines(which=which, runner=runner)
    found = [i for i in infos if i["found"]]
    lines = []
    for i in infos:
        if i["found"]:
            lines.append(f"✓ {i['engine']} {i['version'] or '(版本未知)'}  路径 {i['path']}"
                         + (f"  警告: {i['error']}" if i["error"] else ""))
        else:
            lines.append(f"✗ {i['engine']} 未安装（PATH 中找不到）")
    if not found:
        lines.append("本机没有 docker 也没有 podman，小狗容器不内置引擎，无法列容器/镜像。安装方法：")
        lines += ["  - " + h for h in install_hints(system)]
        lines.append("没装之前可用 demo 命令看假数据演示解析逻辑（会明说假数据）。")
    return {"engines": infos, "available": bool(found), "text": "\n".join(lines)}


# ---------------------------------------------------------------- 解析：镜像
def _norm_image(d):
    repo = d.get("Repository") or d.get("repository") or ""
    tag = d.get("Tag") or d.get("tag") or ""
    names = d.get("Names") or d.get("names") or []
    if not repo and names:
        first = names[0] if isinstance(names, list) else str(names)
        repo, _, tag = str(first).rpartition(":")
        repo = repo or str(first)
    return {
        "repository": repo, "tag": tag or "<none>",
        "id": str(d.get("ID") or d.get("Id") or d.get("id") or "")[:19],
        "size": str(d.get("Size") or d.get("size") or ""),
        "created": str(d.get("CreatedSince") or d.get("Created") or d.get("created") or ""),
        "ref": f"{repo}:{tag}" if repo and repo != "<none>" and tag and tag != "<none>" else "",
    }


def parse_images(text):
    """解析 `images --format '{{json .}}'`（每行 JSON）、podman JSON 数组，或表格。"""
    text = (text or "").strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            return [_norm_image(d) for d in json.loads(text)]
        except (ValueError, AttributeError):
            pass
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if lines and lines[0].lstrip().startswith("{"):
        out = []
        for ln in lines:
            try:
                out.append(_norm_image(json.loads(ln)))
            except ValueError:
                continue
        return out
    return parse_images_table(text)


def parse_images_table(text):
    out = []
    for ln in (text or "").splitlines():
        if not ln.strip() or ln.startswith("REPOSITORY"):
            continue
        parts = re.split(r"\s{2,}", ln.strip())
        if len(parts) < 5:
            parts = ln.split()
        if len(parts) < 3:
            continue
        repo, tag, iid = parts[0], parts[1], parts[2]
        size = parts[-1]
        created = " ".join(parts[3:-1])
        out.append({"repository": repo, "tag": tag, "id": iid[:19],
                    "size": size, "created": created,
                    "ref": f"{repo}:{tag}" if tag != "<none>" and repo != "<none>" else ""})
    return out


# ---------------------------------------------------------------- 解析：容器
def _norm_container(d):
    names = d.get("Names") or d.get("Name") or d.get("names") or ""
    if isinstance(names, list):
        names = ",".join(str(n).lstrip("/") for n in names)
    ports = d.get("Ports") or d.get("ports") or ""
    if isinstance(ports, list):  # podman ps --format json 的端口结构
        pp = []
        for p in ports:
            if isinstance(p, dict):
                host = p.get("host_port") or p.get("HostPort") or ""
                cont = p.get("container_port") or p.get("PrivatePort") or ""
                proto = p.get("protocol") or p.get("Type") or "tcp"
                pp.append(f"{host}->{cont}/{proto}" if host else f"{cont}/{proto}")
            else:
                pp.append(str(p))
        ports = ", ".join(pp)
    image = d.get("Image") or d.get("image") or ""
    if isinstance(image, list):
        image = image[0] if image else ""
    status = str(d.get("Status") or d.get("status") or d.get("State") or "")
    state = str(d.get("State") or "").lower()
    if not state:
        state = "running" if status.lower().startswith("up") else \
            "exited" if status.lower().startswith("exited") else \
            "created" if status.lower().startswith("created") else "unknown"
    return {
        "id": str(d.get("ID") or d.get("Id") or d.get("id") or "")[:12],
        "name": str(names).lstrip("/").split(",")[0],
        "image": str(image),
        "status": status,
        "state": state,
        "ports": str(ports),
        "created": str(d.get("CreatedAt") or d.get("Created") or d.get("created") or ""),
        "command": str(d.get("Command") or d.get("command") or ""),
    }


def parse_containers(text):
    """解析 `ps -a --format '{{json .}}'`、podman JSON 数组，或表格。"""
    text = (text or "").strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            return [_norm_container(d) for d in json.loads(text)]
        except (ValueError, AttributeError):
            pass
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if lines and lines[0].lstrip().startswith("{"):
        out = []
        for ln in lines:
            try:
                out.append(_norm_container(json.loads(ln)))
            except ValueError:
                continue
        return out
    return parse_containers_table(text)


def parse_containers_table(text):
    """表格列：CONTAINER ID  IMAGE  COMMAND  CREATED  STATUS  PORTS  NAMES（2+空格分隔）。"""
    out = []
    for ln in (text or "").splitlines():
        if not ln.strip() or ln.startswith("CONTAINER ID"):
            continue
        parts = re.split(r"\s{2,}", ln.strip())
        if len(parts) < 5:
            continue
        cid, image = parts[0], parts[1]
        name = parts[-1]
        # STATUS 含 Up/Exited/Created 等；PORTS 可能为空（此时少一列）
        status = ""
        ports = ""
        created = ""
        rest = parts[2:-1]
        for i, p in enumerate(rest):
            if re.match(r"(Up|Exited|Created|Paused|Restarting|Dead|Removing)\b", p):
                status = p
                ports = rest[i + 1] if i + 1 < len(rest) else ""
                created = rest[i - 1] if i >= 1 else ""
                command = " ".join(rest[:max(i - 1, 0)])
                break
        else:
            command = " ".join(rest)
        out.append(_norm_container({
            "ID": cid, "Image": image, "Command": command, "CreatedAt": created,
            "Status": status, "Ports": ports, "Names": name}))
    return out


# ---------------------------------------------------------------- 解析：stats / inspect
def _norm_stats(d):
    return {
        "id": str(d.get("ID") or d.get("Id") or d.get("id") or d.get("Container") or "")[:12],
        "name": str(d.get("Name") or d.get("name") or "").lstrip("/"),
        "cpu": str(d.get("CPUPerc") or d.get("cpu_percent") or d.get("CPU") or ""),
        "mem_usage": str(d.get("MemUsage") or d.get("mem_usage") or ""),
        "mem_perc": str(d.get("MemPerc") or d.get("mem_percent") or ""),
        "net_io": str(d.get("NetIO") or d.get("net_io") or ""),
        "block_io": str(d.get("BlockIO") or d.get("block_io") or ""),
        "pids": str(d.get("PIDs") or d.get("pids") or ""),
    }


def parse_stats(text):
    """解析 `stats --no-stream --format '{{json .}}'` / podman 数组 / 表格。"""
    text = (text or "").strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            return [_norm_stats(d) for d in json.loads(text)]
        except (ValueError, AttributeError):
            pass
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if lines and lines[0].lstrip().startswith("{"):
        out = []
        for ln in lines:
            try:
                out.append(_norm_stats(json.loads(ln)))
            except ValueError:
                continue
        return out
    out = []
    for ln in lines:
        if ln.startswith("CONTAINER ID"):
            continue
        parts = re.split(r"\s{2,}", ln.strip())
        if len(parts) < 4:
            parts = ln.split()
        if len(parts) < 3:
            continue
        # ID NAME CPU% MEM USAGE / LIMIT MEM% NET I/O BLOCK I/O PIDS
        out.append({"id": parts[0][:12], "name": parts[1] if len(parts) > 1 else "",
                    "cpu": parts[2] if len(parts) > 2 else "",
                    "mem_usage": parts[3] if len(parts) > 3 else "",
                    "mem_perc": parts[4] if len(parts) > 4 else "",
                    "net_io": parts[5] if len(parts) > 5 else "",
                    "block_io": parts[6] if len(parts) > 6 else "",
                    "pids": parts[7] if len(parts) > 7 else ""})
    return out


def summarize_inspect(text):
    """inspect JSON（数组或对象）→ 摘要 dict；环境变量只给键名不给值（防泄密）。"""
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        raise DockerError("inspect 输出不是合法 JSON")
    if isinstance(data, list):
        if not data:
            raise DockerError("inspect 结果为空（容器不存在？）")
        data = data[0]
    cfg = data.get("Config") or {}
    state = data.get("State") or {}
    net = data.get("NetworkSettings") or {}
    ports = []
    for cport, bindings in (net.get("Ports") or {}).items():
        if bindings:
            for b in bindings:
                ports.append(f"{b.get('HostIp') or '0.0.0.0'}:{b.get('HostPort')}->{cport}")
        else:
            ports.append(f"{cport}（未映射）")
    mounts = [f"{m.get('Source')} -> {m.get('Destination')}"
              f"{'' if m.get('RW', True) else ' (ro)'}"
              for m in (data.get("Mounts") or [])]
    env_keys = [e.split("=", 1)[0] for e in (cfg.get("Env") or [])]
    return {
        "id": str(data.get("Id") or "")[:12],
        "name": str(data.get("Name") or "").lstrip("/"),
        "image": cfg.get("Image") or data.get("Image") or "",
        "status": state.get("Status") or "",
        "running": bool(state.get("Running")),
        "started_at": state.get("StartedAt") or "",
        "finished_at": state.get("FinishedAt") or "",
        "exit_code": state.get("ExitCode"),
        "restart_count": data.get("RestartCount", 0),
        "created": data.get("Created") or "",
        "ports": ports,
        "mounts": mounts,
        "env_keys": env_keys,
        "ip": net.get("IPAddress") or "",
        "health": ((state.get("Health") or {}).get("Status") or ""),
        "restart_policy": ((data.get("HostConfig") or {}).get("RestartPolicy") or {}).get("Name") or "",
        "networks": sorted((net.get("Networks") or {}).keys()),
        "cmd": cfg.get("Cmd") or [],
        "entrypoint": cfg.get("Entrypoint") or [],
    }


def format_inspect_summary(s):
    lines = [
        f"容器 {s['name']} ({s['id']})  镜像 {s['image']}",
        f"状态 {s['status']}  运行中={s['running']}  重启次数 {s['restart_count']}"
        + (f"  退出码 {s['exit_code']}" if s["exit_code"] is not None else ""),
        f"创建 {s['created']}  启动 {s['started_at']}",
        "端口: " + (", ".join(s["ports"]) or "无"),
        "挂载: " + ("; ".join(s["mounts"]) or "无"),
        "环境变量键: " + (", ".join(s["env_keys"]) or "无") + "（只显示键名，不显示值）",
    ]
    if s.get("health"):
        lines.append(f"健康检查: {s['health']}")
    if s.get("restart_policy"):
        lines.append(f"重启策略: {s['restart_policy']}")
    if s.get("networks"):
        lines.append("网络: " + ", ".join(s["networks"]))
    if s["ip"]:
        lines.append(f"IP: {s['ip']}")
    if s["cmd"]:
        lines.append("Cmd: " + shlex.join([str(c) for c in s["cmd"]]))
    return "\n".join(lines)


# ---------------------------------------------------------------- 命令拼装
def build_run_command(engine="docker", image="", name="", ports=None, envs=None,
                      volumes=None, detach=True, restart="", command=None):
    """拼 `docker run` 的 argv 数组 + 预览字符串。只生成，不执行。"""
    if engine not in ENGINES:
        raise DockerError(f"引擎只能是 docker 或 podman: {engine!r}")
    argv = [engine, "run"]
    if detach:
        argv.append("-d")
    if name:
        argv += ["--name", validate_container_name(name)]
    if restart:
        if restart not in ("no", "always", "unless-stopped", "on-failure"):
            raise DockerError(f"restart 策略不合法: {restart!r}")
        argv += ["--restart", restart]
    for p in ports or []:
        argv += ["-p", validate_port(p)]
    for e in envs or []:
        argv += ["-e", validate_env(e)]
    for v in volumes or []:
        argv += ["-v", validate_volume(v)]
    argv.append(validate_image_ref(image))
    for c in command or []:
        if not isinstance(c, str) or "\x00" in c:
            raise DockerError(f"容器内命令参数不合法: {c!r}")
        argv.append(c)
    return argv, shlex.join(argv)


def build_logs_command(engine, name, tail=200):
    if engine not in ENGINES:
        raise DockerError(f"引擎只能是 docker 或 podman: {engine!r}")
    return [engine, "logs", "--tail", str(validate_tail(tail)),
            validate_container_name(name)]


# ---------------------------------------------------------------- 真实操作（需引擎）
def _require_engine(engine, which=None):
    if engine not in ENGINES:
        raise DockerError(f"引擎只能是 docker 或 podman: {engine!r}")
    if which is not None and not which(engine):
        raise DockerError(f"本机没有 {engine}，无法执行。安装方法见 doctor。")
    return engine


def list_images(engine, runner=None, which=None):
    _require_engine(engine, which)
    rc, out, err = run_cmd([engine, "images", "--format", "{{json .}}"], runner=runner)
    if rc != 0:  # 老版本不支持 json 格式则退回表格解析
        rc, out, err = run_cmd([engine, "images"], runner=runner)
        if rc != 0:
            raise DockerError(f"{engine} images 失败: {(err or out).strip()}")
    return parse_images(out)


def list_containers(engine, runner=None, which=None):
    _require_engine(engine, which)
    rc, out, err = run_cmd([engine, "ps", "-a", "--format", "{{json .}}"], runner=runner)
    if rc != 0:
        rc, out, err = run_cmd([engine, "ps", "-a"], runner=runner)
        if rc != 0:
            raise DockerError(f"{engine} ps -a 失败（守护进程没启动？）: {(err or out).strip()}")
    return parse_containers(out)


def container_stats(engine, name="", runner=None, which=None):
    _require_engine(engine, which)
    argv = [engine, "stats", "--no-stream", "--format", "{{json .}}"]
    if name:
        argv.append(validate_container_name(name))
    rc, out, err = run_cmd(argv, timeout=60, runner=runner)
    if rc != 0:
        raise DockerError(f"{engine} stats 失败: {(err or out).strip()}")
    return parse_stats(out)


def container_logs(engine, name, tail=200, runner=None, which=None):
    _require_engine(engine, which)
    rc, out, err = run_cmd(build_logs_command(engine, name, tail), runner=runner)
    if rc != 0:
        raise DockerError(f"看日志失败: {(err or out).strip()}")
    # docker logs 把容器 stderr 也打到 stderr，两边都保留
    return (out or "") + (("\n[stderr]\n" + err) if err.strip() else "")


def inspect_container(engine, name, runner=None, which=None):
    _require_engine(engine, which)
    rc, out, err = run_cmd([engine, "inspect", validate_container_name(name)], runner=runner)
    if rc != 0:
        raise DockerError(f"inspect 失败: {(err or out).strip()}")
    return summarize_inspect(out)


ACTIONS = ("start", "stop", "restart", "rm")
_CONFIRM_ACTIONS = ("stop", "rm")


def container_action(engine, action, name, confirm=False, force=False,
                     runner=None, which=None):
    """启停/重启/删除。stop 与 rm 必须 confirm=True，否则拒绝执行。"""
    _require_engine(engine, which)
    if action not in ACTIONS:
        raise DockerError(f"不支持的操作 {action!r}，只支持 {ACTIONS}")
    name = validate_container_name(name)
    if action in _CONFIRM_ACTIONS and not confirm:
        raise ConfirmationRequired(
            f"{'停止' if action == 'stop' else '删除'}容器 {name} 需要确认，未执行")
    argv = [engine, action]
    if action == "rm" and force:
        argv.append("-f")
    argv.append(name)
    rc, out, err = run_cmd(argv, timeout=60, runner=runner)
    if rc != 0:
        raise DockerError(f"{engine} {action} {name} 失败: {(err or out).strip()}")
    return (out or "").strip() or f"{action} {name} 完成"


def execute_run(argv, confirm=False, runner=None):
    """执行 build_run_command 生成的命令；必须 confirm=True。"""
    if not confirm:
        raise ConfirmationRequired("执行 run 命令需要确认，未执行。预览: " + shlex.join(argv))
    if not argv or argv[0] not in ENGINES or len(argv) < 2 or argv[1] != "run":
        raise DockerError("只能执行 build_run_command 生成的 docker/podman run 命令")
    rc, out, err = run_cmd(argv, timeout=120, runner=runner)
    if rc != 0:
        raise DockerError(f"run 失败: {(err or out).strip()}")
    return (out or "").strip()


# ---------------------------------------------------------------- demo 假数据
DEMO_IMAGES_JSON = "\n".join([
    '{"Repository":"nginx","Tag":"1.27","ID":"a1b2c3d4e5f6","Size":"192MB","CreatedSince":"2 weeks ago"}',
    '{"Repository":"redis","Tag":"7-alpine","ID":"b2c3d4e5f6a7","Size":"41.4MB","CreatedSince":"3 days ago"}',
    '{"Repository":"<none>","Tag":"<none>","ID":"c3d4e5f6a7b8","Size":"85MB","CreatedSince":"1 month ago"}',
])
DEMO_PS_JSON = "\n".join([
    '{"ID":"9f8e7d6c5b4a","Image":"nginx:1.27","Command":"\\"nginx -g \'daemon off;\'\\"",'
    '"CreatedAt":"2026-12-20 10:00:00 +0800 CST","Status":"Up 2 hours","Ports":"0.0.0.0:8080->80/tcp",'
    '"Names":"web","State":"running"}',
    '{"ID":"8e7d6c5b4a39","Image":"redis:7-alpine","Command":"\\"docker-entrypoint.sh redis-server\\"",'
    '"CreatedAt":"2026-12-19 09:00:00 +0800 CST","Status":"Exited (0) 3 hours ago","Ports":"",'
    '"Names":"cache","State":"exited"}',
])
DEMO_STATS_JSON = (
    '{"ID":"9f8e7d6c5b4a","Name":"web","CPUPerc":"0.35%","MemUsage":"12.5MiB / 7.75GiB",'
    '"MemPerc":"0.16%","NetIO":"1.2MB / 3.4MB","BlockIO":"0B / 0B","PIDs":"5"}')
DEMO_INSPECT_JSON = json.dumps([{
    "Id": "9f8e7d6c5b4a" + "0" * 52, "Name": "/web", "Created": "2026-12-20T02:00:00Z",
    "RestartCount": 1,
    "Config": {"Image": "nginx:1.27", "Env": ["PATH=/usr/bin", "TZ=Asia/Shanghai"],
               "Cmd": ["nginx", "-g", "daemon off;"]},
    "State": {"Status": "running", "Running": True, "StartedAt": "2026-12-22T01:00:00Z",
              "ExitCode": 0},
    "NetworkSettings": {"IPAddress": "172.17.0.2",
                        "Ports": {"80/tcp": [{"HostIp": "0.0.0.0", "HostPort": "8080"}]}},
    "Mounts": [{"Source": "/srv/site", "Destination": "/usr/share/nginx/html", "RW": False}],
}])
DEMO_LOGS = ("[假数据] 172.17.0.1 - - \"GET / HTTP/1.1\" 200 615\n"
             "[假数据] nginx worker process started")


def demo_report():
    """用录制的样例输出演示解析逻辑。全部是假数据，明说。"""
    images = parse_images(DEMO_IMAGES_JSON)
    containers = parse_containers(DEMO_PS_JSON)
    stats = parse_stats(DEMO_STATS_JSON)
    insp = summarize_inspect(DEMO_INSPECT_JSON)
    argv, preview = build_run_command(
        "docker", "nginx:1.27", name="web", ports=["8080:80"],
        envs=["TZ=Asia/Shanghai"], volumes=["/srv/site:/usr/share/nginx/html:ro"],
        restart="unless-stopped")
    lines = ["【demo 假数据演示】以下容器/镜像都是录制的样例文本，不是本机真实数据；"
             "演示的是解析与命令拼装逻辑。"]
    lines.append(f"镜像解析 {len(images)} 个: " +
                 ", ".join(f"{i['ref'] or i['id']}({i['size']})" for i in images))
    lines.append(f"容器解析 {len(containers)} 个: " + "; ".join(
        f"{c['name']} [{c['state']}] {c['status']} 端口 {c['ports'] or '无'}"
        for c in containers))
    lines.append("资源占用: " + "; ".join(
        f"{s['name']} CPU {s['cpu']} 内存 {s['mem_usage']} ({s['mem_perc']}) PIDs {s['pids']}"
        for s in stats))
    lines.append("inspect 摘要:\n" + format_inspect_summary(insp))
    lines.append("run 命令拼装预览（只生成不执行）: " + preview)
    lines.append("日志样例:\n" + DEMO_LOGS)
    return {"images": images, "containers": containers, "stats": stats,
            "inspect": insp, "run_argv": argv, "run_preview": preview,
            "text": "\n".join(lines)}


# ---------------------------------------------------------------- v1.1 卷/网络/磁盘/清理/搜索/Compose
_SIZE_UNITS = {"B": 1, "KB": 1000, "MB": 1000**2, "GB": 1000**3, "TB": 1000**4,
               "KIB": 1024, "MIB": 1024**2, "GIB": 1024**3, "TIB": 1024**4,
               "K": 1024, "M": 1024**2, "G": 1024**3}

def parse_size_bytes(text):
    """'192MB'/'12.5MiB'/'1.2GB (86%)' -> 字节数(int)，无法解析返回 0。"""
    m = re.search(r"([\d.]+)\s*([A-Za-z]{1,3})?", str(text or ""))
    if not m:
        return 0
    try:
        return int(float(m.group(1)) * _SIZE_UNITS.get((m.group(2) or "B").upper(), 1))
    except ValueError:
        return 0

def _json_rows(text):
    text = (text or "").strip()
    if not text:
        return None
    if text.startswith("["):
        try:
            return json.loads(text)
        except ValueError:
            return None
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if lines and lines[0].lstrip().startswith("{"):
        out = []
        for ln in lines:
            try:
                out.append(json.loads(ln))
            except ValueError:
                continue
        return out
    return None

def parse_volumes(text):
    rows = _json_rows(text)
    if rows is not None:
        return [{"name": str(d.get("Name") or d.get("name") or ""),
                 "driver": str(d.get("Driver") or d.get("driver") or ""),
                 "mountpoint": str(d.get("Mountpoint") or d.get("mountpoint") or ""),
                 "size": str(d.get("Size") or d.get("size") or ""),
                 "labels": str(d.get("Labels") or "")} for d in rows if isinstance(d, dict)]
    out = []
    for ln in (text or "").splitlines():
        if not ln.strip() or ln.startswith("DRIVER"):
            continue
        parts = re.split(r"\s{2,}", ln.strip())
        if len(parts) >= 2:
            out.append({"name": parts[-1], "driver": parts[0], "mountpoint": "", "size": "", "labels": ""})
    return out

def parse_networks(text):
    rows = _json_rows(text)
    if rows is not None:
        return [{"id": str(d.get("ID") or d.get("Id") or d.get("id") or "")[:12],
                 "name": str(d.get("Name") or d.get("name") or ""),
                 "driver": str(d.get("Driver") or d.get("driver") or ""),
                 "scope": str(d.get("Scope") or d.get("scope") or "")} for d in rows if isinstance(d, dict)]
    out = []
    for ln in (text or "").splitlines():
        if not ln.strip() or ln.startswith("NETWORK ID"):
            continue
        parts = re.split(r"\s{2,}", ln.strip())
        if len(parts) >= 2:
            out.append({"id": parts[0][:12], "name": parts[1],
                        "driver": parts[2] if len(parts) > 2 else "",
                        "scope": parts[3] if len(parts) > 3 else ""})
    return out

def parse_system_df(text):
    """`system df --format '{{json .}}'` 或表格 -> [{type,total,active,size,reclaimable,reclaimable_bytes}]"""
    rows = _json_rows(text)
    if rows is not None:
        return [{"type": str(d.get("Type") or d.get("type") or ""),
                 "total": str(d.get("TotalCount") or d.get("Total") or ""),
                 "active": str(d.get("Active") or ""), "size": str(d.get("Size") or ""),
                 "reclaimable": str(d.get("Reclaimable") or ""),
                 "reclaimable_bytes": parse_size_bytes(d.get("Reclaimable"))}
                for d in rows if isinstance(d, dict)]
    out = []
    for ln in (text or "").splitlines():
        if not ln.strip() or ln.startswith("TYPE"):
            continue
        parts = re.split(r"\s{2,}", ln.strip())
        if len(parts) >= 5:
            out.append({"type": parts[0], "total": parts[1], "active": parts[2],
                        "size": parts[3], "reclaimable": parts[4],
                        "reclaimable_bytes": parse_size_bytes(parts[4])})
    return out

def _list_simple(engine, argv, parser, runner, which, label):
    _require_engine(engine, which)
    rc, out, err = run_cmd(argv, runner=runner)
    if rc != 0:
        rc, out, err = run_cmd(argv[:3] if label != "df" else argv[:3], runner=runner)
        if rc != 0:
            raise DockerError(f"{engine} {label} 失败: {(err or out).strip()}")
    return parser(out)

def list_volumes(engine, runner=None, which=None):
    return _list_simple(engine, [engine, "volume", "ls", "--format", "{{json .}}"],
                        parse_volumes, runner, which, "volume ls")
def list_networks(engine, runner=None, which=None):
    return _list_simple(engine, [engine, "network", "ls", "--format", "{{json .}}"],
                        parse_networks, runner, which, "network ls")
def system_df(engine, runner=None, which=None):
    _require_engine(engine, which)
    rc, out, err = run_cmd([engine, "system", "df", "--format", "{{json .}}"], runner=runner)
    if rc != 0:
        rc, out, err = run_cmd([engine, "system", "df"], runner=runner)
        if rc != 0:
            raise DockerError(f"{engine} system df 失败: {(err or out).strip()}")
    return parse_system_df(out)

def filter_rows(rows, query="", state=""):
    q = (query or "").strip().lower()
    out = []
    for r in rows:
        if state and r.get("state") != state:
            continue
        if q and q not in " ".join(str(v) for v in r.values()).lower():
            continue
        out.append(r)
    return out

def sort_images_by_size(rows, reverse=True):
    return sorted(rows, key=lambda r: parse_size_bytes(r.get("size")), reverse=reverse)

def dashboard_summary(containers, images, volumes=None, networks=None, df_rows=None):
    states = {}
    for c in containers:
        states[c.get("state", "unknown")] = states.get(c.get("state", "unknown"), 0) + 1
    dangling = [i for i in images if i.get("tag") == "<none>" or i.get("repository") == "<none>"]
    return {"containers": len(containers), "running": states.get("running", 0),
            "exited": states.get("exited", 0), "states": states,
            "images": len(images), "dangling_images": len(dangling),
            "volumes": len(volumes or []), "networks": len(networks or []),
            "reclaimable_bytes": sum(r.get("reclaimable_bytes", 0) for r in (df_rows or []))}

def format_summary(s):
    mb = s["reclaimable_bytes"] / 1000**2
    return (f"容器 {s['containers']}（运行 {s['running']} / 已退出 {s['exited']}）  "
            f"镜像 {s['images']}（悬空 {s['dangling_images']}）  卷 {s['volumes']}  网络 {s['networks']}"
            + (f"  可回收约 {mb:.1f}MB（估算，共享层会使实际更少）" if s["reclaimable_bytes"] else ""))

def cleanup_preview(containers, images, volumes=None, df_rows=None):
    """只预览不删除：列出可清理候选与风险分级。卷永远标高风险（可能存数据库数据）。"""
    exited = [c["name"] for c in containers if c.get("state") in ("exited", "created", "dead")]
    dangling = [i["id"] for i in images if i.get("tag") == "<none>" or i.get("repository") == "<none>"]
    return {"stopped_containers": exited, "dangling_images": dangling,
            "volumes": [v["name"] for v in (volumes or [])],
            "df": df_rows or [],
            "warnings": ["停止的容器：可写层里未放进卷的数据会随删除丢失",
                         "悬空镜像：通常是重建后被顶替的旧层，一般可删",
                         "卷：可能存数据库等真实数据，绝不默认清理，必须逐个确认并先备份",
                         "带标签的未用镜像（prune -a）含刚拉的基础镜像，本工具不默认建议"]}

def format_cleanup_preview(p):
    lines = ["【清理预览，只看不删】",
             f"已停止/未启动容器 {len(p['stopped_containers'])}: {', '.join(p['stopped_containers']) or '无'}",
             f"悬空镜像(<none>) {len(p['dangling_images'])}: {', '.join(p['dangling_images']) or '无'}",
             f"卷 {len(p['volumes'])}（不默认删）: {', '.join(p['volumes']) or '无'}"]
    for r in p["df"]:
        lines.append(f"磁盘 {r['type']}: 总 {r['total']} 活跃 {r['active']} 大小 {r['size']} 可回收 {r['reclaimable']}")
    lines += ["注意: " + w for w in p["warnings"]]
    lines.append("真要清理：prune <container|image|network|builder> 先预览，加 --execute --yes 才执行；"
                 "volume/system 含数据风险，另需 --i-understand-data-loss。")
    return "\n".join(lines)

_PRUNE_CATS = {"container": ["container", "prune"], "image": ["image", "prune"],
               "network": ["network", "prune"], "builder": ["builder", "prune"],
               "volume": ["volume", "prune"], "system": ["system", "prune"]}
_UNTIL_RE = re.compile(r"^\d+[smhdw]$|^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?)?$")

def build_prune_command(engine, category, until="", all_images=False, volumes=False):
    if engine not in ENGINES:
        raise DockerError(f"引擎只能是 docker 或 podman: {engine!r}")
    if category not in _PRUNE_CATS:
        raise DockerError(f"清理类别只能是 {sorted(_PRUNE_CATS)}: {category!r}")
    if all_images and category not in ("image", "system", "builder"):
        raise DockerError("--all 只适用于 image/system/builder 清理")
    if volumes and category != "system":
        raise DockerError("--volumes 只适用于 system 清理")
    argv = [engine] + _PRUNE_CATS[category]
    if all_images:
        argv.append("-a")
    if volumes:
        argv.append("--volumes")
    if until:
        if not _UNTIL_RE.match(str(until).strip()):
            raise DockerError(f"until 应为 24h/7d 或日期，已拒绝: {until!r}")
        argv += ["--filter", f"until={str(until).strip()}"]
    return argv, shlex.join(argv)

def execute_prune(engine, category, until="", all_images=False, volumes=False,
                  confirm=False, understand_data_loss=False, runner=None, which=None):
    """危险清理：必须 confirm；volume 或 system--volumes/-a 另需 understand_data_loss。"""
    argv, preview = build_prune_command(engine, category, until, all_images, volumes)
    if not confirm:
        raise ConfirmationRequired(f"清理未确认，未执行。预览: {preview}")
    if (category == "volume" or volumes or (category == "system" and all_images)) \
            and not understand_data_loss:
        raise ConfirmationRequired(
            "该清理可能删除卷数据/全部未用镜像，需另加 --i-understand-data-loss，未执行。预览: " + preview)
    _require_engine(engine, which)
    rc, out, err = run_cmd(argv + ["-f"], timeout=300, runner=runner)
    if rc != 0:
        raise DockerError(f"清理失败: {(err or out).strip()}")
    return (out or "").strip() or "清理完成"

def search_log_lines(text, query="", max_lines=2000):
    lines = (text or "").splitlines()
    if query:
        q = query.lower()
        lines = [ln for ln in lines if q in ln.lower()]
    return lines[-max_lines:]

def _yaml_quote(v):
    return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'

def build_compose_yaml(image, name="", ports=None, envs=None, volumes=None,
                       restart="unless-stopped", command=None):
    """run 参数 -> compose.yaml 文本（只生成不写文件不执行，学 Dockge 文件不绑架）。"""
    validate_image_ref(image)
    svc = validate_container_name(name) if name else "app"
    if restart and restart not in ("no", "always", "unless-stopped", "on-failure"):
        raise DockerError(f"restart 策略不合法: {restart!r}")
    lines = ["services:", f"  {svc}:", f"    image: {_yaml_quote(image)}"]
    if name:
        lines.append(f"    container_name: {_yaml_quote(name)}")
    if restart:
        lines.append(f"    restart: {_yaml_quote(restart)}")
    if ports:
        lines.append("    ports:")
        lines += [f"      - {_yaml_quote(validate_port(p))}" for p in ports]
    if envs:
        lines.append("    environment:")
        for e in envs:
            k, _, v = validate_env(e).partition("=")
            lines.append(f"      {k}: {_yaml_quote(v)}")
    if volumes:
        lines.append("    volumes:")
        lines += [f"      - {_yaml_quote(validate_volume(v))}" for v in volumes]
    if command:
        lines.append("    command: [" + ", ".join(_yaml_quote(c) for c in command) + "]")
    return "\n".join(lines) + "\n"

DEMO_VOLUMES_JSON = "\n".join([
    '{"Name":"site-data","Driver":"local","Mountpoint":"/var/lib/docker/volumes/site-data/_data"}',
    '{"Name":"db-data","Driver":"local","Mountpoint":"/var/lib/docker/volumes/db-data/_data"}'])
DEMO_NETWORKS_JSON = "\n".join([
    '{"ID":"aabbccddeeff","Name":"bridge","Driver":"bridge","Scope":"local"}',
    '{"ID":"112233445566","Name":"app-net","Driver":"bridge","Scope":"local"}'])
DEMO_DF_JSON = "\n".join([
    '{"Type":"Images","TotalCount":"3","Active":"2","Size":"318MB","Reclaimable":"85MB (26%)"}',
    '{"Type":"Containers","TotalCount":"2","Active":"1","Size":"12MB","Reclaimable":"5MB (41%)"}',
    '{"Type":"Local Volumes","TotalCount":"2","Active":"1","Size":"500MB","Reclaimable":"200MB (40%)"}',
    '{"Type":"Build Cache","TotalCount":"10","Active":"0","Size":"1.2GB","Reclaimable":"1.2GB"}'])
