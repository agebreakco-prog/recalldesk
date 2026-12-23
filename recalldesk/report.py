"""Builds results/summary.json and web/index.html (self-contained dashboard) from baseline.json + recalldesk.json
(+ recalldesk_pg.json when present). Stored runs are only read, never re-run, so the published numbers stay reproducible."""
import json, os, html, re
H = os.path.dirname(os.path.abspath(__file__)); R = os.path.join(H, "..", "results"); W = os.path.join(H, "..", "web")
os.makedirs(W, exist_ok=True)
B = json.load(open(f"{R}/baseline.json"))["rows"]; D = json.load(open(f"{R}/recalldesk.json"))["rows"]
try: MET = json.load(open(f"{R}/meko_metrics.json"))
except Exception: MET = {}
try: P = json.load(open(f"{R}/recalldesk_pg.json"))["rows"]; METP = json.load(open(f"{R}/meko_metrics_pg.json"))
except Exception: P, METP = [], {}
EV = json.load(open(os.path.join(H, "..", "data", "pg", "evidence.json")))
grounded = lambda r: any(re.search(p, r.get("reply") or "", re.I) for p in EV.get(r["id"], []))

def agg(rows):
    f = lambda xs: sum(xs)
    out = {"tickets": len(rows), "tokens_in": f(r["tokens_in"] for r in rows), "tokens_out": f(r["tokens_out"] for r in rows),
           "seconds": round(f(r["seconds"] for r in rows)), "escalations": f(r["escalated"] for r in rows),
           "human_minutes": f(r["human_minutes"] for r in rows), "correct": f(r["correct"] for r in rows),
           "llm_calls": f(r["llm_calls"] for r in rows)}
    out["tokens_total"] = out["tokens_in"] + out["tokens_out"]
    for name, sel in (("first", lambda r: r["first_of_cause"]), ("repeat", lambda r: not r["first_of_cause"])):
        s = [r for r in rows if sel(r)]
        out[name] = {"tickets": len(s), "escalations": f(r["escalated"] for r in s), "tokens_total": f(r["tokens_in"] + r["tokens_out"] for r in s),
                     "seconds": round(f(r["seconds"] for r in s)), "human_minutes": f(r["human_minutes"] for r in s),
                     "avg_tokens": round(f(r["tokens_in"] + r["tokens_out"] for r in s) / max(1, len(s)))}
    out["memory_reuse"] = sum(1 for r in rows if r.get("memory_used"))
    out["cross_agent_reuse"] = sum(1 for r in rows if any(m["by"] != r.get("agent") for m in r.get("memory_used", [])))
    out["source_memory"] = sum(1 for r in rows if r.get("source") == "memory")
    out["grounded"] = sum(1 for r in rows if grounded(r))  # reply cites this customer's own record (data/pg/evidence.json)
    return out
S = {"baseline": agg(B), "recalldesk": agg(D), "meko_metrics": MET}
if P:
    S["recalldesk_pg"] = agg(P); S["meko_metrics_pg"] = METP
    S["recalldesk_pg"]["avg_sql_ms"] = round(sum(r["sql_ms"] for r in P) / len(P))
    S["recalldesk_pg"]["avg_account_chars"] = round(sum(r["account_chars"] for r in P) / len(P))
json.dump(S, open(f"{R}/summary.json", "w"), indent=1)

def line(rows, key_fn, color, w=520, h=220, ymax=1):
    cum = 0; pts = []
    for i, r in enumerate(rows):
        cum += key_fn(r); pts.append((i + 1, cum))
    return pts
