"""Issue #52: a direct-read install (--game-files direct) whose folder is moved, with its .nup inside it or not.

The game's own reader (host/romfs.c and romfs_index.c, built here with tests/romfs_test.c) mounts the install the way hos_main.c
does, from another working directory, after the whole folder was moved and the original is gone. Also: an index that still
names a path from before the move (an install built before this fix, or with the .nup beside the folder) finds the one .nup
inside the folder that is the very one it was built from, and no other; and nx2/make_wonder.py --relink names a chosen .nup
without building anything. Game-free: the .nup is made here. Windows and Linux alike.

    python -I -B tests/test_wonder_nup_portable.py [--cc clang]
"""
import contextlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import test_wonder_nup_index as base  # noqa: E402  (its module only: importing its classes would run them twice)

nup, wonder = base.nup, base.wonder
RUN_ALL_ARGS = ["--cc", "{cc}"]
RUN_ALL_MODULES = ["zstandard"]
INDEXES = (nup.ROMFS_INDEX, nup.DLC_INDEX)


class Reader:
    """tests/romfs_test serve, started in a folder that is not the game's"""
    def __init__(self, exe, cwd):
        self.p = subprocess.Popen([str(exe), "serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(cwd))

    def ask(self, *fields):
        self.p.stdin.write("\t".join(map(str, fields)).encode("utf-8") + b"\n")
        self.p.stdin.flush()
        return self.p.stdout.readline().decode("utf-8").rstrip("\n")

    def mount(self, folder):
        """hos_main.c's mount_nup: each index at the folder it stands in for. [what each said]"""
        said = []
        root = str(folder).replace("\\", "/")
        for sub, index in (("romfs", INDEXES[0]), ("dlc", INDEXES[1])):
            answer = self.ask("M", root + "/" + sub, root + "/" + index)
            if answer != "ok":   # (the reason, over lines, up to "." alone)
                lines = [answer]
                while (line := self.p.stdout.readline().decode("utf-8").rstrip("\n")) != ".":
                    lines.append(line)
                answer = "\n".join(lines)
            said.append(answer)
        return said

    def read(self, path, off, n):
        got = int(self.ask("R", path, off, n))
        return self.p.stdout.read(got) if got > 0 else b""

    def close(self):
        self.p.stdin.close()
        self.p.wait(10)
        log = self.p.stderr.read().decode("utf-8", "replace")
        self.p.stdout.close()
        self.p.stderr.close()
        return log


class Portable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which(base.CC):
            raise unittest.SkipTest("no C compiler (--cc)")
        cls.build_dir = tempfile.TemporaryDirectory(prefix="romfs-portable-")
        out = Path(cls.build_dir.name)
        zs = (ROOT / "host/zs.c").read_text(encoding="utf-8")
        a = zs.index("/* one zstd frame (src, n) decoded into dst")
        (out / "frames.c").write_text('#include <stddef.h>\n#include "zstd.h"\n' + zs[a:zs.index("static uint8_t *read_file", a)],
                                      encoding="utf-8")
        lib = ROOT / "third_party/zstd/lib"
        sources = [ROOT / "tests/romfs_test.c", ROOT / "host/romfs.c", ROOT / "host/romfs_index.c", out / "frames.c"]
        sources += [p for d in ("common", "decompress") for p in sorted((lib / d).glob("*.c"))]
        cls.exe = out / ("romfs_test.exe" if os.name == "nt" else "romfs_test")
        subprocess.run([base.CC, "-std=gnu11", "-O2", "-Wall", "-Werror", "-D_FILE_OFFSET_BITS=64", "-DZSTD_DISABLE_ASM",
                        "-I", str(ROOT / "host"), "-I", str(lib), *map(str, sources), "-o", str(cls.exe), "-lpthread",
                        *(["-static"] if os.name == "nt" else [])], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.build_dir.cleanup()

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="portable é ")))
        self.quiet = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.elsewhere = self.tmp / "elsewhere"
        self.elsewhere.mkdir()

    # ---- helpers
    def install(self, where, game, seed=0):
        """What a direct build leaves in where for game (a .nup): the two indexes and the stamp, and the player's own folders"""
        where.mkdir(parents=True, exist_ok=True)
        if not game.exists():
            game.parent.mkdir(parents=True, exist_ok=True)
            base.standard(game, seed)
        source = wonder.DirectSource(str(game), str(where))
        source.write(str(where))
        source.nup.f.close()
        (where / "wondershot_version.txt").write_text("version=v0.1.1-alpha.70\nbuilt=2026-12-09 12:00\ngame=%s\nfiles=direct\n"
                                                      % source.stored_path(str(where)), encoding="utf-8", newline="\n")
        for folder, name, data in (("user", "save.dat", b"the player's save"), ("cache", "shader.bin", b"a compiled shader"),
                                   ("logs", "wondershot.log", b"a log"), ("shader_overrides", "hdr.frag", b"hdr")):
            (where / folder).mkdir(exist_ok=True)
            (where / folder / name).write_bytes(data)
        (where / "wonder_options.ini").write_text("show_console=0\n", encoding="utf-8")
        return where

    def stored(self, where):
        return nup.read_index_head(str(where / INDEXES[0]))[0]

    def mount(self, where):
        """What mounting where says, the first bytes of a game file through it, and the reader's own log"""
        reader = Reader(self.exe, self.elsewhere)
        try:
            said = reader.mount(where)
            data = reader.read(str(where).replace("\\", "/") + "/romfs/Pack/Raw.pack", 0, 100) if said == ["ok", "ok"] else None
        finally:
            log = reader.close()
        return said, data, log

    def other_files(self, where):
        """Everything but the indexes, the stamp and the .nup, as bytes: what a relink must leave alone"""
        found = {}
        for p in sorted(where.rglob("*")):
            if p.is_file() and p.name not in INDEXES + ("wondershot_version.txt",) and p.suffix.lower() != ".nup":
                found[p.relative_to(where).as_posix()] = p.read_bytes()
        return found

    def move(self, where, to):
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(where), str(to))
        self.assertFalse(where.exists())   # (the original path no longer exists)
        return to

    def assertMounts(self, where):
        said, data, log = self.mount(where)
        self.assertEqual(said, ["ok", "ok"], said)
        self.assertEqual(data, base.sample(1, 70000)[:100])
        return log

    def put(self, source, target):
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target))
        return target

    # ---- a .nup inside the install
    def test_the_whole_install_moves_with_its_nup_in_a_subfolder(self):
        where = self.install(self.tmp / "Wondershot", self.tmp / "Wondershot" / "my game ü" / "Super Mario Wonder é.nup")
        self.assertEqual(self.stored(where), "my game ü/Super Mario Wonder é.nup")
        self.assertMounts(where)
        moved = self.move(where, self.tmp / "another drive" / "Portable copy ü" / "Wondershot")
        before = (moved / INDEXES[0]).read_bytes()
        self.assertNotIn("not where", self.assertMounts(moved))
        self.assertEqual((moved / INDEXES[0]).read_bytes(), before)   # (nothing is rewritten: the path was right)
        self.assertEqual(self.stored(moved), "my game ü/Super Mario Wonder é.nup")

    def test_the_nup_beside_the_index_moves_too(self):
        where = self.install(self.tmp / "a", self.tmp / "a" / "g.nup")
        self.assertEqual(self.stored(where), "g.nup")
        self.assertMounts(self.move(where, self.tmp / "b b" / "c"))

    def test_a_moved_install_works_through_a_link(self):
        where = self.install(self.tmp / "real", self.tmp / "real" / "sub" / "g.nup")
        link = self.tmp / "via link"
        try:
            os.symlink(where, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("no symbolic links here")
        self.assertMounts(link)

    # ---- an index that names a path from before (an earlier build, or a .nup outside the folder)
    def test_a_nup_outside_the_install_keeps_its_absolute_path(self):
        where = self.install(self.tmp / "Wondershot", self.tmp / "roms" / "game.nup")
        self.assertEqual(Path(self.stored(where)), self.tmp / "roms" / "game.nup")
        self.assertMounts(where)

    def test_a_stale_absolute_path_finds_the_one_nup_that_was_moved_into_the_install(self):
        where = self.install(self.tmp / "Wondershot", self.tmp / "roms" / "SMBW Wonder.nup")
        self.put(self.tmp / "roms" / "SMBW Wonder.nup", self.tmp / "Wondershot" / "SMBW Wonder.nup")
        moved = self.move(where, self.tmp / "portable" / "Wondershot é")
        others = self.other_files(moved)
        self.assertIn("the index names it now", self.assertMounts(moved))
        self.assertEqual(self.stored(moved), "SMBW Wonder.nup")   # (relinked: the next start does not look)
        self.assertEqual(self.other_files(moved), others)
        self.assertIn("game=C:" if os.name == "nt" else "game=/", self.stamp(moved))   # (the stamp is the Builder's, and says what it did)
        self.assertIn("linked already", self.relink(moved))       # (the Builder: nothing to do but say the same in the stamp)
        self.assertIn("game=SMBW Wonder.nup\n", self.stamp(moved))
        self.assertNotIn("not where", self.assertMounts(self.move(moved, self.tmp / "once more" / "x")))

    def test_it_finds_the_nup_under_another_name_in_a_subfolder(self):
        where = self.install(self.tmp / "Wondershot", self.tmp / "roms" / "game.nup")
        self.put(self.tmp / "roms" / "game.nup", where / "games ü" / "dump 2" / "Wonder (renamed).NUP")
        moved = self.move(where, self.tmp / "m")
        self.assertIn("the index names it now", self.assertMounts(moved))
        self.assertEqual(self.stored(moved), "games ü/dump 2/Wonder (renamed).NUP")

    def test_a_relative_path_that_no_longer_leads_anywhere_is_found_again(self):
        where = self.install(self.tmp / "Wondershot", self.tmp / "Wondershot" / "old" / "g.nup")
        self.put(where / "old" / "g.nup", where / "new" / "g.nup")
        self.assertIn("the index names it now", self.assertMounts(where))
        self.assertEqual(self.stored(where), "new/g.nup")

    def test_a_missing_nup_is_said_and_nothing_is_changed(self):
        where = self.install(self.tmp / "Wondershot", self.tmp / "roms" / "game.nup")
        (self.tmp / "roms" / "game.nup").unlink()
        index, others = (where / INDEXES[0]).read_bytes(), self.other_files(where)
        said, _, _ = self.mount(where)
        self.assertTrue(said[0].startswith("nup_missing:"), said)
        self.assertIn("Builder", said[0])
        self.assertIn("Relink", said[0])
        self.assertEqual((where / INDEXES[0]).read_bytes(), index)
        self.assertEqual(self.other_files(where), others)

    def test_a_file_that_only_has_the_same_name_is_not_taken(self):
        where = self.install(self.tmp / "Wondershot", self.tmp / "roms" / "game.nup")
        (self.tmp / "roms" / "game.nup").unlink()
        base.standard(where / "game.nup", seed=1)   # (the same size and name, another TOC: another game version)
        said, _, _ = self.mount(where)
        self.assertTrue(said[0].startswith("nup_missing:"), said)
        self.assertEqual(Path(self.stored(where)), self.tmp / "roms" / "game.nup")

    def test_a_file_of_another_size_is_not_taken(self):
        where = self.install(self.tmp / "Wondershot", self.tmp / "roms" / "game.nup")
        (self.tmp / "roms" / "game.nup").unlink()
        (where / "game.nup").write_bytes(b"NUP\x01" + bytes(200))
        self.assertTrue(self.mount(where)[0][0].startswith("nup_missing:"))

    def test_two_copies_of_the_nup_are_ambiguous(self):
        where = self.install(self.tmp / "Wondershot", self.tmp / "roms" / "game.nup")
        self.put(self.tmp / "roms" / "game.nup", where / "game.nup")
        (where / "backup").mkdir()
        shutil.copy2(where / "game.nup", where / "backup" / "game copy.nup")
        index = (where / INDEXES[0]).read_bytes()
        said, _, _ = self.mount(where)
        self.assertTrue(said[0].startswith("nup_ambiguous:"), said)
        self.assertEqual((where / INDEXES[0]).read_bytes(), index)

    def test_a_nup_in_a_folder_of_the_install_itself_is_not_looked_for(self):
        where = self.install(self.tmp / "Wondershot", self.tmp / "roms" / "game.nup")
        (where / "build-workspace").mkdir()
        for folder in ("cache", "user", "build-workspace"):
            shutil.copy2(self.tmp / "roms" / "game.nup", where / folder / "game.nup")
        (self.tmp / "roms" / "game.nup").unlink()
        self.assertTrue(self.mount(where)[0][0].startswith("nup_missing:"))

    def test_a_replaced_nup_at_the_named_path_is_refused_and_not_searched_around(self):
        where = self.install(self.tmp / "Wondershot", self.tmp / "Wondershot" / "game.nup")
        (where / "good").mkdir()
        shutil.copy2(where / "game.nup", where / "good" / "game.nup")
        base.standard(where / "game.nup", seed=2)
        said, _, _ = self.mount(where)
        self.assertTrue(said[0].startswith("nup_replaced:"), said)
        self.assertEqual(self.stored(where), "game.nup")

    def test_a_read_only_folder_still_plays_and_looks_again_next_time(self):
        where = self.install(self.tmp / "Wondershot", self.tmp / "roms" / "game.nup")
        self.put(self.tmp / "roms" / "game.nup", where / "game.nup")
        if os.name == "nt":   # (a folder's read-only attribute means nothing on Windows: the index files' own do)
            for n in INDEXES:
                os.chmod(where / n, 0o444)
            self.addCleanup(lambda: [os.chmod(where / n, 0o666) for n in INDEXES])
        else:
            if os.geteuid() == 0:
                self.skipTest("root writes anywhere")
            os.chmod(where, 0o555)
            self.addCleanup(os.chmod, where, 0o755)
        said, data, log = self.mount(where)
        self.assertEqual(said, ["ok", "ok"], said)
        self.assertEqual(data, base.sample(1, 70000)[:100])
        if os.name != "nt":
            self.assertIn("could not be updated", log)
            self.assertEqual(self.mount(where)[0], ["ok", "ok"])

    # ---- the Builder's relink (make_wonder.py --relink): no build, no extraction
    def relink(self, where, game=None, check_only=False):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            wonder.relink(str(where), str(game) if game else None, check_only)
        return out.getvalue()

    def stamp(self, where):
        return (where / "wondershot_version.txt").read_text(encoding="utf-8")

    def test_a_chosen_nup_that_matches_is_linked_without_a_build(self):
        where = self.install(self.tmp / "Wondershot", self.tmp / "roms" / "game.nup")
        chosen = self.put(self.tmp / "roms" / "game.nup", self.tmp / "moved roms ü" / "Super Mario Wonder.nup")
        moved = self.move(where, self.tmp / "portable")
        others = self.other_files(moved)
        self.assertTrue(self.mount(moved)[0][0].startswith("nup_missing:"))
        self.relink(moved, chosen)
        self.assertEqual(Path(self.stored(moved)), chosen)   # (outside the install: an absolute path)
        self.assertEqual(nup.read_index_head(str(moved / INDEXES[1]))[0], str(chosen))
        self.assertIn("game=%s\n" % chosen, self.stamp(moved))
        self.assertIn("files=direct\n", self.stamp(moved))
        self.assertIn("version=v0.1.1-alpha.70\n", self.stamp(moved))
        self.assertEqual(self.other_files(moved), others)
        self.assertMounts(moved)

    def test_a_chosen_nup_inside_the_install_is_stored_relative(self):
        where = self.install(self.tmp / "Wondershot", self.tmp / "roms" / "game.nup")
        self.put(self.tmp / "roms" / "game.nup", where / "in here" / "g.nup")
        self.relink(where, where / "in here" / "g.nup")
        self.assertEqual(self.stored(where), "in here/g.nup")
        self.assertIn("game=in here/g.nup\n", self.stamp(where))
        self.assertMounts(self.move(where, self.tmp / "elsewhere 2"))

    def test_relinking_changes_only_the_path_in_each_index(self):
        where = self.install(self.tmp / "Wondershot", self.tmp / "roms" / "game.nup")
        longer = self.put(self.tmp / "roms" / "game.nup", where / "game with a much longer name than before ü.nup")
        raw = {n: (where / n).read_bytes() for n in INDEXES}
        self.relink(where, longer)

        def rest(b):   # (what follows the path: the entries and the names)
            return b[0x40 + (int.from_bytes(b[0x38:0x3c], "little") + 7) // 8 * 8:]
        for n in INDEXES:
            after = (where / n).read_bytes()
            self.assertEqual(rest(raw[n]), rest(after))
            self.assertEqual(raw[n][:0x38], after[:0x38])
            self.assertEqual(raw[n][0x3c:0x40], after[0x3c:0x40])
            self.assertNotEqual(raw[n], after)
        with nup.IndexedRomfs(str(where / INDEXES[0])) as game:
            self.assertEqual(game.read("Pack/Raw.pack"), base.sample(1, 70000))
            self.assertEqual(game.read("Pack/Packed.pack.zs"), base.sample(2, 300000))

    def test_a_different_nup_is_refused_by_the_relink_and_nothing_changes(self):
        where = self.install(self.tmp / "Wondershot", self.tmp / "roms" / "game.nup")
        other = self.tmp / "other" / "another version.nup"
        other.parent.mkdir()
        base.standard(other, seed=1)
        index, stamp = (where / INDEXES[0]).read_bytes(), (where / "wondershot_version.txt").read_bytes()
        for check_only in (False, True):
            with self.assertRaises(SystemExit):
                self.relink(where, other, check_only)
        self.assertEqual((where / INDEXES[0]).read_bytes(), index)
        self.assertEqual((where / "wondershot_version.txt").read_bytes(), stamp)

    def test_relink_without_a_game_finds_the_only_copy_inside_and_refuses_otherwise(self):
        where = self.install(self.tmp / "Wondershot", self.tmp / "roms" / "game.nup")
        (where / "build-workspace").mkdir()
        shutil.copy2(self.tmp / "roms" / "game.nup", where / "build-workspace" / "game.nup")   # (not looked into)
        self.put(self.tmp / "roms" / "game.nup", where / "game.nup")
        index = (where / INDEXES[0]).read_bytes()
        self.assertIn("is the .nup this game folder was built from", self.relink(where, check_only=True))
        self.assertEqual((where / INDEXES[0]).read_bytes(), index)   # (only said)
        (where / "again").mkdir()
        shutil.copy2(where / "game.nup", where / "again" / "game.nup")
        with self.assertRaises(SystemExit):   # (two)
            self.relink(where)
        (where / "again" / "game.nup").unlink()
        self.relink(where)
        self.assertEqual(self.stored(where), "game.nup")
        self.assertIn("linked already", self.relink(where))

    def test_relink_without_a_game_says_when_there_is_none(self):
        where = self.install(self.tmp / "Wondershot", self.tmp / "roms" / "game.nup")
        (self.tmp / "roms" / "game.nup").unlink()
        with self.assertRaises(SystemExit):
            self.relink(where)

    def test_the_relink_is_for_direct_installs_only(self):
        extracted = self.tmp / "Wondershot"
        (extracted / "romfs").mkdir(parents=True)
        (extracted / "romfs" / "a").write_bytes(b"1")
        (extracted / "wondershot_version.txt").write_text("version=v0.1.1-alpha.70\ngame=C:\\dump\nfiles=link\n", encoding="utf-8")
        before = self.other_files(extracted), (extracted / "wondershot_version.txt").read_bytes()
        with self.assertRaises(SystemExit):
            self.relink(extracted)
        self.assertEqual((self.other_files(extracted), (extracted / "wondershot_version.txt").read_bytes()), before)
        self.assertEqual(list(extracted.glob("*.idx")), [])


class FindInFolder(unittest.TestCase):
    """nx2/nup.py find_nups, which the Builder uses, takes the same files the game's search does"""
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="find é ")))
        self.game = self.tmp / "g.nup"
        base.standard(self.game)
        self.size, self.toc = self.game.stat().st_size, self.game.read_bytes()[24:56]

    def test_links_are_not_followed_and_the_install_s_own_folders_are_skipped(self):
        where = self.tmp / "install"
        (where / "cache").mkdir(parents=True)
        (where / "ok").mkdir()
        shutil.copy2(self.game, where / "cache" / "g.nup")
        shutil.copy2(self.game, where / "ok" / "g.nup")
        self.assertEqual(nup.find_nups(str(where), self.size, self.toc), ([str(where / "ok" / "g.nup")], True))
        try:
            os.symlink(self.tmp, where / "link to everything", target_is_directory=True)
        except (OSError, NotImplementedError):
            return
        self.assertEqual(nup.find_nups(str(where), self.size, self.toc)[0], [str(where / "ok" / "g.nup")])

    def test_too_many_files_means_nothing_is_taken(self):
        where = self.tmp / "install"
        where.mkdir()
        shutil.copy2(self.game, where / "g.nup")
        for i in range(30):
            (where / ("f%d" % i)).write_bytes(b"")
        with unittest.mock.patch.object(nup, "SCAN_ENTRIES", 10):
            self.assertFalse(nup.find_nups(str(where), self.size, self.toc)[1])


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--cc")
    args, rest = ap.parse_known_args()
    if args.cc:
        base.CC = args.cc
    unittest.main(argv=[sys.argv[0], *rest])
