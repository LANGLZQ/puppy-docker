"""小狗容器 CLI：doctor/images/containers/logs/demo + stats/inspect/启停/run预览。"""
import argparse
import json
import sys

from . import __version__
from . import core


def _engine(args):
    info = core.pick_engine(prefer=getattr(args, "engine", None))
    if not info:
        print(core.doctor()["text"], file=sys.stderr)
        raise SystemExit(2)
    return info["engine"]


def main(argv=None):
    p = argparse.ArgumentParser(prog="puppy-docker",
                                description="小狗容器：Docker/Podman 轻量管理（无广告，不内置引擎）")
    p.add_argument("--version", action="version", version=f"puppy-docker {__version__}")
    p.add_argument("--engine", choices=["docker", "podman"], default=None,
                   help="指定引擎（默认自动检测，docker 优先）")
    sub = p.add_subparsers(dest="cmd")

    sub.add_parser("doctor", help="检测 docker/podman 是否安装及版本")
    for _n,_h in [("images","列镜像"),("containers","列容器（ps -a）")]:
        sp=sub.add_parser(_n,help=_h); sp.add_argument("--search",default=""); sp.add_argument("--json",action="store_true")
        if _n=="containers": sp.add_argument("--state",default="",choices=["","running","exited","created","paused","unknown"])
        else: sp.add_argument("--sort-size",action="store_true")
    sub.add_parser("volumes", help="列卷（只列不删）")
    sub.add_parser("networks", help="列网络")
    sub.add_parser("df", help="磁盘占用 system df（可回收估算）")
    sub.add_parser("summary", help="一屏总览：容器/镜像/卷/网络/可回收")
    sub.add_parser("cleanup-preview", help="清理预览（只看不删，卷标高风险）")
    sp=sub.add_parser("prune",help="清理（默认只预览；--execute --yes 才执行，卷另需确认数据风险）")
    sp.add_argument("category",choices=["container","image","network","builder","volume","system"])
    sp.add_argument("--until",default=""); sp.add_argument("--all",action="store_true",dest="all_images")
    sp.add_argument("--volumes",action="store_true"); sp.add_argument("--execute",action="store_true")
    sp.add_argument("--yes",action="store_true"); sp.add_argument("--i-understand-data-loss",action="store_true")
    sp=sub.add_parser("compose-preview",help="run 参数生成 compose.yaml（只生成不写文件）")
    sp.add_argument("image"); sp.add_argument("--name",default="")
    sp.add_argument("-p","--port",action="append",default=[],dest="ports")
    sp.add_argument("-e","--env",action="append",default=[],dest="envs")
    sp.add_argument("-v","--volume",action="append",default=[],dest="volumes")
    sp.add_argument("--restart",default="unless-stopped")
    sub.add_parser("demo", help="假数据演示解析逻辑（明说假数据）")

    sp = sub.add_parser("logs", help="看容器日志")
    sp.add_argument("name"); sp.add_argument("--tail", type=int, default=200); sp.add_argument("--search",default="")

    sp = sub.add_parser("stats", help="资源占用（stats --no-stream）")
    sp.add_argument("name", nargs="?", default="")

    sp = sub.add_parser("inspect", help="容器 inspect 摘要")
    sp.add_argument("name")

    for act, help_ in [("start", "启动容器"), ("stop", "停止容器（需 --yes）"),
                       ("restart", "重启容器"), ("rm", "删除容器（需 --yes）")]:
        sp = sub.add_parser(act, help=help_)
        sp.add_argument("name")
        if act in ("stop", "rm"):
            sp.add_argument("--yes", action="store_true", help="确认执行")
        if act == "rm":
            sp.add_argument("-f", "--force", action="store_true", help="强制删除运行中容器")

    sp = sub.add_parser("run-preview", help="拼装 docker run 命令（只生成预览，不执行）")
    sp.add_argument("image")
    sp.add_argument("--name", default="")
    sp.add_argument("-p", "--port", action="append", default=[], dest="ports")
    sp.add_argument("-e", "--env", action="append", default=[], dest="envs")
    sp.add_argument("-v", "--volume", action="append", default=[], dest="volumes")
    sp.add_argument("--restart", default="")
    sp.add_argument("--no-detach", action="store_true")
    sp.add_argument("--execute", action="store_true", help="确认后真执行（仍需 --yes）")
    sp.add_argument("--yes", action="store_true", help="确认执行")

    args = p.parse_args(argv)
    if not args.cmd:
        from .gui import run_gui
        return run_gui()
    try:
        if args.cmd == "doctor":
            print(core.doctor()["text"])
        elif args.cmd == "demo":
            print(core.demo_report()["text"])
        elif args.cmd == "volumes":
            for r in core.list_volumes(_engine(args)): print(f"{r['name']:<32} {r['driver']:<12} {r['mountpoint']}")
        elif args.cmd == "networks":
            for r in core.list_networks(_engine(args)): print(f"{r['name']:<32} {r['driver']:<12} {r['scope']:<8} {r['id']}")
        elif args.cmd == "df":
            for r in core.system_df(_engine(args)): print(f"{r['type']:<16} 总{r['total']} 活跃{r['active']} 大小{r['size']} 可回收{r['reclaimable']}")
        elif args.cmd in ("summary","cleanup-preview"):
            eng=_engine(args)
            cs,ims=core.list_containers(eng),core.list_images(eng)
            vs,ns,dfs=core.list_volumes(eng),core.list_networks(eng),core.system_df(eng)
            print(core.format_summary(core.dashboard_summary(cs,ims,vs,ns,dfs)) if args.cmd=="summary"
                  else core.format_cleanup_preview(core.cleanup_preview(cs,ims,vs,dfs)))
        elif args.cmd == "prune":
            argv_cmd,preview=core.build_prune_command(args.engine or "docker",args.category,args.until,args.all_images,args.volumes)
            print("预览（未执行）: "+preview)
            if args.execute:
                print(core.execute_prune(_engine(args),args.category,args.until,args.all_images,args.volumes,
                      confirm=args.yes,understand_data_loss=args.i_understand_data_loss))
        elif args.cmd == "compose-preview":
            print(core.build_compose_yaml(args.image,name=args.name,ports=args.ports,envs=args.envs,volumes=args.volumes,restart=args.restart),end="")
        elif args.cmd == "images":
            rows = core.filter_rows(core.list_images(_engine(args)),args.search)
            if args.sort_size: rows=core.sort_images_by_size(rows)
            if args.json: print(json.dumps(rows,ensure_ascii=False,indent=2)); return 0
            if not rows:
                print("（没有镜像）")
            for r in rows:
                print(f"{r['ref'] or r['id']:<40} {r['id']:<20} {r['size']:<10} {r['created']}")
        elif args.cmd == "containers":
            rows = core.filter_rows(core.list_containers(_engine(args)),args.search,args.state)
            if args.json: print(json.dumps(rows,ensure_ascii=False,indent=2)); return 0
            if not rows:
                print("（没有容器）")
            for r in rows:
                print(f"{r['name']:<24} [{r['state']}] {r['image']:<32} {r['status']:<28} {r['ports']}")
        elif args.cmd == "logs":
            txt=core.container_logs(_engine(args), args.name, tail=args.tail)
            print("\n".join(core.search_log_lines(txt,args.search)) if args.search else txt)
        elif args.cmd == "stats":
            rows = core.container_stats(_engine(args), args.name)
            if not rows:
                print("（没有运行中容器，无资源数据）")
            for r in rows:
                print(f"{r['name']:<24} CPU {r['cpu']:<8} 内存 {r['mem_usage']} ({r['mem_perc']}) "
                      f"网络 {r['net_io']} 磁盘 {r['block_io']} PIDs {r['pids']}")
        elif args.cmd == "inspect":
            print(core.format_inspect_summary(core.inspect_container(_engine(args), args.name)))
        elif args.cmd in core.ACTIONS:
            confirm = getattr(args, "yes", False)
            print(core.container_action(_engine(args), args.cmd, args.name,
                                        confirm=confirm,
                                        force=getattr(args, "force", False)))
        elif args.cmd == "run-preview":
            eng = args.engine or (core.pick_engine() or {}).get("engine", "docker")
            argv_cmd, preview = core.build_run_command(
                eng, args.image, name=args.name, ports=args.ports, envs=args.envs,
                volumes=args.volumes, detach=not args.no_detach, restart=args.restart)
            print("预览（只生成，未执行）: " + preview)
            if args.execute:
                print(core.execute_run(argv_cmd, confirm=args.yes))
        return 0
    except core.ConfirmationRequired as e:
        print(f"需要确认：{e}（加 --yes 才执行）", file=sys.stderr)
        return 3
    except core.DockerError as e:
        print(f"错误：{e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
