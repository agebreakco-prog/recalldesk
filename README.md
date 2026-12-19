# RecallDesk: never solve it twice

Built for ContextCon "Remember Everything" (Yugabyte x HackerEarth), theme 02: Agentic support.

RecallDesk is a support-desk agent team that remembers. When a ticket is solved once (from a runbook or by a human engineer), the approved fix goes into Meko's collective memory. Every other agent, and every later phrasing of the same problem, gets that fix from `context_search` instead of re-reading the runbook, re-reasoning, or paging an engineer again.

## Result (36 tickets, same model, same order)

| | Baseline (runbook in every prompt, no memory) | RecallDesk (Meko) |
|---|---|---|
| LLM tokens, net of fixed client overhead | 117,811 | 48,461 (-59%) |
| Human escalations | 12 (300 engineer-min) | 6 (150 engineer-min) |
| Escalations on repeat tickets (24) | 8 | 2 |
| Correct replies | 36/36 | 36/36 |
| Tickets answered from a remembered fix (source = memory) | 0 | 9 (4 of them from the other agent's fix) |
| Tickets where the other agent's saved fix was retrieved (relevant or not) | 0 | 11 |

Token note: the 59% includes one measurement outlier (T-1017 on the baseline shows +21k tokens, a client-overhead calibration artifact). Excluding that ticket from both sides the saving is 49% (93,298 vs 47,429); by estimated prompt size (chars/4, all calls) it is 64% (47,301 vs 17,068).

Meko datapack metrics for the run: 92% context tokens saved (707k avoided vs 61k sent), 72% of retrieved context rated relevant. Full per-ticket trace: `web/index.html`; raw data: `results/*.json`.

Honest caveats: synthetic fictional product ("Parcelo"); the runbook is small (4 KB), so the baseline stuffing is cheap and the saving would grow with a real KB; the "human engineer" is simulated by `data/human_fixes.json` and 25 min per escalation is an assumption; the approval gate is an automatic rubric check standing in for a human clicking Approve; 2 of 24 repeat tickets still escalated (one documented tracking-delay case, and one Safari-PDF case where memory was retrieved but the agent still escalated or failed the gate). Tokens come from `claude -p --model haiku` usage minus a calibrated fixed overhead (~21.7k per call).

![dashboard](docs/dashboard.jpg)

Demo video (2:25, silent, captioned): https://youtu.be/h_RZLPcQF38

Live dashboard (GitHub Pages): https://agebreakco-prog.github.io/recalldesk/web/

## How it works

1. `knowledgebase_upload_file`: 5 runbooks into a fresh datapack.
2. For each ticket an agent (`recalldesk:tier1-a` or `tier1-b`, alternating) opens a Meko `conversation`, runs `context_search` (runbook chunks + collective memory), and answers only from that context. If nothing matches, it must escalate.
3. Escalation: a human engineer's fix is drafted into a reply.
4. Approval gate: only approved replies are stored: `memory_add` (fact with symptom, root cause, fix, ticket metadata) then `memory_promote` into collective memory.
5. `conversation_add_message` stores each turn with reasoning and which memory ids were used (decision trace).
6. `datapack_metrics` is read at the end; `report.py` builds the dashboard.

See ARCHITECTURE.md.

## Run it

```
# install Meko locally (installer or release tarball: github.com/yugabyte/meko, docs https://mekodata.ai/docs/cli), no service needed
meko start
python3 recalldesk/run.py baseline      # needs the `claude` CLI (Haiku)
python3 recalldesk/run.py recalldesk
python3 recalldesk/report.py            # writes web/index.html + results/summary.json
```
Python 3 standard library only. Meko runs locally (127.0.0.1:7777), no account or key.

## AI assistance
Built with Claude Code (Claude). The agents inside the demo run on Claude Haiku.
