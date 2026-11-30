"""
Unit tests for hardened remote execution, HTTP job log streaming, session caching,
overwrite-safe transfers, and 3D Studio Blender/OPTIX subsystems.
"""

import json
import os
import time
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from molab_cli import config
from molab_cli.cli import cli
from molab_cli.jobs import JobManager
from molab_cli.mcp import MoLabMCPServer
from molab_cli.sandbox import SandboxSession
from molab_cli.studio3d import (
    Studio3DManager,
    build_asset_audit_script,
    compose_showcase_sheet,
    generate_turntable_script,
    probe_3d_environment,
)
from molab_cli.workloads import WorkloadRegistry


def test_session_cache_roundtrip_and_expiry(tmp_path):
    cache_file = tmp_path / "session_cache.json"
    with patch("molab_cli.config.CONFIG_DIR", tmp_path), \
         patch("molab_cli.config.SESSION_CACHE_FILE", cache_file), \
         patch.dict(os.environ, {}, clear=False):
        os.environ.pop("PYTEST_CURRENT_TEST", None)
        config.set_cached_sandbox_session("nb_live_1", {
            "sandbox_id": "sb-123",
            "auth_token": "tok-live",
            "expires_at": int(time.time()) + 3600,
        })
        hit = config.get_cached_sandbox_session("nb_live_1")
        assert hit is not None
        assert hit["auth_token"] == "tok-live"

        # Expired entry should return None
        config.set_cached_sandbox_session("nb_expired", {
            "sandbox_id": "sb-old",
            "auth_token": "tok-old",
            "expires_at": int(time.time()) + 10,
        })
        assert config.get_cached_sandbox_session("nb_expired", min_ttl_seconds=90) is None


def test_push_file_removes_existing_and_sends_bearer(tmp_path):
    src = tmp_path / "script.py"
    src.write_text("print('updated')", encoding="utf-8")

    sess = SandboxSession("nb_up_test")
    sess.sandbox_id = "sb-up"
    sess.auth_token = "tok-secret"
    sess._resolved = True

    exec_cmds = []

    def fake_exec(cmd, timeout=25.0):
        exec_cmds.append(cmd)
        return "0"

    captured_posts = []

    class MockResp:
        def raise_for_status(self):
            pass

    class MockClient:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def post(self, url, **kwargs):
            captured_posts.append((url, kwargs))
            return MockResp()

    with patch.object(sess, "execute_command", side_effect=fake_exec), \
         patch("httpx.Client", return_value=MockClient()):
        dest, sz = sess.push_file(str(src), "/workspace/poncho/script.py")
        assert dest == "/workspace/poncho/script.py"
        assert sz == len("print('updated')")
        assert any("rm -f /workspace/poncho/script.py" in c for c in exec_cmds)
        assert len(captured_posts) == 1
        assert captured_posts[0][1]["headers"]["Authorization"] == "Bearer tok-secret"
        assert "access_token=access_token" not in captured_posts[0][0]


def test_job_wait_streams_http_logs(tmp_path):
    db_file = str(tmp_path / "jobs.db")
    jm = JobManager(db_path=db_file)

    with patch("molab_cli.jobs.SandboxSession") as mock_sess_cls, \
         patch("molab_cli.jobs.RemoteExecutor") as mock_exec_cls:
        sess_inst = MagicMock()
        sess_inst.sandbox_id = "sb-run"
        log_chunks = ["RENDER: 1/3\n", "RENDER: 1/3\nRENDER: 2/3\nPONCHO_DONE\n"]

        def fake_http(path, timeout=15.0):
            return log_chunks[0] if len(log_chunks) == 1 else log_chunks.pop(0)

        sess_inst.read_file_http.side_effect = fake_http
        mock_sess_cls.return_value = sess_inst

        exec_inst = MagicMock()
        exec_inst.execute_background.return_value = 4321
        mock_exec_cls.return_value = exec_inst

        job = jm.submit_job("nb_run_test", "blender -b -P test.py", name="render-test")
        assert "echo $? >" in exec_inst.execute_background.call_args[1]["cmd"]

        # Simulate exit_code absent on first poll, present on second poll
        checks = iter(["0", "1", "0"])

        def fake_status_exec(cmd, timeout=8.0):
            r = MagicMock()
            r.stdout = next(checks, "0")
            return r

        exec_inst.execute.side_effect = fake_status_exec
        exec_inst.is_process_running.return_value = True

        seen = []
        done = jm.wait_job(job["id"], poll_interval=0.01, follow_logs=True, on_log=seen.append)
        assert done["status"] == "COMPLETED"
        assert done["exit_code"] == 0
        assert "RENDER: 1/3" in "".join(seen)
        assert "PONCHO_DONE" in "".join(seen)


