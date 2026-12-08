"""A portable Wondershot install keeps its shader store in its own folder (issue #44).

The store's header, built into a small program and run from game folders, with the user's cache folders pointed at empty ones:

- a normal install uses the user's cache folder, as before;
- a portable one (nx2/make_wonder.py's marker) uses cache/shaders beside the executable, whatever the working directory, and
  writes nothing in the user's folders;
- LONGSHOT_SHADER_STORE still wins, a folder or 0;
- the folder moved to a path with spaces finds the same store there;
- a portable store that cannot be written opens none, rather than the user's.

And the builders' side: the marker written, kept or removed by the choice, and the choice passed to make_wonder.py; a release
before the marker, updating itself, still marks a folder built with the two portable choices.
python -I -B tests/test_portable_shader_store.py [--cxx <compiler>]
"""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

RUN_ALL_ARGS = ["--cxx", "{cxx}"]

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "nx2"))
import make_wonder  # noqa: E402

WINDOWS = os.name == "nt"
EXE = "wonder.exe" if WINDOWS else "wonder"


def check(ok, what):
    if not ok:
        raise SystemExit("FAIL: " + what)


def same(a, b):
    return os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))


def files(folder):
    return [p for p in Path(folder).rglob("*") if p.is_file()]


def run(game, cwd, env):
    r = subprocess.run([str(game / EXE)], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
    check(r.returncode == 0, "the store program stopped: " + r.stdout + r.stderr)
    return dict(line.split("=", 1) for line in r.stdout.splitlines())


def check_store(cxx, tmp):
    program = tmp / EXE
    subprocess.run([cxx, "-std=c++20", "-O1", "-Wall", "-Wextra", "-Werror", "-D_CRT_SECURE_NO_WARNINGS",
                    *(["-static"] if WINDOWS else []), "-I" + str(ROOT / "gpu/vk"),
                    str(ROOT / "tests/portable_shader_store_test.cpp"), "-o", str(program)], check=True, cwd=tmp)
    user, cwd = tmp / "user", tmp / "elsewhere"
    user.mkdir()
    cwd.mkdir()
    env = {k: v for k, v in os.environ.items() if k != "LONGSHOT_SHADER_STORE"}
    env.update(LOCALAPPDATA=str(user), XDG_CACHE_HOME=str(user), HOME=str(user))
    shared = user / ("Longshot" if WINDOWS else "longshot") / "shaders"
    normal, portable = tmp / "normal", tmp / "portable"
    for game in (normal, portable):
        game.mkdir()
        shutil.copy2(program, game / EXE)
    make_wonder.mark_portable(str(portable), True)
    # (a marker where the game is started from says nothing: only the executable's folder counts)
    make_wonder.mark_portable(str(cwd), True)

    own = portable / "cache" / "shaders"
    got = run(portable, cwd, env)
    check(got["source"] == "portable install" and same(got["dir"], own) and got["put"] == "1", "portable store: %s" % got)
    check((own / "spirv.pack").is_file() and not (cwd / "cache").exists(), "the portable store is not in the install folder")
    check(not files(user), "a portable install wrote in the user's folders: %s" % files(user))
    first = got

    got = run(normal, cwd, env)
    check(same(got["dir"], shared) and got["put"] == "1" and (shared / "spirv.pack").is_file(), "normal install: %s" % got)
    check(not (normal / "cache").exists(), "a normal install made a store in its folder")
    kept = {p: p.read_bytes() for p in files(user)}

    named = tmp / "named store"
    got = run(portable, cwd, dict(env, LONGSHOT_SHADER_STORE=str(named)))
    check(got["source"] == "LONGSHOT_SHADER_STORE" and same(got["dir"], named) and (named / "spirv.pack").is_file(),
          "a named store: %s" % got)
    got = run(portable, cwd, dict(env, LONGSHOT_SHADER_STORE="0"))
    check(got["dir"] == "" and got["open"] == "0", "LONGSHOT_SHADER_STORE=0: %s" % got)

    moved = tmp / "Moved Games" / "Wonder shot portable"
    moved.parent.mkdir()
    portable.rename(moved)
    got = run(moved, cwd, env)
    check(same(got["dir"], moved / "cache" / "shaders") and got["id"] == first["id"] and got["blobs"] == "1",
          "the moved install does not find its store: %s" % got)
    check(not portable.exists(), "the old place came back")

    shutil.rmtree(moved / "cache" / "shaders")
    (moved / "cache" / "shaders").write_text("a file where the folder goes")
    got = run(moved, cwd, env)
    check(got["open"] == "0" and same(got["dir"], moved / "cache" / "shaders"), "an unwritable portable store: %s" % got)
    check({p: p.read_bytes() for p in files(user)} == kept, "the user's shared store was written or removed")


def check_builders(tmp):
    game = tmp / "marked"
    game.mkdir()
    marker = game / make_wonder.PORTABLE_MARKER
    make_wonder.mark_portable(str(game), None)
    check(not marker.exists(), "a command-line build made a folder portable")
    make_wonder.mark_portable(str(game), True)
    text = marker.read_text(encoding="utf-8")
    check(str(tmp) not in text and tmp.as_posix() not in text, "the marker holds a path")
    make_wonder.mark_portable(str(game), None)
    check(marker.is_file(), "a command-line rebuild forgot the folder is portable")
    make_wonder.mark_portable(str(game), False)
    check(not marker.exists(), "--no-portable kept the marker")

    for flags, want in (([], None), (["--portable"], True), (["--no-portable"], False)):
        argv = ["make_wonder.py", "--game", str(tmp), "--out", str(game), *flags]
        with patch.object(sys, "argv", argv), patch.object(make_wonder, "build") as build:
            make_wonder.main()
        check(build.call_args.args[7] is want, "make_wonder.py %s passed %r" % (flags, build.call_args.args[7]))

    # (not built or run here: the text of what each builder and the renderer do)
    header = (ROOT / "gpu/vk/spirv_pack.h").read_text(encoding="utf-8")
    app = (ROOT / "builder/WondershotBuilder/MainWindow.xaml.cs").read_text(encoding="utf-8")
    gui = (ROOT / "builder/linux/wonder_gui.py").read_text(encoding="utf-8")
    launch = (ROOT / "builder/linux/wondershot.py").read_text(encoding="utf-8")
    cache = (ROOT / "gpu/vk/vk_progcache.cpp").read_text(encoding="utf-8")
    for name, body in (("the header", header), ("the Windows Builder", app)):
        check('"%s"' % make_wonder.PORTABLE_MARKER in body, "%s names another marker" % name)
    check('PortableInstall() ? "--portable" : "--no-portable"' in app
          and "FilesCopy.IsChecked == true && PortableWorkspace.IsChecked == true" in app,
          "the Windows Builder does not pass the portable choice")
    check('"--portable" if self.portable_install() else "--no-portable"' in gui
          and "self.modes.checkedId() == 1 and self.portable.isChecked()" in gui,
          "the Linux Builder does not pass the portable choice")
    check('cmd.append("--portable" if a.portable else "--no-portable")' in launch, "wondershot.py drops the portable choice")
    check('"vk: shader store %s (%s): %zu SPIR-V blobs"' in cache and "could not be opened for writing" in cache,
          "the log does not say where the store is, or why there is none")


def check_older_builder(tmp):
    """The release before this one, updating itself: its make_wonder.py runs this release's wonder_wide_ui.py --game <out>."""
    def folder(name, files, workspace, exe):
        out = tmp / name
        built = (workspace or out / "build-workspace") / "sa" / "build"
        built.mkdir(parents=True)
        out.mkdir(exist_ok=True)
        (built / exe[1]).write_bytes(b"game")
        shutil.copy2(built / exe[1], out / exe[0])
        (out / "wondershot_version.txt").write_text("version=v0.1.1-alpha.62\nfiles=%s\n" % files, encoding="utf-8")
        return out

    for exe in (("wonder.exe", "wonder.exe"), ("wonder", "longshot")):
        tag = exe[0].replace(".", "-")
        chosen = folder("chosen " + tag, "copy", None, exe)
        check(make_wonder.own_workspace_build(str(chosen)), "the portable choices are not seen (%s)" % exe[0])
        linked = folder("linked " + tag, "link", None, exe)
        check(not make_wonder.own_workspace_build(str(linked)), "a linked install is taken for portable")
        outside = folder("outside " + tag, "copy", tmp / ("workspace " + tag), exe)
        check(not make_wonder.own_workspace_build(str(outside)), "an outside workspace is taken for portable")
        # (a workspace left from an earlier portable build: the same bytes, linked at another time)
        stale = outside / "build-workspace" / "sa" / "build"
        stale.mkdir(parents=True)
        (stale / exe[1]).write_bytes(b"game")
        os.utime(stale / exe[1], (1_000_000_000, 1_000_000_000))
        check(not make_wonder.own_workspace_build(str(outside)), "a leftover workspace makes a folder portable")

        step = [sys.executable, "-I", "-B", str(ROOT / "nx2" / "wonder_wide_ui.py"), "--game"]
        for out, flags, want in ((chosen, ["--marked"], False), (chosen, [], True), (linked, [], False), (outside, [], False)):
            # (no romfs here: the step's own work stops after the marker)
            subprocess.run(step + [str(out), *flags], capture_output=True, timeout=60)
            check((out / make_wonder.PORTABLE_MARKER).is_file() is want, "wonder_wide_ui.py %s on %s" % (flags, out.name))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cxx", default="clang++")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="portable store ") as tmp:
        check_store(args.cxx, Path(tmp))
        check_builders(Path(tmp))
        check_older_builder(Path(tmp))
    print("PASS: a portable install keeps its shader store in its folder, moved or not; others are unchanged")


if __name__ == "__main__":
    main()
