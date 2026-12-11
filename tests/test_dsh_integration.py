from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from lightworker import __version__, dsh_integration as dsh
from lightworker.config import Config


def _snapshot(root: Path) -> dict[str, bytes]:
    if not root.is_dir():
        return {}
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"), key=lambda item: item.as_posix())
        if path.is_file()
    }


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_HOME", str(tmp_path / "dsh home"))
    monkeypatch.delenv("DSH_PROFILE_DIR", raising=False)
    monkeypatch.setattr(dsh, "dsh_cli_path", lambda command: None)
    dsh._VERSION_CACHE.clear()
    return Config(home=tmp_path / "state 中文")


def test_prepare_lite_creates_complete_installable_bundle(config):
    result = dsh.prepare_dsh_bundle(config)
    bundle = dsh.dsh_bundle_dir(config)

    assert result["action"] == "created"
    assert result["mode"] == "lite"
    assert Path(result["bundle_path"]) == bundle
    assert result["status"]["bundle_ready"] is True
    assert result["status"]["mcp_mode"] == "lite"
    assert result["status"]["mcp_server_name"] == "lightworker"
    assert result["status"]["installed"] is False
    assert result["status"]["installed_profiles"] == []
    assert result["status"]["config_error"] is None
    assert result["status"]["available"] is False
    assert result["status"]["cli_path"] is None
    assert result["status"]["dsh_home"] == str(dsh.dsh_home())

    manifest = json.loads((bundle / "package.json").read_text(encoding="utf-8"))
    assert manifest["name"] == dsh.DSH_BUNDLE_NAME == "lightworker-dsh-mcp"
    assert manifest["version"] == __version__
    assert manifest["private"] is True
    assert manifest["type"] == "module"
    assert manifest["exports"] == {"./locale/*.json": "./locale/*.json", "./icon": "./icon.svg"}
    assert manifest["files"] == ["cordis.patch.yml", "locale/*.json", "docs", "icon.svg", "README.md", "lobehub-icons.LICENSE.txt"]
    assert manifest["dsh"] == {"bundle": {"patch": "./cordis.patch.yml"}}

    patch = (bundle / "cordis.patch.yml").read_text(encoding="utf-8")
    assert "- insert:" in patch
    assert "id: lightworker-mcp" in patch
    assert "name: '@deepseek-ai/dsh-mcp-client'" in patch
    assert "serverName: lightworker" in patch
    assert "transport: stdio" in patch
    assert "command: '" in patch and sys.executable in patch
    for token in ("'-X'", "'utf8'", "'-m'", "'lightworker'", "'--home'", "'mcp'", "'--lite'"):
        assert token in patch
    assert f"'{config.home}'" in patch
    assert f"cwd: '{config.package_root.parent}'" in patch
    assert "args: [" in patch
    assert "env: {PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8'}" in patch
    assert "startupTimeoutMs: 30000" in patch
    assert "toolCallTimeoutMs: 60000" in patch
    assert "failOnStartupError: true" in patch

    en = json.loads((bundle / "locale/en.json").read_text(encoding="utf-8"))
    zh = json.loads((bundle / "locale/zh.json").read_text(encoding="utf-8"))
    assert en["meta"]["detail"] == "docs/DETAIL.md"
    assert zh["meta"]["detail"] == "docs/DETAIL.md"
    assert en["meta"]["title"] == "LightWorker task bridge"
    assert "LightWorker" in en["meta"]["description"]
    assert "mcp__lightworker__" in en["meta"]["description"]
    assert "LightWorker" in zh["meta"]["title"]
    assert any("\u4e00" <= char <= "\u9fff" for char in zh["meta"]["description"])

    detail = (bundle / "docs/DETAIL.md").read_text(encoding="utf-8")
    for keyword in ("功能", "安装", "验证", "限制", "Add plugin", "mcp__lightworker__", "KEY", "DSH_*"):
        assert keyword in detail
    assert (bundle / "README.md").is_file()

    source_icon = config.package_root / "web" / "deepseek-icon.svg"
    assert source_icon.is_file()
    assert (bundle / "icon.svg").read_bytes() == source_icon.read_bytes()
    assert (bundle / "lobehub-icons.LICENSE.txt").read_bytes() == source_icon.with_name("lobehub-icons.LICENSE.txt").read_bytes()

    for path in bundle.rglob("*"):
        if path.is_file():
            assert not path.read_bytes().startswith(b"\xef\xbb\xbf"), path


