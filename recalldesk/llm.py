"""LLM backend: `claude -p` (Haiku) with real token usage. Fixed Claude Code overhead is calibrated and subtracted."""
import json, os, re, subprocess, time

RUN_DIR = os.path.expanduser("~/.cache/contextcon/run")
os.makedirs(RUN_DIR, exist_ok=True)

def ask(system, prompt, model="haiku"):
    t0 = time.time()
    for attempt in range(3):
        p = subprocess.run(["claude", "-p", "--model", model, "--output-format", "json", "--tools", "",
                            "--system-prompt", system, "--setting-sources", "", "--no-session-persistence", prompt],
                           capture_output=True, text=True, cwd=RUN_DIR, timeout=300)
        try:
            j = json.loads(p.stdout); break
        except ValueError:
            time.sleep(3)
    else:
        raise RuntimeError("claude -p failed: " + p.stderr[:300])
    u = j["usage"]
    total_in = u["input_tokens"] + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)
    return {"text": j.get("result", ""), "in_raw": total_in, "out": u["output_tokens"],
            "sec": round(time.time() - t0, 2), "cost_usd": j.get("total_cost_usd", 0)}

_OVERHEAD = None
def overhead():
    """Input tokens Claude Code adds to every call regardless of our prompt (measured with a trivial prompt)."""
    global _OVERHEAD
    if _OVERHEAD is None:
        _OVERHEAD = ask("Reply with OK.", "OK?")["in_raw"]
    return _OVERHEAD

def parse_json(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m: return None
    try: return json.loads(m.group(0))
    except ValueError: return None
