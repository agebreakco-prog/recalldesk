"""Generates seed.sql (Parcelo's operational Postgres: customers, printers, webhooks, imports, auth events,
API keys, invoices, shipments, pickups, integrations, SSO, label downloads, ticket queue) and evidence.json.

The rows are the *account data* a real support agent would look up. They never name a root cause; they only
hold the symptoms' traces (a 300-DPI printer profile, a webhook host still on an old secret version, ...).
evidence.json (scoring only, never shown to agents) lists, per ticket, the customer-specific record ids/values
a data-grounded reply should cite. Deterministic: same tickets.json -> same seed.sql."""
import json, os, random

H = os.path.dirname(os.path.abspath(__file__))
T = json.load(open(os.path.join(H, "..", "tickets.json")))
rnd = random.Random(42)
NAMES = ["Nordbloom", "Kastanie Home", "Fjordline Gear", "Atelier Brume", "Vela Outdoor", "Tinta Paper", "Lumo Pets",
         "Brava Coffee", "Oakridge Tools", "Pixel Kite", "Saltmarsh Soap", "Hanami Tea", "Quarry Bikes", "Mistral Wear",
         "Copperleaf", "Dune & Fern", "Ivory Loom", "Kiln Studio", "Bright Arbor", "Polar Pantry", "Cobalt Socks",
         "Juniper Labs", "Larkspur Co"]
COUNTRY = ["DE", "DK", "NL", "ES", "FR", "SE", "DE", "ES", "IE", "DE", "DK", "NL", "FR", "ES", "DE", "SE", "NL", "DE",
           "IE", "DK", "FR", "DE", "NL"]
TZ = {"DE": "Europe/Berlin", "DK": "Europe/Copenhagen", "NL": "Europe/Amsterdam", "ES": "Europe/Madrid",
      "FR": "Europe/Paris", "SE": "Europe/Stockholm", "IE": "Europe/Dublin"}
PLANS = ["Starter", "Growth", "Scale"]

def q(v):
    if v is None: return "NULL"
    if isinstance(v, bool): return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)): return str(v)
    return "'" + str(v).replace("'", "''") + "'"

ins = {}
def add(table, **row): ins.setdefault(table, []).append(row)
evidence = {}

by_cust = {}
for t in T: by_cust.setdefault(t["customer"], []).append(t)