def test_mcp_entry_uses_absolute_python_and_explicit_config(config, tmp_path):
    explicit = tmp_path / "custom config.toml"
    config.explicit_config_path = explicit
    entry = dsh.dsh_mcp_entry(config, lite=False)

    assert entry["serverName"] == "lightworker"
    assert entry["transport"] == "stdio"
    assert entry["command"] == sys.executable
    assert entry["cwd"] == str(config.package_root.parent)
    assert entry["env"] == {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    assert entry["startupTimeoutMs"] == 30000
    assert entry["toolCallTimeoutMs"] == 60000
    assert entry["failOnStartupError"] is True
    args = entry["args"]
    assert args[:6] == ["-X", "utf8", "-m", "lightworker", "--home", str(config.home)]
    assert Path(args[args.index("--config") + 1]) == explicit
    assert args[-1] == "mcp"
    assert "--lite" not in args


def test_repeated_prepare_is_byte_identical(config):
    assert dsh.prepare_dsh_bundle(config)["action"] == "created"
    bundle = dsh.dsh_bundle_dir(config)
    before = _snapshot(bundle)
    mtimes = {
        path.relative_to(bundle).as_posix(): path.stat().st_mtime_ns
        for path in bundle.rglob("*")
        if path.is_file()
    }
    result = dsh.prepare_dsh_bundle(config)
    assert result["action"] == "unchanged"
    assert _snapshot(bundle) == before
    assert {
        path.relative_to(bundle).as_posix(): path.stat().st_mtime_ns
        for path in bundle.rglob("*")
        if path.is_file()
    } == mtimes


def test_switch_full_rewrites_patch_and_switches_back(config):
    dsh.prepare_dsh_bundle(config)
    bundle = dsh.dsh_bundle_dir(config)
    lite_patch = (bundle / "cordis.patch.yml").read_bytes()
    lite_manifest = (bundle / "package.json").read_bytes()

    result = dsh.prepare_dsh_bundle(config, lite=False)
    assert result["action"] == "updated"
    assert result["mode"] == "full"
    assert result["status"]["bundle_ready"] is True
    assert result["status"]["mcp_mode"] == "full"
    full_patch = (bundle / "cordis.patch.yml").read_text(encoding="utf-8")
    assert "--lite" not in full_patch
    assert "'mcp'" in full_patch
    assert (bundle / "package.json").read_bytes() == lite_manifest

    back = dsh.prepare_dsh_bundle(config, lite=True)
    assert back["action"] == "updated"
    assert back["status"]["mcp_mode"] == "lite"
    assert (bundle / "cordis.patch.yml").read_bytes() == lite_patch
    assert dsh.prepare_dsh_bundle(config, lite=True)["action"] == "unchanged"


def test_status_detects_installed_bundle_in_dsh_profiles(config):
    home = dsh.dsh_home()
    desktop = home / "profiles" / "desktop"
    desktop.mkdir(parents=True)
    (desktop / "package.json").write_text(
        json.dumps({"dependencies": {dsh.DSH_BUNDLE_NAME: "file:../lightworker-dsh-mcp"}}),
        encoding="utf-8",
    )
    linked = home / "profiles" / "linked"
    (linked / "node_modules" / dsh.DSH_BUNDLE_NAME).mkdir(parents=True)
    # Shared dependencies at the profiles root are not a DSH profile.
    (home / "profiles" / "node_modules").mkdir()

    status = dsh.dsh_status(config)
    assert status["installed"] is True
    assert status["installed_profiles"] == ["desktop", "linked"]
    assert status["config_error"] is None
    assert "插件" in status["install_hint"]
    assert "移除" in status["install_hint"]


def test_remove_deletes_generated_bundle_and_keeps_user_files(config):
    dsh.prepare_dsh_bundle(config)
    bundle = dsh.dsh_bundle_dir(config)
    (bundle.parent / "user-notes.txt").write_text("keep", encoding="utf-8")
    (config.home / "user-file.txt").write_text("keep", encoding="utf-8")

    result = dsh.prepare_dsh_bundle(config, remove=True)
    assert result["action"] == "removed"
    assert result["status"]["bundle_ready"] is False
    assert result["status"]["mcp_mode"] is None
    assert not bundle.exists()
    assert (bundle.parent / "user-notes.txt").read_text(encoding="utf-8") == "keep"
    assert (config.home / "user-file.txt").read_text(encoding="utf-8") == "keep"
    assert dsh.prepare_dsh_bundle(config, remove=True)["action"] == "not_present"


def test_remove_is_blocked_while_bundle_is_installed(config):
    dsh.prepare_dsh_bundle(config)
    bundle = dsh.dsh_bundle_dir(config)
    before = _snapshot(bundle)
    profile = dsh.dsh_home() / "profiles" / "desktop"
    profile.mkdir(parents=True)
    (profile / "package.json").write_text(
        json.dumps({"dependencies": {dsh.DSH_BUNDLE_NAME: __version__}}),
        encoding="utf-8",
    )

    result = dsh.prepare_dsh_bundle(config, remove=True)
    assert result["action"] == "blocked"
    assert result["status"]["installed"] is True
    assert result["status"]["installed_profiles"] == ["desktop"]
    assert bundle.is_dir()
    assert _snapshot(bundle) == before
    assert "插件" in result["status"]["install_hint"]
    assert "移除" in result["status"]["install_hint"]


def test_refuses_to_overwrite_or_remove_a_foreign_directory(config):
    bundle = dsh.dsh_bundle_dir(config)
    bundle.mkdir(parents=True)
    marker = bundle / "keep.txt"
    marker.write_text("user", encoding="utf-8")

    with pytest.raises(ValueError):
        dsh.prepare_dsh_bundle(config)
    assert marker.read_text(encoding="utf-8") == "user"

    result = dsh.prepare_dsh_bundle(config, remove=True)
    assert result["action"] == "blocked"
    assert marker.exists()
    assert "未删除" in result["status"]["install_hint"]


def _assert_protected(config, bundle):
    before = _snapshot(bundle)
    for lite in (True, False):
        with pytest.raises(ValueError):
            dsh.prepare_dsh_bundle(config, lite=lite)
    result = dsh.prepare_dsh_bundle(config, remove=True)
    assert result["action"] == "blocked"
    assert "未删除" in result["status"]["install_hint"]
    assert _snapshot(bundle) == before


@pytest.mark.parametrize("relative", [
    "notes.txt", "docs/notes.txt", "README.md", "locale/en.json", "cordis.patch.yml",
    "lobehub-icons.LICENSE.txt", "icon.svg", "docs/DETAIL.md",
])
def test_preserves_user_additions_and_edits(config, relative):
    dsh.prepare_dsh_bundle(config)
    bundle = dsh.dsh_bundle_dir(config)
    with (bundle / relative).open("ab") as file:
        file.write(b"\nfixture note\n")
    _assert_protected(config, bundle)


def test_checks_empty_directories_and_manifest_contents(config):
    bundle = dsh.dsh_bundle_dir(config)
    bundle.mkdir(parents=True)
    assert dsh.prepare_dsh_bundle(config)["action"] == "created"
    extra = bundle / "docs" / "empty"
    extra.mkdir()
    _assert_protected(config, bundle)
    assert extra.is_dir()
    extra.rmdir()
    manifest = bundle / "package.json"
    payload = json.loads(manifest.read_bytes())
    payload["description"] = "Local fixture description"
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    _assert_protected(config, bundle)


def test_recorded_generation_survives_changed_config(config, tmp_path):
    bundle = dsh.dsh_bundle_dir(config)
    config.explicit_config_path = tmp_path / "first [local] config.toml"
    assert dsh.prepare_dsh_bundle(config)["action"] == "created"
    config.explicit_config_path = tmp_path / "second config.toml"
    result = dsh.prepare_dsh_bundle(config, lite=False)
    assert result["action"] == "updated"
    assert str(config.explicit_config_path) in (bundle / "cordis.patch.yml").read_text("utf-8")
    config.explicit_config_path = None
    assert dsh.prepare_dsh_bundle(config, remove=True)["action"] == "removed"
    assert not bundle.exists()


def test_cli_dsh_lifecycle_with_explicit_config(config, tmp_path, capsys):
    from lightworker.cli import main

    explicit = tmp_path / "explicit config.toml"
    explicit.write_text("[runner]\nmax_concurrency = 2\n", encoding="utf-8")
    base = ["--home", str(config.home), "--config", str(explicit), "mcp-install", "--target", "dsh"]
    for flags, action in [([], "created"), (["--full"], "updated"), (["--remove"], "removed")]:
        assert main([*base, *flags]) == 0
        result = json.loads(capsys.readouterr().out)
        assert result["action"] == action
        if action != "removed":
            patch = Path(result["bundle_path"]) / "cordis.patch.yml"
            assert f"'--config', '{explicit}'" in patch.read_text("utf-8")


@pytest.mark.parametrize("layout", ["licensed", "branded", "fallback"])
@pytest.mark.parametrize("remove", [True, False])
def test_legacy_bundle_without_receipt(config, tmp_path, layout, remove):
    config.explicit_config_path = tmp_path / "explicit config.toml"
    bundle = dsh.dsh_bundle_dir(config)
    files = dsh._bundle_files(config, lite=False)
    if layout != "licensed":
        files.pop("lobehub-icons.LICENSE.txt")
        manifest = json.loads(files["package.json"])
        manifest["files"].remove("lobehub-icons.LICENSE.txt")
        files["package.json"] = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    if layout == "fallback":
        files["icon.svg"] = dsh._FALLBACK_ICON
    for name, content in files.items():
        path = bundle / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    result = dsh.prepare_dsh_bundle(config, remove=remove)
    if remove:
        assert result["action"] == "removed"
        assert not bundle.exists()
    else:
        assert result["action"] == "updated"
        assert result["status"]["mcp_mode"] == "lite"
        assert _snapshot(bundle) == dsh._bundle_files(config, lite=True)


@pytest.mark.parametrize("content", [
    None, b"{", b"\xff", b"[]", b'{"dependencies":null}', b'{"dependencies":{},"dependencies":{}}',
])
def test_unverified_profile_blocks_removal(config, content):
    dsh.prepare_dsh_bundle(config)
    bundle = dsh.dsh_bundle_dir(config)
    before = _snapshot(bundle)
    profile = dsh.dsh_home() / "profiles" / "desktop"
    profile.mkdir(parents=True)
    if content is not None:
        (profile / "package.json").write_bytes(content)
    result = dsh.prepare_dsh_bundle(config, remove=True)
    assert result["action"] == "blocked"
    assert str(profile) in result["status"]["config_error"]
    assert "核验" in result["status"]["install_hint"]
    assert _snapshot(bundle) == before


@pytest.mark.parametrize("method,location", [
    ("iterdir", "profiles"), ("read_text", "profiles/local/package.json"),
    ("lstat", "profiles/local/node_modules"),
])
def test_profile_io_failure_can_be_retried(config, monkeypatch, method, location):
    dsh.prepare_dsh_bundle(config)
    home = dsh.dsh_home()
    profile = home / "profiles" / "local"
    profile.mkdir(parents=True)
    (profile / "package.json").write_bytes(b'{"dependencies":{}}')
    before = _snapshot(dsh.dsh_bundle_dir(config))
    original = getattr(Path, method)

    def unavailable(path, *args, **kwargs):
        if path == home / location:
            raise PermissionError(f"Unreadable fixture: {path}")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, method, unavailable)
        result = dsh.prepare_dsh_bundle(config, remove=True)
        assert result["action"] == "blocked"
        assert "Unreadable fixture" in result["status"]["install_hint"]
        assert _snapshot(dsh.dsh_bundle_dir(config)) == before
    assert dsh.prepare_dsh_bundle(config, remove=True)["action"] == "removed"