def test_probe_3d_environment_parses_optix():
    sess = SandboxSession("nb_3d_test")
    sess.sandbox_id = "sb-3d"
    sess.auth_token = "tok-3d"
    sess._resolved = True

    payload = {
        "gpu": "NVIDIA RTX PRO 6000 Blackwell Server Edition",
        "vram_gb": 94.97,
        "blender_bin": "/workspace/blender/blender",
        "blender_version": "Blender 5.0.1",
        "optix_devices": [["NVIDIA RTX PRO 6000 Blackwell Server Edition", "OPTIX"]],
        "cuda_devices": [],
        "cache_warmed": True,
        "ffmpeg": "/usr/bin/ffmpeg",
        "ffprobe": "/usr/bin/ffprobe",
        "ready": True,
    }
    with patch.object(sess, "execute_command", return_value="___PROBE_3D___" + json.dumps(payload)):
        rep = probe_3d_environment(sess)
        assert rep["ready"] is True
        assert rep["blender_version"] == "Blender 5.0.1"
        assert rep["optix_devices"][0][1] == "OPTIX"


def test_3d_script_builders_and_workloads():
    audit_src = build_asset_audit_script("/workspace/poncho/poncho.glb", spike_threshold=1.5)
    assert "___3D_AUDIT___" in audit_src
    assert "black_textures" in audit_src
    assert "geometry_spikes" in audit_src

    turn_src = generate_turntable_script("/workspace/poncho/poncho.blend", "/workspace/poncho/out.mp4", frames=48)
    assert "OPENIMAGEDENOISE" in turn_src
    assert "libx264" in turn_src
    assert "TURNTABLE_FRAME_OK" in turn_src

    reg = WorkloadRegistry()
    names = {w.name for w in reg.list_workloads()}
    assert "blender-render-optix" in names
    assert "blender-turntable-360" in names


def test_compose_showcase_sheet_and_cli_help(tmp_path):
    pytest.importorskip("PIL")
    from PIL import Image

    rdir = tmp_path / "renders"
    rdir.mkdir()
    Image.new("RGB", (120, 160), (140, 80, 40)).save(rdir / "cam_front.png")
    Image.new("RGB", (120, 120), (40, 30, 25)).save(rdir / "closeup_1_hood.png")

    out_jpg = tmp_path / "sheet.jpg"
    res = compose_showcase_sheet(str(rdir), str(out_jpg), title="TEST SHEET")
    assert os.path.isfile(res)
    assert out_jpg.stat().st_size > 1000

    runner = CliRunner()
    for sub in (["3d", "--help"], ["3d", "render", "--help"], ["3d", "inspect", "--help"], ["job", "wait", "--help"], ["run", "--help"]):
        r = runner.invoke(cli, sub)
        assert r.exit_code == 0, r.output


def test_mcp_includes_new_job_and_3d_tools():
    srv = MoLabMCPServer()
    tools = {t["name"] for t in srv.get_tool_definitions()}
    assert {"molab_job_wait", "molab_3d_doctor", "molab_3d_inspect"}.issubset(tools)


def test_execute_background_uses_start_new_session_and_unbuffered():
    from molab_cli.execution import ExecutionResult, RemoteExecutor

    sess = MagicMock()
    sess.notebook_id = "nb_bg_test"
    exec_eng = RemoteExecutor(sess)

    calls = []

    def fake_exec(cmd, workdir=None, env=None, timeout=60.0, retries=1):
        calls.append(cmd)
        if len(calls) == 2:
            # Verify launcher script body contains PYTHONUNBUFFERED=1
            import base64
            b64_part = cmd.split("'")[1]
            decoded = base64.b64decode(b64_part).decode("utf-8")
            assert "PYTHONUNBUFFERED='1'" in decoded or "PYTHONUNBUFFERED=1" in decoded
            return ExecutionResult(cmd, 0, "", "", 0.1)
        if len(calls) == 3:
            assert "start_new_session=True" in cmd
            return ExecutionResult(cmd, 0, "8842\n", "", 0.1)
        return ExecutionResult(cmd, 0, "", "", 0.1)

    with patch.object(exec_eng, "execute", side_effect=fake_exec):
        pid = exec_eng.execute_background("python3 train.py", "/workspace/jobs/j1/run.log", workdir="/workspace")
        assert pid == 8842
        assert len(calls) == 3


