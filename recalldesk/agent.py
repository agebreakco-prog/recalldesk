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