def test_checks_explicit_profile_outside_dsh_home(config, tmp_path, monkeypatch):
    profile = tmp_path / "selected profile"
    profile.mkdir()
    monkeypatch.setenv("DSH_PROFILE_DIR", str(profile))
    manifest = profile / "package.json"
    manifest.write_text(json.dumps({"dependencies": {dsh.DSH_BUNDLE_NAME: "1"}}), "utf-8")
    dsh.prepare_dsh_bundle(config)
    result = dsh.prepare_dsh_bundle(config, remove=True)
    assert result["action"] == "blocked"
    assert result["status"]["installed_profiles"] == [profile.name]
    manifest.write_bytes(b"{")
    assert dsh.prepare_dsh_bundle(config, remove=True)["action"] == "blocked"
    manifest.write_bytes(b'{"dependencies":{"other":"1"}}')
    assert dsh.prepare_dsh_bundle(config, remove=True)["action"] == "removed"


def _make_link(link, target, *, directory=False):
    try:
        link.symlink_to(target, target_is_directory=directory)
    except OSError as exc:
        if os.name != "nt" or exc.winerror != 1314:
            raise
        if not directory:
            pytest.skip("Windows has not granted file symlink creation to this process")
        # A real NTFS junction also exercises existing and dangling directory links.
        import _winapi

        missing = not target.exists()
        if missing:
            target.mkdir()
        _winapi.CreateJunction(str(target), str(link))
        if missing:
            target.rmdir()


