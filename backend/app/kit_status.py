"""`operator_kit.py status` without the folders of Clip covers and the Carousel Engine.

They keep their own work inside the library (stills, videos, a Chrome profile) and change it all the time, so the workspace looked changed after every carousel (seen on
Sakshi's laptop, 2026-12-31), and reading gigabytes made the page wait. No episode, decision or id is in them. The kit itself is protected and stays as it is: this only
runs it with those folders left out, on both sides of the comparison. Run as a script: kit_status.py <workspace>."""
import argparse
import importlib.util
import os
import sys
from pathlib import Path

OWN = ("Clip Covers", "Carousel Engine", "Reels Cutter")                 # directly in the library; the same names elsewhere are still checked


def main(ws: str) -> int:
    spec = importlib.util.spec_from_file_location("operator_kit", Path(ws) / "operator" / "operator_kit.py")
    kit = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(kit)
    out = tuple(os.path.join(kit.LIB, x) + os.sep for x in OWN)
    walk, load = os.walk, kit.load

    def fewer(top, *a, **kw):
        for root, dirs, files in walk(top, *a, **kw):
            if os.path.relpath(root, ws) == kit.LIB:
                dirs[:] = [d for d in dirs if d not in OWN]
            yield root, dirs, files

    def known(path):
        m = load(path)
        if isinstance(m.get("files"), dict):             # what an earlier checkpoint recorded of them
            m["files"] = {k: v for k, v in m["files"].items() if not k.replace("/", os.sep).replace("\\", os.sep).startswith(out)}
        return m
    os.walk, kit.load = fewer, known
    try:
        return kit.cmd_status(argparse.Namespace(ws=ws))
    finally:
        os.walk = walk


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