def test_job_refresh_race_recheck_avoids_false_137(tmp_path):
    jm = JobManager(db_path=str(tmp_path / "jobs_race.db"))
    with patch("molab_cli.jobs.SandboxSession") as mock_sess_cls, \
         patch("molab_cli.jobs.RemoteExecutor") as mock_exec_cls:
        sess_inst = MagicMock()
        sess_inst.sandbox_id = "sb-race"
        mock_sess_cls.return_value = sess_inst

        exec_inst = MagicMock()
        exec_inst.execute_background.return_value = 777
        mock_exec_cls.return_value = exec_inst

        job = jm.submit_job("nb_race", "echo fast")

        # 1st [ -f exit_code ] -> "0", is_process_running -> False, 2nd race recheck [ -f exit_code ] -> "1", cat -> "0"
        outputs = iter(["0", "1", "0"])

        def fake_ex(cmd, timeout=8.0):
            r = MagicMock()
            r.stdout = next(outputs, "0")
            return r

        exec_inst.execute.side_effect = fake_ex
        exec_inst.is_process_running.return_value = False

        refreshed = jm.refresh_job_status(job["id"])
        assert refreshed["status"] == "COMPLETED"
        assert refreshed["exit_code"] == 0


def test_sandbox_execute_retries_stale_cache_on_ws_error():
    from websockets.exceptions import WebSocketException

    sess = SandboxSession("nb_retry_ws")
    sess.sandbox_id = "sb-stale"
    sess.auth_token = "tok-stale"
    sess._resolved = True

    attempts = {"n": 0}

    async def fake_async_exec(cmd, timeout):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise WebSocketException("stale pod")
        return "OK_AFTER_REFRESH"

    def fake_resolve(force_refresh=False):
        if force_refresh:
            sess.sandbox_id = "sb-fresh"

    with patch.object(sess, "_async_execute", side_effect=fake_async_exec), \
         patch.object(sess, "resolve", side_effect=fake_resolve) as mock_res:
        out = sess.execute_command("echo hi")
        assert out == "OK_AFTER_REFRESH"
        mock_res.assert_any_call(force_refresh=True)


def test_sync_prunes_excluded_subdirs(tmp_path):
    from molab_cli.transfer import TransferManager

    (tmp_path / "src.py").write_text("x = 1", encoding="utf-8")
    (tmp_path / "renders_draft").mkdir()
    (tmp_path / "renders_draft" / "big.png").write_bytes(b"PNGDATA" * 100)
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "src.cpython-312.pyc").write_bytes(b"PYC")

    tm = TransferManager(MagicMock())
    manifest = tm.build_local_manifest(str(tmp_path), exclude=["__pycache__/*", "renders_*/*", "*.pyc"])
    assert "src.py" in manifest
    assert not any("renders_draft" in k or "__pycache__" in k for k in manifest)



def test_execution_zombie_safe_is_process_running_and_pgid_kill():
    from molab_cli.execution import ExecutionResult, RemoteExecutor

    sess = MagicMock()
    eng = RemoteExecutor(sess)

    with patch.object(eng, "execute", return_value=ExecutionResult("ps", 0, "0", "", 0.05)) as mock_ex:
        assert eng.is_process_running(4242) is False
        assert "ps -p 4242 -o stat=" in mock_ex.call_args[0][0]
        assert "Z*|z*" in mock_ex.call_args[0][0]

    with patch.object(eng, "execute", return_value=ExecutionResult("kill", 0, "1", "", 0.05)) as mock_ex:
        assert eng.kill_process(4242, signal=15) is True
        assert "kill -15 -4242" in mock_ex.call_args[0][0]


def test_refresh_and_cancel_reconcile_http_exit_code_without_false_cancel_failed(tmp_path):
    jm = JobManager(db_path=str(tmp_path / "jobs_http_exit.db"))
    real_sess = SandboxSession("nb_http_exit")
    real_sess.sandbox_id = "sb-http"
    real_sess.auth_token = "tok"
    real_sess._resolved = True

    with patch("molab_cli.jobs.SandboxSession", return_value=real_sess), \
         patch("molab_cli.jobs.RemoteExecutor") as mock_exec_cls:
        exec_inst = MagicMock()
        exec_inst.execute_background.return_value = 9191
        mock_exec_cls.return_value = exec_inst

        job = jm.submit_job("nb_http_exit", "echo done")

        with patch.object(real_sess, "read_file_http", return_value="0\n"):
            # Even if cancel is invoked after process already exited, it must reconcile COMPLETED (not CANCEL_FAILED!)
            res = jm.cancel_job(job["id"])
            assert res["status"] == "COMPLETED"
            assert res["exit_code"] == 0
            exec_inst.kill_process.assert_not_called()