@pytest.mark.parametrize("directory", [False, True])
def test_preserves_linked_bundle_entries(config, tmp_path, directory):
    dsh.prepare_dsh_bundle(config)
    bundle = dsh.dsh_bundle_dir(config)
    link = bundle / ("docs" if directory else "cordis.patch.yml")
    other = tmp_path / "fixture original"
    link.rename(other)
    _make_link(link, other, directory=directory)
    _assert_protected(config, bundle)
    assert os.readlink(link)
    assert other.exists()


@pytest.mark.parametrize("dangling", [True, False])
def test_linked_bundle_root_is_preserved(config, tmp_path, dangling):
    bundle = dsh.dsh_bundle_dir(config)
    bundle.parent.mkdir(parents=True)
    other = tmp_path / "fixture directory"
    if not dangling:
        other.mkdir()
    _make_link(bundle, other, directory=True)
    _assert_protected(config, bundle)
    assert os.readlink(bundle)
    assert other.exists() == (not dangling)


def test_linked_profile_is_unverified(config, tmp_path):
    dsh.prepare_dsh_bundle(config)
    profiles = dsh.dsh_home() / "profiles"
    profiles.mkdir(parents=True)
    _make_link(profiles / "desktop", tmp_path / "missing profile", directory=True)
    result = dsh.prepare_dsh_bundle(config, remove=True)
    assert result["action"] == "blocked"
    assert "desktop" in result["status"]["config_error"]
    assert dsh.dsh_bundle_dir(config).is_dir()


