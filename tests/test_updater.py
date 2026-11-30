"""Unit and UI tests for src/updater.py, get_app_dir(), and SettingsDialog update controls."""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import stat
import sys
import tarfile
from unittest.mock import MagicMock, patch
import urllib.error

import pytest
from PySide6.QtWidgets import QApplication

from src.config import AppConfig, get_app_dir
from src.ui.settings_dlg import SettingsDialog
from src.updater import (
    CHECKSUMS_ASSET_NAME,
    LINUX_ASSET_NAME,
    WINDOWS_ASSET_NAME,
    UpdateError,
    UpdateInfo,
    _clean_subprocess_env,
    _safe_extract_tar_gz,
    apply_linux_update,
    can_self_update,
    check_for_update,
    is_newer_version,
    is_safe_github_url,
    parse_sha256_sums,
    parse_version,
    perform_update,
    prepare_and_apply_windows_update,
    verify_file_sha256,
)


def _ensure_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _create_tar_gz(dest: Path, entries: dict[str, bytes], symlink_name: str | None = None) -> None:
    with tarfile.open(dest, "w:gz") as tf:
        for rel_path, content in entries.items():
            ti = tarfile.TarInfo(name=rel_path)
            ti.size = len(content)
            ti.mode = 0o644
            tf.addfile(ti, io.BytesIO(content))
        if symlink_name:
            sym = tarfile.TarInfo(name=symlink_name)
            sym.type = tarfile.SYMTYPE
            sym.linkname = "/etc/passwd"
            tf.addfile(sym)


def test_parse_version_and_is_newer() -> None:
    assert parse_version("1.0.1") == (1, 0, 1)
    assert parse_version("v1.2.3") == (1, 2, 3)
    assert parse_version("V2.0") == (2, 0)
    assert parse_version("v1.2.3-rc1+build5") == (1, 2, 3)
    with pytest.raises(ValueError):
        parse_version("")
    with pytest.raises(ValueError):
        parse_version("v1.a.0")

    assert is_newer_version("v1.1.0", "1.0.1")
    assert is_newer_version("1.2", "1.1.9")
    assert not is_newer_version("v1.0.1", "1.0.1")
    assert not is_newer_version("v1.0.0", "1.0.1")


def test_safe_github_urls() -> None:
    assert is_safe_github_url("https://api.github.com/repos/WhiteSephi/system-box/releases/latest")
    assert is_safe_github_url("https://github.com/WhiteSephi/system-box/releases/download/v1.1.0/SystemBox.exe")
    assert is_safe_github_url("https://objects.githubusercontent.com/github-production-release-asset/123")
    assert is_safe_github_url("https://release-assets.githubusercontent.com/some-file")

    assert not is_safe_github_url("http://github.com/WhiteSephi/system-box")
    assert not is_safe_github_url("https://evil-github.com/SystemBox.exe")
    assert not is_safe_github_url("https://github.com.attacker.tld/file")
    assert not is_safe_github_url("file:///C:/SystemBox.exe")
    assert not is_safe_github_url("")


def test_parse_sha256_sums_and_verify(tmp_path: Path) -> None:
    sample_file = tmp_path / "SystemBox.exe"
    payload = b"systembox-binary-payload"
    sample_file.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()

    sums_text = (
        f"{digest}  dist/SystemBox.exe\n"
        f"{'0' * 64} *SystemBox-linux-src.tar.gz\n"
        "invalid-line\n"
    )
    parsed = parse_sha256_sums(sums_text)
    assert parsed["SystemBox.exe"] == digest
    assert parsed["SystemBox-linux-src.tar.gz"] == "0" * 64

    assert verify_file_sha256(sample_file, digest.upper())
    assert not verify_file_sha256(sample_file, "f" * 64)
    assert not verify_file_sha256(sample_file, "short")


def test_can_self_update_checks(tmp_path: Path) -> None:
    git_dir = tmp_path / "repo"
    (git_dir / ".git").mkdir(parents=True)
    allowed, reason = can_self_update(app_dir=git_dir, platform_name="win32", is_frozen=True)
    assert not allowed
    assert ".git" in reason

    standalone = tmp_path / "standalone"
    standalone.mkdir()
    allowed_unfrozen, reason_unfrozen = can_self_update(
        app_dir=standalone, platform_name="win32", is_frozen=False
    )
    assert not allowed_unfrozen
    assert "SystemBox.exe" in reason_unfrozen

    allowed_win, _ = can_self_update(app_dir=standalone, platform_name="win32", is_frozen=True)
    allowed_lin, _ = can_self_update(app_dir=standalone, platform_name="linux", is_frozen=False)
    assert allowed_win
    assert allowed_lin


