from pathlib import Path

from ncm_taskbar_lyrics.models import MediaSnapshot
from ncm_taskbar_lyrics.netease_detect import (
    official_netease_present,
    probe_official_netease,
    reset_detect_cache,
)
from ncm_taskbar_lyrics.playback import (
    PlaybackModel,
    chip_should_show,
    follows_netease_lifetime,
    visible_app_should_quit,
)
from ncm_taskbar_lyrics.store import Settings, load_settings, save_settings
from ncm_taskbar_lyrics.watcher import (
    clear_visible_app_starting,
    helper_should_keep_running,
    helper_should_launch,
    main_app_seems_running,
    mark_visible_app_starting,
    startup_in_progress,
    watch_step,
)
from ncm_taskbar_lyrics.win_shell import (
    STARTUP_LINK_NAME,
    apply_startup_from_settings,
    launch_command_parts,
    project_root,
    startup_entry_wanted,
    startup_link_path,
    startup_mode,
    sync_startup_entry,
)


def test_official_client_detected_by_window_or_process():
    assert official_netease_present(orpheus_hwnd=0, process_ids=()) is False
    assert official_netease_present(orpheus_hwnd=0, process_ids=[0]) is False
    assert official_netease_present(orpheus_hwnd=123, process_ids=()) is True
    assert official_netease_present(orpheus_hwnd=0, process_ids=[456]) is True
    assert official_netease_present(orpheus_hwnd=1, process_ids=[2]) is True


def test_probe_uses_injected_lookups_and_tolerates_errors():
    assert probe_official_netease(
        find_orpheus_hwnd=lambda: 0,
        list_process_ids=lambda: [],
    ) is False
    assert probe_official_netease(
        find_orpheus_hwnd=lambda: 99,
        list_process_ids=lambda: [],
    ) is True
    assert probe_official_netease(
        find_orpheus_hwnd=lambda: 0,
        list_process_ids=lambda: [1000],
    ) is True

    def boom_window():
        raise RuntimeError("no desktop")

    def boom_process():
        raise RuntimeError("no snapshot")

    assert probe_official_netease(
        find_orpheus_hwnd=boom_window,
        list_process_ids=lambda: [12],
    ) is True
    assert probe_official_netease(
        find_orpheus_hwnd=lambda: 8,
        list_process_ids=boom_process,
    ) is True
    assert probe_official_netease(
        find_orpheus_hwnd=boom_window,
        list_process_ids=boom_process,
    ) is False
    reset_detect_cache()


def test_visible_app_quits_after_netease_exits_but_not_during_a_brief_gap():
    settings = Settings(
        launch_with_netease=True,
        launch_on_startup=False,
        idle_behavior="hint",
        show_bar=True,
    )
    assert follows_netease_lifetime(settings) is True
    hint = PlaybackModel().view(0.0, settings)
    assert hint.primary == "未在播放"
    # Idle hint is unchanged; the visible app should quit instead of hiding and waiting.
    assert chip_should_show(settings.show_bar, hint.shown) is True
    assert visible_app_should_quit(settings, True, missing_for=0) is False
    assert visible_app_should_quit(settings, False, missing_for=0.5, grace_sec=2.0) is False
    assert visible_app_should_quit(settings, False, missing_for=2.0, grace_sec=2.0) is True


def test_immediate_logon_start_keeps_the_visible_app_running():
    settings = Settings(launch_with_netease=True, launch_on_startup=True, idle_behavior="hint")
    assert follows_netease_lifetime(settings) is False
    assert visible_app_should_quit(settings, False, missing_for=10) is False
    assert visible_app_should_quit(Settings(launch_with_netease=False), False, missing_for=10) is False
    hint = PlaybackModel().view(0.0, settings)
    assert chip_should_show(True, hint.shown) is True


def test_helper_launches_the_app_when_netease_starts_and_waits_after_it_quits():
    assert helper_should_keep_running(False, True) is True
    assert helper_should_keep_running(True, True) is False
    assert helper_should_keep_running(False, False) is False
    assert helper_should_launch(False, False) is False
    assert helper_should_launch(True, True) is False
    assert helper_should_launch(True, False) is True

    launched = {"count": 0}

    def launch():
        launched["count"] += 1

    assert watch_step(netease_running=False, main_app_running=False, keep_running=True, launch=launch) == "wait"
    assert launched["count"] == 0
    assert watch_step(netease_running=True, main_app_running=False, keep_running=True, launch=launch) == "launch"
    assert launched["count"] == 1
    assert watch_step(netease_running=True, main_app_running=True, keep_running=True, launch=launch) == "wait"
    assert launched["count"] == 1
    # After the visible app quits with Cloud Music, the helper waits and can launch again.
    assert watch_step(netease_running=False, main_app_running=False, keep_running=True, launch=launch) == "wait"
    assert watch_step(netease_running=True, main_app_running=False, keep_running=True, launch=launch) == "launch"
    assert launched["count"] == 2
    assert watch_step(netease_running=True, main_app_running=False, keep_running=False, launch=launch) == "stop"


