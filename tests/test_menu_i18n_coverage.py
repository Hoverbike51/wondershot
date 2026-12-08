"""The overlay's translations are complete (scripts/menu_i18n.py), and that check does catch what it is there for: each kind
of breakage is made in a copy of the sources and must be reported. No game, no compiler.

Run with: python -I tests/test_menu_i18n_coverage.py
"""
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import menu_i18n  # noqa: E402

ROOT = menu_i18n.ROOT


class Coverage(unittest.TestCase):
    def test_complete(self):
        self.assertEqual(menu_i18n.check(), [], "see python -I scripts/menu_i18n.py")

    def test_report_is_current(self):
        written = (ROOT / "docs" / "menu-translations.md").read_text(encoding="utf-8")
        self.assertEqual(written, menu_i18n.report(), "python -I scripts/menu_i18n.py --report docs/menu-translations.md")


class Catches(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory(prefix="menu-i18n-")
        cls.root = Path(cls.folder.name)
        files = menu_i18n.overlay_files() + [ROOT / rel for rel in menu_i18n.HOST_PARTS] + [menu_i18n.CATALOG]
        for path in files:
            copy = cls.root / path.relative_to(ROOT)
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, copy)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def broken(self, rel, change, expected):
        path = self.root / rel
        before = path.read_bytes()
        try:
            after = change(before)
            self.assertNotEqual(after, before, "the breakage was not made")
            path.write_bytes(after)
            problems = menu_i18n.check(self.root)
            self.assertTrue(any(expected in p for p in problems), "%r not reported: %s" % (expected, problems[:3]))
        finally:
            path.write_bytes(before)

    def entry(self, change):
        """The Korean line of "A cheat of %s." changed"""
        def edit(data):
            text = data.decode("utf-8")
            start = text.index("inline constexpr Entry kko[]")
            m = re.compile(r'    \{"A cheat of %s\.", "[^\n]*"\},\n').search(text, start)
            return (text[:m.start()] + change(m.group()) + text[m.end():]).encode("utf-8")
        return edit

    CATALOG = "gpu/vk/menu_i18n.h"

    def test_clean_copy(self):
        self.assertEqual(menu_i18n.check(self.root), [])

    def test_missing(self):
        self.broken(self.CATALOG, self.entry(lambda line: ""), 'ko: missing "A cheat of %s."')

    def test_empty(self):
        self.broken(self.CATALOG, self.entry(lambda line: '    {"A cheat of %s.", ""},\n'), "ko: empty")

    def test_placeholder(self):
        self.broken(self.CATALOG, self.entry(lambda line: '    {"A cheat of %s.", "%d"},\n'), "ko: placeholders")

    def test_english_copy(self):
        self.broken(self.CATALOG, self.entry(lambda line: '    {"A cheat of %s.", "A cheat of %s."},\n'), "left in English")

    def test_utf8(self):
        self.broken(self.CATALOG, lambda data: data.replace("한".encode("utf-8"), b"\xff", 1), "not UTF-8")

    def test_new_text_in_a_row(self):
        self.broken("gpu/vk/menu/hdr.cpp", lambda data: data + b'\nconst char* added = "A brand new row";\n',
                    '"A brand new row" is not in the catalog')

    def test_new_text_from_the_host(self):
        self.broken("host/wonder_online/transport.cpp", lambda data: data + b'\nvoid f() { status("A new status."); }\n',
                    '"A new status." is not in the catalog')


if __name__ == "__main__":
    unittest.main()
