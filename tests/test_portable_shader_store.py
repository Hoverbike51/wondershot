"""Every Wondershot install keeps its shader store in its own folder (issue #44).

The store's header, built into a small program and run from game folders, with the user's cache folders pointed at empty ones:

- the store is cache/shaders beside the executable, whatever the working directory, and nothing is written in the user's
  folders;
- LONGSHOT_SHADER_STORE still wins, a folder or 0;
- the folder moved to a path with spaces finds the same store there;
- a store that cannot be written opens none, rather than one elsewhere.

And the build scripts still take what v0.1.1-alpha.62's Builder and builds pass them.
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
    game = tmp / "game"
    game.mkdir()
    shutil.copy2(program, game / EXE)

    own = game / "cache" / "shaders"
    got = run(game, cwd, env)
    check(got["source"] == "game folder" and same(got["dir"], own) and got["put"] == "1", "the game folder's store: %s" % got)
    check((own / "spirv.pack").is_file() and not (cwd / "cache").exists(), "the store is not in the game folder")
    check(not files(user), "the game wrote in the user's folders: %s" % files(user))
    first = got

    named = tmp / "named store"
    got = run(game, cwd, dict(env, LONGSHOT_SHADER_STORE=str(named)))
    check(got["source"] == "LONGSHOT_SHADER_STORE" and same(got["dir"], named) and (named / "spirv.pack").is_file(),
          "a named store: %s" % got)
    got = run(game, cwd, dict(env, LONGSHOT_SHADER_STORE="0"))
    check(got["dir"] == "" and got["open"] == "0", "LONGSHOT_SHADER_STORE=0: %s" % got)

    moved = tmp / "Moved Games" / "Wonder shot portable"
    moved.parent.mkdir()
    game.rename(moved)
    got = run(moved, cwd, env)
    check(same(got["dir"], moved / "cache" / "shaders") and got["id"] == first["id"] and got["blobs"] == "1",
          "the moved game folder does not find its store: %s" % got)
    check(not game.exists(), "the old place came back")

    shutil.rmtree(moved / "cache" / "shaders")
    (moved / "cache" / "shaders").write_text("a file where the folder goes")
    got = run(moved, cwd, env)
    check(got["open"] == "0" and same(got["dir"], moved / "cache" / "shaders"), "an unwritable store: %s" % got)
    check(not files(user), "a store was written in the user's folders instead")


def check_scripts(tmp):
    """v0.1.1-alpha.62 passes --portable/--no-portable to make_wonder.py (its Builder app) and --marked to wonder_wide_ui.py
    (its builds, updating themselves to newer sources): refused, either would break a build."""
    game = tmp / "built"
    game.mkdir()
    marker = game / "wondershot_portable.txt"
    for flags, want in ((["--portable"], True), ([], True), (["--no-portable"], False), ([], False)):
        argv = ["make_wonder.py", "--game", str(tmp), "--out", str(game), *flags]
        with patch.object(sys, "argv", argv), patch.object(make_wonder, "build"):
            make_wonder.main()
        check(marker.is_file() is want, "make_wonder.py %s left the alpha.62 Builder's file %s" % (flags, not want))
    ran = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "nx2" / "wonder_wide_ui.py"), "--game", str(game), "--marked"],
                         capture_output=True, text=True, timeout=60)
    check("unrecognized arguments" not in ran.stderr, "wonder_wide_ui.py refuses --marked: " + ran.stderr)

    cache = (ROOT / "gpu/vk/vk_progcache.cpp").read_text(encoding="utf-8")
    check('"vk: shader store %s (%s): %zu SPIR-V blobs"' in cache and "could not be opened for writing" in cache,
          "the log does not say where the store is, or why there is none")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cxx", default="clang++")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="portable store ") as tmp:
        check_store(args.cxx, Path(tmp))
        check_scripts(Path(tmp))
    print("PASS: every install keeps its shader store in its folder, moved or not")


if __name__ == "__main__":
    main()
