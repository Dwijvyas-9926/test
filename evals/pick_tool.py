"""Checks whether a free model picks the right action. Needs a running model, so not part of pytest.

    python evals/pick_tool.py --url http://localhost:11434/v1 --model benchmate
"""

import argparse
import json
import os
import tempfile
import time
from pathlib import Path

CASES = [  # request, acceptable first tools, text the arguments must have, and must not have
    ("I can't find my drop zone detection code, can you locate it?", "search_files", "drop"),
    ("Please organise the mess in my Downloads", "sort_folder", "Downloads"),
    ("start the arduino software for me", "start_app", "rduino"),
    ("how much space is left on my laptop", "laptop_status", ""),
    ("do I have any new emails from my professor?", "check_email", ""),
    ("search the web for ESP32-S3 deep sleep current", "web_search research", "S3"),
    ("research which IMU is best for a small drone and give me a report", "research", "IMU"),
    ("my drone code stopped working since yesterday, what is different?", "what_changed", ""),
    ("is my portfolio website up?", "check_websites", ""),
    ("record the readings from my board on COM5", "record_serial", "COM5"),
    ("every morning at 8 give me a summary of my email", "schedule", "08:00", "days"),
    ("make a file notes.txt in Documents that says buy M3 screws", "write_text_file", "M3 screws"),
    ("write a draft reply to ravi@example.com saying I come on Monday", "draft_email", "ravi@"),
    ("delete old.txt from my Documents", "recycle_files", "old.txt"),
    ("read the BME280 datasheet in Documents and tell me the max voltage",
     "search_files read_file list_folder", ""),
    ("thanks, that's all", "", ""),
]


def main():
    options = argparse.ArgumentParser()
    options.add_argument("--url", required=True)
    options.add_argument("--model", required=True)
    options = options.parse_args()

    home = Path(tempfile.mkdtemp())
    os.environ["BENCHMATE_HOME"] = str(home / "data")
    folders = [home / "Documents", home / "Downloads"]
    for folder in folders:
        folder.mkdir()
    from benchmate.brain import Brain
    from benchmate.chat import ChatAgent, ChatClient, groups_for
    from benchmate.config import Config

    config = Config(folders=[str(f) for f in folders], url=options.url, model=options.model)
    brain = Brain(config, lambda *event: None)
    client, passed = ChatClient(config), 0
    for request, wanted, needle, *wrong in CASES:
        agent = ChatAgent(client, brain.toolbox, lambda question: False)
        tools = [
            {"type": "function", "function": {
                "name": t["name"], "description": t["description"],
                "parameters": t["input_schema"],
            }} for t in brain.toolbox.definitions({"basic"} | groups_for(request))
        ]
        start = time.time()
        text, calls, _ = client.send(
            [*agent.messages, {"role": "user", "content": agent.stamped(request)}], tools
        )
        name = calls[0]["function"]["name"] if calls else ""
        arguments = calls[0]["function"]["arguments"] if calls else ""
        try:
            valid = not calls or bool(json.loads(arguments or "{}")) or not needle
        except ValueError:
            valid = False
        good = name in wanted.split() if wanted else not calls
        good = good and valid and needle.lower() in arguments.lower()
        good = good and not any(w in arguments for w in wrong)
        passed += good
        print(
            f"{'PASS' if good else 'FAIL'} {time.time() - start:5.0f}s {len(tools):2} tools  "
            f"{request[:52]:52}  {name}{arguments[:110]} {'' if calls else text[:80]!r}",
            flush=True,
        )
    print(f"{passed} of {len(CASES)}")


if __name__ == "__main__":
    main()
