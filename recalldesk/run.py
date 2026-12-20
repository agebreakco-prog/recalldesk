"""RecallDesk experiment. Usage: python3 run.py baseline|recalldesk|recalldesk-pg [--limit N]
baseline   : every ticket solved with the whole runbook in the prompt, no memory (typical stateless support bot).
recalldesk : Meko context_search per ticket (KB chunks + approved memories from ALL agents), approved fixes are
             saved with memory_add and promoted to collective memory. Two agents (different agent_id) share one datapack.
recalldesk-pg : recalldesk + Postgres. Tickets are read from the Postgres ticket queue; per ticket the agent blends
             Meko context (KB + collective memory) with the customer's account rows (parcelo.account_snapshot) and writes the
             outcome back to Postgres. Memories store the pattern + data signal + generic fix, never customer rows."""
import base64, json, os, re, sys, time, glob
sys.path.insert(0, os.path.dirname(__file__))
import llm, agent
from meko_client import Meko

HERE = os.path.dirname(os.path.abspath(__file__)); DATA = os.path.join(HERE, "..", "data")
OUT = os.path.join(HERE, "..", "results"); os.makedirs(OUT, exist_ok=True)
FIXES = json.load(open(os.path.join(DATA, "human_fixes.json")))
TICKETS = json.load(open(os.path.join(DATA, "tickets.json")))
RB = {"RC-LABEL-DPI": "RB-101", "RC-WEBHOOK-SIG": "RB-201", "RC-CSV-BOM": "RB-301", "RC-2FA-DRIFT": "RB-401",
      "RC-RATE-429": "RB-202", "RC-INVOICE-VAT": "RB-501", "RC-SSO-CLAIM": "RB-402", "RC-TRACKING-DELAY": "RB-203"}
ENGINEER_MINUTES = 25  # assumption: one human escalation costs 25 min of senior-engineer time

def kb_sections():
    s = {}
    for f in sorted(glob.glob(os.path.join(DATA, "kb", "*.md"))):
        for sec in re.split(r"\n(?=## )", open(f).read()):
            m = re.search(r"\((RB-\d+)\)", sec.split("\n")[0])
            if m: s[m.group(1)] = sec.strip()
    return s
SECTIONS = kb_sections()

def engineer_fix(rc):
    return FIXES[rc].get("fix") or SECTIONS[RB[rc]]

def approved(rc, reply):
    """Approval gate. In production a human clicks Approve; here the reviewer applies the rubric."""
    low = reply.lower()
    return all(any(k in low for k in grp) for grp in FIXES[rc]["rubric"])

def est_tokens(chars): return round(chars / 4)

