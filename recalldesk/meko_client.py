"""Minimal Meko MCP client (stdlib only). Talks JSON-RPC to the local Meko server."""
import json, subprocess, urllib.request, urllib.error, shutil

URL = "http://127.0.0.1:7777/mcp"

def _token():
    return subprocess.check_output([shutil.which("meko") or "meko", "token"], text=True).strip()

class Meko:
    def __init__(self, agent_id="recalldesk", datapack_id=None):
        self.token = _token(); self.agent_id = agent_id; self.datapack_id = datapack_id; self._id = 0; self.conv = None
    def as_agent(self, agent_id):
        m = Meko.__new__(Meko); m.__dict__.update(self.__dict__); m.agent_id = agent_id; return m
    def call(self, tool, **args):
        self._id += 1
        if self.datapack_id and "datapack_id" not in args and not tool.startswith(("datapack_list", "datapack_create", "project_", "conversation_create")):
            args["datapack_id"] = self.datapack_id
        if self.conv and "conversation_id" not in args and tool != "conversation_create":
            args["conversation_id"] = self.conv
        if self.agent_id and "agent_id" not in args and not tool.startswith(("datapack_", "project_", "knowledgebase_delete")):
            args["agent_id"] = self.agent_id
        body = json.dumps({"jsonrpc": "2.0", "id": self._id, "method": "tools/call",
                           "params": {"name": tool, "arguments": args}}).encode()
        req = urllib.request.Request(URL, body, {"Authorization": "Bearer " + self.token,
                                                 "Content-Type": "application/json",
                                                 "Accept": "application/json, text/event-stream"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                resp = json.load(r)
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{tool}: HTTP {e.code} {e.read()[:300]!r}")
        if "error" in resp:
            raise RuntimeError(f"{tool}: {resp['error']}")
        res = resp["result"]
        text = "".join(c.get("text", "") for c in res.get("content", []))
        if res.get("isError"):
            raise RuntimeError(f"{tool}: {text}")
        try:
            return json.loads(text)
        except ValueError:
            return text