def test_main_app_running_checks_pid_and_beacon(tmp_path):
    pid_path = tmp_path / "instance.pid"
    assert main_app_seems_running(pid_path=pid_path, process_exists=lambda pid: True) is False
    pid_path.write_text("4242", encoding="utf-8")
    assert main_app_seems_running(pid_path=pid_path, process_exists=lambda pid: pid == 4242) is True
    assert main_app_seems_running(pid_path=pid_path, process_exists=lambda pid: False) is False
    assert main_app_seems_running(
        pid_path=tmp_path / "missing.pid",
        process_exists=lambda pid: False,
        beacon_present=lambda: True,
    ) is True


def test_main_app_running_sees_starting_pid_before_instance_pid(tmp_path):
    starting = tmp_path / "starting.pid"
    instance = tmp_path / "instance.pid"
    assert main_app_seems_running(
        pid_path=instance,
        starting_pid_path=starting,
        process_exists=lambda pid: pid == 77,
    ) is False
    alive = lambda pid: pid == 77
    mark_visible_app_starting(77, path=starting, process_exists=alive)
    assert starting.read_text(encoding="utf-8") == "77"
    assert main_app_seems_running(
        pid_path=instance,
        starting_pid_path=starting,
        process_exists=alive,
    ) is True
    # A second spawn must not overwrite a live starting marker.
    mark_visible_app_starting(88, path=starting, process_exists=alive)
    assert starting.read_text(encoding="utf-8") == "77"
    instance.write_text("77", encoding="utf-8")
    clear_visible_app_starting(path=starting)
    assert not starting.exists()
    assert main_app_seems_running(
        pid_path=instance,
        starting_pid_path=starting,
        process_exists=lambda pid: pid == 77,
    ) is True


def test_helper_does_not_relaunch_during_startup_grace():
    launched = {"count": 0}

    def launch():
        launched["count"] += 1

    launched_at = 10.0
    running = False
    assert startup_in_progress(None, 10.4) is False
    assert startup_in_progress(launched_at, 10.4) is True
    assert startup_in_progress(launched_at, 18.0) is False
    # Next helper tick, 0.4s later: app is still starting, so do not launch again.
    assert (
        watch_step(
            netease_running=True,
            main_app_running=running or startup_in_progress(launched_at, 10.4),
            keep_running=True,
            launch=launch,
        )
        == "wait"
    )
    assert launched["count"] == 0
    # After the grace window, a failed start can be retried.
    assert (
        watch_step(
            netease_running=True,
            main_app_running=running or startup_in_progress(launched_at, 18.1),
            keep_running=True,
            launch=launch,
        )
        == "launch"
    )
    assert launched["count"] == 1


def test_startup_entry_wanted_for_either_option():
    assert startup_entry_wanted(True, False) is True
    assert startup_entry_wanted(False, True) is True
    assert startup_entry_wanted(True, True) is True
    assert startup_entry_wanted(False, False) is False
    assert startup_mode(True, False) == "app"
    assert startup_mode(True, True) == "app"
    assert startup_mode(False, True) == "watch"
    assert startup_mode(False, False) is None


def test_startup_link_path_uses_startup_folder(tmp_path):
    path = startup_link_path(tmp_path)
    assert path == tmp_path / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / STARTUP_LINK_NAME


def test_project_root_from_venv_python():
    root = project_root(r"D:\AICoding\ncm-taskbar-lyrics\.venv\Scripts\pythonw.exe")
    assert root == Path(r"D:\AICoding\ncm-taskbar-lyrics")


def test_launch_command_parts_prefer_pythonw_and_watch_mode(tmp_path, monkeypatch):
    scripts = tmp_path / ".venv" / "Scripts"
    scripts.mkdir(parents=True)
    python = scripts / "python.exe"
    pythonw = scripts / "pythonw.exe"
    python.write_text("", encoding="utf-8")
    pythonw.write_text("", encoding="utf-8")
    monkeypatch.setattr("ncm_taskbar_lyrics.win_shell.sys.frozen", False, raising=False)
    monkeypatch.setattr("ncm_taskbar_lyrics.win_shell.sys.executable", str(python), raising=False)
    target, arguments, workdir, _icon = launch_command_parts(python, mode="app")
    assert Path(target) == pythonw
    assert arguments == "-m ncm_taskbar_lyrics"
    assert Path(workdir) == tmp_path
    _, watch_args, _, _ = launch_command_parts(python, mode="watch")
    assert watch_args == "-m ncm_taskbar_lyrics --watch"


