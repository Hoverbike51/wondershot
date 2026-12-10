"""The Cheats tab's Yoshi colours: what is recoloured and what is not (gpu/vk/yoshi_colour.h), the texture table's shape, and
its hash against the renderer's. Made-up pixels only; no game data."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import wonder_yoshi_textures as T

MAIN = r'''
#include "yoshi_textures.h"
#include "astc_reuse.h"
#include <cassert>
#include <cstdio>
#include <cstring>
#include <vector>
using namespace yoshi_colour;

static uint32_t one(int variant, Kind kind, uint32_t rgb, uint32_t to, uint8_t alpha = 255) {
    uint8_t p[4] = {(uint8_t)(rgb >> 16), (uint8_t)(rgb >> 8), (uint8_t)rgb, alpha};
    recolour(p, 1, 1, variant, kind, to);
    assert(p[3] == alpha);
    return (uint32_t)p[0] << 16 | p[1] << 8 | p[2];
}
static bool near(uint32_t a, uint32_t b, int by = 3) {
    for (int k = 0; k < 24; k += 8)
        if (abs((int)(a >> k & 255) - (int)(b >> k & 255)) > by) return false;
    return true;
}

int main() {
    const Kind kinds[] = {Skin, Board, Standee, Portrait, Icon, Glow, Emblem, Face, Plain};
    // belly white, outline, eye navy, saddle red, spike orange, shoe sole: never another Yoshi's body
    const uint32_t white = 0xebebeb, outline = 0x1e271e, navy = 0x1c2850, saddle = 0xb80000, spike = 0xf56a00;
    for (int v = 0; v < kVariants; v++)
        for (Kind k : kinds) {
            // the body colour becomes the one asked for
            assert(near(one(v, k, kDefault[v], 0x8030d0), 0x8030d0, 6));
            // asking for the Yoshi's own colour changes nothing
            assert(near(one(v, k, kDefault[v], kDefault[v]), kDefault[v]));
            for (uint32_t keep : {white, outline})
                assert(one(v, k, keep, 0x8030d0) == keep);
            if (k != Face) assert(one(v, k, spike, 0x8030d0) == spike);
        }
    for (int v = 0; v < kVariants; v++) {
        assert(one(v, Standee, navy, 0xff60b0) == navy);
        if (v != 1) assert(one(v, Skin, saddle, 0xff60b0) == saddle);
    }
    assert(one(1, Skin, saddle, 0x3499d0) == saddle);      // (Red's saddle is a purer red than its body)
    assert(one(2, Skin, 0xe0c420, 0xff60b0) == 0xe0c420);  // (the model's soles, beside Yellow's body)
    assert(one(0, Skin, 0xaa5528, 0xff60b0) == 0xaa5528);  // (Green's brown shoes)
    assert(one(3, Skin, 0x783296, 0xff60b0) == 0x783296);  // (Light blue's purple shoes)
    assert(one(1, Standee, 0xa4604f, 0x3499d0) == 0xa4604f);   // (the Goomba)
    // dark and grey colours stay so on texels brighter and purer than the Yoshi's own (the menus' pictures)
    const uint32_t art[kVariants] = {0x40d208, 0xf05848, 0xebdc0a, 0x40b4ff};
    for (int v = 0; v < kVariants; v++) {
        const uint32_t black = one(v, Standee, art[v], 0x303038), white = one(v, Standee, art[v], 0xe4e4ec);
        for (int k = 0; k < 24; k += 8) assert((black >> k & 255) < 100 && (white >> k & 255) > 200);
        const Hsv w = to_hsv(white >> 16, white >> 8 & 255, white & 255);
        assert(w.s < 0.1f);
    }
    // shading stays in order: a darker texel of the body stays darker
    const uint32_t light = one(0, Skin, 0x38c000, 0xff60b0), dark = one(0, Skin, 0x207000, 0xff60b0);
    assert((light >> 16) > (dark >> 16));

    {   // Yellow's standee: a patch of the pale sole colour stays, the body round it changes, a thin line of it changes too
        const int n = 32;
        std::vector<uint8_t> img(n * n * 4, 255);
        auto set = [&](int x, int y, uint32_t c) {
            uint8_t* p = &img[(y * n + x) * 4];
            p[0] = c >> 16, p[1] = c >> 8, p[2] = c;
        };
        for (int y = 0; y < n; y++)
            for (int x = 0; x < n; x++) set(x, y, 0xebdc0a);
        for (int y = 8; y < 20; y++)
            for (int x = 8; x < 20; x++) set(x, y, 0xfde42d);
        for (int x = 0; x < n; x++) set(x, 28, 0xfde42d);
        recolour(img.data(), n, n, 2, Standee, 0x3499d0);
        auto at = [&](int x, int y) { const uint8_t* p = &img[(y * n + x) * 4]; return (uint32_t)p[0] << 16 | p[1] << 8 | p[2]; };
        assert(at(13, 13) == 0xfde42d);
        assert((at(2, 2) & 255) > 128);
        assert((at(13, 28) & 255) > 128);
    }

    // one Yoshi's colour is its own; reset takes only it back
    assert(g_serial == 0);
    for (int v = 0; v < kVariants; v++) assert(custom(v) == -1);
    set_custom(1, 0x000000);   // (black is a colour, not "unset")
    set_custom(3, 0xff60b0);
    assert(custom(1) == 0 && custom(3) == 0xff60b0 && custom(0) == -1 && custom(2) == -1 && g_serial == 2);
    set_custom(1, -1);
    assert(custom(1) == -1 && custom(3) == 0xff60b0 && g_serial == 3);
    set_custom(1, -1);
    assert(g_serial == 3);

    // the table: sorted, found by its hash and size, every Yoshi with the same set of pictures
    int count[kVariants] = {};
    const int total = (int)(sizeof kTextures / sizeof kTextures[0]);
    for (int i = 0; i < total; i++) {
        const Texel& t = kTextures[i];
        assert(!i || kTextures[i - 1].hash < t.hash);
        assert(size_known(t.width, t.height) && find(t.hash, t.width, t.height) == i);
        assert(find(t.hash, t.width + 1, t.height) == -1);
        count[t.variant]++;
    }
    for (int v = 1; v < kVariants; v++) assert(count[v] == count[0]);

    // the generator's hash is the renderer's
    for (int n : {0, 5, 12, 31, 32, 100, 4096}) {
        std::vector<uint8_t> d(n);
        for (int i = 0; i < n; i++) d[i] = (uint8_t)(i * 7 + 3);
        printf("%d %016llx\n", n, (unsigned long long)astc_reuse::xxh64(d.data(), n, 0));
    }
    return 0;
}
'''


class YoshiColourTest(unittest.TestCase):
    def test_rules_table_and_hash(self):
        cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++')
        self.assertIsNotNone(cxx, 'a C++ compiler is required (CXX)')
        with tempfile.TemporaryDirectory() as tmp:
            main = Path(tmp) / 'main.cpp'
            exe = Path(tmp) / ('t.exe' if os.name == 'nt' else 't')
            main.write_text(MAIN, encoding='utf-8')
            subprocess.run([cxx, '-std=c++20', '-O1', '-Wall', '-Werror', '-static', '-I' + str(ROOT / 'gpu' / 'vk'),
                            str(main), '-o', str(exe)], check=True)
            out = subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout
        lines = out.split('\n')[:-1]
        self.assertEqual(len(lines), 7)
        for line in lines:
            n, h = line.split()
            self.assertEqual(T.xxh64(bytes((i * 7 + 3) & 255 for i in range(int(n)))), int(h, 16), n)

    def test_kinds_match(self):
        src = (ROOT / 'gpu' / 'vk' / 'yoshi_colour.h').read_text(encoding='utf-8')
        body = src.split('enum Kind : uint8_t {')[1].split('};')[0]
        self.assertEqual(tuple(re.findall(r'^\s*(\w+),', body, re.M)), T.KINDS)

    def test_hoppycat_colours_match_material_animations(self):
        header = (ROOT / 'gpu' / 'vk' / 'yoshi_textures.h').read_text(encoding='utf-8')
        for form in ('JumpUni', 'JumpUniSuper'):
            for variant in range(4):
                name = f'{form}BodyMat_Alb.{7 + variant}'
                self.assertEqual(T.model(name), (variant, 'Skin'))
                self.assertRegex(header, rf', {variant}, Skin\}},\s*// {re.escape(name)}\n')
                self.assertIsNone(T.model(f'{form}SpikeMat_Alb.{7 + variant}'))
            self.assertIsNone(T.model(f'{form}BodyMat_Alb.6'))
            self.assertIsNone(T.model(f'{form}BodyMat_Alb.11'))

    def test_game_and_dlc_dump_layouts(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [Path(tmp, sub) for sub in ('romfs', 'dlc/romfs', 'dlc')]
            for path in paths:
                (path / 'Model').mkdir(parents=True, exist_ok=True)
            self.assertEqual([Path(root) for root in T.romfs_roots(tmp)], paths)

    def test_transformation_lookup_remains_variant_specific(self):
        header = (ROOT / 'gpu' / 'vk' / 'yoshi_textures.h').read_text(encoding='utf-8')
        for material in ('YoshiBallBody', 'YoshiBallFace', 'YoshiBallEyelid',
                         'YoshiBalloonBody', 'YoshiBalloonFace', 'YoshiKuriboEgg', 'YoshiParachute'):
            variants = {int(v) for v in re.findall(r', ([0-3]), (?:Skin|Face)\},\s*// ' + material + r'Mat_Alb\.', header)}
            self.assertEqual(variants, set(range(4)), material)
        # No variant suffix means pixel identity doesn't tell us which player is using it.
        for material in ('YoshiBlockSinkFace', 'YoshiNose', 'YoshiSlimeBody', 'YoshiSlimeEyeBody',
                         'JumpUniBody', 'SlimeBody'):
            self.assertIsNone(T.model(material + 'Mat_Alb'))

    def test_pictures(self):
        self.assertEqual(T.picture('CharaImgYoshiRed^w'), (1, 'Portrait'))
        self.assertEqual(T.picture('KakashiYoshiYellow11'), (2, 'Plain'))
        self.assertEqual(T.picture('IconDummyKakashiYoshiBlue01'), (3, 'Glow'))
        self.assertIsNone(T.picture('CharaImgOutlineYoshiRed^s'))
        self.assertEqual(T.model('YoshiFaceMat_Alb.6'), (2, 'Face'))
        self.assertEqual(T.model('BlockCharaBMat_Alb.11'), (2, 'Emblem'))
        self.assertIsNone(T.model('BlockCharaBMat_Alb.1'))
        self.assertIsNone(T.model('YoshiEyeMat_Alb'))


if __name__ == '__main__':
    unittest.main()