for k in range(1, 24):
    cid = f"cust-{k:02d}"; name = NAMES[k - 1]; cc = COUNTRY[k - 1]
    dom = name.lower().replace(" & ", "-").replace(" ", "-") + ".example"
    add("customers", id=cid, name=name, domain=dom, country=cc, plan=PLANS[k % 3], timezone=TZ[cc],
        vat_id=None, vat_id_added_at=None, created_at=f"202{4 + k % 2}-0{1 + k % 9}-1{k % 9}")
    # neutral background rows every account has
    for j in range(2):
        add("shipments", id=f"PX-{70000 + k * 97 + j}", customer_id=cid, carrier=rnd.choice(["DHL", "DPD", "GLS", "PostNord"]),
            status_parcelo="delivered", status_carrier="delivered", last_carrier_event_at="2026-12-17 10:0%d" % j,
            last_synced_at="2026-12-17 12:00", error=None)
    add("invoices", id=f"INV-{20000 + k * 31}", customer_id=cid, issued_at="2026-10-01", total_eur=[19, 49, 149][k % 3],
        vat_id_on_invoice=None, reverse_charge=False)
    for t in by_cust.get(cid, []):
        rc, tid = t["root_cause"], t["id"]; ev = []
        if rc == "RC-LABEL-DPI":
            model = {"cust-04": "Zebra GK420d", "cust-10": "MUNBYN ITPP941", "cust-20": "Rollo X1040"}[cid]
            prof = f"{['Packing desk', 'Dispatch bench', 'Returns table'][k % 3]} {k % 4 + 1}"
            add("printers", customer_id=cid, profile_name=prof, model=model, native_dpi=203, profile_dpi=300,
                paper="4x6 in", added_at="2026-12-09")
            ev = [prof]
        elif rc == "RC-WEBHOOK-SIG":
            ver = 2 + k % 3
            hosts = [f"hooks-{i}.{dom}" for i in (1, 2, 3)]
            if cid == "cust-12":  # one host never got the new secret
                stale = hosts[2]
                for h in hosts:
                    add("webhook_endpoints", customer_id=cid, host=h, secret_version_in_use=ver if h == stale else ver + 1,
                        current_secret_version=ver + 1, secret_rotated_at="2026-12-18 09:12", failures_24h=212 if h == stale else 0,
                        clock_skew_s=1)
                ev = [stale]
            else:
                stale = hosts[0]
                add("webhook_endpoints", customer_id=cid, host=stale, secret_version_in_use=ver, current_secret_version=ver + 1,
                    secret_rotated_at="2026-12-18 09:12", failures_24h=640, clock_skew_s=0)
                ev = [stale]
        elif rc == "RC-CSV-BOM":
            fn = f"{['orders', 'export', 'parcelo_template'][k % 3]}_{1200 + k}.csv"
            add("imports", customer_id=cid, file_name=fn, at="2026-12-18 08:4%d" % (k % 10),
                detected_encoding="UTF-8 with BOM" if cid != "cust-23" else "Windows-1252",
                delimiter="," if cid != "cust-23" else ";", rows=0,
                error='unknown column "\\ufeffOrder ID"' if cid != "cust-23" else "1 column detected (expected 14)")
            ev = [fn]
        elif rc == "RC-2FA-DRIFT":
            user = f"{['ops', 'anna', 'lars', 'mia'][k % 4]}@{dom}"
            off = 70 + k * 3
            add("auth_events", customer_id=cid, user_email=user, at="2026-12-19 07:5%d" % (k % 10), event="totp_invalid",
                detail=f"11 rejected codes; device clock offset +{off} s vs server", )
            ev = [user, rf"\b{off}\b"]
        elif rc == "RC-RATE-429":
            key = f"{['nightly-labels', 'bf-sync', 'label-bot'][k % 3]}-{k}"
            add("api_keys", customer_id=cid, key_name=key, limit_rps=10, burst=20, peak_rps_24h=31 + k,
                http_429_24h=1400 + 37 * k, uses_batch_endpoint=False)
            ev = [key]
        elif rc == "RC-INVOICE-VAT":
            vat = {"cust-06": "ESB" + str(61000000 + k * 1234), "cust-07": "DE" + str(310000000 + k * 777),
                   "cust-13": "NL" + str(860000000 + k * 991) + "B01"}[cid]
            inv = "INV-20931" if cid == "cust-07" else f"INV-{21000 + k * 17}"
            ins["customers"][-1]["vat_id"] = vat; ins["customers"][-1]["vat_id_added_at"] = "2026-12-12"
            add("invoices", id=inv, customer_id=cid, issued_at="2026-12-01", total_eur=149, vat_id_on_invoice=None,
                reverse_charge=False)
            ev = [inv, vat]
        elif rc == "RC-SSO-CLAIM":
            prov = {"cust-11": "Entra ID", "cust-18": "Okta", "cust-22": "Entra ID"}[cid]
            upn_dom = dom.split(".")[0].replace("-", "") + ".onmicrosoft.com"
            add("sso_config", customer_id=cid, provider=prov, match_claim="upn", enabled_at="2026-12-15")
            for nm in (["j.berg", "s.ortiz"] if cid != "cust-22" else ["k.lind", "p.moreau"]):
                add("users", customer_id=cid, email=f"{nm}@{upn_dom}", workspace="(new empty workspace)", created_at="2026-12-16")
                add("users", customer_id=cid, email=f"{nm}@{dom}", workspace=name, created_at="2025-03-01")
            ev = [upn_dom]
        elif rc == "RC-TRACKING-DELAY":
            sid = "PX-88213" if cid == "cust-14" else f"PX-{88000 + k * 41}"
            add("shipments", id=sid, customer_id=cid, carrier="PostNord" if k % 2 else "GLS", status_parcelo="label_created",
                status_carrier="in_transit", last_carrier_event_at="2026-12-19 06:40", last_synced_at="2026-12-18 22:00",
                error=None)
            ev = [sid]
        elif rc == "RC-PDF-SAFARI":
            ver = {"cust-06": "18.1.1", "cust-17": "18.2", "cust-21": "18.3"}[cid]
            add("label_downloads", customer_id=cid, browser=f"Safari {ver}", os="macOS 15.2", delivery_mode="in-browser preview",
                downloads_7d=20 + k, empty_renders_7d=20 + k)
            ev = [rf"Safari {ver}\b", rf"\b{20 + k}\b (label )?(downloads|labels|times|empty)"]
        elif rc == "RC-ZONE-DST":
            pid = f"PU-{3100 + k * 7}"
            add("pickup_schedules", id=pid, customer_id=cid, warehouse=f"{name} {['Main', 'North', 'East'][k % 3]} warehouse",
                window_local="15:00-17:00" if cid == "cust-02" else "14:00-16:00", tz_setting="UTC+1", recurring="Mon-Fri",
                created_at="2026-06-02")
            ev = [pid]
        elif rc == "RC-SHOPIFY-SCOPE":
            shop = dom.split(".")[0] + ".myshopify.com"
            add("integrations", customer_id=cid, kind="shopify", account=shop, status_shown="Connected",
                app_version="5.0.0 (updated 2026-12-16)", granted_scopes="read_orders,write_orders",
                requested_scopes="read_orders,write_orders,read_fulfillments,write_fulfillments", last_order_synced_at="2026-12-15 23:58")
            ev = [shop]
        elif rc == "RC-ADDR-UNICODE":
            ids = [f"PX-{90000 + k * 53 + j}" for j in range(2)]
            street = {"cust-01": "Lindenstraße 4", "cust-05": "Müllerstraße 12", "cust-22": "Søndergade 9"}[cid]
            for sid in ids:
                add("shipments", id=sid, customer_id=cid, carrier="DHL", status_parcelo="label_failed", status_carrier=None,
                    last_carrier_event_at=None, last_synced_at="2026-12-19 09:00",
                    error=f"carrier 400: invalid characters in address line 1 ('{street}')")
            add("account_settings", customer_id=cid, key="transliterate_addresses_for_carriers", value="false")
            ev = ids
        evidence[tid] = ev

