# Architecture

```
tickets.json --> run.py --+--> agent.py --> claude -p (Haiku)       (answer from CONTEXT only)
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
