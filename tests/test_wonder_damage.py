"""The Cheats tab's Yoshi & Nabbit damage: its rules (host/wonder_damage.h) and its lift patch; no game code."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'nx2'))
import oot_patches as P

MAIN = r'''
#include "wonder_damage.h"
#include <assert.h>
#include <stdio.h>

/* the hits the game's tables give: a Yoshi's, a Nabbit's, a harmless bump, an instant death, an empty request */
static const WdHit yoshi = {0, WD_KNOCKBACK_SMALL, -1, 1}, nabbit = {0, WD_ONLY_EFFECT, -1, -1},
                   bump = {0, WD_KNOCKBACK_SMALL, -1, -1}, lava = {1, WD_IGNORE, 5, -1}, none = {0, WD_IGNORE, -1, -1};

static int same(WdHit a, WdHit b) {
    return a.damage == b.damage && a.reaction == b.reaction && a.death == b.death && a.transition == b.transition;
}
static WdResult hit(WdPlayer *p, int mode, int who, WdHit in, WdHit *out) {
    *out = in;
    return wd_hit(p, mode, who, 1, out);
}
/* play for `frames` 60 Hz frames at `fps` */
static void play(WdPlayer *p, int frames, int fps) {
    for (int i = 0; i < frames * fps / 60; i++) wd_tick(p, WD_TWO_HITS, p->component, 0, 1, 60.0f / fps);
}
static void spawn(WdPlayer *p, uint64_t component) { wd_tick(p, WD_TWO_HITS, component, 0, 1, 1.0f); }

int main(void) {
    WdHit h;
    for (uint32_t t = 0; t < 16; t++)
        assert(wd_character(t) == (t >= 8 && t <= 11 ? WD_YOSHI : t == 7 ? WD_NABBIT : WD_NOBODY));

    {   /* Off, and every other character: the game's own */
        WdPlayer p = {0};
        assert(hit(&p, WD_OFF, WD_YOSHI, yoshi, &h) == WD_UNTOUCHED && same(h, yoshi));
        assert(hit(&p, WD_ONE_HIT, WD_NOBODY, yoshi, &h) == WD_UNTOUCHED && same(h, yoshi));
    }
    {   /* what does not count stays the game's in both modes */
        WdPlayer p = {0};
        for (int mode = WD_ONE_HIT; mode <= WD_TWO_HITS; mode++) {
            assert(hit(&p, mode, WD_YOSHI, bump, &h) == WD_UNTOUCHED && same(h, bump));
            assert(hit(&p, mode, WD_YOSHI, none, &h) == WD_UNTOUCHED && same(h, none));
            assert(hit(&p, mode, WD_NABBIT, bump, &h) == WD_UNTOUCHED && same(h, bump));
            assert(hit(&p, mode, WD_NABBIT, lava, &h) == WD_UNTOUCHED && same(h, lava));
        }
    }
    {   /* one hit */
        WdPlayer p = {0};
        assert(hit(&p, WD_ONE_HIT, WD_YOSHI, yoshi, &h) == WD_KILL && h.damage == 1);
        assert(hit(&p, WD_ONE_HIT, WD_NABBIT, nabbit, &h) == WD_KILL && h.damage == 1);
        WdHit shock = {0, WD_ELECTRIC, -1, -1};
        assert(hit(&p, WD_ONE_HIT, WD_NABBIT, shock, &h) == WD_KILL);
    }
    for (int fps = 60; fps <= 240; fps *= 2) {   /* two hits, the same game time of recovery at every rate */
        WdPlayer p = {0};
        spawn(&p, 100);
        assert(hit(&p, WD_TWO_HITS, WD_YOSHI, yoshi, &h) == WD_HURT && same(h, yoshi));
        play(&p, (int)WD_RECOVERY - 2, fps);
        assert(hit(&p, WD_TWO_HITS, WD_YOSHI, yoshi, &h) == WD_SWALLOWED && same(h, none));
        play(&p, 4, fps);
        assert(hit(&p, WD_TWO_HITS, WD_YOSHI, yoshi, &h) == WD_KILL && h.damage == 1);
    }
    {   /* Nabbit's first of two knocks back, without Yoshi's table switch */
        WdPlayer p = {0};
        spawn(&p, 100);
        assert(hit(&p, WD_TWO_HITS, WD_NABBIT, nabbit, &h) == WD_HURT && same(h, bump));
    }
    {   /* a power-up heals: the next hit is a first hit again */
        WdPlayer p = {0};
        spawn(&p, 100);
        assert(hit(&p, WD_TWO_HITS, WD_YOSHI, yoshi, &h) == WD_HURT);
        wd_heal(&p);
        play(&p, 150, 120);
        assert(hit(&p, WD_TWO_HITS, WD_YOSHI, yoshi, &h) == WD_HURT);
    }
    {   /* players apart: one's damage and healing are not the other's */
        WdPlayer a = {0}, b = {0};
        spawn(&a, 100), spawn(&b, 200);
        assert(hit(&a, WD_TWO_HITS, WD_YOSHI, yoshi, &h) == WD_HURT);
        assert(hit(&b, WD_TWO_HITS, WD_NABBIT, nabbit, &h) == WD_HURT);
        wd_heal(&b);
        play(&a, 150, 60), play(&b, 150, 60);
        assert(hit(&a, WD_TWO_HITS, WD_YOSHI, yoshi, &h) == WD_KILL);
        assert(hit(&b, WD_TWO_HITS, WD_NABBIT, nabbit, &h) == WD_HURT);
    }
    {   /* full again after a death, a respawn or a restart (a new component), a pit, or the cheat off */
        for (int way = 0; way < 4; way++) {
            WdPlayer p = {0};
            spawn(&p, 100);
            assert(hit(&p, WD_TWO_HITS, WD_YOSHI, yoshi, &h) == WD_HURT);
            if (way == 0) wd_tick(&p, WD_TWO_HITS, 101, 0, 1, 1.0f);
            if (way == 1) wd_tick(&p, WD_TWO_HITS, 100, 1, 1, 1.0f);
            if (way == 2) wd_tick(&p, WD_TWO_HITS, 100, 0, 0, 1.0f);
            if (way == 3) wd_tick(&p, WD_ONE_HIT, 100, 0, 1, 1.0f);
            assert(!p.hurt && p.recovery == 0);
        }
        WdPlayer p = {0};   /* an instant death while hurt leaves nothing behind either */
        spawn(&p, 100);
        assert(hit(&p, WD_TWO_HITS, WD_YOSHI, yoshi, &h) == WD_HURT);
        assert(hit(&p, WD_TWO_HITS, WD_YOSHI, lava, &h) == WD_UNTOUCHED && same(h, lava) && !p.hurt);
    }
    puts("ok");
    return 0;
}
'''


class Rules(unittest.TestCase):
    def test_rules(self):
        cc = os.environ.get('CC') or shutil.which('clang') or shutil.which('gcc')
        if not cc:
            self.skipTest('no C compiler')
        with tempfile.TemporaryDirectory() as tmp:
            source, exe = Path(tmp) / 'damage.c', Path(tmp) / 'damage.exe'
            source.write_text(MAIN, encoding='utf-8')
            subprocess.run([cc, '-std=c11', '-Wall', '-Werror', '-I', str(ROOT / 'host'), str(source), '-o', str(exe)],
                           check=True)
            self.assertEqual(subprocess.check_output([str(exe)], text=True).strip(), 'ok')


def lifted():
    """The patched functions' shape, as the lift writes them."""
    out = '#include "a64.h"\n'
    for addr in sorted({site[0] for site in P.WONDER_DAMAGE_SITES}):
        sigs = dict.fromkeys(site[2] for site in P.WONDER_DAMAGE_SITES if site[0] == addr)
        out += 'void f_%x(Ctx *__restrict A64_NOESC c) {\n%s}\n' % (addr, ''.join(sigs))
    return out


