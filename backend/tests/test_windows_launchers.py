from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_windows_batch_launchers_use_crlf_line_endings() -> None:
    for filename in ("啟動敘事工坊.bat", "停止敘事工坊.bat"):
        content = (PROJECT_ROOT / filename).read_bytes()
        assert b"\r\n" in content
        assert b"\n" not in content.replace(b"\r\n", b"")


def test_start_launcher_keeps_the_window_open_on_failure() -> None:
    content = (PROJECT_ROOT / "啟動敘事工坊.bat").read_text(encoding="utf-8")
    assert "launcher-error.log" in content
    assert "pause" in content.lower()


def test_start_launcher_opens_the_desktop_shell_instead_of_a_browser() -> None:
    content = (PROJECT_ROOT / "啟動敘事工坊.ps1").read_text(encoding="utf-8-sig")
    assert "'-m','backend.desktop'" in content
    assert "pythonw.exe" in content
    assert "Start-Process 'http" not in content


def test_installer_removes_stale_frontend_assets_before_overwriting() -> None:
    content = (PROJECT_ROOT / "packaging" / "ArcADVtools.iss").read_text(encoding="utf-8-sig")

    assert "[InstallDelete]" in content
    assert 'Name: "{app}\\_internal\\frontend\\dist\\app-static"' in content