def test_check_for_update_windows_linux_and_rate_limit() -> None:
    release_payload = {
        "tag_name": "v1.2.0",
        "html_url": "https://github.com/WhiteSephi/system-box/releases/tag/v1.2.0",
        "body": "Release notes",
        "assets": [
            {
                "name": WINDOWS_ASSET_NAME,
                "browser_download_url": "https://github.com/WhiteSephi/system-box/releases/download/v1.2.0/SystemBox.exe",
            },
            {
                "name": LINUX_ASSET_NAME,
                "browser_download_url": "https://github.com/WhiteSephi/system-box/releases/download/v1.2.0/SystemBox-linux-src.tar.gz",
            },
            {
                "name": CHECKSUMS_ASSET_NAME,
                "browser_download_url": "https://github.com/WhiteSephi/system-box/releases/download/v1.2.0/SHA256SUMS.txt",
            },
        ],
    }

    resp = MagicMock()
    resp.geturl.return_value = "https://api.github.com/repos/WhiteSephi/system-box/releases/latest"
    resp.read.return_value = json.dumps(release_payload).encode("utf-8")
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False

    with patch("urllib.request.urlopen", return_value=resp):
        win_info = check_for_update("1.1.0", platform_name="win32")
        assert win_info.is_update_available
        assert win_info.latest_version == "1.2.0"
        assert win_info.asset_name == WINDOWS_ASSET_NAME
        assert win_info.asset_url.endswith(WINDOWS_ASSET_NAME)

        lin_info = check_for_update("1.2.0", platform_name="linux")
        assert not lin_info.is_update_available
        assert lin_info.asset_name == LINUX_ASSET_NAME
        assert lin_info.asset_url.endswith(LINUX_ASSET_NAME)

    http_err = urllib.error.HTTPError(
        url="https://api.github.com/repos/WhiteSephi/system-box/releases/latest",
        code=403,
        msg="Forbidden",
        hdrs=None,  # type: ignore[arg-type]
        fp=None,
    )
    with patch("urllib.request.urlopen", side_effect=http_err):
        with pytest.raises(UpdateError) as ctx:
            check_for_update("1.0.0")
        assert "Ratenlimit" in str(ctx.value)


def test_safe_extract_blocks_traversal_and_symlinks(tmp_path: Path) -> None:
    bad_trav = tmp_path / "trav.tar.gz"
    _create_tar_gz(bad_trav, {"../evil.txt": b"boom"})
    with pytest.raises(UpdateError):
        _safe_extract_tar_gz(bad_trav, tmp_path / "out1")

    bad_sym = tmp_path / "sym.tar.gz"
    _create_tar_gz(bad_sym, {"src/__init__.py": b"__version__='1.1.0'"}, symlink_name="src/link")
    with pytest.raises(UpdateError):
        _safe_extract_tar_gz(bad_sym, tmp_path / "out2")


def test_apply_linux_update_preserves_venv_and_local(tmp_path: Path) -> None:
    app_dir = tmp_path / "app"
    (app_dir / "src").mkdir(parents=True)
    (app_dir / "src" / "__init__.py").write_text('__version__ = "1.0.0"\n', encoding="utf-8")
    (app_dir / "src" / "old_file.py").write_text("# old\n", encoding="utf-8")
    (app_dir / ".venv" / "bin").mkdir(parents=True)
    (app_dir / ".venv" / "bin" / "python").write_text("venv", encoding="utf-8")
    (app_dir / "local").mkdir()
    (app_dir / "local" / "config.json").write_text("{}", encoding="utf-8")

    archive = tmp_path / LINUX_ASSET_NAME
    _create_tar_gz(
        archive,
        {
            "src/__init__.py": b'__version__ = "1.1.0"\n',
            "start_linux.sh": b"#!/usr/bin/env bash\necho ok\n",
        },
    )

    apply_linux_update(archive, app_dir, launch_after=False)

    assert "1.1.0" in (app_dir / "src" / "__init__.py").read_text(encoding="utf-8")
    assert not (app_dir / "src" / "old_file.py").exists()
    assert (app_dir / ".venv" / "bin" / "python").is_file()
    assert (app_dir / "local" / "config.json").is_file()
    assert (app_dir / "start_linux.sh").is_file()
    if os.name != "nt":
        mode = (app_dir / "start_linux.sh").stat().st_mode
        assert bool(mode & stat.S_IXUSR)


def test_prepare_windows_update_creates_new_and_script(tmp_path: Path) -> None:
    dl_exe = tmp_path / "dl.exe"
    dl_exe.write_bytes(b"new-exe")
    target_exe = tmp_path / "SystemBox.exe"
    target_exe.write_bytes(b"old-exe")

    script_path = prepare_and_apply_windows_update(
        dl_exe, target_exe, pid=999999, parent_pid=888888, spawn=False
    )
    try:
        assert script_path.suffix == ".ps1"
        assert target_exe.with_name("SystemBox.exe.new").is_file()
        assert script_path.is_file()
        script_text = script_path.read_text(encoding="utf-8-sig")
        assert "SystemBox.exe.new" in script_text
        assert "999999" in script_text
        assert "888888" in script_text
        assert "Start-Process" in script_text
    finally:
        script_path.unlink(missing_ok=True)