SCHEMA = """
DROP SCHEMA IF EXISTS parcelo CASCADE; CREATE SCHEMA parcelo; SET search_path = parcelo;
CREATE TABLE customers (id text PRIMARY KEY, name text, domain text, country text, plan text, timezone text,
  vat_id text, vat_id_added_at date, created_at date);
CREATE TABLE printers (customer_id text REFERENCES customers, profile_name text, model text, native_dpi int, profile_dpi int, paper text, added_at date);
CREATE TABLE webhook_endpoints (customer_id text REFERENCES customers, host text, secret_version_in_use int, current_secret_version int,
  secret_rotated_at timestamp, failures_24h int, clock_skew_s int);
CREATE TABLE imports (customer_id text REFERENCES customers, file_name text, at timestamp, detected_encoding text, delimiter text, rows int, error text);
CREATE TABLE auth_events (customer_id text REFERENCES customers, user_email text, at timestamp, event text, detail text);
CREATE TABLE api_keys (customer_id text REFERENCES customers, key_name text, limit_rps int, burst int, peak_rps_24h int, http_429_24h int, uses_batch_endpoint bool);
CREATE TABLE invoices (id text PRIMARY KEY, customer_id text REFERENCES customers, issued_at date, total_eur numeric, vat_id_on_invoice text, reverse_charge bool);
CREATE TABLE sso_config (customer_id text REFERENCES customers, provider text, match_claim text, enabled_at date);
CREATE TABLE users (customer_id text REFERENCES customers, email text, workspace text, created_at date);
CREATE TABLE shipments (id text PRIMARY KEY, customer_id text REFERENCES customers, carrier text, status_parcelo text, status_carrier text,
  last_carrier_event_at timestamp, last_synced_at timestamp, error text);
CREATE TABLE label_downloads (customer_id text REFERENCES customers, browser text, os text, delivery_mode text, downloads_7d int, empty_renders_7d int);
CREATE TABLE pickup_schedules (id text PRIMARY KEY, customer_id text REFERENCES customers, warehouse text, window_local text, tz_setting text, recurring text, created_at date);
CREATE TABLE integrations (customer_id text REFERENCES customers, kind text, account text, status_shown text, app_version text,
  granted_scopes text, requested_scopes text, last_order_synced_at timestamp);
CREATE TABLE account_settings (customer_id text REFERENCES customers, key text, value text);
-- the ticket queue: RecallDesk reads tickets from here and writes every outcome back (system of record)
CREATE TABLE tickets (id text PRIMARY KEY, customer_id text REFERENCES customers, subject text, body text, received_seq int,
  status text DEFAULT 'open', handled_by text, source text, escalated bool, reused_from text[], memory_saved text,
  meko_conversation_id text, meko_datapack_id text, reply text, resolved_at timestamptz);

-- account_snapshot(customer): the customer's operational rows rendered as compact text for the LLM context.
-- Empty sections are skipped, so the context only carries what exists for this account.
CREATE FUNCTION account_snapshot(cid text) RETURNS text LANGUAGE sql STABLE SET search_path = parcelo AS $$
SELECT concat_ws(E'\\n',
 (SELECT format('customer %s "%s" domain=%s country=%s plan=%s timezone=%s vat_id=%s vat_id_added_at=%s',
         id, name, domain, country, plan, timezone, coalesce(vat_id,'-'), coalesce(vat_id_added_at::text,'-')) FROM customers WHERE id=cid),
 (SELECT string_agg(format('printers: profile "%s" model=%s native_dpi=%s profile_dpi=%s paper=%s', profile_name, model, native_dpi, profile_dpi, paper), E'\\n') FROM printers WHERE customer_id=cid),
 (SELECT string_agg(format('webhook_endpoints: host=%s secret_version_in_use=v%s current_secret=v%s rotated_at=%s failures_24h=%s clock_skew_s=%s', host, secret_version_in_use, current_secret_version, secret_rotated_at, failures_24h, clock_skew_s), E'\\n') FROM webhook_endpoints WHERE customer_id=cid),
 (SELECT string_agg(format('imports: file=%s at=%s encoding=%s delimiter="%s" rows=%s error=%s', file_name, at, detected_encoding, delimiter, rows, error), E'\\n') FROM imports WHERE customer_id=cid),
 (SELECT string_agg(format('auth_events: user=%s at=%s event=%s detail=%s', user_email, at, event, detail), E'\\n') FROM auth_events WHERE customer_id=cid),
 (SELECT string_agg(format('api_keys: key=%s limit_rps=%s burst=%s peak_rps_24h=%s http_429_24h=%s uses_batch_endpoint=%s', key_name, limit_rps, burst, peak_rps_24h, http_429_24h, uses_batch_endpoint), E'\\n') FROM api_keys WHERE customer_id=cid),
 (SELECT string_agg(format('invoices: %s issued=%s total_eur=%s vat_id_on_invoice=%s reverse_charge=%s', id, issued_at, total_eur, coalesce(vat_id_on_invoice,'-'), reverse_charge), E'\\n' ORDER BY issued_at DESC) FROM invoices WHERE customer_id=cid),
 (SELECT string_agg(format('sso_config: provider=%s match_claim=%s enabled_at=%s', provider, match_claim, enabled_at), E'\\n') FROM sso_config WHERE customer_id=cid),
 (SELECT string_agg(format('users: %s workspace="%s" created=%s', email, workspace, created_at), E'\\n') FROM users WHERE customer_id=cid),
 (SELECT string_agg(format('shipments: %s carrier=%s parcelo_status=%s carrier_status=%s last_carrier_event=%s last_synced=%s error=%s', id, carrier, status_parcelo, coalesce(status_carrier,'-'), coalesce(last_carrier_event_at::text,'-'), last_synced_at, coalesce(error,'-')), E'\\n' ORDER BY id) FROM shipments WHERE customer_id=cid),
 (SELECT string_agg(format('label_downloads: browser=%s os=%s mode=%s downloads_7d=%s empty_renders_7d=%s', browser, os, delivery_mode, downloads_7d, empty_renders_7d), E'\\n') FROM label_downloads WHERE customer_id=cid),
 (SELECT string_agg(format('pickup_schedules: %s warehouse="%s" window=%s tz_setting=%s recurring=%s created=%s', id, warehouse, window_local, tz_setting, recurring, created_at), E'\\n') FROM pickup_schedules WHERE customer_id=cid),
 (SELECT string_agg(format('integrations: %s account=%s shown=%s app=%s granted_scopes=%s requested_scopes=%s last_order_synced=%s', kind, account, status_shown, app_version, granted_scopes, requested_scopes, last_order_synced_at), E'\\n') FROM integrations WHERE customer_id=cid),
 (SELECT string_agg(format('account_settings: %s=%s', key, value), E'\\n') FROM account_settings WHERE customer_id=cid),
 (SELECT string_agg(format('previous ticket %s "%s": %s via %s', id, subject, status, coalesce(source,'-')), E'\\n' ORDER BY received_seq)
    FROM tickets WHERE customer_id=cid AND status='resolved'))
$$;

-- decision trace in SQL: which ticket's approved fix was reused by which later ticket
CREATE VIEW memory_reuse AS
 SELECT t.id AS ticket, t.handled_by, t.source, src.id AS learned_from, src.handled_by AS learned_by, src.source AS learned_via
 FROM tickets t CROSS JOIN LATERAL unnest(t.reused_from) AS r(tid) JOIN tickets src ON src.id = r.tid;
"""

out = [SCHEMA]
for table, rows in ins.items():
    cols = list(rows[0].keys())
    for r in rows:
        out.append(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(q(r.get(c)) for c in cols)});")
for n, t in enumerate(T, 1):
    out.append(f"INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES "
               f"({q(t['id'])}, {q(t['customer'])}, {q(t['subject'])}, {q(t['body'])}, {n});")
open(os.path.join(H, "seed.sql"), "w").write("\n".join(out) + "\n")
json.dump({"_comment": "Scoring only, never shown to agents: regexes for the customer-specific record a data-grounded reply should cite.",
           **evidence}, open(os.path.join(H, "evidence.json"), "w"), indent=1, ensure_ascii=False)
print(sum(len(v) for v in ins.values()), "rows,", len(T), "tickets,", len(evidence), "evidence entries")
