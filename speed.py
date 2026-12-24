import json, os, sys, tempfile, time, urllib.request
os.environ["BENCHMATE_HOME"] = tempfile.mkdtemp()
from benchmate.brain import Brain
from benchmate.chat import ChatAgent, ChatClient, tool_list
from benchmate.config import Config
b = Brain(Config(folders=[tempfile.mkdtemp()]), lambda *a: None)
a, tools = ChatAgent(ChatClient(b.config), b.toolbox, None), tool_list(b.toolbox)
for text in ("hi", "start the arduino software for me", "do I have new emails", "make it darker, 40"):
    body = {"model": "qwen3.5:4b", "stream": False, "think": False, "tools": tools, "options": {"temperature": 0, "num_predict": 60, "num_ctx": 16384} | {"batch128": {"num_batch": 128}, "batch2048": {"num_batch": 2048}}.get(sys.argv[1], {}),
            "messages": [*a.messages, {"role": "user", "content": a.stamped(text)}]}
    s = time.time()
    try:
        r = json.load(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:11434/api/chat", json.dumps(body).encode()), timeout=600))
        print(f"NATIVE {sys.argv[1]} {time.time()-s:5.1f}s read {r.get('prompt_eval_count')} in {r.get('prompt_eval_duration',0)/1e9:.1f}s wrote {r.get('eval_count')} in {r.get('eval_duration',0)/1e9:.1f}s {json.dumps(r['message'])[:160]}", flush=True)
    except Exception as e: print("NATIVE", e, getattr(e, "read", lambda: b"")()[:300])
