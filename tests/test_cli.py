"""
Unit tests for Click CLI commands and help flags.
"""

from click.testing import CliRunner
import pytest
from molab_cli import __version__
from molab_cli.cli import cli


def test_cli_version():
    runner = CliRunner()
    result = runner.invoke(cli, ["--version"])
    assert result.exit_code == 0
    assert "molab" in result.output
    assert __version__ in result.output


def test_cli_help():
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "molab" in result.output
    assert "list" in result.output
    assert "create" in result.output
    assert "compute" in result.output
    assert "shell" in result.output
    assert "chat" in result.output
    assert "forward" in result.output


def test_cli_subcommand_helps():
    runner = CliRunner()
    for sub in ["list", "create", "compute", "shell", "exec", "gpu", "chat", "forward", "push", "pull", "install", "stop", "clone", "rename", "delete", "status", "login", "ui", "web", "dashboard", "free", "generate", "import"]:
        result = runner.invoke(cli, [sub, "--help"])
        assert result.exit_code == 0, f"Command {sub} --help failed: {result.output}"


def test_cli_json_flags():
    from unittest.mock import patch
    runner = CliRunner()
    
    with patch("molab_cli.commands.system.inspect_auth_status", return_value={"authenticated": True, "user_email": "test@marimo.io"}):
        res = runner.invoke(cli, ["status", "--json"])
        assert res.exit_code == 0
        assert '"authenticated": true' in res.output

    with patch("molab_cli.client.MoLabClient.list_notebooks", return_value=[{"id": "nb_1", "title": "Test", "gpu": "rtxp6000", "running": True}]):
        res = runner.invoke(cli, ["list", "--json"])
        assert res.exit_code == 0
        assert '"nb_1"' in res.output


def test_theme_render_status_bar():
    from molab_cli.theme import render_banner, render_error_card, render_status_bar
    render_banner()
    render_status_bar({"authenticated": True, "user_email": "test@example.com"}, running_pods_count=1)
    render_status_bar({"authenticated": True, "user_email": "test@example.com"}, running_count=2)
    render_status_bar({"authenticated": False})
    render_error_card("Test Error", "Test Message", hint="Test Hint")


def test_cli_unauthenticated():
    from unittest.mock import patch
    runner = CliRunner()
    with patch("molab_cli.config.load_config", return_value={}):
        res = runner.invoke(cli, ["status"])
        assert res.exit_code == 0
        assert "Authentication Inactive" in res.output or "molab login" in res.output

        res_json = runner.invoke(cli, ["status", "--json"])
        assert res_json.exit_code == 0
        assert '"authenticated": false' in res_json.output


def test_exec_missing_command_validation():
    runner = CliRunner()
    res = runner.invoke(cli, ["exec", "nb_test_123"])
    assert res.exit_code == 1
    assert "Missing command to execute on pod" in res.output


def test_install_missing_packages_validation():
    runner = CliRunner()
    res = runner.invoke(cli, ["install", "nb_test_123"])
    assert res.exit_code == 1
    assert "No packages specified to install on pod" in res.output


def test_tui_non_tty_exit():
    from unittest.mock import patch
    runner = CliRunner()
    with patch("sys.stdin.isatty", return_value=False):
        res = runner.invoke(cli, ["ui"])
        assert res.exit_code == 0
        assert "requires an interactive terminal" in res.output


def test_cli_annotations_resolve():
    import inspect
    from molab_cli.cli import cmd_chat
    assert cmd_chat.callback is not None
    ann = inspect.get_annotations(cmd_chat.callback)
    assert "extra_args" in ann


def test_cli_credentials_active():
    from unittest.mock import patch
    runner = CliRunner()
    mock_tunnel = {
        "pid": 9999,
        "port": 8000,
        "public_url": "https://test-tunnel.trycloudflare.com",
        "openai_base_url": "https://test-tunnel.trycloudflare.com/v1",
        "anthropic_base_url": "https://test-tunnel.trycloudflare.com",
        "api_key": "sk-molab-test-key",
        "model": "qwen2.5-coder-32b-abliterated",
        "pod_id": "nb_test_pod",
        "hardware": "NVIDIA Blackwell",
    }
    with patch("molab_cli.tunnel.PublicTunnelManager.get_active_tunnel", return_value=mock_tunnel):
        # Default card render
        res = runner.invoke(cli, ["credentials"])
        assert res.exit_code == 0
        assert "https://test-tunnel.trycloudflare.com/v1" in res.output

        # Creds shortcut alias
        res_alias = runner.invoke(cli, ["creds"])
        assert res_alias.exit_code == 0
        assert "https://test-tunnel.trycloudflare.com/v1" in res_alias.output

        # Export flag
        res_exp = runner.invoke(cli, ["creds", "-e"])
        assert res_exp.exit_code == 0
        assert 'export OPENAI_BASE_URL="https://test-tunnel.trycloudflare.com/v1"' in res_exp.output
        assert 'export OPENAI_API_KEY="sk-molab-test-key"' in res_exp.output

        # JSON flag
        res_json = runner.invoke(cli, ["creds", "-j"])
        assert res_json.exit_code == 0
        assert '"public_url": "https://test-tunnel.trycloudflare.com"' in res_json.output


def test_cli_credentials_offline():
    from unittest.mock import patch
    runner = CliRunner()
    with patch("molab_cli.tunnel.PublicTunnelManager.get_active_tunnel", return_value=None), \
         patch("urllib.request.urlopen", side_effect=Exception("Connection refused")):
        res = runner.invoke(cli, ["credentials", "-j"])
        assert res.exit_code == 0
        assert '"status": "offline"' in res.output


def test_cli_generate_command():
    from unittest.mock import patch
    runner = CliRunner()
    with patch("molab_cli.client.MoLabClient.generate_with_ai", return_value="nb_gen123"), \
         patch("molab_cli.client.MoLabClient.update_compute", return_value={"success": True}):
        res = runner.invoke(cli, ["generate", "Build a neural network classifier", "--title", "NN Classifier"])
        assert res.exit_code == 0
        assert "nb_gen123" in res.output
        assert "AI Notebook Generated Successfully!" in res.output


def test_cli_import_command():
    from unittest.mock import patch
    runner = CliRunner()
    with patch("molab_cli.client.MoLabClient.import_from_url", return_value="nb_imp456"), \
         patch("molab_cli.client.MoLabClient.update_compute", return_value={"success": True}):
        res = runner.invoke(cli, ["import", "https://github.com/user/repo/blob/main/model.py", "--title", "Model Import"])
        assert res.exit_code == 0
        assert "nb_imp456" in res.output
        assert "Notebook Imported Successfully!" in res.output