def run(mode, limit=None):
    over = llm.overhead()
    tickets = TICKETS[:limit] if limit else TICKETS
    mk = None
    if mode == "recalldesk":
        mk = Meko("recalldesk:setup")
        mk.conv = mk.call("conversation_create", title="recalldesk setup")["id"]
        dp = mk.call("datapack_create", name=f"recalldesk-{int(time.time())}")
        mk.datapack_id = dp["datapack_id"]
        ups = []
        for f in sorted(glob.glob(os.path.join(DATA, "kb", "*.md"))):
            ups.append(mk.call("knowledgebase_upload_file", path=os.path.abspath(f)))
        for up in ups:
            for _ in range(60):
                st = mk.call("knowledgebase_document_status", document_key=up["document_key"])
                if st.get("state") == "completed": break
                time.sleep(2)
        time.sleep(5)
        agents = [mk.as_agent("recalldesk:tier1-a"), mk.as_agent("recalldesk:tier1-b")]
        print("datapack", mk.datapack_id, flush=True)
    full_kb = "\n\n".join(open(f).read() for f in sorted(glob.glob(os.path.join(DATA, "kb", "*.md"))))
    seen = {}; rows = []; saved = {}
    for i, t in enumerate(tickets):
        rc = t["root_cause"]; first = rc not in seen; seen[rc] = seen.get(rc, 0) + 1
        row = {"n": i + 1, "id": t["id"], "subject": t["subject"], "root_cause": rc, "first_of_cause": first,
               "documented": FIXES[rc]["documented"], "mode": mode}
        t0 = time.time(); tok_in = tok_out = 0; chars = 0; calls = 0
        mem_used = []
        if mode == "baseline":
            ctx = full_kb; ag = None
        else:
            ag = agents[i % 2]; row["agent"] = ag.agent_id
            ag.conv = ag.call("conversation_create", title=f"{t['id']} {t['subject']}", session_id=t["id"])["id"]
            res = ag.call("context_search", query=t["subject"] + ". " + t["body"], limit=3)["results"]
            parts = []
            for c in res.get("knowledge_base", [])[:4]:
                txt = c["chunk_text"]
                if txt.startswith("Document:"):
                    parts.append("[KB RUNBOOK] " + txt)
                else:  # a promoted memory (collective memory) comes back through the knowledge base
                    who = next((v for k, v in saved.items() if k[:80] in txt), ("?", "?"))
                    parts.append(f"[COLLECTIVE MEMORY {c['id'][:8]}, approved resolution saved by {who[0]} from {who[1]}] " + txt)
                    mem_used.append({"id": c["id"], "by": who[0], "ticket": who[1], "score": round(c.get("rerank_score", 0), 2)})
            ctx = "\n\n".join(parts) or "(nothing found)"
            row["meko_tokens_saved"] = 0
        r = agent.solve(t, ctx); calls += 1
        tok_in += r["in_raw"] - over; tok_out += r["out"]; chars += r["prompt_chars"]
        j = r["json"]; reply = j.get("reply", ""); diag = j.get("diagnosis", "")
        solved = bool(j.get("can_solve")) and approved(rc, reply)
        escalated = False
        if not solved:
            escalated = True  # agent could not solve (or its answer failed the approval gate): human engineer fixes it
            d = agent.draft_from_fix(t, engineer_fix(rc)); calls += 1
            tok_in += d["in_raw"] - over; tok_out += d["out"]; chars += d["prompt_chars"]
            reply, diag = d["json"].get("reply", ""), d["json"].get("diagnosis", "")
        correct = approved(rc, reply)
        source = j.get("source") if not escalated else "human"
        row.update(escalated=escalated, source=source, correct=correct, memory_used=mem_used,
                   tokens_in=tok_in, tokens_out=tok_out, est_prompt_tokens=est_tokens(chars), llm_calls=calls,
                   seconds=round(time.time() - t0, 1), reply=reply, diagnosis=diag,
                   human_minutes=ENGINEER_MINUTES if escalated else 0)
        if mode == "recalldesk":
            mem_id = None
            if correct and (escalated or (source != "memory" and not mem_used)):
                fact = (f"Approved resolution. Symptom: {t['subject']}. {t['body']} "
                        f"Root cause: {diag} Approved fix to send: {reply}")
                a = ag.call("memory_add", text=fact, metadata={"ticket": t["id"], "origin": "human" if escalated else "kb",
                                                                  "approved": True})
                mem_id = (a.get("results") or [{}])[0].get("id")
                if mem_id: ag.call("memory_promote", memory_ids=[mem_id])
                saved[fact] = (ag.agent_id, t["id"])
            row["memory_saved"] = mem_id
            ag.call("conversation_add_message", input=f"{t['subject']}\n{t['body']}", output=reply, reasoning=diag,
                    metadata={"ticket": t["id"], "source": source, "escalated": escalated, "memory_used": [m["id"] for m in mem_used]})
        rows.append(row)
        print(f"{mode} {row['n']:2d} {t['id']} first={first!s:5} esc={escalated!s:5} src={source:6} ok={correct!s:5} "
              f"in={tok_in} out={tok_out} {row['seconds']}s mem={len(mem_used)}", flush=True)
        json.dump({"mode": mode, "overhead": over, "rows": rows}, open(os.path.join(OUT, f"{mode}.json"), "w"), indent=1)
    if mk:
        mt = mk.call("datapack_metrics"); json.dump(mt, open(os.path.join(OUT, "meko_metrics.json"), "w"), indent=1)
        print(json.dumps(mt)[:600])
        json.dump({"datapack_id": mk.datapack_id}, open(os.path.join(OUT, "datapack.json"), "w"))

