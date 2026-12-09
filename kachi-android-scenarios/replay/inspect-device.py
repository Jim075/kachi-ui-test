from datetime import datetime
from html import escape
from io import BytesIO
from pathlib import Path
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from PIL import Image, ImageDraw

base = Path(__file__).resolve().parents[2]
scratch = Path(__file__).resolve().parent
adb = ["adb", "-P", os.environ.get("ADB_SERVER_PORT", "5037"), "-s", os.environ["ANDROID_SERIAL"]]

def device(*args):
    return subprocess.check_output([*adb, *args], timeout=22)

def snapshot(path, mask=False):
    png = device("exec-out", "screencap", "-p")
    with Image.open(BytesIO(png)) as im:
        if mask:
            im = im.convert("RGB")
            ImageDraw.Draw(im).rectangle((0, 1140, im.width, 1620), fill="#303134")
            im.save(path)
        else:
            im.verify()
            path.write_bytes(png)

def hierarchy():
    remote = "/data/local/tmp/kachi-scenarios.xml"
    device("shell", "uiautomator", "dump", remote)
    return list(ET.fromstring(device("exec-out", "cat", remote)).iter("node"))

def listing():
    for n in hierarchy():
        desc, val, kind, rid, box = (n.get(key, "") for key in ("content-desc", "text", "class", "resource-id", "bounds"))
        label = val or desc
        if "com.google.android.gms:id/account_" in rid:
            label = "[Google 账号]"
        if rid or label or kind.endswith("EditText"):
            print(box, rid.split("/")[-1], kind.split(".")[-1], "选中" if n.get("selected") == "true" else "", label)

cmd, *args = sys.argv[1:]
if cmd == "view":
    snapshot(scratch / "current.png")
    with Image.open(scratch / "current.png") as im:
        im.thumbnail((445, 1000))
        im.save(scratch / "view.png")
elif cmd == "ui":
    listing()
elif cmd == "tap":
    device("shell", "input", "tap", *args)
elif cmd == "swipe":
    device("shell", "input", "swipe", *args)
elif cmd == "back":
    device("shell", "input", "keyevent", "KEYCODE_BACK")
elif cmd == "input":
    device("shell", "input", "text", args[0].replace(" ", "%s"))
