"""Wondershot hides the unsupported temporal upscaler and frame-generation settings.

Verify the real menu model, stable shared config keys, and pure upscaler helper
behavior separately. No game or GPU is opened.

python -I -B tests/test_upscaler_rows.py [--cxx g++]
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

RUN_ALL_ARGS = ["--cxx", "{cxx}"]

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from menu_model_fixture import built_menu, module_rows  # noqa: E402
from srccut import block  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cxx", default="g++")
    args = parser.parse_args()
    # The Switch 2 render path does not expose the inherited temporal upscaler or frame-generation controls.
    pages, diagnostics = built_menu(args.cxx, ROOT)
    if diagnostics:
        raise SystemExit("menu model diagnostics: " + "; ".join(diagnostics))
    graphics = [r.key for r in pages["graphics"] if not r.heading]
    exposed = ("output_res", "sharpness", "frame_rate_cap", "nvidia_reflex", "upscaling")
    indices = [graphics.index(key) for key in exposed]
    if indices != sorted(indices):
        raise SystemExit("Wondershot's scaling and latency rows are out of order")
    if set(graphics) & {"dlss", "dlss_model", "dlss_pre_bloom", "resolution", "frame_generation", "frame_generation_by"}:
        raise SystemExit("Wondershot exposes a graphics setting whose game hooks aren't supported")
    # Inherited options keep stable keys even while their rows aren't exposed.
    saved = {r["value"]: r["key"].strip('"') for r in module_rows(ROOT) if "value" in r and "key" in r}
    for value, name in (("opts.resolution", "resolution"), ("opts.upscale", "upscaling"), ("opts.dlss", "dlss")):
        if saved.get("&" + value) != name:
            raise SystemExit("%s is not registered with the stable key %s" % (value, name))
    # The display filter is active Wonder functionality: only a real gameplay
    # image can publish the dimensions that decide whether scaling is needed.
    renderer = (ROOT / "gpu/vk/vk_replay.cpp").read_text(encoding="utf-8")
    present = block(renderer, "OutputTrialSource trial) {")
    if "menu_note_present_sizes(" not in block(present, "if (src) {", unique=False):
        raise SystemExit("The window filter must use the gameplay image dimensions, not the startup screen")
    menu = (ROOT / "gpu/vk/vk_menu.cpp").read_text(encoding="utf-8")
    if "value == &opts.upscale && !filter_needed()" not in block(menu, "bool row_fixed("):
        raise SystemExit("A 1:1 window must not let the player change a filter that has no effect")
    with tempfile.TemporaryDirectory(prefix="upscaler-rows-") as tmp:
        exe = Path(tmp) / "upscaler-rows"
        subprocess.run([args.cxx, "-std=c++20", "-Wall", "-Wextra", "-Werror",
                        str(ROOT / "tests" / "test_upscaler_rows.cpp"), "-o", str(exe)], check=True)
        subprocess.run([str(exe)], check=True)


if __name__ == "__main__":
    main()
