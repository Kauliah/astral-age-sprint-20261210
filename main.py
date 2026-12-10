#!/usr/bin/env python3
"""Astral Age Sprint entrypoint.

Copies the sheet of stills (keyframes.jpg) to the grader's output path
and prints that path. The video itself is made by make_video.py, run on
the author's own machine; this file only hands in the sheet.
"""
import os
import shutil
import sys

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "keyframes.jpg")
if not os.path.exists(SRC):
    print("keyframes.jpg missing — run make_video.py first", file=sys.stderr)
    raise SystemExit(1)

out = os.path.join(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"), "entry.png")
shutil.copyfile(SRC, out)
print(out)
