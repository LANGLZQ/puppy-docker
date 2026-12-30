"""小狗容器 GUI（tkinter，纯标准库）。分组布局，深/浅主题一致切换。

无 docker/podman 时顶部诚实提示安装方法，可点「假数据演示」看解析效果（明说假数据）。
停止/删除/run 执行都要确认弹窗；命令一律参数数组，不用 shell。
"""
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from . import __version__
from . import core

THEMES = {
    "light": {"bg": "#f4f6f8", "panel": "#ffffff", "fg": "#1c2733",
              "muted": "#5b6b7a", "accent": "#1f7aec", "danger": "#c0392b",
              "border": "#d5dde4"},
    "dark": {"bg": "#161c22", "panel": "#1f2831", "fg": "#e8eef4",
             "muted": "#9db0c0", "accent": "#4aa3ff", "danger": "#ff7a6b",
             "border": "#33414e"},
}


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"小狗容器 puppy-docker v{__version__}")
        self.geometry("980x680")
        self.minsize(820, 560)
        self.theme_name = "light"
        self.engine = None
        self.demo_mode = False
        self._build()
        self.apply_theme()
        self.refresh_engine()

    # ------------------------------------------------------------ 布局
    def _build(self):
        self.top = tk.Frame(self)
        self.top.pack(fill="x", padx=10, pady=(10, 4))
        tk.Label(self.top, text="🐶 小狗容器", font=("", 15, "bold")).pack(side="left")
        self.engine_var = tk.StringVar(value="检测引擎中…")
        self.engine_label = tk.Label(self.top, textvariable=self.engine_var)
        self.engine_label.pack(side="left", padx=12)
        self.theme_btn = ttk.Button(self.top, text="深色", command=self.toggle_theme)
        self.theme_btn.pack(side="right")
        ttk.Button(self.top, text="假数据演示", command=self.load_demo).pack(side="right", padx=6)
        ttk.Button(self.top, text="刷新", command=self.refresh_all).pack(side="right")

        self.hint_var = tk.StringVar(value="")
        self.hint_label = tk.Label(self, textvariable=self.hint_var, anchor="w",
                                   justify="left", wraplength=940)
        self.hint_label.pack(fill="x", padx=10)

        body = tk.Frame(self)
        body.pack(fill="both", expand=True, padx=10, pady=6)
        self.body = body

        left = tk.LabelFrame(body, text="容器 / 镜像")
        left.pack(side="left", fill="both", expand=True)
        self.left_frame = left
        self.tabs = ttk.Notebook(left)
        self.tabs.pack(fill="both", expand=True, padx=6, pady=6)

        ctab = tk.Frame(self.tabs); self.tabs.add(ctab, text="容器")
        self.containers = ttk.Treeview(
            ctab, columns=("name", "state", "image", "status", "ports"),
            show="headings", selectmode="browse")
        for col, title, w in [("name", "名称", 130), ("state", "状态", 80),
                              ("image", "镜像", 160), ("status", "详情", 170),
                              ("ports", "端口", 170)]:
            self.containers.heading(col, text=title)
            self.containers.column(col, width=w)
        self.containers.pack(fill="both", expand=True)
        self.containers.bind("<<TreeviewSelect>>", lambda _e: self.on_select())

        itab = tk.Frame(self.tabs); self.tabs.add(itab, text="镜像")
        self.images = ttk.Treeview(
            itab, columns=("ref", "id", "size", "created"), show="headings")
        for col, title, w in [("ref", "镜像", 240), ("id", "ID", 150),
                              ("size", "大小", 90), ("created", "创建", 130)]:
            self.images.heading(col, text=title)
            self.images.column(col, width=w)
        self.images.pack(fill="both", expand=True)

        for _title,_cols in [("卷（只列不删）",(("name","卷名",220),("driver","驱动",100),("mount","挂载点",300))),
                             ("网络",(("name","网络",200),("driver","驱动",110),("scope","范围",90),("id","ID",140)))]:
            _tab=tk.Frame(self.tabs); self.tabs.add(_tab,text=_title)
            _tree=ttk.Treeview(_tab,columns=tuple(c[0] for c in _cols),show="headings")
            for _c,_t,_w in _cols: _tree.heading(_c,text=_t); _tree.column(_c,width=_w)
            _tree.pack(fill="both",expand=True)
            setattr(self,"volumes" if "卷" in _title else "networks",_tree)
        searchrow=tk.Frame(left); searchrow.pack(fill="x",padx=6,pady=(0,4))
        tk.Label(searchrow,text="搜索容器/镜像").pack(side="left")
        self.search_var=tk.StringVar(value="")
        tk.Entry(searchrow,textvariable=self.search_var,width=22).pack(side="left",padx=4)
        ttk.Button(searchrow,text="过滤",command=self.apply_search).pack(side="left")
        ttk.Button(searchrow,text="总览/磁盘",command=self.show_summary).pack(side="left",padx=4)
        ttk.Button(searchrow,text="清理预览",command=self.show_cleanup).pack(side="left")
        actions = tk.Frame(left)
        actions.pack(fill="x", padx=6, pady=(0, 6))
        for text, act in [("启动", "start"), ("停止", "stop"),
                          ("重启", "restart"), ("删除", "rm")]:
            ttk.Button(actions, text=text,
                       command=lambda a=act: self.do_action(a)).pack(side="left", padx=3)
        ttk.Button(actions, text="日志", command=self.show_logs).pack(side="left", padx=3)
        ttk.Button(actions, text="详情", command=self.show_inspect).pack(side="left", padx=3)
        ttk.Button(actions, text="资源", command=self.show_stats).pack(side="left", padx=3)

        right = tk.LabelFrame(body, text="日志 / 详情 / 资源占用")
        right.pack(side="right", fill="both", expand=True, padx=(8, 0))
        self.right_frame = right
        self.output = tk.Text(right, wrap="word", height=20)
        self.output.pack(fill="both", expand=True, padx=6, pady=6)

        runbox = tk.LabelFrame(self, text="常用命令生成（run 拼装：只生成预览，执行需确认）")
        runbox.pack(fill="x", padx=10, pady=(2, 10))
        self.run_frame = runbox
        self.run_vars = {}
        fields = [("image", "镜像", "nginx:1.27"), ("name", "容器名", "web"),
                  ("ports", "端口(逗号分隔)", "8080:80"), ("envs", "环境变量", "TZ=Asia/Shanghai"),
                  ("volumes", "卷挂载", "")]
        for i, (key, label, default) in enumerate(fields):
            tk.Label(runbox, text=label).grid(row=0, column=i * 2, padx=(8, 2), pady=6, sticky="e")
            var = tk.StringVar(value=default)
            self.run_vars[key] = var
            tk.Entry(runbox, textvariable=var, width=17).grid(row=0, column=i * 2 + 1, pady=6)
        btns = tk.Frame(runbox)
        btns.grid(row=1, column=0, columnspan=10, sticky="w", padx=8, pady=(0, 6))
        ttk.Button(btns, text="生成预览", command=self.preview_run).pack(side="left")
        ttk.Button(btns, text="执行（需确认）", command=self.execute_run).pack(side="left", padx=6)
        ttk.Button(btns, text="生成 compose.yaml", command=self.preview_compose).pack(side="left", padx=6)
        self.preview_var = tk.StringVar(value="")
        tk.Label(runbox, textvariable=self.preview_var, anchor="w", wraplength=920).grid(
            row=2, column=0, columnspan=10, sticky="w", padx=8, pady=(0, 6))
        self._run_argv = None

    # ------------------------------------------------------------ 主题
    def toggle_theme(self):
        self.theme_name = "dark" if self.theme_name == "light" else "light"
        self.theme_btn.config(text="浅色" if self.theme_name == "dark" else "深色")
        self.apply_theme()

    def apply_theme(self):
        t = THEMES[self.theme_name]
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", background=t["bg"], foreground=t["fg"],
                        fieldbackground=t["panel"], bordercolor=t["border"])
        style.configure("Treeview", background=t["panel"], foreground=t["fg"],
                        fieldbackground=t["panel"])
        style.configure("TButton", background=t["panel"], foreground=t["fg"])
        style.configure("TNotebook", background=t["bg"])
        style.configure("TNotebook.Tab", background=t["panel"], foreground=t["fg"])
        for w in (self, self.top, self.body):
            w.configure(bg=t["bg"])
        for w in (self.left_frame, self.right_frame, self.run_frame):
            w.configure(bg=t["bg"], fg=t["fg"])
        self.engine_label.configure(bg=t["bg"], fg=t["muted"])
        self.hint_label.configure(bg=t["bg"], fg=t["danger"])
        self.output.configure(bg=t["panel"], fg=t["fg"], insertbackground=t["fg"])
        self._theme_walk(self, t)

    def _theme_walk(self, widget, t):
        for child in widget.winfo_children():
            cls = child.winfo_class()
            try:
                if cls == "Label":
                    child.configure(bg=t["bg"], fg=t["fg"])
                elif cls == "Frame":
                    child.configure(bg=t["bg"])
                elif cls == "Entry":
                    child.configure(bg=t["panel"], fg=t["fg"],
                                    insertbackground=t["fg"])
            except tk.TclError:
                pass
            self._theme_walk(child, t)
        # 特殊标签颜色恢复
        self.engine_label.configure(fg=t["muted"])
        self.hint_label.configure(fg=t["danger"])

    # ------------------------------------------------------------ 数据
    def say(self, text):
        self.output.delete("1.0", "end")
        self.output.insert("1.0", text)

    def refresh_engine(self):
        info = core.pick_engine()
        if info:
            self.engine = info["engine"]
            self.engine_var.set(f"引擎 {info['engine']} {info['version']}  {info['path']}")
            self.hint_var.set("")
        else:
            self.engine = None
            self.engine_var.set("未检测到 docker / podman")
            self.hint_var.set("本机没装容器引擎（小狗容器不内置引擎，不假装有容器）。安装："
                              + "；".join(core.install_hints())
                              + "。没装之前可点右上「假数据演示」。")

    def refresh_all(self):
        self.refresh_engine()
        if not self.engine:
            self.say(core.doctor()["text"])
            return
        self.demo_mode = False
        self._bg(self._load_real)

    def _bg(self, fn):
        threading.Thread(target=lambda: self.after(0, fn), daemon=True).start()

    def _load_real(self):
        try:
            containers = core.list_containers(self.engine)
            images = core.list_images(self.engine)
            volumes = core.list_volumes(self.engine)
            networks = core.list_networks(self.engine)
        except core.DockerError as e:
            self.say(f"读取失败：{e}\n（引擎装了但守护进程没启动时也会这样，"
                     "请先启动 Docker Desktop / systemctl start docker）")
            return
        self._all_containers,self._all_images=containers,images
        self._fill(containers, images, volumes, networks)
        self.say(f"已刷新：{len(containers)} 个容器，{len(images)} 个镜像。"
                 "选中容器后可看日志/详情/资源。")

    def apply_search(self):
        q=self.search_var.get().strip()
        if hasattr(self,"_all_containers"):
            self._fill(core.filter_rows(self._all_containers,q),
                       core.filter_rows(self._all_images,q),
                       getattr(self,"_all_volumes",[]),getattr(self,"_all_networks",[]))
            self.say(f"已按「{q}」过滤（清空搜索再点过滤恢复全部）。" if q else "已恢复全部。")
    def _demo_or_real(self):
        if self.demo_mode:
            return (core.parse_containers(core.DEMO_PS_JSON),core.parse_images(core.DEMO_IMAGES_JSON),
                    core.parse_volumes(core.DEMO_VOLUMES_JSON),core.parse_networks(core.DEMO_NETWORKS_JSON),
                    core.parse_system_df(core.DEMO_DF_JSON))
        if not self.engine: return None
        return (core.list_containers(self.engine),core.list_images(self.engine),
                core.list_volumes(self.engine),core.list_networks(self.engine),core.system_df(self.engine))
    def show_summary(self):
        try: data=self._demo_or_real()
        except core.DockerError as e: messagebox.showerror("失败",str(e)); return
        if not data: messagebox.showwarning("没有引擎","先按顶部提示安装，或点假数据演示。"); return
        cs,ims,vs,ns,dfs=data
        self.say(core.format_summary(core.dashboard_summary(cs,ims,vs,ns,dfs))+"\n"+"\n".join(
            f"磁盘 {r['type']}: 大小 {r['size']} 可回收 {r['reclaimable']}" for r in dfs))
    def show_cleanup(self):
        try: data=self._demo_or_real()
        except core.DockerError as e: messagebox.showerror("失败",str(e)); return
        if not data: messagebox.showwarning("没有引擎","先按顶部提示安装，或点假数据演示。"); return
        cs,ims,vs,ns,dfs=data
        self.say(core.format_cleanup_preview(core.cleanup_preview(cs,ims,vs,dfs))
                 +"\n\n（GUI 只预览不删；真清理请用 CLI prune 并逐级确认。）")
    def _fill(self, containers, images, volumes=None, networks=None):
        if volumes is not None: self._all_volumes=volumes
        if networks is not None: self._all_networks=networks
        for tree in (self.containers, self.images, self.volumes, self.networks):
            for item in tree.get_children():
                tree.delete(item)
        for c in containers:
            self.containers.insert("", "end", iid=c["name"] or c["id"], values=(
                c["name"], c["state"], c["image"], c["status"], c["ports"]))
        for i in images:
            self.images.insert("", "end", values=(
                i["ref"] or i["id"], i["id"], i["size"], i["created"]))
        for v in (volumes or []):
            self.volumes.insert("", "end", values=(v["name"], v["driver"], v["mountpoint"]))
        for n in (networks or []):
            self.networks.insert("", "end", values=(n["name"], n["driver"], n["scope"], n["id"]))

    def load_demo(self):
        self.demo_mode = True
        rep = core.demo_report()
        self._all_containers,self._all_images=rep["containers"],rep["images"]
        self._fill(rep["containers"], rep["images"],
                   core.parse_volumes(core.DEMO_VOLUMES_JSON),
                   core.parse_networks(core.DEMO_NETWORKS_JSON))
        self.say(rep["text"] + "\n\n【注意】当前是假数据演示模式，启停/删除不会真执行。")

    def selected(self):
        sel = self.containers.selection()
        return sel[0] if sel else ""

    def on_select(self):
        name = self.selected()
        if name:
            self.run_vars["name"].set(name)

    def _guard_real(self):
        if self.demo_mode:
            messagebox.showinfo("假数据演示", "当前是假数据演示，不会真执行操作。")
            return False
        if not self.engine:
            messagebox.showwarning("没有引擎", "本机没有 docker/podman，先按顶部提示安装。")
            return False
        if not self.selected():
            messagebox.showinfo("先选容器", "请先在左侧选中一个容器。")
            return False
        return True

    def do_action(self, action):
        if not self._guard_real():
            return
        name = self.selected()
        confirm = False
        if action in ("stop", "rm"):
            verb = "停止" if action == "stop" else "删除"
            if not messagebox.askyesno(f"确认{verb}", f"确定要{verb}容器 {name} 吗？"):
                return
            confirm = True
        try:
            self.say(core.container_action(self.engine, action, name, confirm=confirm))
            self._load_real()
        except core.DockerError as e:
            messagebox.showerror("失败", str(e))

    def show_logs(self):
        if self.demo_mode:
            self.say(core.DEMO_LOGS)
            return
        if not self._guard_real():
            return
        try:
            self.say(core.container_logs(self.engine, self.selected(), tail=200) or "（无日志）")
        except core.DockerError as e:
            messagebox.showerror("失败", str(e))

    def show_inspect(self):
        if self.demo_mode:
            self.say(core.format_inspect_summary(core.demo_report()["inspect"]))
            return
        if not self._guard_real():
            return
        try:
            self.say(core.format_inspect_summary(
                core.inspect_container(self.engine, self.selected())))
        except core.DockerError as e:
            messagebox.showerror("失败", str(e))

    def show_stats(self):
        if self.demo_mode:
            rows = core.demo_report()["stats"]
        elif self._guard_real():
            try:
                rows = core.container_stats(self.engine, self.selected())
            except core.DockerError as e:
                messagebox.showerror("失败", str(e))
                return
        else:
            return
        self.say("\n".join(
            f"{r['name']}  CPU {r['cpu']}  内存 {r['mem_usage']} ({r['mem_perc']})  "
            f"网络 {r['net_io']}  磁盘 {r['block_io']}  PIDs {r['pids']}" for r in rows)
            or "（无资源数据，容器可能没在运行）")

    # ------------------------------------------------------------ run 拼装
    def _split(self, key):
        return [s.strip() for s in self.run_vars[key].get().split(",") if s.strip()]

    def preview_run(self):
        try:
            argv, preview = core.build_run_command(
                self.engine or "docker", self.run_vars["image"].get().strip(),
                name=self.run_vars["name"].get().strip(), ports=self._split("ports"),
                envs=self._split("envs"), volumes=self._split("volumes"),
                restart="unless-stopped")
        except core.DockerError as e:
            messagebox.showerror("拼装失败", str(e))
            return None
        self._run_argv = argv
        self.preview_var.set("预览（未执行）: " + preview)
        return argv

    def preview_compose(self):
        try:
            self.say(core.build_compose_yaml(
                self.run_vars["image"].get().strip(),name=self.run_vars["name"].get().strip(),
                ports=self._split("ports"),envs=self._split("envs"),volumes=self._split("volumes"))
                +"\n（只生成文本，不写文件、不执行；可复制保存为 compose.yaml）")
        except core.DockerError as e:
            messagebox.showerror("生成失败",str(e))
    def execute_run(self):
        if self.demo_mode or not self.engine:
            messagebox.showwarning("不能执行", "没有真实引擎（或在假数据演示模式），不会执行。")
            return
        argv = self.preview_run()
        if not argv:
            return
        if not messagebox.askyesno("确认执行", "确定执行这条命令吗？\n" + self.preview_var.get()):
            return
        try:
            self.say(core.execute_run(argv, confirm=True))
            self._load_real()
        except core.DockerError as e:
            messagebox.showerror("失败", str(e))


def run_gui():
    app = App()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(run_gui())