def test_sync_startup_entry_on_and_off(tmp_path):
    link = tmp_path / "Startup" / STARTUP_LINK_NAME
    written: dict = {}
    removed = {"count": 0}

    def write_link(path, target, arguments, working_directory, icon_path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("shortcut", encoding="utf-8")
        written.update(
            {
                "path": path,
                "target": Path(target),
                "arguments": arguments,
                "working_directory": Path(working_directory),
                "icon_path": Path(icon_path) if icon_path else None,
            }
        )

    def remove_run():
        removed["count"] += 1

    target = Path(r"D:\AICoding\ncm-taskbar-lyrics\.venv\Scripts\pythonw.exe")
    workdir = Path(r"D:\AICoding\ncm-taskbar-lyrics")
    icon = Path(r"D:\AICoding\ncm-taskbar-lyrics\src\ncm_taskbar_lyrics\ui\assets\app.ico")

    result = sync_startup_entry(
        True,
        link_path=link,
        target=target,
        arguments="-m ncm_taskbar_lyrics --watch",
        working_directory=workdir,
        icon_path=icon,
        write_link=write_link,
        remove_run_value=remove_run,
    )
    assert result == link
    assert link.is_file()
    assert written["target"] == target
    assert written["arguments"] == "-m ncm_taskbar_lyrics --watch"
    assert written["working_directory"] == workdir
    assert written["icon_path"] == icon
    assert removed["count"] == 1

    sync_startup_entry(
        False,
        link_path=link,
        write_link=write_link,
        remove_run_value=remove_run,
    )
    assert not link.exists()
    assert removed["count"] == 2


def test_apply_startup_from_settings_uses_helper_when_only_following_netease(tmp_path):
    link = tmp_path / "Startup" / STARTUP_LINK_NAME
    written: dict = {}

    def write_link(path, target, arguments, working_directory, icon_path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("shortcut", encoding="utf-8")
        written["arguments"] = arguments
        written["target"] = Path(target)

    apply_startup_from_settings(
        False,
        True,
        link_path=link,
        target=Path(r"D:\AICoding\ncm-taskbar-lyrics\.venv\Scripts\pythonw.exe"),
        arguments="-m ncm_taskbar_lyrics --watch",
        working_directory=Path(r"D:\AICoding\ncm-taskbar-lyrics"),
        icon_path=Path("app.ico"),
        write_link=write_link,
        remove_run_value=lambda: None,
    )
    assert written["arguments"] == "-m ncm_taskbar_lyrics --watch"

    apply_startup_from_settings(
        True,
        True,
        link_path=link,
        target=Path(r"D:\AICoding\ncm-taskbar-lyrics\.venv\Scripts\pythonw.exe"),
        arguments="-m ncm_taskbar_lyrics",
        working_directory=Path(r"D:\AICoding\ncm-taskbar-lyrics"),
        icon_path=Path("app.ico"),
        write_link=write_link,
        remove_run_value=lambda: None,
    )
    assert written["arguments"] == "-m ncm_taskbar_lyrics"


def test_launch_with_netease_roundtrips(tmp_path):
    path = tmp_path / "settings.json"
    settings = Settings(launch_with_netease=True, launch_on_startup=False)
    save_settings(settings, path)
    loaded = load_settings(path)
    assert loaded.launch_with_netease is True
    assert loaded.launch_on_startup is False


def test_settings_dialog_has_launch_with_netease_option():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import pytest

    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication, QLabel
    from ncm_taskbar_lyrics.ui.settings_dialog import SettingsDialog

    app = QApplication.instance() or QApplication([])
    settings = Settings(launch_on_startup=False, launch_with_netease=False)
    dialog = SettingsDialog(settings)
    assert dialog.startup.text() == "登录 Windows 后自动启动"
    assert dialog.launch_with_netease.text() == "随网易云音乐一起启动"
    assert dialog.launch_with_netease.isChecked() is False
    hints = " ".join(label.text() for label in dialog.findChildren(QLabel))
    assert "关掉网易云后歌词会一起退出" in hints
    dialog.launch_with_netease.setChecked(True)
    assert settings.launch_with_netease is True
    assert settings.launch_on_startup is False
    dialog.close()
