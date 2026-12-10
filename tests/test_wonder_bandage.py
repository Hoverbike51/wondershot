"""The procedural gameplay bandages: exact surface identification, no alpha edits, localized at each mip."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PROGRAM = r"""
#include "wonder_bandage.h"
#include <cassert>
#include <vector>
int main() {
    using namespace wonder_bandage;
    assert(surface(0xde5d71c17e95fae7ULL,512,512)==0);
    assert(surface(0xae7daf85f6163479ULL,512,512)==1);
    assert(surface(0x4a3ecfafb7f7c96cULL,512,512)==4);
    // PlayerYoshiAnm's face atlases use the same cheek UV as their base-model counterparts.
    assert(surface(0x963af612ab87caafULL,512,512)==1);
    assert(surface(0x74b7bcffa4fd9c55ULL,512,512)==2);
    assert(surface(0xb4a5616f10ffa46dULL,512,512)==3);
    assert(surface(0x04e2fa0e90171e52ULL,512,512)==4);
    assert(surface(0xf540cc279a139f51ULL,512,512)==-1); // Nabbit's bag is not changed.
    assert(surface(0x8aada3ba600138d9ULL,128,128)==-1); // Not the world-map Yoshi model.
    assert(surface(0xd9c6a1b18949d69fULL,128,128)==-1); // Nor world-map Nabbit.
    for (int skin=0; skin<=4; ++skin) for (unsigned dim : {512u,256u,128u,64u}) {
        const Placement* spots = skin ? kYoshiCheeks : &kNabbitEarWrap;
        const int count = skin ? 2 : 1;
        std::vector<uint8_t> image(dim*dim*4, 231);
        apply(image.data(), dim, dim, dim, 0, skin);
        const auto blue_at = [&](float u, float v) {
            return image[4 * (unsigned(v*dim)*dim + unsigned(u*dim)) + 2];
        };
        for (int i=0; i<count; ++i) assert(blue_at(spots[i].u, spots[i].v) < 231);
        if (skin == 0) {
            // Points measured on the front, outside and back of both mirrored ears.
            assert(blue_at(.1325f,.8304f) < 231 && blue_at(.1895f,.8276f) < 231);
            assert(blue_at(.2355f,.8224f) < 231);
            // Nabbit's old cheek strips are gone.
            assert(blue_at(.154f,.186f) == 231 && blue_at(.370f,.186f) == 231);
        } else {
            assert(blue_at((spots[0].u+spots[1].u)/2, (spots[0].v+spots[1].v)/2) == 231);
        }
        std::vector<uint8_t> split(dim*dim*4, 231);
        const unsigned half = dim/2;
        apply(split.data(), dim, half, dim, 0, skin);
        apply(split.data()+4*dim*half, dim, dim-half, dim, half, skin);
        assert(split == image);
        unsigned changes=0;
        for (unsigned y=0; y<dim; ++y) for(unsigned x=0; x<dim; ++x) {
            auto* q=&image[4*(y*dim+x)];
            assert(q[3]==231);
            if(q[0]!=231 || q[1]!=231 || q[2]!=231) {
                bool in_bandage = false;
                for (int i=0; i<count; ++i) {
                    const auto p = spots[i];
                    in_bandage |= std::abs(float(x)-p.u*dim) < (p.width/2+.01f)*dim+2 &&
                                  std::abs(float(y)-p.v*dim) < .04f*dim+2;
                }
                assert(in_bandage);
                ++changes;
            }
        }
        assert(changes>0 && changes<dim*dim/50);
    }
}
"""
class Bandage(unittest.TestCase):
    def test_decal(self):
        compiler = os.getenv("CXX") or shutil.which("clang++") or shutil.which("g++")
        if not compiler:
            self.skipTest("no C++ compiler")
        with tempfile.TemporaryDirectory() as tmp:
            src, exe = Path(tmp)/"decal.cpp", Path(tmp)/"decal.exe"
            src.write_text(PROGRAM,encoding="utf-8")
            subprocess.run([compiler,"-std=c++17","-Wall","-Werror",*(["-static"] if os.name=="nt" else []),"-I",str(ROOT/"gpu/vk"),str(src),"-o",str(exe)],check=True)
            subprocess.run([str(exe)],check=True)

if __name__=="__main__":
    unittest.main()
