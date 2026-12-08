"""Run with the extracted AppImage's Python and the AppDir as the first argument."""
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
root = Path(sys.argv[1]).resolve() / "usr/share/longshot"
sys.path.insert(0, str(root / "builder/linux"))
import wondershot as launcher
import wonder_gui as gui

app = gui.QApplication([])
app.setStyle("Fusion")


def wait(predicate):
    end = time.monotonic() + 30
    while not predicate():
        app.processEvents()
        time.sleep(0.01)
        assert time.monotonic() < end, "GUI did not respond"


with tempfile.TemporaryDirectory() as tmp:
    temp = Path(tmp)
    os.environ["XDG_CONFIG_HOME"] = str(temp / "config")
    os.environ["XDG_DATA_HOME"] = str(temp / "data")
    args = SimpleNamespace(out=temp / "My Build", jobs=1)
    window = gui.Builder(launcher, args, launcher.builder.installed_version(str(root)), False)
    window.show()
    app.processEvents()
    print("GUI ready", window.size(), flush=True)
    assert not window.build.isEnabled()
    window.check(tmp)
    wait(lambda: window.process is None)
    assert not window.build.isEnabled()
    game = temp / "My Game"
    (game / "exefs").mkdir(parents=True)
    (game / "exefs/main").write_bytes(b"NSO0" + bytes(60) + bytes.fromhex(launcher.builder.SUPPORTED_BUILD) + bytes(28))
    heap = game / "romfs/System/HeapSize"
    heap.mkdir(parents=True)
    (heap / launcher.builder.HEAP_DEFS[0]).touch()
    window.check(game)
    wait(lambda: window.process is None)
    assert window.build.isEnabled(), window.status.text()
    portable = window.work()
    assert portable == args.out / "build-workspace"
    window.modes.button(1).click()
    window.portable.click()
    assert window.work().is_relative_to(temp / "data")
    cache_button = next(b for b in window.findChildren(gui.QPushButton) if b.text() == "Delete build cache…")
    external = window.work()
    for work in (portable, external):
        (work / "sa/build").mkdir(parents=True)
        (work / "sa/build/object.o").write_bytes(b"object")
        (work / "dump-extracted").mkdir()
        (work / "dump-extracted/keep").write_bytes(b"original")
    save = args.out / "user/save"
    save.mkdir(parents=True)
    (save / "keep").write_bytes(b"progress")
    with patch.object(gui.QMessageBox, "question", return_value=gui.QMessageBox.No) as ask:
        cache_button.click()
        ask.assert_called_once()
        assert (external / "sa/build/object.o").is_file()
    with patch.object(gui.QMessageBox, "question", return_value=gui.QMessageBox.Yes):
        cache_button.click()
        assert not (external / "sa").exists() and (portable / "sa/build/object.o").is_file()
        window.portable.click()
        cache_button.click()
        assert not (portable / "sa").exists()
        window.portable.click()
    assert all((work / "dump-extracted/keep").read_bytes() == b"original" for work in (portable, external))
    assert (save / "keep").read_bytes() == b"progress"
    (external / "sa").symlink_to(save, target_is_directory=True)
    with patch.object(gui.QMessageBox, "information") as info:
        cache_button.click()
        info.assert_called_once()
    assert (save / "keep").read_bytes() == b"progress"
    print("WORKSPACE_CACHE_PASS", flush=True)
    # A process can deliver partial lines, or several messages in one read.
    stream = gui.QProcess(window)
    window.process = stream
    window.buffer = b"@@stage compile Compiling\n@@files 1 2\n@@pro"
    with patch.object(stream, "readAllStandardOutput", return_value=b"gress 0.6000\n"):
        window.read(stream, False)
    assert window.bar.value() == 600 and "1 of 2 files" in window.percent.text()
    with patch.object(stream, "readAllStandardOutput", return_value=b"@@stage assemble Installing\n@@progress 0.9400\n"):
        window.read(stream, False)
    assert window.bar.value() == 940 and "files" not in window.percent.text()
    window.process = None
    print("PROGRESS_PASS", flush=True)
    (args.out / "wonder.exe").touch()
    window.build.click()
    wait(lambda: window.process is None)
    assert window.pages.currentIndex() == 3 and "separate output" in window.details.toPlainText()
    window.back()
    wait(lambda: window.process is None)
    (args.out / "wonder.exe").unlink()
    for name in ("wonder_vk.so", "libSDL2-2.0.so.0", "image.bin"):
        (args.out / name).touch()
    exe = args.out / "wonder"
    exe.write_text('#!/bin/sh\necho "$WONDER_MENU_AT_START" > started\n')
    exe.chmod(0o755)
    window.refresh()
    assert window.installed.isVisible()
    window.play(True)
    wait(lambda: (args.out / "started").is_file())
    assert (args.out / "started").read_text().strip() == "1"
    window.close()
    other = gui.Builder(launcher, args, "dev", False)
    wait(lambda: other.process is None)
    assert other.game == str(game) and other.modes.checkedId() == 1 and not other.portable.isChecked()
    other.close()
    print("GUI_FLOW_PASS", flush=True)

    # Reading from the .nup: offered for a .nup only, built with --game-files direct, and a .nup put into the install folder
    # keeps that folder. The packaged make_wonder.py writes the indexes and extracts the executables, nothing of the romfs.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import test_wonder_nup_index as made
    portable_folder = temp / "Direct build"
    (portable_folder / "dump").mkdir(parents=True)
    package = portable_folder / "dump/game.nup"
    made.standard(package)
    os.environ["XDG_CONFIG_HOME"] = str(temp / "config for a new player")
    window = gui.Builder(launcher, SimpleNamespace(out=temp / "Elsewhere", jobs=1), "dev", False)
    wait(lambda: window.process is None)
    window.check(game)
    wait(lambda: window.process is None)
    assert not window.modes.button(2).isEnabled()
    window.check(package)
    wait(lambda: window.process is None)
    assert window.build.isEnabled(), window.status.text()
    assert window.modes.button(2).isEnabled() and window.modes.checkedId() == 2, "preselected for a .nup"
    window.modes.button(1).click()
    window.check(game)
    wait(lambda: window.process is None)
    window.check(package)
    wait(lambda: window.process is None)
    assert window.modes.checkedId() == 1, "the player's own choice stays"
    window.modes.button(2).click()
    with patch.object(gui.QFileDialog, "getExistingDirectory", return_value=str(portable_folder)):
        window.change()
    assert window.folder == portable_folder.resolve(), window.folder
    with patch.object(window, "execute") as run:
        window.start()
        command = run.call_args.args[0]
        assert command[command.index("--game-files") + 1] == "direct"
    window.busy = False
    window.check(game)
    wait(lambda: window.process is None)
    assert window.modes.checkedId() == 0 and not window.modes.button(2).isEnabled()
    window.close()
    # An install built by copying keeps that choice: the Builder offers Play, not a rebuild into another mode.
    old_install = temp / "Copied build"
    old_install.mkdir()
    (old_install / "wondershot_version.txt").write_text(f"version=dev\ngame={package}\nfiles=copy\n", encoding="utf-8")
    os.environ["XDG_CONFIG_HOME"] = str(temp / "config for an existing install")
    window = gui.Builder(launcher, SimpleNamespace(out=old_install, jobs=1), "dev", False)
    window.check(package)
    wait(lambda: window.process is None)
    assert window.modes.checkedId() == 1
    window.close()
    source = launcher.builder.DirectSource(str(package), str(portable_folder))
    source.exefs(str(portable_folder / "build-workspace"))
    source.write(str(portable_folder))
    source.nup.f.close()
    unpacked = sorted(p.name for p in portable_folder.rglob("*") if p.is_file())
    assert unpacked == ["game.nup", "main", "main.npdm", "wondershot_dlc.idx", "wondershot_romfs.idx"], unpacked
    print("DIRECT_NUP_PASS", flush=True)

    # The Builder only offers its update. An older game build is not rebuilt without a click either.
    old, new = "v0.1.1-alpha.52", "v0.1.1-alpha.53"
    (args.out / "wondershot_version.txt").write_text(f"version={old}\ngame={game}\nfiles=copy\n", encoding="utf-8")
    found = (temp / "Builder.AppImage", (new, "url", 1, "digest"))
    with patch.object(launcher, "find_update", return_value=found), patch.object(launcher, "install") as install, \
         patch.object(launcher, "restart") as restart:
        window = gui.Builder(launcher, args, new, True)
        window.show()
        wait(lambda: window.update_button.isVisible() and window.process is None)
        assert window.pages.currentIndex() == 0 and not window.busy and window.build.text() == "UPDATE WONDERSHOT"
        install.assert_not_called()

        # The dialog: empty until the first percentage, then one number for the bar and the label.
        dialog = gui.UpdateWindow(window, gui.Update(window, *found))
        dialog.show()
        for bad in (None, -5, 101):
            if bad is not None:
                dialog.report(bad)
            assert dialog.status.text() == "Preparing…" and dialog.bar.value() == 0 and not dialog.percent.isVisible()
        for percent in (0, 21, 50, 99, 100):
            dialog.report(percent)
            assert dialog.bar.value() == percent and dialog.percent.text() == f"{percent}%"
        dialog.hide()

        def downloading(image, update, progress):
            progress(21)

        install.side_effect = downloading
        window.update_button.click()
        restart.assert_called_once_with(found[0])

        def broken(image, update, progress):
            raise ValueError("Linux download failed verification")

        restart.reset_mock()
        install.side_effect = broken
        with patch.object(gui.QMessageBox, "warning") as warning:
            window.update_button.click()
            assert "failed verification" in warning.call_args.args[2]
        restart.assert_not_called()
        assert window.pages.isEnabled() and window.update_button.isEnabled()

        # Closing the dialog flags the download thread and keeps the dialog up until that thread has stopped.
        worker = gui.Update(window, *found)
        dialog = gui.UpdateWindow(window, worker)
        dialog.show()
        dialog.close()
        assert worker.cancelled and dialog.isVisible()
        dialog.hide()

        def cancelled(image, update, progress):
            progress.__self__.cancelled = True
            progress(40)
            raise AssertionError("not cancelled")

        install.side_effect = cancelled
        with patch.object(gui.QMessageBox, "warning") as warning:
            window.update_button.click()
            warning.assert_not_called()
        restart.assert_not_called()
        assert window.pages.isEnabled()
        window.close()
    print("BUILDER_UPDATE_PASS", flush=True)
