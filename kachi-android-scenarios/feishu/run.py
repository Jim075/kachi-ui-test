"""Run one Feishu UI operation in an existing ego-browser task space."""
import argparse
import json
from pathlib import Path
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("action", choices=["import-word", "check-images", "send-reminder"])
parser.add_argument("config", type=Path, help="Local JSON with space, page and operation parameters")
args = parser.parse_args()
settings = json.loads(args.config.read_text())
script = Path(__file__).with_name(args.action + ".mjs").read_text()
subprocess.run(["ego-browser", "nodejs"], input="const config = " + json.dumps(settings) + ";\n" + script,
               text=True, check=True)