def test_transfer_remote_manifest_pruning_and_tar_batch_sync(tmp_path):
    import base64
    from molab_cli.transfer import TransferManager

    (tmp_path / "a.py").write_text("print('a')", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.py").write_text("print('b')", encoding="utf-8")

    sess = SandboxSession("nb_sync_tar")
    sess.sandbox_id = "sb-tar"
    sess.auth_token = "tok-tar"
    sess._resolved = True
    tm = TransferManager(sess)

    cmds = []

    def fake_exec(cmd, timeout=30.0):
        cmds.append(cmd)
        if "base64 -d | python3" in cmd:
            b64_part = cmd.split()[1]
            decoded = base64.b64decode(b64_part).decode("utf-8")
            assert "do_hash = False" in decoded or "fnmatch.fnmatch" in decoded
            return "___MANIFEST___" + json.dumps({})
        return ""

    curl_calls = []

    def fake_run(cmd, **kwargs):
        curl_calls.append(cmd)
        r = MagicMock()
        r.returncode = 0
        r.stderr = ""
        return r

    # Verify build_remote_manifest embeds exclude + hash_files=False
    with patch.object(sess, "execute_command", side_effect=fake_exec):
        res_m = tm.build_remote_manifest("/workspace/proj", exclude=["renders_*/*"], hash_files=False)
        assert res_m == {}

    cmds.clear()
    with patch.object(sess, "execute_command", side_effect=fake_exec), \
         patch("subprocess.run", side_effect=fake_run):
        res = tm.sync_dir(str(tmp_path), "/workspace/proj", batch_tar=True)
        assert res["to_upload_count"] == 2
        assert len(curl_calls) == 1  # Both files uploaded in 1 tar HTTP POST!
        assert any("tar -xzf /tmp/_sync_" in c for c in cmds)


def test_studio3d_clay_convert_init_and_reference_sheet(tmp_path):
    pytest.importorskip("PIL")
    from PIL import Image
    from molab_cli.studio3d import (
        build_asset_convert_script,
        build_studio_render_script,
        compose_showcase_sheet,
        init_3d_project,
    )

    clay_src = build_studio_render_script("/workspace/model.glb", "/workspace/out", mode="clay", samples=24)
    assert "Studio_Clay_LookDev" in clay_src
    assert "Pointiness" in clay_src
    assert "OPENIMAGEDENOISE" in clay_src

    conv_src = build_asset_convert_script(
        "/workspace/in.blend",
        "/workspace/out.glb",
        decimate_ratio=0.5,
        center_ground=True,
        recalc_normals=True,
    )
    assert "AutoDecimate" in conv_src
    assert "normals_make_consistent" in conv_src
    assert "export_scene.gltf" in conv_src

    proj_res = init_3d_project(str(tmp_path / "my_prop"))
    assert os.path.isfile(tmp_path / "my_prop" / "build_scene.py")
    assert "MOLAB_3D_MODE" in (tmp_path / "my_prop" / "build_scene.py").read_text(encoding="utf-8")
    assert len(proj_res["files"]) == 2

    ref = tmp_path / "ref.jpg"
    Image.new("RGB", (100, 120), (80, 60, 40)).save(ref)
    rdir = tmp_path / "renders"
    rdir.mkdir()
    Image.new("RGB", (120, 150), (120, 80, 50)).save(rdir / "cam_front.png")
    sheet_path = compose_showcase_sheet(str(rdir), str(tmp_path / "cmp_sheet.jpg"), reference_image=str(ref))
    assert os.path.isfile(sheet_path)


def test_studio_subcommands_mcp_and_workloads_parity():
    srv = MoLabMCPServer()
    tools = {t["name"] for t in srv.get_tool_definitions()}
    assert {"molab_job_wait", "molab_3d_doctor", "molab_3d_inspect", "molab_3d_render", "molab_3d_convert"}.issubset(tools)

    reg = WorkloadRegistry()
    w_conv = reg.get("blender-convert-3d")
    assert w_conv is not None
    cmd = w_conv.command_builder({"input_asset": "/workspace/a.blend", "output_asset": "/workspace/a.glb", "decimate": 0.4})
    assert "blender" in cmd

    runner = CliRunner()
    for sub in (
        ["3d", "init", "--help"],
        ["3d", "convert", "--help"],
        ["3d", "video", "--help"],
        ["3d", "video", "info", "--help"],
        ["3d", "video", "encode", "--help"],
        ["job", "list", "--help"],
    ):
        r = runner.invoke(cli, sub)
        assert r.exit_code == 0, r.output