class LiftPatch(unittest.TestCase):
    def test_every_site_once(self):
        out = P.patch_wonder_player_damage(lifted())
        self.assertEqual(out.count('    hos_wonder_damage_tick(c, '), 1)
        self.assertEqual(out.count('    hos_wonder_damage_hit(c, c->x[19]);\n'), 2)
        self.assertEqual(out.count('    hos_wonder_damage_reset(c, c->x[0]);\n'), 1)
        self.assertEqual(out.count('    hos_wonder_item_get(c, c->x[0]);\n'), 1)
        self.assertEqual(out.count(P.WONDER_DAMAGE_DECL), 1)
        # the hit is looked at before the game reads its cost
        self.assertIn('L_80435918:;\n    hos_wonder_damage_hit(c, c->x[19]);\n' + P.WONDER_DAMAGE_COST, out)
        self.assertIn('L_80d246b0:;\n    hos_wonder_damage_hit(c, c->x[19]);\n' + P.WONDER_DAMAGE_COST, out)
        self.assertEqual(P.patch_wonder_player_damage(out), out)

    def test_other_code_is_left_alone(self):
        other = '#include "a64.h"\nvoid f_80000000(Ctx *__restrict A64_NOESC c) {\n}\n'
        self.assertEqual(P.patch_wonder_player_damage(other), other)

    def test_a_changed_function_stops_the_build(self):
        for addr in {site[0] for site in P.WONDER_DAMAGE_SITES}:
            with self.assertRaises(RuntimeError):
                P.patch_wonder_player_damage('void f_%x(Ctx *__restrict A64_NOESC c) {\n    return;\n}\n' % addr)


if __name__ == '__main__':
    unittest.main()
