"""用录制的样例输出真测解析/拼装/注入拒绝/无引擎诚实报告。"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dockercore import core  # noqa: E402

IMAGES_TABLE = """REPOSITORY          TAG         IMAGE ID       CREATED        SIZE
nginx               1.27        a1b2c3d4e5f6   2 weeks ago    192MB
redis               7-alpine    b2c3d4e5f6a7   3 days ago     41.4MB
<none>              <none>      c3d4e5f6a7b8   1 month ago    85MB
"""
PS_TABLE = """CONTAINER ID   IMAGE          COMMAND                  CREATED       STATUS                   PORTS                  NAMES
9f8e7d6c5b4a   nginx:1.27     "nginx -g 'daemon…"     2 hours ago   Up 2 hours               0.0.0.0:8080->80/tcp   web
8e7d6c5b4a39   redis:7-alpine "docker-entrypoint…"     3 days ago    Exited (0) 3 hours ago                          cache
"""
STATS_TABLE = """CONTAINER ID   NAME      CPU %     MEM USAGE / LIMIT     MEM %     NET I/O           BLOCK I/O   PIDS
9f8e7d6c5b4a   web       0.35%     12.5MiB / 7.75GiB     0.16%     1.2MB / 3.4MB     0B / 0B     5
"""
PODMAN_PS = json.dumps([{
    "Id": "aa11bb22cc33" + "0" * 52, "Image": "docker.io/library/nginx:latest",
    "Names": ["pod-web"], "Status": "Up 5 minutes", "State": "running",
    "Ports": [{"host_port": 9090, "container_port": 80, "protocol": "tcp"}],
    "Created": "2026-12-22T00:00:00Z"}])


class TestParse(unittest.TestCase):
    def test_images_json(self):
        rows = core.parse_images(core.DEMO_IMAGES_JSON)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["ref"], "nginx:1.27")
        self.assertEqual(rows[0]["size"], "192MB")
        self.assertEqual(rows[2]["tag"], "<none>")

    def test_images_table(self):
        rows = core.parse_images(IMAGES_TABLE)
        self.assertEqual([r["ref"] for r in rows], ["nginx:1.27", "redis:7-alpine", ""])
        self.assertEqual(rows[1]["created"], "3 days ago")

    def test_containers_json(self):
        rows = core.parse_containers(core.DEMO_PS_JSON)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["name"], "web")
        self.assertEqual(rows[0]["state"], "running")
        self.assertIn("8080->80", rows[0]["ports"])
        self.assertEqual(rows[1]["state"], "exited")
        self.assertEqual(rows[1]["ports"], "")

    def test_containers_table(self):
        rows = core.parse_containers(PS_TABLE)
        self.assertEqual([r["name"] for r in rows], ["web", "cache"])
        self.assertEqual(rows[0]["state"], "running")
        self.assertIn("8080->80", rows[0]["ports"])
        self.assertEqual(rows[1]["state"], "exited")
        self.assertIn("Exited (0)", rows[1]["status"])

    def test_podman_ps_array(self):
        rows = core.parse_containers(PODMAN_PS)
        self.assertEqual(rows[0]["name"], "pod-web")
        self.assertEqual(rows[0]["ports"], "9090->80/tcp")

    def test_stats_json_and_table(self):
        a = core.parse_stats(core.DEMO_STATS_JSON)
        self.assertEqual(a[0]["cpu"], "0.35%")
        self.assertEqual(a[0]["pids"], "5")
        b = core.parse_stats(STATS_TABLE)
        self.assertEqual(b[0]["name"], "web")
        self.assertEqual(b[0]["mem_usage"], "12.5MiB / 7.75GiB")
        self.assertEqual(b[0]["mem_perc"], "0.16%")

    def test_inspect_summary_no_env_values(self):
        s = core.summarize_inspect(core.DEMO_INSPECT_JSON)
        self.assertEqual(s["name"], "web")
        self.assertTrue(s["running"])
        self.assertEqual(s["env_keys"], ["PATH", "TZ"])
        text = core.format_inspect_summary(s)
        self.assertIn("8080->80/tcp", text)
        self.assertNotIn("Asia/Shanghai", text)  # 只显示键名
        self.assertIn("(ro)", text)

    def test_empty_and_garbage(self):
        self.assertEqual(core.parse_images(""), [])
        self.assertEqual(core.parse_containers(""), [])
        self.assertEqual(core.parse_stats(""), [])
        with self.assertRaises(core.DockerError):
            core.summarize_inspect("not json")


class TestValidateInjection(unittest.TestCase):
    def test_bad_container_names(self):
        for bad in ["web; rm -rf /", "web && id", "$(id)", "`id`", "a b", "-f",
                    "--privileged", "a/b", "../etc", "", "web|cat", "web\nid"]:
            with self.assertRaises(core.DockerError, msg=bad):
                core.validate_container_name(bad)

    def test_good_names(self):
        for ok in ["web", "my-app_1.2", "9f8e7d6c5b4a"]:
            self.assertEqual(core.validate_container_name(ok), ok)

    def test_bad_images(self):
        for bad in ["nginx;id", "$(id)", "-v", "nginx latest", "NGINX", "nginx|cat", ""]:
            with self.assertRaises(core.DockerError, msg=bad):
                core.validate_image_ref(bad)

    def test_good_images(self):
        for ok in ["nginx", "nginx:1.27", "docker.io/library/nginx:latest",
                   "myreg.example.com:5000/team/app:v2"]:
            self.assertEqual(core.validate_image_ref(ok), ok)

    def test_ports_env_volume(self):
        self.assertEqual(core.validate_port("8080:80"), "8080:80")
        self.assertEqual(core.validate_port("127.0.0.1:53:53/udp"), "127.0.0.1:53:53/udp")
        for bad in ["0:80", "99999:80", "abc", "8080", "8080:80;id"]:
            with self.assertRaises(core.DockerError, msg=bad):
                core.validate_port(bad)
        self.assertEqual(core.validate_env("TZ=Asia/Shanghai"), "TZ=Asia/Shanghai")
        with self.assertRaises(core.DockerError):
            core.validate_env("1BAD=x")
        with self.assertRaises(core.DockerError):
            core.validate_volume("-v")
        self.assertEqual(core.validate_volume("/srv:/data:ro"), "/srv:/data:ro")


class TestBuildRun(unittest.TestCase):
    def test_build(self):
        argv, preview = core.build_run_command(
            "docker", "nginx:1.27", name="web", ports=["8080:80"],
            envs=["TZ=Asia/Shanghai"], volumes=["/srv/site:/usr/share/nginx/html:ro"],
            restart="unless-stopped")
        self.assertEqual(argv[:4], ["docker", "run", "-d", "--name"])
        self.assertIn("-p", argv); self.assertIn("8080:80", argv)
        self.assertEqual(argv[-1], "nginx:1.27")
        self.assertIn("docker run -d --name web", preview)

    def test_build_rejects_injection(self):
        with self.assertRaises(core.DockerError):
            core.build_run_command("docker", "nginx; rm -rf /")
        with self.assertRaises(core.DockerError):
            core.build_run_command("docker", "nginx", name="x;id")
        with self.assertRaises(core.DockerError):
            core.build_run_command("sh", "nginx")

    def test_execute_needs_confirm(self):
        argv, _ = core.build_run_command("docker", "nginx")
        with self.assertRaises(core.ConfirmationRequired):
            core.execute_run(argv, confirm=False,
                             runner=lambda a: (0, "should-not-run", ""))
        out = core.execute_run(argv, confirm=True, runner=lambda a: (0, "abc123\n", ""))
        self.assertEqual(out, "abc123")


class TestActionsAndDetect(unittest.TestCase):
    def test_stop_rm_need_confirm(self):
        calls = []
        runner = lambda a: (calls.append(a), (0, "web\n", ""))[1]  # noqa: E731
        for act in ("stop", "rm"):
            with self.assertRaises(core.ConfirmationRequired):
                core.container_action("docker", act, "web", runner=runner)
        self.assertEqual(calls, [])  # 未确认绝不执行
        core.container_action("docker", "stop", "web", confirm=True, runner=runner)
        self.assertEqual(calls[-1], ["docker", "stop", "web"])
        core.container_action("docker", "start", "web", runner=runner)
        self.assertEqual(calls[-1], ["docker", "start", "web"])

    def test_action_injection_rejected_before_run(self):
        with self.assertRaises(core.DockerError):
            core.container_action("docker", "rm", "web;id", confirm=True,
                                  runner=lambda a: (0, "", ""))

    def test_no_engine_honest(self):
        rep = core.doctor(which=lambda _e: None, system="Linux")
        self.assertFalse(rep["available"])
        self.assertIn("未安装", rep["text"])
        self.assertIn("apt install", rep["text"])
        self.assertIsNone(core.pick_engine(which=lambda _e: None))

    def test_detect_with_fake_runner(self):
        infos = core.detect_engines(
            which=lambda e: f"/usr/bin/{e}" if e == "podman" else None,
            runner=lambda a: (0, "podman version 5.2.1\n", ""))
        self.assertFalse(infos[0]["found"])
        self.assertTrue(infos[1]["found"])
        self.assertEqual(infos[1]["version"], "5.2.1")

    def test_logs_command(self):
        self.assertEqual(core.build_logs_command("docker", "web", 50),
                         ["docker", "logs", "--tail", "50", "web"])
        with self.assertRaises(core.DockerError):
            core.build_logs_command("docker", "web", 0)
        with self.assertRaises(core.DockerError):
            core.build_logs_command("docker", "web;id", 50)

    def test_list_via_fake_runner(self):
        def runner(argv):
            if argv[1] == "images":
                return 0, core.DEMO_IMAGES_JSON, ""
            if argv[1] == "ps":
                return 0, core.DEMO_PS_JSON, ""
            return 1, "", "unknown"
        self.assertEqual(len(core.list_images("docker", runner=runner)), 3)
        self.assertEqual(len(core.list_containers("docker", runner=runner)), 2)

    def test_demo_says_fake(self):
        rep = core.demo_report()
        self.assertIn("假数据", rep["text"])
        self.assertEqual(len(rep["containers"]), 2)


if __name__ == "__main__":
    unittest.main()


class TestV11(unittest.TestCase):
    def test_volumes_networks_json_and_table(self):
        v=core.parse_volumes(core.DEMO_VOLUMES_JSON); self.assertEqual([x["name"] for x in v],["site-data","db-data"])
        v2=core.parse_volumes("DRIVER    VOLUME NAME\nlocal     myvol\n"); self.assertEqual(v2[0]["name"],"myvol")
        n=core.parse_networks(core.DEMO_NETWORKS_JSON); self.assertEqual(n[1]["name"],"app-net")
        n2=core.parse_networks("NETWORK ID     NAME      DRIVER    SCOPE\naabbccddeeff   bridge    bridge    local\n")
        self.assertEqual(n2[0]["driver"],"bridge")
    def test_system_df_and_size(self):
        rows=core.parse_system_df(core.DEMO_DF_JSON); self.assertEqual(len(rows),4)
        self.assertEqual(rows[0]["reclaimable_bytes"],85_000_000)
        t=core.parse_system_df("TYPE            TOTAL     ACTIVE    SIZE      RECLAIMABLE\nImages          47        12        8.234GB   5.1GB (61%)\n")
        self.assertEqual(t[0]["type"],"Images"); self.assertGreater(t[0]["reclaimable_bytes"],5_000_000_000)
        self.assertEqual(core.parse_size_bytes("12.5MiB"),int(12.5*1024**2))
        self.assertEqual(core.parse_size_bytes("garbage"),0)
    def test_summary_and_cleanup_preview_no_delete(self):
        cs,ims=core.parse_containers(core.DEMO_PS_JSON),core.parse_images(core.DEMO_IMAGES_JSON)
        vs,dfs=core.parse_volumes(core.DEMO_VOLUMES_JSON),core.parse_system_df(core.DEMO_DF_JSON)
        s=core.dashboard_summary(cs,ims,vs,[],dfs)
        self.assertEqual((s["running"],s["exited"],s["dangling_images"]),(1,1,1))
        p=core.cleanup_preview(cs,ims,vs,dfs)
        self.assertEqual(p["stopped_containers"],["cache"]); self.assertEqual(len(p["dangling_images"]),1)
        txt=core.format_cleanup_preview(p); self.assertIn("只看不删",txt); self.assertIn("数据库",txt)
    def test_prune_preview_and_confirm_gates(self):
        argv,prev=core.build_prune_command("docker","container",until="24h")
        self.assertEqual(argv,["docker","container","prune","--filter","until=24h"])
        calls=[]; runner=lambda a:(calls.append(a),(0,"done",""))[1]
        with self.assertRaises(core.ConfirmationRequired):
            core.execute_prune("docker","container",runner=runner)
        with self.assertRaises(core.ConfirmationRequired):  # 卷需双重确认
            core.execute_prune("docker","volume",confirm=True,runner=runner)
        with self.assertRaises(core.ConfirmationRequired):
            core.execute_prune("docker","system",volumes=True,confirm=True,runner=runner)
        self.assertEqual(calls,[])  # 未确认绝不执行
        core.execute_prune("docker","volume",confirm=True,understand_data_loss=True,runner=runner)
        self.assertEqual(calls[-1],["docker","volume","prune","-f"])
    def test_prune_rejects_injection_and_bad_combo(self):
        for kw in [dict(category="container",until="24h;id"),dict(category="x"),
                   dict(category="container",all_images=True),dict(category="image",volumes=True)]:
            with self.assertRaises(core.DockerError): core.build_prune_command("docker",**kw)
    def test_filter_sort_search_logs(self):
        cs=core.parse_containers(core.DEMO_PS_JSON)
        self.assertEqual([c["name"] for c in core.filter_rows(cs,"nginx")],["web"])
        self.assertEqual([c["name"] for c in core.filter_rows(cs,"","exited")],["cache"])
        ims=core.sort_images_by_size(core.parse_images(core.DEMO_IMAGES_JSON))
        self.assertEqual(ims[0]["ref"],"nginx:1.27")
        self.assertEqual(core.search_log_lines("a ERROR x\nb ok\nc error y","error"),["a ERROR x","c error y"])
    def test_compose_yaml_and_injection(self):
        y=core.build_compose_yaml("nginx:1.27",name="web",ports=["8080:80"],envs=["TZ=Asia/Shanghai"],volumes=["/srv:/data:ro"])
        self.assertIn('image: "nginx:1.27"',y); self.assertIn('"8080:80"',y); self.assertIn('TZ: "Asia/Shanghai"',y)
        with self.assertRaises(core.DockerError): core.build_compose_yaml("nginx;id")
        with self.assertRaises(core.DockerError): core.build_compose_yaml("nginx",name="x;id")
    def test_inspect_health_networks(self):
        import json as _j
        data=_j.loads(core.DEMO_INSPECT_JSON); data[0]["State"]["Health"]={"Status":"healthy"}
        data[0]["HostConfig"]={"RestartPolicy":{"Name":"unless-stopped"}}
        data[0]["NetworkSettings"]["Networks"]={"app-net":{}}
        s=core.summarize_inspect(_j.dumps(data))
        self.assertEqual(s["health"],"healthy"); self.assertEqual(s["networks"],["app-net"])
        self.assertIn("unless-stopped",core.format_inspect_summary(s))
    def test_list_volumes_via_fake_runner(self):
        def runner(argv):
            return (0,core.DEMO_VOLUMES_JSON,"") if argv[1]=="volume" else (0,core.DEMO_DF_JSON,"")
        self.assertEqual(len(core.list_volumes("docker",runner=runner)),2)
        self.assertEqual(len(core.system_df("docker",runner=runner)),4)