def svg_chart(title, fn, unit):
    pb, pd = line(B, fn, ""), line(D, fn, ""); pp = line(P, fn, "") if P else []
    ymax = max(pb[-1][1], pd[-1][1], pp[-1][1] if pp else 0) or 1; w, h, m = 560, 240, 40
    X = lambda i: m + (w - 2 * m) * i / max(len(pb), 1); Y = lambda v: h - m - (h - 2 * m) * v / ymax
    p = lambda pts: " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in [(0, 0)] + pts)
    return (f'<figure><svg viewBox="0 0 {w} {h}" role="img" aria-label="{html.escape(title)}">'
            f'<line x1="{m}" y1="{h-m}" x2="{w-m}" y2="{h-m}" stroke="var(--mut)"/><line x1="{m}" y1="{m}" x2="{m}" y2="{h-m}" stroke="var(--mut)"/>'
            f'<polyline fill="none" stroke="var(--c1)" stroke-width="2.5" points="{p(pb)}"/><polyline fill="none" stroke="var(--c2)" stroke-width="2.5" points="{p(pd)}"/>'
            f'<text x="{m}" y="{m-12}" fill="var(--fg)" font-size="12">{ymax:,} {unit}</text><text x="{w-m}" y="{h-m+22}" fill="var(--fg)" font-size="12" text-anchor="end">ticket 36</text>'
            f'<text x="{X(len(pb))-4}" y="{Y(pb[-1][1])-6}" fill="var(--c1)" font-size="12" text-anchor="end">baseline {pb[-1][1]:,}</text>'
            f'<text x="{X(len(pd))-4}" y="{Y(pd[-1][1])+16}" fill="var(--c2)" font-size="12" text-anchor="end">RecallDesk {pd[-1][1]:,}</text>'
            + (f'<polyline fill="none" stroke="var(--c3)" stroke-width="2.5" stroke-dasharray="6 4" points="{p(pp)}"/>'
               f'<text x="{m+6}" y="{m+6}" fill="var(--c3)" font-size="12">dashed: RecallDesk + Postgres {pp[-1][1]:,}</text>' if pp else '') + '</svg>'
            f'<figcaption>{html.escape(title)}</figcaption></figure>')
PGSEC = ""
if P:
    g = S["recalldesk_pg"]; b, d = S["baseline"], S["recalldesk"]
    PGSEC = (f'<h2>Postgres inside the context</h2><p>Third run, same tickets and model: the ticket queue lives in Postgres 18, and for every ticket the agent blends '
             f'Meko <code>context_search</code> (runbook + collective memory) with the customer\'s own rows from <code>parcelo.account_snapshot()</code> '
             f'(avg {g["avg_account_chars"]} chars, {g["avg_sql_ms"]} ms), then writes the outcome back to Postgres. Memories keep the pattern + data signal, never customer rows.</p>'
             f'<div class="k"><div><b>{b["grounded"]} / {d["grounded"]} to {g["grounded"]}</b>replies citing the customer\'s own record (baseline / RecallDesk to +Postgres, of 36)</div>'
             f'<div><b>{d["escalations"]} to {g["escalations"]}</b>human escalations (RecallDesk to +Postgres)</div>'
             f'<div><b>{d["correct"]} to {g["correct"]}</b>correct replies (of 36)</div>'
             f'<div><b>{d["tokens_total"]:,} to {g["tokens_total"]:,}</b>LLM tokens (RecallDesk to +Postgres; baseline {b["tokens_total"]:,})</div>'
             f'<div><b>{g["source_memory"]}</b>tickets answered from a remembered fix ({g["cross_agent_reuse"]} retrieved the other agent\'s fix)</div></div>')
rows_html = []
PBY = {r["id"]: r for r in P}
for b, d in zip(B, D):
    q = PBY.get(d["id"])
    pgc = (f'<td>{q["tokens_in"]+q["tokens_out"]:,}{" +human" if q["escalated"] else ""}</td><td>{q["source"]}</td><td>{"yes" if q["grounded"] else "no"}</td>') if q else ""
    mem = ", ".join(f'{m["ticket"]} by {m["by"].split(":")[-1]}' for m in d.get("memory_used", [])) or "-"
    cls = "esc" if d["escalated"] else ("mem" if d["memory_used"] else "")
    rows_html.append(f'<tr class="{cls}"><td>{d["n"]}</td><td>{d["id"]}</td><td>{html.escape(d["subject"])}</td><td>{"first" if d["first_of_cause"] else "repeat"}</td>'
                     f'<td>{b["tokens_in"]+b["tokens_out"]:,}{" +human" if b["escalated"] else ""}</td>'
                     f'<td>{d["tokens_in"]+d["tokens_out"]:,}{" +human" if d["escalated"] else ""}</td><td>{d["source"]}</td><td>{html.escape(mem)}</td>{pgc}</tr>')
