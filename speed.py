import json, os, sys, tempfile, time, urllib.request
os.environ["BENCHMATE_HOME"] = tempfile.mkdtemp()
from benchmate.brain import Brain
from benchmate.chat import ChatAgent, ChatClient, tool_list
from benchmate.config import Config
b = Brain(Config(folders=[tempfile.mkdtemp()]), lambda *a: None)
a, tools = ChatAgent(ChatClient(b.config), b.toolbox, None), tool_list(b.toolbox)
client = ChatClient(b.config); client.config.url = "http://127.0.0.1:11434/v1"; client.config.model = "benchmate"
for text in ("hi", "start the arduino software for me", "do I have new emails", "make it darker, 40"):
    s = time.time()
    _, calls, _ = client.send([*a.messages, {"role": "user", "content": a.stamped(text)}], tools)
    print(f"V1 {time.time()-s:5.1f}s {json.dumps(calls)[:120]}", flush=True)
