"""Minimal Postgres access through the `psql` CLI (keeps RecallDesk stdlib-only).
Connection: RECALLDESK_PG_HOST/PORT/USER/DB (default 127.0.0.1:55432 recalldesk/recalldesk); psql binary: RECALLDESK_PSQL.
Values are passed as psql variables (:'name'), which psql quotes safely; SQL text is fed on stdin."""
import json, os, shutil, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
_LOCAL = os.path.expanduser("~/.local/pg18")  # user-space install made by scripts/pg_local.sh

def _psql():
    p = os.environ.get("RECALLDESK_PSQL") or shutil.which("psql")
    if not p and os.path.exists(f"{_LOCAL}/usr/lib/postgresql/18/bin/psql"):
        p = f"{_LOCAL}/usr/lib/postgresql/18/bin/psql"
    if not p: raise RuntimeError("psql not found: set RECALLDESK_PSQL or run scripts/pg_local.sh")
    return p

def _env():
    e = dict(os.environ)
    lib = f"{_LOCAL}/usr/lib/x86_64-linux-gnu"
    if os.path.isdir(lib): e["LD_LIBRARY_PATH"] = lib + ":" + e.get("LD_LIBRARY_PATH", "")
    return e

def conn_args():
    g = os.environ.get
    return ["-h", g("RECALLDESK_PG_HOST", "127.0.0.1"), "-p", g("RECALLDESK_PG_PORT", "55432"),
            "-U", g("RECALLDESK_PG_USER", "recalldesk"), "-d", g("RECALLDESK_PG_DB", "recalldesk")]

def run_sql(sql, **vars):
    """Runs SQL (stdin) with psql variables; returns stdout text (unaligned, tuples only)."""
    cmd = [_psql(), *conn_args(), "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1"]
    for k, v in vars.items():
        cmd += ["-v", f"{k}={'' if v is None else v}"]
    p = subprocess.run(cmd, input=sql, capture_output=True, text=True, env=_env(), timeout=60)
    if p.returncode: raise RuntimeError("psql: " + p.stderr.strip()[:400])
    return p.stdout.rstrip("\n")

def run_file(path):
    p = subprocess.run([_psql(), *conn_args(), "-X", "-q", "-v", "ON_ERROR_STOP=1", "-f", path],
                       capture_output=True, text=True, env=_env(), timeout=120)
    if p.returncode: raise RuntimeError("psql: " + p.stderr.strip()[:400])

def rows(sql, **vars):
    """SELECT ... -> list of dicts (wrapped in json_agg server-side)."""
    out = run_sql(f"SELECT coalesce(json_agg(x), '[]') FROM ({sql.rstrip().rstrip(';')}) x;", **vars)
    return json.loads(out or "[]")

def reset():
    """Re-creates schema parcelo from data/pg/seed.sql (fresh ticket queue for every run)."""
    run_file(os.path.join(HERE, "..", "data", "pg", "seed.sql"))

SNAPSHOT_SQL = "SELECT parcelo.account_snapshot(:'cust');"

def account_snapshot(customer_id):
    return run_sql(SNAPSHOT_SQL, cust=customer_id)

def open_tickets():
    return rows("SELECT id, customer_id AS customer, subject, body FROM parcelo.tickets WHERE status = 'open' ORDER BY received_seq")

def write_back(tid, **f):
    """Writes the outcome of one ticket back to the ticket queue (system of record)."""
    run_sql("""UPDATE parcelo.tickets SET status = 'resolved', handled_by = :'handled_by', source = :'source',
               escalated = :'escalated'::bool, reused_from = string_to_array(nullif(:'reused_from', ''), ','),
               memory_saved = nullif(:'memory_saved', ''), meko_conversation_id = :'conv', meko_datapack_id = :'dp',
               reply = :'reply', resolved_at = now() WHERE id = :'tid';""",
            tid=tid, handled_by=f["handled_by"], source=f["source"], escalated=str(bool(f["escalated"])).lower(),
            reused_from=",".join(f.get("reused_from") or []), memory_saved=f.get("memory_saved") or "",
            conv=f.get("conv") or "", dp=f.get("dp") or "", reply=f.get("reply", ""))
