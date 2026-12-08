// Where the shader store goes (gpu/vk/spirv_pack.h): tests/test_portable_shader_store.py builds this, puts it in game folders
// and runs it from there. Opens default_dir() as vk_progcache.cpp does, puts one blob, and says what it found.
// SPDX-License-Identifier: GPL-3.0-or-later
#include <cstdio>

#include "spirv_pack.h"

int main() {
    const std::string dir = spirv_pack::default_dir();
    std::printf("source=%s\n", spirv_pack::dir_source());
    std::printf("dir=%s\n", dir.c_str());
    spirv_pack::Store store;
    const bool open = store.open(dir);
    const uint32_t words[] = {0x07230203, 1, 2, 3};
    const bool put = open && store.put(words, 4) >= 0;
    std::printf("open=%d\nput=%d\nid=%u\nblobs=%zu\n", open, put, open ? store.id() : 0, open ? store.blob_count() : 0);
    return 0;
}