def test_preserves_hard_link_even_if_bytes_match(config, tmp_path):
    dsh.prepare_dsh_bundle(config)
    bundle = dsh.dsh_bundle_dir(config)
    original = bundle / "README.md"
    linked = tmp_path / "fixture readme"
    linked.hardlink_to(original)
    _assert_protected(config, bundle)
    assert linked.samefile(original)


def test_contended_bundle_lock_preserves_generation(config):
    dsh.prepare_dsh_bundle(config)
    bundle = dsh.dsh_bundle_dir(config)
    before = _snapshot(bundle)
    with dsh._lock_for(bundle):
        with pytest.raises(ValueError, match="Another LightWorker"):
            dsh.prepare_dsh_bundle(config, lite=False)
        result = dsh.prepare_dsh_bundle(config, remove=True)
        assert result["action"] == "blocked"
        assert "retry" in result["status"]["install_hint"]
    assert _snapshot(bundle) == before
    assert dsh.prepare_dsh_bundle(config, remove=True)["action"] == "removed"


def test_failed_publish_restores_previous_generation(config, monkeypatch):
    dsh.prepare_dsh_bundle(config)
    bundle = dsh.dsh_bundle_dir(config)
    before = _snapshot(bundle.parent)
    rename = Path.rename

    def unavailable(path, target):
        if target == bundle and path.name == "new":
            raise PermissionError("Fixture directory busy")
        return rename(path, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", unavailable)
        with pytest.raises(ValueError, match="Fixture directory busy"):
            dsh.prepare_dsh_bundle(config, lite=False)
    assert _snapshot(bundle.parent) == before
    assert dsh.prepare_dsh_bundle(config, lite=False)["action"] == "updated"


@pytest.mark.parametrize("remove", [False, True])
def test_rechecks_contents_during_directory_swap(config, monkeypatch, remove):
    dsh.prepare_dsh_bundle(config)
    bundle = dsh.dsh_bundle_dir(config)
    expected = _snapshot(bundle)
    expected["notes.txt"] = b"concurrent fixture note"
    rename = Path.rename

    def add_note(path, target):
        if path == bundle:
            (path / "notes.txt").write_bytes(expected["notes.txt"])
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", add_note)
    if remove:
        assert dsh.prepare_dsh_bundle(config, remove=True)["action"] == "blocked"
    else:
        with pytest.raises(ValueError, match="notes.txt"):
            dsh.prepare_dsh_bundle(config, lite=False)
    assert _snapshot(bundle) == expected


def test_rechecks_profiles_immediately_before_removal(config, monkeypatch):
    dsh.prepare_dsh_bundle(config)
    bundle = dsh.dsh_bundle_dir(config)
    before = _snapshot(bundle)
    profile = dsh.dsh_home() / "profiles" / "desktop"
    rename = Path.rename

    def new_profile(path, target):
        if path == bundle:
            profile.mkdir(parents=True)
            (profile / "package.json").write_bytes(b"{")
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", new_profile)
    result = dsh.prepare_dsh_bundle(config, remove=True)
    assert result["action"] == "blocked"
    assert "desktop" in result["status"]["install_hint"]
    assert _snapshot(bundle) == before


def test_retains_late_note_during_cleanup(config, monkeypatch):
    dsh.prepare_dsh_bundle(config)
    bundle = dsh.dsh_bundle_dir(config)
    discard = dsh._discard_verified

    def leave_note(root, hashes):
        (root / "local note.txt").write_bytes(b"keep this fixture")
        return discard(root, hashes)

    monkeypatch.setattr(dsh, "_discard_verified", leave_note)
    result = dsh.prepare_dsh_bundle(config, remove=True)
    assert result["action"] == "blocked"
    assert str(bundle) in result["status"]["install_hint"]
    assert (bundle / "local note.txt").read_bytes() == b"keep this fixture"


def test_bundle_override_keeps_default_location_untouched(config, tmp_path):
    custom = tmp_path / "custom bundle"
    result = dsh.prepare_dsh_bundle(config, bundle_override=custom)
    assert result["action"] == "created"
    assert Path(result["bundle_path"]) == custom
    assert (custom / "package.json").is_file()
    assert not dsh.dsh_bundle_dir(config).exists()

    status = dsh.dsh_status(config, bundle_override=custom)
    assert status["bundle_ready"] is True
    assert status["bundle_path"] == str(custom)
    assert status["mcp_mode"] == "lite"
    assert dsh.dsh_status(config)["bundle_ready"] is False


def test_prepare_uses_fallback_icon_when_brand_asset_is_missing(config, tmp_path, monkeypatch):
    fake_root = tmp_path / "fake package"
    fake_root.mkdir()
    monkeypatch.setattr(Config, "package_root", property(lambda self: fake_root))
    result = dsh.prepare_dsh_bundle(config)
    assert result["action"] == "created"
    icon = (dsh.dsh_bundle_dir(config) / "icon.svg").read_bytes()
    assert icon.startswith(b"<svg")
    assert b"LightWorker" in icon


def test_dsh_home_honors_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_HOME", str(tmp_path / "custom dsh"))
    assert dsh.dsh_home() == tmp_path / "custom dsh"


@pytest.mark.skipif(sys.platform != "win32", reason="requires the Windows npm .cmd shim layout")
def test_cmd_cli_prefix_resolves_node_and_entrypoint(tmp_path, monkeypatch):
    npm = tmp_path / "npm"
    script = npm / "node_modules" / "@deepseek-ai" / "dsh" / "lib" / "bin.js"
    script.parent.mkdir(parents=True)
    script.write_text("", encoding="utf-8")
    (npm / "node.exe").write_bytes(b"")
    shim = npm / "dsh.cmd"
    shim.write_bytes(b"@echo off\n")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(dsh, "resolve_executable", lambda command: None)

    assert dsh.dsh_cli_path("dsh") == str(shim)
    assert dsh.dsh_cli_prefix("dsh") == [str(npm / "node.exe"), str(script)]


def test_cli_version_parses_dsh_output_and_fails_softly(monkeypatch):
    monkeypatch.setattr(dsh, "dsh_cli_prefix", lambda command: ["dsh"])
    calls = []

    class Result:
        returncode = 0
        stdout = "0.2.2-rc.5\n"
        stderr = ""

    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        return Result()

    monkeypatch.setattr(dsh.subprocess, "run", run)
    assert dsh.dsh_cli_version("dsh") == "0.2.2-rc.5"
    assert calls[0][0] == ["dsh", "--version"]
    assert calls[0][1]["timeout"] == 3.5
    assert calls[0][1]["check"] is False

    def timeout(argv, **kwargs):
        raise subprocess.TimeoutExpired("dsh", 3.5)

    monkeypatch.setattr(dsh.subprocess, "run", timeout)
    assert dsh.dsh_cli_version("dsh") is None


def test_status_never_probes_a_version_without_a_cli(config, monkeypatch):
    calls = []
    monkeypatch.setattr(dsh, "dsh_cli_version", lambda command: calls.append(command))
    status = dsh.dsh_status(config)
    assert calls == []
    assert status["cli_version"] is None
    assert status["installed_profiles"] == []
    assert "生成" in status["install_hint"]


def test_status_reuses_and_expires_the_cli_version_probe(config, monkeypatch):
    monkeypatch.setattr(dsh, "dsh_cli_path", lambda command: r"C:\tools\dsh.cmd")
    calls = []
    monkeypatch.setattr(dsh, "dsh_cli_version", lambda command: calls.append(command) or "0.2.2-rc.5")
    dsh._VERSION_CACHE.clear()

    assert dsh.dsh_status(config)["cli_version"] == "0.2.2-rc.5"
    assert dsh.dsh_status(config)["cli_version"] == "0.2.2-rc.5"
    assert calls == ["dsh"]

    dsh._VERSION_CACHE.clear()
    monkeypatch.setattr(dsh, "dsh_cli_version", lambda command: "0.2.3")
    assert dsh.dsh_status(config)["cli_version"] == "0.2.3"


def test_credential_status_reports_presence_without_values(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_HOME", str(tmp_path / "dsh home"))
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    status = dsh.dsh_credential_status()
    assert status["logged_in"] is False
    assert status["api_key_env"] is False
    assert status["api_key_in_env_file"] is False

    monkeypatch.setenv("DEEPSEEK_API_KEY", "env-secret")
    status = dsh.dsh_credential_status()
    assert status["logged_in"] is True
    assert status["api_key_env"] is True
    assert "env-secret" not in repr(status)

    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    env_file = dsh.dsh_home() / ".env"
    env_file.parent.mkdir(parents=True, exist_ok=True)
    env_file.write_text(
        "# generated by a deployment script\nexport DEEPSEEK_API_KEY='file-secret'\n",
        encoding="utf-8",
    )
    status = dsh.dsh_credential_status()
    assert status["logged_in"] is True
    assert status["api_key_in_env_file"] is True
    assert "file-secret" not in repr(status)
