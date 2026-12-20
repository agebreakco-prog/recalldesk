"""Support agent: answers one ticket from supplied CONTEXT only."""
import llm

SYSTEM = ("You are a tier-1 support agent for Parcelo, a shipping-label SaaS. Answer ONLY from the CONTEXT block. "
          "Never invent causes or menu paths. If CONTEXT contains a matching runbook section or an approved past "
          "resolution for this symptom, solve it. If it does not, you must escalate (can_solve=false). "
          'Output ONE JSON object and nothing else: {"can_solve": bool, "source": "memory"|"kb"|"none", '
          '"diagnosis": "root cause in one sentence", "reply": "customer reply, 2-5 sentences with exact steps", '
          '"citations": ["RB-xxx or memory id"]}')

def solve(ticket, context):
    prompt = f"CONTEXT:\n{context}\n\nTICKET {ticket['id']}\nSubject: {ticket['subject']}\n{ticket['body']}"
    r = llm.ask(SYSTEM, prompt)
    r["prompt_chars"] = len(prompt) + len(SYSTEM)
    r["json"] = llm.parse_json(r["text"]) or {"can_solve": False, "source": "none", "diagnosis": "", "reply": r["text"], "citations": []}
    return r

DRAFT_SYSTEM = ("You are a tier-1 support agent. A senior engineer gave you the fix. Write the customer reply "
                "(2-5 sentences, exact steps) and a one-sentence root cause. "
                'Output ONE JSON object: {"diagnosis": "...", "reply": "..."}')

def draft_from_fix(ticket, fix):
    prompt = f"TICKET {ticket['id']}\nSubject: {ticket['subject']}\n{ticket['body']}\n\nENGINEER FIX:\n{fix}"
    r = llm.ask(DRAFT_SYSTEM, prompt)
    r["prompt_chars"] = len(prompt) + len(DRAFT_SYSTEM)
    r["json"] = llm.parse_json(r["text"]) or {"diagnosis": "", "reply": r["text"]}
    return r

# --- recalldesk-pg mode: same agent, CONTEXT also carries the customer's ACCOUNT DATA rows from Postgres ---
SYSTEM_PG = ("You are a tier-1 support agent for Parcelo, a shipping-label SaaS. Answer ONLY from the CONTEXT block. "
             "CONTEXT has KNOWLEDGE (runbook sections and approved past resolutions from shared memory) and ACCOUNT DATA "
             "(this customer's rows from the Parcelo database). Never invent causes, menu paths or data. If KNOWLEDGE has a "
             "matching runbook section or approved past resolution for this symptom, solve it, and use ACCOUNT DATA to confirm "
             "which record is affected: name the exact record (id, host, file, profile, user, value) in the reply. If KNOWLEDGE "
             "has no fix for this symptom, you must escalate (can_solve=false); data alone is not a fix. "
             'Output ONE JSON object and nothing else: {"can_solve": bool, "source": "memory"|"kb"|"none", '
             '"diagnosis": "root cause in one sentence", "reply": "customer reply, 2-5 sentences with exact steps", '
             '"data_signal": "which table/column in ACCOUNT DATA shows this cause, generic, no customer values", '
             '"generic_fix": "the fix with its exact steps and menu paths, 1-4 sentences, no customer-specific values", "citations": ["RB-xxx or memory id"]}')

def solve_pg(ticket, knowledge, account):
    prompt = (f"CONTEXT:\nKNOWLEDGE:\n{knowledge}\n\nACCOUNT DATA (Postgres, customer {ticket['customer']}):\n{account}\n\n"
              f"TICKET {ticket['id']}\nSubject: {ticket['subject']}\n{ticket['body']}")
    r = llm.ask(SYSTEM_PG, prompt)
    r["prompt_chars"] = len(prompt) + len(SYSTEM_PG)
    r["json"] = llm.parse_json(r["text"]) or {"can_solve": False, "source": "none", "diagnosis": "", "reply": r["text"], "citations": []}
    return r

DRAFT_SYSTEM_PG = ("You are a tier-1 support agent. A senior engineer gave you the fix. Write the customer reply "
                   "(2-5 sentences, exact steps), naming the affected record from ACCOUNT DATA (id, host, file, profile, user, value), "
                   "and a one-sentence root cause. Never invent data. "
                   'Output ONE JSON object: {"diagnosis": "...", "reply": "...", '
                   '"data_signal": "which table/column in ACCOUNT DATA shows this cause, generic, no customer values", '
                   '"generic_fix": "the fix with its exact steps and menu paths, 1-4 sentences, no customer-specific values"}')

def draft_from_fix_pg(ticket, fix, account):
    prompt = (f"TICKET {ticket['id']}\nSubject: {ticket['subject']}\n{ticket['body']}\n\n"
              f"ACCOUNT DATA (Postgres, customer {ticket['customer']}):\n{account}\n\nENGINEER FIX:\n{fix}")
    r = llm.ask(DRAFT_SYSTEM_PG, prompt)
    r["prompt_chars"] = len(prompt) + len(DRAFT_SYSTEM_PG)
    r["json"] = llm.parse_json(r["text"]) or {"diagnosis": "", "reply": r["text"]}
    return r
