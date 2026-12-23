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

## Postgres inside the context (third run, 2026-12-20)

Meko knows what the team has learned; it does not know this customer's printer profile, webhook hosts or invoices. Those live in the product database. In `recalldesk-pg` mode the ticket queue and the account data are in a real **PostgreSQL 18** server, and every ticket gets both:

1. Meko `context_search`: runbook chunks + collective memory (unchanged).
2. `SELECT parcelo.account_snapshot(:'customer')`: one SQL function that renders the customer's own rows (customers, printers, webhook_endpoints, imports, auth_events, api_keys, invoices, sso_config, users, shipments, label_downloads, pickup_schedules, integrations, account_settings, previous tickets), only the sections that exist, avg 909 chars, avg 71 ms.

The agent solves from KNOWLEDGE and must confirm and cite the affected record from ACCOUNT DATA (T-1032: "hooks-3.hanami-tea.example is still using signing secret v2"; T-1015: "printer profile 'Dispatch bench 1' is set to 300 DPI"). Every outcome is written back to `parcelo.tickets` with the Meko conversation and datapack ids and the tickets whose memory was reused; `parcelo.memory_reuse` turns the decision trace into a SQL view, which is also stored in the datapack with `artifact_put`. Memories keep the pattern + a generic *data signal* ("webhook_endpoints.secret_version_in_use != current_secret_version") + the generic fix, never the customer's rows.

| | Baseline | RecallDesk (Meko) | RecallDesk + Postgres |
|---|---|---|---|
| Replies citing the customer's own record | 2/36 | 2/36 | **36/36** |
| Human escalations | 12 | 6 | **4** (only the 4 undocumented first occurrences) |
| Escalations on repeat tickets (24) | 8 | 2 | **0** |
| Correct replies | 36/36 | 36/36 | 36/36 |
| Answered from a remembered fix | 0 | 9 | 15 |
| Other agent's fix retrieved | 0 | 11 | 12 |
| LLM tokens (net of client overhead) | 117,811 | 48,461 | 93,479 |
| Est. prompt tokens (chars/4) | 47,301 | 17,068 | 32,190 |

Cost of grounding, honestly: tokens roughly double vs the Meko-only run (account rows in the prompt, plus the extra `data_signal` / `generic_fix` fields in the output), still 21% under the stateless baseline. "Cites own record" is our metric: a reply passes if it contains the customer-specific id/host/file/value listed in `data/pg/evidence.json` (scoring only, never shown to agents); the two earlier runs score 2/36 only where the ticket text itself contained the id. One run per mode, and the Postgres run uses a longer prompt, so the 6 -> 4 escalation change is not attributable to the data alone. Meko metrics for this run: 92% context tokens saved, 71% relevant. The baseline and Meko-only numbers above are read from the stored `results/baseline.json` / `results/recalldesk.json` and are unchanged.

Why the blend happens in the agent: local Meko keeps its own state in embedded SQLite and has no external-database connector, so RecallDesk queries Postgres itself and puts both sources into one context. Postgres here is a genuine server, installed user-space (no sudo) from the signed Ubuntu archive by `scripts/pg_local.sh`.

![dashboard](docs/dashboard.jpg)

Demo video (3:03, silent, captioned, includes the Postgres run): https://youtu.be/PsS-wSiGNHc

Live dashboard (GitHub Pages): https://agebreakco-prog.github.io/recalldesk/web/

## How it works

1. `knowledgebase_upload_file`: 5 runbooks into a fresh datapack.
2. For each ticket an agent (`recalldesk:tier1-a` or `tier1-b`, alternating) opens a Meko `conversation`, runs `context_search` (runbook chunks + collective memory), and answers only from that context. If nothing matches, it must escalate.
3. Escalation: a human engineer's fix is drafted into a reply.
4. Approval gate: only approved replies are stored: `memory_add` (fact with symptom, root cause, fix, ticket metadata) then `memory_promote` into collective memory.
5. `conversation_add_message` stores each turn with reasoning and which memory ids were used (decision trace).
6. `datapack_metrics` is read at the end; `report.py` builds the dashboard.
7. (`recalldesk-pg`) Postgres account snapshot in the context, outcome write-back, SQL decision-trace view stored as a Meko artifact.

See ARCHITECTURE.md.

## Run it

```
# install Meko locally (installer or release tarball: github.com/yugabyte/meko, docs https://mekodata.ai/docs/cli), no service needed
meko start
python3 recalldesk/run.py baseline      # needs the `claude` CLI (Haiku)
python3 recalldesk/run.py recalldesk
sh scripts/pg_local.sh                  # user-space PostgreSQL 18 on 127.0.0.1:55432 (or point RECALLDESK_PG_* at yours)
python3 data/pg/gen_seed.py             # (already generated) data/pg/seed.sql + evidence.json
python3 recalldesk/run.py recalldesk-pg # reseeds schema parcelo, reads the queue from Postgres, writes outcomes back
python3 recalldesk/report.py            # writes web/index.html + results/summary.json (reads stored runs only)
```
Python 3 standard library only (Postgres through the `psql` CLI, values passed as psql variables). Meko runs locally (127.0.0.1:7777), no account or key.

## AI disclosure
Created by AI (Claude, by Anthropic, via Claude Code) at Mick Paja's direction. The agents inside the demo run on Claude Haiku.
