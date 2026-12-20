"""Builds docs/recalldesk-presentation.pdf (stdlib only): text slides + the dashboard screenshot."""
import os, struct
H = os.path.dirname(os.path.abspath(__file__))
W, Hh = 960, 540
slides = [
 ("RecallDesk: never solve it twice", ["ContextCon 2026 - theme 02 Agentic support (Challenge 2)", "Built on local open-source Meko", "Mick Paja - github.com/agebreakco-prog/recalldesk"]),
 ("The problem", ["Support bots are stateless: the same undocumented problem, phrased by a new customer,", "is researched and escalated to an engineer again and again.", "Test: 36 tickets, 12 root causes x 3 phrasings, 4 causes not in the runbook."]),
 ("The idea", ["Every approved fix becomes shared memory for every agent.", "Two agents (different agent_id) share one Meko datapack.", "Memory is written only after an approval gate, then promoted to collective memory."]),
 ("How Meko is used", ["knowledgebase_upload_file: 5 runbooks", "context_search: runbook chunks + collective memory in one call", "conversation_create / add_message: decision trace per ticket", "memory_add + memory_promote: approved fixes only", "datapack_metrics: measured context savings"]),
 ("Results (same model, same tickets)", ["LLM tokens 117,811 -> 48,461 (-59%; -49% without one outlier ticket)", "Human escalations 12 -> 6 (300 -> 150 engineer minutes, 25 min assumed each)", "Escalations on repeat tickets 8 -> 2", "Correct replies 36/36 in both runs; 9 tickets answered from remembered fixes", "Meko metrics: 92% context tokens saved, 72% relevant context"]),
 ("Postgres inside the context (3rd run)", ["Ticket queue + account data in PostgreSQL 18; outcomes written back (system of record)", "Per ticket: Meko context_search (what we know) + account_snapshot() SQL (what is true now)", "Replies citing the customer's own record 2/36 -> 36/36; escalations 6 -> 4, repeat 2 -> 0", "Correct 36/36; 15 answered from memory; tokens 48,461 -> 93,479 (still -21% vs baseline)", "Memories keep pattern + data signal + generic fix, never customer rows"]),
 ("Honest caveats", ["Synthetic fictional product; runbook only 4 KB (real KBs would save more).", "Engineer is simulated; approval gate is a rubric check.", "Single run per mode; the Postgres run also uses a longer prompt.", "Grounding regexes (data/pg/evidence.json) are our own metric.", "Everything is reproducible from the repo."]),
 ("Links", ["Repo: github.com/agebreakco-prog/recalldesk", "Dashboard: agebreakco-prog.github.io/recalldesk/web/", "Video (3:03): youtu.be/PsS-wSiGNHc"]),
]
objs = []
def add(b): objs.append(b); return len(objs)
def esc(s): return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
fontb = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")
jpg = open(os.path.join(H, "dashboard.jpg"), "rb").read()
# JPEG size
i = 2
while True:
    m = jpg[i + 1]; ln = struct.unpack(">H", jpg[i + 2:i + 4])[0]
    if m in (0xC0, 0xC2): jh, jw = struct.unpack(">HH", jpg[i + 5:i + 9]); break
    i += 2 + ln
img = add(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n" % (jw, jh, len(jpg)) + jpg + b"\nendstream")
pages = []
def page(content, with_img=False):
    c = add(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    res = "<< /Font << /F1 %d 0 R /F2 %d 0 R >> %s >>" % (font, fontb, ("/XObject << /Im1 %d 0 R >>" % img) if with_img else "")
    pages.append((c, res))
for n, (t, lines) in enumerate(slides):
    s = "0.04 0.07 0.09 rg 0 0 %d %d re f\n0.18 0.83 0.75 rg BT /F2 34 Tf 50 %d Td (%s) Tj ET\n" % (W, Hh, Hh - 80, esc(t))
    y = Hh - 150
    s += "0.9 0.94 0.96 rg\n"
    for l in lines:
        s += "BT /F1 20 Tf 50 %d Td (%s) Tj ET\n" % (y, esc(l)); y -= 36
    page(s.encode("latin-1", "replace"))
    if n == 4:  # dashboard screenshot slide
        sc = min((W - 60) / jw, (Hh - 100) / jh)
        s = "0.04 0.07 0.09 rg 0 0 %d %d re f\n0.18 0.83 0.75 rg BT /F2 26 Tf 30 %d Td (Dashboard: every ticket traced) Tj ET\nq %f 0 0 %f 30 20 cm /Im1 Do Q\n" % (W, Hh, Hh - 50, jw * sc, jh * sc)
        page(s.encode(), True)
kids = []
pages_id = len(objs) + len(pages) + 1
for c, res in pages:
    kids.append(add(("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d] /Contents %d 0 R /Resources %s >>" % (pages_id, W, Hh, c, res)).encode()))
assert add(("<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join("%d 0 R" % k for k in kids), len(kids))).encode()) == pages_id
cat = add(("<< /Type /Catalog /Pages %d 0 R >>" % pages_id).encode())
out = b"%PDF-1.4\n"; offs = []
for n, b in enumerate(objs, 1):
    offs.append(len(out)); out += b"%d 0 obj\n" % n + b + b"\nendobj\n"
x = len(out); out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, cat, x)
open(os.path.join(H, "recalldesk-presentation.pdf"), "wb").write(out); print(len(out))