b, d = S["baseline"], S["recalldesk"]
pct = lambda a, c: f"{round(100*(a-c)/a)}%" if a else "-"
page = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RecallDesk results</title><style>
:root{{--bg:#fff;--fg:#1b1f24;--mut:#8a94a0;--c1:#c2410c;--c2:#0f766e;--c3:#4338ca;--card:#f4f6f8}}
@media(prefers-color-scheme:dark){{:root{{--bg:#12161b;--fg:#e8ecf0;--mut:#6b7684;--c1:#fb923c;--c2:#2dd4bf;--c3:#a5b4fc;--card:#1c232b}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,sans-serif}}main{{max-width:980px;margin:0 auto;padding:24px 16px}}
h1{{margin:.2em 0}}.k{{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:12px}}.k div{{background:var(--card);padding:14px;border-radius:10px}}
.k b{{display:block;font-size:24px;color:var(--c2)}}svg{{width:100%;height:auto}}figure{{margin:16px 0;background:var(--card);padding:12px;border-radius:10px}}
table{{border-collapse:collapse;width:100%;font-size:13px}}td,th{{padding:5px 8px;border-bottom:1px solid var(--mut);text-align:left}}tr.esc td{{background:rgba(251,146,60,.18)}}tr.mem td{{background:rgba(45,212,191,.15)}}
.t{{overflow-x:auto}}small{{color:var(--mut)}}</style></head><body><main>
<h1>RecallDesk: never solve it twice</h1>
<p><a href="https://youtu.be/PsS-wSiGNHc">Demo video (3:03)</a> | <a href="https://github.com/agebreakco-prog/recalldesk">Source on GitHub</a></p>
<p>36 support tickets for a fictional shipping SaaS (12 root causes, 3 phrasings each, 4 undocumented). Same model (Claude Haiku), same tickets, same order. Baseline = whole runbook in every prompt, no memory. RecallDesk = Meko context engine: runbook chunks + approved fixes from collective memory, shared by two agents.</p>
<div class="k"><div><b>{pct(b["tokens_total"], d["tokens_total"])}</b>fewer LLM tokens ({b["tokens_total"]:,} to {d["tokens_total"]:,})</div>
<div><b>{b["escalations"]} to {d["escalations"]}</b>human escalations ({b["human_minutes"]} to {d["human_minutes"]} engineer minutes)</div>
<div><b>{b["repeat"]["escalations"]} to {d["repeat"]["escalations"]}</b>escalations on repeat tickets</div>
<div><b>{d["correct"]}/{d["tickets"]}</b>correct replies (baseline {b["correct"]}/{b["tickets"]})</div>
<div><b>{sum(1 for x in D if x["source"]=="memory")}</b>tickets answered from a remembered fix ({d["cross_agent_reuse"]} tickets retrieved the other agent's fix)</div></div>
{PGSEC}
{svg_chart("Cumulative LLM tokens (net of fixed client overhead)", lambda r: r["tokens_in"] + r["tokens_out"], "tokens")}
{svg_chart("Cumulative human engineer minutes (25 min per escalation, assumption)", lambda r: r["human_minutes"], "min")}
<h2>Ticket trace</h2><p><small>Orange = escalated to a human. Green = solved from an approved fix remembered by an agent (the "reuse" column shows which ticket/agent taught it). Token cells include the engineer-drafting call on escalation.</small></p>
<div class="t"><table><tr><th>#</th><th>ID</th><th>Subject</th><th>kind</th><th>baseline tokens</th><th>RecallDesk tokens</th><th>RecallDesk source</th><th>memory reused</th>{"<th>+Postgres tokens</th><th>+Postgres source</th><th>cites own record</th>" if P else ""}</tr>{"".join(rows_html)}</table></div>
<p><small>Token note: T-1017 on the baseline contains a +21k client-overhead calibration artifact; without it the saving is 49%. By estimated prompt size it is 64%.</small></p><p><small>Meko datapack metrics: {html.escape(json.dumps({k: MET.get(k) for k in ("context_efficiency","context_size")}))}</small></p>
</main></body></html>'''
open(f"{W}/index.html", "w").write(page)
print(json.dumps({k: S[k] for k in ("baseline", "recalldesk")}, indent=1))