EVIDENCE = json.load(open(os.path.join(DATA, "pg", "evidence.json")))

def grounded(tid, reply):
    """Scoring only: does the reply cite this customer's specific record (from data/pg/evidence.json)?"""
    return any(re.search(p, reply or "", re.I) for p in EVIDENCE.get(tid, []))

def meko_setup(tag):
    mk = Meko("recalldesk:setup")
    mk.conv = mk.call("conversation_create", title=f"{tag} setup")["id"]
    mk.datapack_id = mk.call("datapack_create", name=f"{tag}-{int(time.time())}")["datapack_id"]
    ups = [mk.call("knowledgebase_upload_file", path=os.path.abspath(f)) for f in sorted(glob.glob(os.path.join(DATA, "kb", "*.md")))]
    for up in ups:
        for _ in range(60):
            if mk.call("knowledgebase_document_status", document_key=up["document_key"]).get("state") == "completed": break
            time.sleep(2)
    time.sleep(5)
    return mk

def run_pg(limit=None):
    import pg
    mode = "recalldesk-pg"; over = llm.overhead()
    pg.reset()                                   # fresh Postgres ticket queue + account data
    tickets = pg.open_tickets()                  # the queue comes from Postgres, not tickets.json
    tickets = tickets[:limit] if limit else tickets
    truth = {t["id"]: t["root_cause"] for t in TICKETS}   # scoring only
    mk = meko_setup("recalldesk-pg")
    agents = [mk.as_agent("recalldesk:tier1-a"), mk.as_agent("recalldesk:tier1-b")]
    print("datapack", mk.datapack_id, flush=True)
    seen = {}; rows = []; saved = {}
    for i, t in enumerate(tickets):
        rc = truth[t["id"]]; first = rc not in seen; seen[rc] = seen.get(rc, 0) + 1
        row = {"n": i + 1, "id": t["id"], "subject": t["subject"], "root_cause": rc, "first_of_cause": first,
               "documented": FIXES[rc]["documented"], "mode": mode, "customer": t["customer"]}
        t0 = time.time(); tok_in = tok_out = 0; chars = 0; calls = 0; mem_used = []
        ag = agents[i % 2]; row["agent"] = ag.agent_id
        ag.conv = ag.call("conversation_create", title=f"{t['id']} {t['subject']}", session_id=t["id"])["id"]
        tq = time.time(); account = pg.account_snapshot(t["customer"]); row["sql_ms"] = round(1000 * (time.time() - tq))
        res = ag.call("context_search", query=t["subject"] + ". " + t["body"], limit=3)["results"]
        parts = []
        for c in res.get("knowledge_base", [])[:4]:
            txt = c["chunk_text"]
            if txt.startswith("Document:"):
                parts.append("[KB RUNBOOK] " + txt)
            else:
                who = next((v for k, v in saved.items() if k[:80] in txt), ("?", "?"))
                parts.append(f"[COLLECTIVE MEMORY {c['id'][:8]}, approved resolution saved by {who[0]} from {who[1]}] " + txt)
                mem_used.append({"id": c["id"], "by": who[0], "ticket": who[1], "score": round(c.get("rerank_score", 0), 2)})
        knowledge = "\n\n".join(parts) or "(nothing found)"
        row["account_chars"] = len(account)
        r = agent.solve_pg(t, knowledge, account); calls += 1
        tok_in += r["in_raw"] - over; tok_out += r["out"]; chars += r["prompt_chars"]
        j = r["json"]; reply = j.get("reply", ""); diag = j.get("diagnosis", "")
        signal, gfix = j.get("data_signal", ""), j.get("generic_fix", "")
        solved = bool(j.get("can_solve")) and approved(rc, reply)
        escalated = not solved
        if escalated:
            d = agent.draft_from_fix_pg(t, engineer_fix(rc), account); calls += 1
            tok_in += d["in_raw"] - over; tok_out += d["out"]; chars += d["prompt_chars"]
            reply, diag = d["json"].get("reply", ""), d["json"].get("diagnosis", "")
            signal, gfix = d["json"].get("data_signal", ""), d["json"].get("generic_fix", "")
        correct = approved(rc, reply); source = j.get("source") if not escalated else "human"
        row.update(escalated=escalated, source=source, correct=correct, memory_used=mem_used, grounded=grounded(t["id"], reply),
                   tokens_in=tok_in, tokens_out=tok_out, est_prompt_tokens=est_tokens(chars), llm_calls=calls,
                   seconds=round(time.time() - t0, 1), reply=reply, diagnosis=diag, data_signal=signal,
                   human_minutes=ENGINEER_MINUTES if escalated else 0)
        mem_id = None
        if correct and (escalated or (source != "memory" and not mem_used)):
            # privacy by design: the memory keeps the pattern, the data signal and the generic fix, not the customer's rows
            fact = (f"Approved resolution. Symptom: {t['subject']}. {t['body']} Root cause: {diag} "
                    f"Data signal to check in the account data: {signal} Approved fix: {gfix or reply}")
            a = ag.call("memory_add", text=fact, metadata={"ticket": t["id"], "origin": "human" if escalated else "kb", "approved": True})
            mem_id = (a.get("results") or [{}])[0].get("id")
            if mem_id: ag.call("memory_promote", memory_ids=[mem_id])
            saved[fact] = (ag.agent_id, t["id"])
        row["memory_saved"] = mem_id
        ag.call("conversation_add_message", input=f"{t['subject']}\n{t['body']}", output=reply,
                reasoning=f"{diag} Data signal: {signal}",
                plan=["context_search: runbook + collective memory", f"Postgres: {pg.SNAPSHOT_SQL.strip()} for {t['customer']}",
                      "answer from KNOWLEDGE, confirm with ACCOUNT DATA" + (", escalated to engineer" if escalated else "")],
                metadata=json.dumps({"ticket": t["id"], "customer": t["customer"], "source": source, "escalated": escalated,
                                     "memory_used": [m["id"] for m in mem_used], "postgres_query": pg.SNAPSHOT_SQL.strip(),
                                     "postgres_chars": len(account)}))
        pg.write_back(t["id"], handled_by=ag.agent_id, source=source, escalated=escalated,
                      reused_from=sorted({m["ticket"] for m in mem_used if m["ticket"] != "?"}), memory_saved=mem_id,
                      conv=ag.conv, dp=mk.datapack_id, reply=reply)
        rows.append(row)
        print(f"{mode} {row['n']:2d} {t['id']} first={first!s:5} esc={escalated!s:5} src={source:6} ok={correct!s:5} "
              f"grounded={row['grounded']!s:5} in={tok_in} out={tok_out} {row['seconds']}s mem={len(mem_used)} sql={row['sql_ms']}ms", flush=True)
        json.dump({"mode": mode, "overhead": over, "rows": rows}, open(os.path.join(OUT, "recalldesk_pg.json"), "w"), indent=1)
    # blend back: the SQL decision trace (which ticket reused whose fix) is kept in the datapack as an artifact
    reuse = pg.rows("SELECT * FROM parcelo.memory_reuse ORDER BY ticket")
    json.dump(reuse, open(os.path.join(OUT, "pg_memory_reuse.json"), "w"), indent=1)
    mk.call("artifact_put", filename="memory_reuse.json", content_type="application/json",
            content_base64=base64.b64encode(json.dumps(reuse, indent=1).encode()).decode())
    mt = mk.call("datapack_metrics"); json.dump(mt, open(os.path.join(OUT, "meko_metrics_pg.json"), "w"), indent=1)
    print(json.dumps(mt)[:600])
    json.dump({"datapack_id": mk.datapack_id}, open(os.path.join(OUT, "datapack_pg.json"), "w"))

if __name__ == "__main__":
    lim = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    run_pg(lim) if sys.argv[1] == "recalldesk-pg" else run(sys.argv[1], lim)
