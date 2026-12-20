# Architecture

```
tickets.json --> run.py --+--> agent.py --> claude -p (Haiku)       (answer from CONTEXT only)
  (or the Postgres       |
   ticket queue in       +--> pg.py --psql--> Postgres 18  parcelo.*   (recalldesk-pg mode)
   recalldesk-pg)        |        tickets (queue + write-back), account_snapshot(customer),
                         |        customers/printers/webhooks/imports/auth/api_keys/invoices/sso/users/
                         |        shipments/label_downloads/pickups/integrations/settings, view memory_reuse
                          |
                          +--> meko_client.py --JSON-RPC--> Meko MCP  http://127.0.0.1:7777/mcp
                                   datapack_create / knowledgebase_upload_file
                                   conversation_create / conversation_add_message   (decision trace)
                                   context_search                                    (KB + collective memory)
                                   memory_add + memory_promote                       (approved fixes only)
                                   datapack_metrics
```

- One datapack per run. Two agent identities (`agent_id`) share it, so a fix learned by tier1-a is retrieved by tier1-b (shared memory).
- Promoted memories come back through the knowledge-base side of `context_search`; the runner labels them `[COLLECTIVE MEMORY ...]` and tracks author agent and source ticket.
- Memory is written only after the approval gate, and only when the answer did not itself come from memory (no duplicates).
- Ground truth (root cause ids, rubric) is never given to the agents; it is used for scoring and as the simulated engineer.
- Baseline uses the same agent prompt but with the whole runbook as context and no Meko calls.
- Meko is run locally with `--no-service`; no cloud, no agent-config changes.

## Postgres inside the context (recalldesk-pg mode)

```
ticket (from parcelo.tickets) --+--> Meko context_search ----------> KNOWLEDGE   (runbook chunks + collective memory)
                                +--> SELECT parcelo.account_snapshot(customer) --> ACCOUNT DATA (this customer's rows)
                                         |
                       agent: solve from KNOWLEDGE, confirm + cite the affected record from ACCOUNT DATA
                                         |
            +----------------------------+-------------------------------+
            v                            v                               v
 Meko memory_add + promote     Meko conversation_add_message    UPDATE parcelo.tickets (status, source,
 (pattern + data signal +      (reasoning, plan incl. the SQL,   reused_from, memory_saved, Meko conversation
  generic fix, NO customer     metadata: postgres_query)         + datapack ids, reply)
  rows: privacy by design)
                                                                  end of run: SELECT * FROM parcelo.memory_reuse
                                                                  -> Meko artifact_put (decision trace as data)
```

- Local Meko stores its own state in embedded SQLite and has no external-database connector, so the blend happens in the agent: Meko supplies what the team *knows* (runbooks, approved fixes), Postgres supplies what is *true for this customer right now*.
- `account_snapshot(cid)` is one SQL function that renders only the sections that have rows for that customer (avg ~860 chars), so the DB adds a small, bounded slice of context.
- A remembered fix carries a generic "data signal" (e.g. "webhook_endpoints.secret_version_in_use differs from current_secret_version"), so the next agent knows which rows confirm the cause for a different customer.
- The ticket queue is the system of record: every outcome, the Meko conversation id and the source ticket of any reused memory are written back, so "which fix was reused where" is a SQL join (`parcelo.memory_reuse`).
- Postgres is a real PostgreSQL 18 server, installed user-space without sudo from the signed Ubuntu archive by `scripts/pg_local.sh` (port 55432, trust auth on 127.0.0.1 only). Any Postgres works via `RECALLDESK_PG_*` env vars.