def test_clean_subprocess_env_strips_pyinstaller_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", "C:/temp/app.exe")
    monkeypatch.setenv("_MEIPASS2", "C:/temp/_MEI123")
    monkeypatch.setenv("PYINSTALLER_RESET_ENVIRONMENT", "1")
    monkeypatch.setenv("SYSTEMBOX_TEST_KEEP", "ok")

    cleaned = _clean_subprocess_env()
    assert "_PYI_ARCHIVE_FILE" not in cleaned
    assert "_MEIPASS2" not in cleaned
    assert "PYINSTALLER_RESET_ENVIRONMENT" not in cleaned
    assert cleaned["SYSTEMBOX_TEST_KEEP"] == "ok"


def test_perform_update_fails_closed_on_hash_mismatch(tmp_path: Path) -> None:
    info = UpdateInfo(
        current_version="1.0.0",
        latest_version="1.1.0",
        tag_name="v1.1.0",
        is_update_available=True,
        release_url="https://github.com/WhiteSephi/system-box/releases/tag/v1.1.0",
        release_notes="",
        asset_name=WINDOWS_ASSET_NAME if sys.platform == "win32" else LINUX_ASSET_NAME,
        asset_url="https://github.com/WhiteSephi/system-box/releases/download/v1.1.0/SystemBox.exe",
        checksums_url="https://github.com/WhiteSephi/system-box/releases/download/v1.1.0/SHA256SUMS.txt",
    )

    def _fake_download(url: str, dest: Path, progress_cb=None, timeout=30.0) -> Path:
        if dest.name == CHECKSUMS_ASSET_NAME:
            dest.write_text(f"{'a' * 64}  {info.asset_name}\n", encoding="utf-8")
        else:
            dest.write_bytes(b"tampered-content")
        return dest

    with patch("src.updater.can_self_update", return_value=(True, "")):
        with patch("src.updater.download_file", side_effect=_fake_download):
            with pytest.raises(UpdateError) as ctx:
                perform_update(info, app_dir=tmp_path)
            assert "SHA256" in str(ctx.value)


def test_get_app_dir_unfrozen() -> None:
    app_dir = get_app_dir()
    assert (app_dir / "src" / "__init__.py").is_file()


def test_settings_dialog_update_controls_and_states() -> None:
    _ensure_qapp()
    cfg = AppConfig()
    cfg.save = lambda: None
    dlg = SettingsDialog(cfg, [], lambda: None, disks=[])

    assert hasattr(dlg, "btn_open_app_dir")
    assert hasattr(dlg, "btn_check_update")
    assert hasattr(dlg, "btn_install_update")
    assert hasattr(dlg, "lbl_update_status")
    assert dlg.btn_install_update.isHidden()
    assert dlg.lbl_update_status.isHidden()

    # 1. Up-to-date
    up_to_date = UpdateInfo(
        current_version="1.1.0",
        latest_version="1.1.0",
        tag_name="v1.1.0",
        is_update_available=False,
        release_url="https://github.com/WhiteSephi/system-box/releases/tag/v1.1.0",
        release_notes="",
        asset_name=WINDOWS_ASSET_NAME,
        asset_url="https://github.com/WhiteSephi/system-box/releases/download/v1.1.0/SystemBox.exe",
        checksums_url="https://github.com/WhiteSephi/system-box/releases/download/v1.1.0/SHA256SUMS.txt",
    )
    dlg._on_check_update_finished(up_to_date)
    assert dlg.btn_install_update.isHidden()
    assert not dlg.lbl_update_status.isHidden()
    assert "neuesten Stand" in dlg.lbl_update_status.text()

    # 2. Update available and self-update allowed
    available = UpdateInfo(
        current_version="1.1.0",
        latest_version="1.2.0",
        tag_name="v1.2.0",
        is_update_available=True,
        release_url="https://github.com/WhiteSephi/system-box/releases/tag/v1.2.0",
        release_notes="",
        asset_name=WINDOWS_ASSET_NAME,
        asset_url="https://github.com/WhiteSephi/system-box/releases/download/v1.2.0/SystemBox.exe",
        checksums_url="https://github.com/WhiteSephi/system-box/releases/download/v1.2.0/SHA256SUMS.txt",
    )
    with patch("src.ui.settings_dlg.can_self_update", return_value=(True, "")):
        dlg._on_check_update_finished(available)
    assert not dlg.btn_install_update.isHidden()
    assert dlg.btn_install_update.isEnabled()
    assert "v1.2.0" in dlg.lbl_update_status.text()

    # 3. Update available but self-update blocked (e.g. .git checkout)
    with patch("src.ui.settings_dlg.can_self_update", return_value=(False, "Git-Entwicklerverzeichnis erkannt.")):
        dlg._on_check_update_finished(available)
    assert dlg.btn_install_update.isHidden()
    assert "Git-Entwicklerverzeichnis" in dlg.lbl_update_status.text()

    dlg.close()
