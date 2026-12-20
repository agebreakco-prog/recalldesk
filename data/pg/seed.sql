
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
SELECT concat_ws(E'\n',
 (SELECT format('customer %s "%s" domain=%s country=%s plan=%s timezone=%s vat_id=%s vat_id_added_at=%s',
         id, name, domain, country, plan, timezone, coalesce(vat_id,'-'), coalesce(vat_id_added_at::text,'-')) FROM customers WHERE id=cid),
 (SELECT string_agg(format('printers: profile "%s" model=%s native_dpi=%s profile_dpi=%s paper=%s', profile_name, model, native_dpi, profile_dpi, paper), E'\n') FROM printers WHERE customer_id=cid),
 (SELECT string_agg(format('webhook_endpoints: host=%s secret_version_in_use=v%s current_secret=v%s rotated_at=%s failures_24h=%s clock_skew_s=%s', host, secret_version_in_use, current_secret_version, secret_rotated_at, failures_24h, clock_skew_s), E'\n') FROM webhook_endpoints WHERE customer_id=cid),
 (SELECT string_agg(format('imports: file=%s at=%s encoding=%s delimiter="%s" rows=%s error=%s', file_name, at, detected_encoding, delimiter, rows, error), E'\n') FROM imports WHERE customer_id=cid),
 (SELECT string_agg(format('auth_events: user=%s at=%s event=%s detail=%s', user_email, at, event, detail), E'\n') FROM auth_events WHERE customer_id=cid),
 (SELECT string_agg(format('api_keys: key=%s limit_rps=%s burst=%s peak_rps_24h=%s http_429_24h=%s uses_batch_endpoint=%s', key_name, limit_rps, burst, peak_rps_24h, http_429_24h, uses_batch_endpoint), E'\n') FROM api_keys WHERE customer_id=cid),
 (SELECT string_agg(format('invoices: %s issued=%s total_eur=%s vat_id_on_invoice=%s reverse_charge=%s', id, issued_at, total_eur, coalesce(vat_id_on_invoice,'-'), reverse_charge), E'\n' ORDER BY issued_at DESC) FROM invoices WHERE customer_id=cid),
 (SELECT string_agg(format('sso_config: provider=%s match_claim=%s enabled_at=%s', provider, match_claim, enabled_at), E'\n') FROM sso_config WHERE customer_id=cid),
 (SELECT string_agg(format('users: %s workspace="%s" created=%s', email, workspace, created_at), E'\n') FROM users WHERE customer_id=cid),
 (SELECT string_agg(format('shipments: %s carrier=%s parcelo_status=%s carrier_status=%s last_carrier_event=%s last_synced=%s error=%s', id, carrier, status_parcelo, coalesce(status_carrier,'-'), coalesce(last_carrier_event_at::text,'-'), last_synced_at, coalesce(error,'-')), E'\n' ORDER BY id) FROM shipments WHERE customer_id=cid),
 (SELECT string_agg(format('label_downloads: browser=%s os=%s mode=%s downloads_7d=%s empty_renders_7d=%s', browser, os, delivery_mode, downloads_7d, empty_renders_7d), E'\n') FROM label_downloads WHERE customer_id=cid),
 (SELECT string_agg(format('pickup_schedules: %s warehouse="%s" window=%s tz_setting=%s recurring=%s created=%s', id, warehouse, window_local, tz_setting, recurring, created_at), E'\n') FROM pickup_schedules WHERE customer_id=cid),
 (SELECT string_agg(format('integrations: %s account=%s shown=%s app=%s granted_scopes=%s requested_scopes=%s last_order_synced=%s', kind, account, status_shown, app_version, granted_scopes, requested_scopes, last_order_synced_at), E'\n') FROM integrations WHERE customer_id=cid),
 (SELECT string_agg(format('account_settings: %s=%s', key, value), E'\n') FROM account_settings WHERE customer_id=cid),
 (SELECT string_agg(format('previous ticket %s "%s": %s via %s', id, subject, status, coalesce(source,'-')), E'\n' ORDER BY received_seq)
    FROM tickets WHERE customer_id=cid AND status='resolved'))
$$;

-- decision trace in SQL: which ticket's approved fix was reused by which later ticket
CREATE VIEW memory_reuse AS
 SELECT t.id AS ticket, t.handled_by, t.source, src.id AS learned_from, src.handled_by AS learned_by, src.source AS learned_via
 FROM tickets t CROSS JOIN LATERAL unnest(t.reused_from) AS r(tid) JOIN tickets src ON src.id = r.tid;

INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-01', 'Nordbloom', 'nordbloom.example', 'DE', 'Growth', 'Europe/Berlin', NULL, NULL, '2025-02-11');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-02', 'Kastanie Home', 'kastanie-home.example', 'DK', 'Scale', 'Europe/Copenhagen', NULL, NULL, '2024-03-12');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-03', 'Fjordline Gear', 'fjordline-gear.example', 'NL', 'Starter', 'Europe/Amsterdam', NULL, NULL, '2025-04-13');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-04', 'Atelier Brume', 'atelier-brume.example', 'ES', 'Growth', 'Europe/Madrid', NULL, NULL, '2024-05-14');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-05', 'Vela Outdoor', 'vela-outdoor.example', 'FR', 'Scale', 'Europe/Paris', NULL, NULL, '2025-06-15');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-06', 'Tinta Paper', 'tinta-paper.example', 'SE', 'Starter', 'Europe/Stockholm', 'ESB61007404', '2026-12-12', '2024-07-16');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-07', 'Lumo Pets', 'lumo-pets.example', 'DE', 'Growth', 'Europe/Berlin', 'DE310005439', '2026-12-12', '2025-08-17');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-08', 'Brava Coffee', 'brava-coffee.example', 'ES', 'Scale', 'Europe/Madrid', NULL, NULL, '2024-09-18');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-09', 'Oakridge Tools', 'oakridge-tools.example', 'IE', 'Starter', 'Europe/Dublin', NULL, NULL, '2025-01-10');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-10', 'Pixel Kite', 'pixel-kite.example', 'DE', 'Growth', 'Europe/Berlin', NULL, NULL, '2024-02-11');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-11', 'Saltmarsh Soap', 'saltmarsh-soap.example', 'DK', 'Scale', 'Europe/Copenhagen', NULL, NULL, '2025-03-12');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-12', 'Hanami Tea', 'hanami-tea.example', 'NL', 'Starter', 'Europe/Amsterdam', NULL, NULL, '2024-04-13');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-13', 'Quarry Bikes', 'quarry-bikes.example', 'FR', 'Growth', 'Europe/Paris', 'NL860012883B01', '2026-12-12', '2025-05-14');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-14', 'Mistral Wear', 'mistral-wear.example', 'ES', 'Scale', 'Europe/Madrid', NULL, NULL, '2024-06-15');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-15', 'Copperleaf', 'copperleaf.example', 'DE', 'Starter', 'Europe/Berlin', NULL, NULL, '2025-07-16');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-16', 'Dune & Fern', 'dune-fern.example', 'SE', 'Growth', 'Europe/Stockholm', NULL, NULL, '2024-08-17');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-17', 'Ivory Loom', 'ivory-loom.example', 'NL', 'Scale', 'Europe/Amsterdam', NULL, NULL, '2025-09-18');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-18', 'Kiln Studio', 'kiln-studio.example', 'DE', 'Starter', 'Europe/Berlin', NULL, NULL, '2024-01-10');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-19', 'Bright Arbor', 'bright-arbor.example', 'IE', 'Growth', 'Europe/Dublin', NULL, NULL, '2025-02-11');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-20', 'Polar Pantry', 'polar-pantry.example', 'DK', 'Scale', 'Europe/Copenhagen', NULL, NULL, '2024-03-12');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-21', 'Cobalt Socks', 'cobalt-socks.example', 'FR', 'Starter', 'Europe/Paris', NULL, NULL, '2025-04-13');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-22', 'Juniper Labs', 'juniper-labs.example', 'DE', 'Growth', 'Europe/Berlin', NULL, NULL, '2024-05-14');
INSERT INTO customers (id, name, domain, country, plan, timezone, vat_id, vat_id_added_at, created_at) VALUES ('cust-23', 'Larkspur Co', 'larkspur-co.example', 'NL', 'Scale', 'Europe/Amsterdam', NULL, NULL, '2025-06-15');
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70097', 'cust-01', 'DHL', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70098', 'cust-01', 'DHL', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-90053', 'cust-01', 'DHL', 'label_failed', NULL, NULL, '2026-12-19 09:00', 'carrier 400: invalid characters in address line 1 (''Lindenstraße 4'')');
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-90054', 'cust-01', 'DHL', 'label_failed', NULL, NULL, '2026-12-19 09:00', 'carrier 400: invalid characters in address line 1 (''Lindenstraße 4'')');
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70194', 'cust-02', 'GLS', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70195', 'cust-02', 'DPD', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70291', 'cust-03', 'DPD', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70292', 'cust-03', 'DPD', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70388', 'cust-04', 'DHL', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70389', 'cust-04', 'DHL', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70485', 'cust-05', 'PostNord', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70486', 'cust-05', 'DHL', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-90265', 'cust-05', 'DHL', 'label_failed', NULL, NULL, '2026-12-19 09:00', 'carrier 400: invalid characters in address line 1 (''Müllerstraße 12'')');
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-90266', 'cust-05', 'DHL', 'label_failed', NULL, NULL, '2026-12-19 09:00', 'carrier 400: invalid characters in address line 1 (''Müllerstraße 12'')');
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70582', 'cust-06', 'DHL', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70583', 'cust-06', 'DHL', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70679', 'cust-07', 'DPD', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70680', 'cust-07', 'DPD', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70776', 'cust-08', 'DHL', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70777', 'cust-08', 'DPD', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-88328', 'cust-08', 'GLS', 'label_created', 'in_transit', '2026-12-19 06:40', '2026-12-18 22:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70873', 'cust-09', 'PostNord', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70874', 'cust-09', 'DPD', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70970', 'cust-10', 'PostNord', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-70971', 'cust-10', 'GLS', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71067', 'cust-11', 'DHL', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71068', 'cust-11', 'DPD', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71164', 'cust-12', 'PostNord', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71165', 'cust-12', 'GLS', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71261', 'cust-13', 'GLS', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71262', 'cust-13', 'DPD', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71358', 'cust-14', 'DPD', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71359', 'cust-14', 'GLS', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-88213', 'cust-14', 'GLS', 'label_created', 'in_transit', '2026-12-19 06:40', '2026-12-18 22:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71455', 'cust-15', 'DHL', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71456', 'cust-15', 'DHL', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71552', 'cust-16', 'PostNord', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71553', 'cust-16', 'DHL', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71649', 'cust-17', 'GLS', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71650', 'cust-17', 'GLS', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71746', 'cust-18', 'GLS', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71747', 'cust-18', 'DHL', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71843', 'cust-19', 'PostNord', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71844', 'cust-19', 'DHL', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71940', 'cust-20', 'PostNord', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-71941', 'cust-20', 'DHL', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-72037', 'cust-21', 'GLS', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-72038', 'cust-21', 'GLS', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-88861', 'cust-21', 'PostNord', 'label_created', 'in_transit', '2026-12-19 06:40', '2026-12-18 22:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-72134', 'cust-22', 'DPD', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-72135', 'cust-22', 'DHL', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-91166', 'cust-22', 'DHL', 'label_failed', NULL, NULL, '2026-12-19 09:00', 'carrier 400: invalid characters in address line 1 (''Søndergade 9'')');
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-91167', 'cust-22', 'DHL', 'label_failed', NULL, NULL, '2026-12-19 09:00', 'carrier 400: invalid characters in address line 1 (''Søndergade 9'')');
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-72231', 'cust-23', 'DHL', 'delivered', 'delivered', '2026-12-17 10:00', '2026-12-17 12:00', NULL);
INSERT INTO shipments (id, customer_id, carrier, status_parcelo, status_carrier, last_carrier_event_at, last_synced_at, error) VALUES ('PX-72232', 'cust-23', 'DPD', 'delivered', 'delivered', '2026-12-17 10:01', '2026-12-17 12:00', NULL);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20031', 'cust-01', '2026-10-01', 49, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20062', 'cust-02', '2026-10-01', 149, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20093', 'cust-03', '2026-10-01', 19, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20124', 'cust-04', '2026-10-01', 49, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20155', 'cust-05', '2026-10-01', 149, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20186', 'cust-06', '2026-10-01', 19, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-21102', 'cust-06', '2026-12-01', 149, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20217', 'cust-07', '2026-10-01', 49, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20931', 'cust-07', '2026-12-01', 149, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20248', 'cust-08', '2026-10-01', 149, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20279', 'cust-09', '2026-10-01', 19, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20310', 'cust-10', '2026-10-01', 49, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20341', 'cust-11', '2026-10-01', 149, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20372', 'cust-12', '2026-10-01', 19, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20403', 'cust-13', '2026-10-01', 49, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-21221', 'cust-13', '2026-12-01', 149, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20434', 'cust-14', '2026-10-01', 149, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20465', 'cust-15', '2026-10-01', 19, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20496', 'cust-16', '2026-10-01', 49, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20527', 'cust-17', '2026-10-01', 149, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20558', 'cust-18', '2026-10-01', 19, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20589', 'cust-19', '2026-10-01', 49, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20620', 'cust-20', '2026-10-01', 149, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20651', 'cust-21', '2026-10-01', 19, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20682', 'cust-22', '2026-10-01', 49, NULL, FALSE);
INSERT INTO invoices (id, customer_id, issued_at, total_eur, vat_id_on_invoice, reverse_charge) VALUES ('INV-20713', 'cust-23', '2026-10-01', 149, NULL, FALSE);
INSERT INTO account_settings (customer_id, key, value) VALUES ('cust-01', 'transliterate_addresses_for_carriers', 'false');
INSERT INTO account_settings (customer_id, key, value) VALUES ('cust-05', 'transliterate_addresses_for_carriers', 'false');
INSERT INTO account_settings (customer_id, key, value) VALUES ('cust-22', 'transliterate_addresses_for_carriers', 'false');
INSERT INTO pickup_schedules (id, customer_id, warehouse, window_local, tz_setting, recurring, created_at) VALUES ('PU-3114', 'cust-02', 'Kastanie Home East warehouse', '15:00-17:00', 'UTC+1', 'Mon-Fri', '2026-06-02');
INSERT INTO pickup_schedules (id, customer_id, warehouse, window_local, tz_setting, recurring, created_at) VALUES ('PU-3212', 'cust-16', 'Dune & Fern North warehouse', '14:00-16:00', 'UTC+1', 'Mon-Fri', '2026-06-02');
INSERT INTO pickup_schedules (id, customer_id, warehouse, window_local, tz_setting, recurring, created_at) VALUES ('PU-3219', 'cust-17', 'Ivory Loom East warehouse', '14:00-16:00', 'UTC+1', 'Mon-Fri', '2026-06-02');
INSERT INTO auth_events (customer_id, user_email, at, event, detail) VALUES ('cust-02', 'lars@kastanie-home.example', '2026-12-19 07:52', 'totp_invalid', '11 rejected codes; device clock offset +76 s vs server');
INSERT INTO auth_events (customer_id, user_email, at, event, detail) VALUES ('cust-08', 'ops@brava-coffee.example', '2026-12-19 07:58', 'totp_invalid', '11 rejected codes; device clock offset +94 s vs server');
INSERT INTO auth_events (customer_id, user_email, at, event, detail) VALUES ('cust-20', 'ops@polar-pantry.example', '2026-12-19 07:50', 'totp_invalid', '11 rejected codes; device clock offset +130 s vs server');
INSERT INTO api_keys (customer_id, key_name, limit_rps, burst, peak_rps_24h, http_429_24h, uses_batch_endpoint) VALUES ('cust-03', 'nightly-labels-3', 10, 20, 34, 1511, FALSE);
INSERT INTO api_keys (customer_id, key_name, limit_rps, burst, peak_rps_24h, http_429_24h, uses_batch_endpoint) VALUES ('cust-12', 'nightly-labels-12', 10, 20, 43, 1844, FALSE);
INSERT INTO api_keys (customer_id, key_name, limit_rps, burst, peak_rps_24h, http_429_24h, uses_batch_endpoint) VALUES ('cust-19', 'bf-sync-19', 10, 20, 50, 2103, FALSE);
INSERT INTO webhook_endpoints (customer_id, host, secret_version_in_use, current_secret_version, secret_rotated_at, failures_24h, clock_skew_s) VALUES ('cust-03', 'hooks-1.fjordline-gear.example', 2, 3, '2026-12-18 09:12', 640, 0);
INSERT INTO webhook_endpoints (customer_id, host, secret_version_in_use, current_secret_version, secret_rotated_at, failures_24h, clock_skew_s) VALUES ('cust-11', 'hooks-1.saltmarsh-soap.example', 4, 5, '2026-12-18 09:12', 640, 0);
INSERT INTO webhook_endpoints (customer_id, host, secret_version_in_use, current_secret_version, secret_rotated_at, failures_24h, clock_skew_s) VALUES ('cust-12', 'hooks-1.hanami-tea.example', 3, 3, '2026-12-18 09:12', 0, 1);
INSERT INTO webhook_endpoints (customer_id, host, secret_version_in_use, current_secret_version, secret_rotated_at, failures_24h, clock_skew_s) VALUES ('cust-12', 'hooks-2.hanami-tea.example', 3, 3, '2026-12-18 09:12', 0, 1);
INSERT INTO webhook_endpoints (customer_id, host, secret_version_in_use, current_secret_version, secret_rotated_at, failures_24h, clock_skew_s) VALUES ('cust-12', 'hooks-3.hanami-tea.example', 2, 3, '2026-12-18 09:12', 212, 1);
INSERT INTO printers (customer_id, profile_name, model, native_dpi, profile_dpi, paper, added_at) VALUES ('cust-04', 'Dispatch bench 1', 'Zebra GK420d', 203, 300, '4x6 in', '2026-12-09');
INSERT INTO printers (customer_id, profile_name, model, native_dpi, profile_dpi, paper, added_at) VALUES ('cust-10', 'Dispatch bench 3', 'MUNBYN ITPP941', 203, 300, '4x6 in', '2026-12-09');
INSERT INTO printers (customer_id, profile_name, model, native_dpi, profile_dpi, paper, added_at) VALUES ('cust-20', 'Returns table 1', 'Rollo X1040', 203, 300, '4x6 in', '2026-12-09');
INSERT INTO label_downloads (customer_id, browser, os, delivery_mode, downloads_7d, empty_renders_7d) VALUES ('cust-06', 'Safari 18.1.1', 'macOS 15.2', 'in-browser preview', 26, 26);
INSERT INTO label_downloads (customer_id, browser, os, delivery_mode, downloads_7d, empty_renders_7d) VALUES ('cust-17', 'Safari 18.2', 'macOS 15.2', 'in-browser preview', 37, 37);
INSERT INTO label_downloads (customer_id, browser, os, delivery_mode, downloads_7d, empty_renders_7d) VALUES ('cust-21', 'Safari 18.3', 'macOS 15.2', 'in-browser preview', 41, 41);
INSERT INTO imports (customer_id, file_name, at, detected_encoding, delimiter, rows, error) VALUES ('cust-07', 'export_1207.csv', '2026-12-18 08:47', 'UTF-8 with BOM', ',', 0, 'unknown column "\ufeffOrder ID"');
INSERT INTO imports (customer_id, file_name, at, detected_encoding, delimiter, rows, error) VALUES ('cust-15', 'orders_1215.csv', '2026-12-18 08:45', 'UTF-8 with BOM', ',', 0, 'unknown column "\ufeffOrder ID"');
INSERT INTO imports (customer_id, file_name, at, detected_encoding, delimiter, rows, error) VALUES ('cust-23', 'parcelo_template_1223.csv', '2026-12-18 08:43', 'Windows-1252', ';', 0, '1 column detected (expected 14)');
INSERT INTO integrations (customer_id, kind, account, status_shown, app_version, granted_scopes, requested_scopes, last_order_synced_at) VALUES ('cust-09', 'shopify', 'oakridge-tools.myshopify.com', 'Connected', '5.0.0 (updated 2026-12-16)', 'read_orders,write_orders', 'read_orders,write_orders,read_fulfillments,write_fulfillments', '2026-12-15 23:58');
INSERT INTO integrations (customer_id, kind, account, status_shown, app_version, granted_scopes, requested_scopes, last_order_synced_at) VALUES ('cust-15', 'shopify', 'copperleaf.myshopify.com', 'Connected', '5.0.0 (updated 2026-12-16)', 'read_orders,write_orders', 'read_orders,write_orders,read_fulfillments,write_fulfillments', '2026-12-15 23:58');
INSERT INTO integrations (customer_id, kind, account, status_shown, app_version, granted_scopes, requested_scopes, last_order_synced_at) VALUES ('cust-16', 'shopify', 'dune-fern.myshopify.com', 'Connected', '5.0.0 (updated 2026-12-16)', 'read_orders,write_orders', 'read_orders,write_orders,read_fulfillments,write_fulfillments', '2026-12-15 23:58');
INSERT INTO sso_config (customer_id, provider, match_claim, enabled_at) VALUES ('cust-11', 'Entra ID', 'upn', '2026-12-15');
INSERT INTO sso_config (customer_id, provider, match_claim, enabled_at) VALUES ('cust-18', 'Okta', 'upn', '2026-12-15');
INSERT INTO sso_config (customer_id, provider, match_claim, enabled_at) VALUES ('cust-22', 'Entra ID', 'upn', '2026-12-15');
INSERT INTO users (customer_id, email, workspace, created_at) VALUES ('cust-11', 'j.berg@saltmarshsoap.onmicrosoft.com', '(new empty workspace)', '2026-12-16');
INSERT INTO users (customer_id, email, workspace, created_at) VALUES ('cust-11', 'j.berg@saltmarsh-soap.example', 'Saltmarsh Soap', '2025-03-01');
INSERT INTO users (customer_id, email, workspace, created_at) VALUES ('cust-11', 's.ortiz@saltmarshsoap.onmicrosoft.com', '(new empty workspace)', '2026-12-16');
INSERT INTO users (customer_id, email, workspace, created_at) VALUES ('cust-11', 's.ortiz@saltmarsh-soap.example', 'Saltmarsh Soap', '2025-03-01');
INSERT INTO users (customer_id, email, workspace, created_at) VALUES ('cust-18', 'j.berg@kilnstudio.onmicrosoft.com', '(new empty workspace)', '2026-12-16');
INSERT INTO users (customer_id, email, workspace, created_at) VALUES ('cust-18', 'j.berg@kiln-studio.example', 'Kiln Studio', '2025-03-01');
INSERT INTO users (customer_id, email, workspace, created_at) VALUES ('cust-18', 's.ortiz@kilnstudio.onmicrosoft.com', '(new empty workspace)', '2026-12-16');
INSERT INTO users (customer_id, email, workspace, created_at) VALUES ('cust-18', 's.ortiz@kiln-studio.example', 'Kiln Studio', '2025-03-01');
INSERT INTO users (customer_id, email, workspace, created_at) VALUES ('cust-22', 'k.lind@juniperlabs.onmicrosoft.com', '(new empty workspace)', '2026-12-16');
INSERT INTO users (customer_id, email, workspace, created_at) VALUES ('cust-22', 'k.lind@juniper-labs.example', 'Juniper Labs', '2025-03-01');
INSERT INTO users (customer_id, email, workspace, created_at) VALUES ('cust-22', 'p.moreau@juniperlabs.onmicrosoft.com', '(new empty workspace)', '2026-12-16');
INSERT INTO users (customer_id, email, workspace, created_at) VALUES ('cust-22', 'p.moreau@juniper-labs.example', 'Juniper Labs', '2025-03-01');
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1001', 'cust-15', 'Shopify sync stopped', 'Our Shopify store stopped sending orders to Parcelo after the app update notice. Old orders are there.', 1);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1002', 'cust-06', 'Downloaded labels are blank', 'On my Mac every label PDF I download is a blank white page. On my colleague''s Windows PC they''re fine.', 2);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1003', 'cust-20', 'Locked out by two-factor', 'My authenticator codes stopped working after I came back from a trip. Password is correct.', 3);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1004', 'cust-11', 'HMAC verification error', 'We verify Parcelo-Signature with HMAC-SHA256 like the docs say but get a mismatch on every request since this morning''s secret change.', 4);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1005', 'cust-02', 'Wrong pickup window', 'The pickup confirmation email says 16:00-18:00 but we booked 15:00-17:00. Started end of October.', 5);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1006', 'cust-16', 'Pickup one hour late', 'Since the clock change our scheduled carrier pickups show 15:00 instead of 14:00 and the driver came at the wrong time.', 6);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1007', 'cust-07', 'Import template rejected', 'I filled your import template in Excel and saved as CSV UTF-8, now the importer says the first column doesn''t exist.', 7);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1008', 'cust-21', 'Status lag vs carrier', 'Tracking events in Parcelo are hours behind the carrier website. Can we speed this up?', 8);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1009', 'cust-12', 'Bulk label script throttled', 'Python script loops over orders and calls POST /v2/shipments; after ~20 calls it returns 429.', 9);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1010', 'cust-03', 'API 429 errors', 'Our nightly job creating ~2000 labels gets HTTP 429 Too Many Requests after a few seconds.', 10);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1011', 'cust-17', 'Pickup time shifted after DST', 'All our recurring pickups moved by one hour after daylight saving ended. Didn''t change anything.', 11);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1012', 'cust-08', 'Tracking not updating', 'Customer is asking where the parcel is, Parcelo still shows the old status from yesterday morning.', 12);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1013', 'cust-22', 'Danish address error', 'Labels for addresses with ø or å fail: carrier error ''unsupported character''.', 13);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1014', 'cust-13', 'VAT number missing on invoice', 'Our November invoice doesn''t show our VAT ID, so our accountant can''t book it. We added the VAT ID last week.', 14);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1015', 'cust-04', 'Labels print cut off', 'Our new Zebra GK420d prints the shipping label with half the barcode missing. Worked fine on the old laser printer.', 15);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1016', 'cust-18', 'Duplicate users after Okta', 'After enabling Okta, we see duplicate users like j.doe@corp.onmicrosoft.com next to j.doe@corp.com.', 16);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1017', 'cust-09', 'Shopify orders not syncing', 'No new Shopify orders have appeared in Parcelo since Tuesday. The connection page says Connected.', 17);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1018', 'cust-23', 'All data in one column', 'When I upload my order export from Excel (German Windows) the preview shows every row squashed into column A.', 18);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1019', 'cust-14', 'Tracking stuck', 'Shipment PX-88213 shows ''label created'' for a day but the carrier site says in transit.', 19);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1020', 'cust-05', 'Special characters in street', 'Any order with umlauts or ß in the street name fails label creation. Other orders are fine.', 20);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1021', 'cust-19', 'Too many requests during peak', 'During Black Friday our integration hits rate limit errors when creating shipments one by one.', 21);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1022', 'cust-10', 'Label split over two stickers', 'MUNBYN thermal printer: each label is spread over two stickers, the bottom part with the barcode is on the second one.', 22);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1023', 'cust-01', 'Carrier rejects address', 'Shipments to Straße addresses get rejected by the carrier with ''invalid characters in address line''.', 23);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1024', 'cust-15', 'CSV import: unknown column', 'Importing orders.csv gives: unknown column "\ufeffOrder ID". The header looks right to me.', 24);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1025', 'cust-06', 'Invoice without reverse charge', 'We''re a B2B customer in Spain, the invoice charges VAT instead of reverse charge and has no VAT ID on it.', 25);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1026', 'cust-20', 'Barcode tiny in the corner', 'Since we moved to a Rollo printer every 4x6 label comes out shrunk into the top left corner. Carriers can''t scan it.', 26);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1027', 'cust-11', 'SSO login opens empty account', 'Since we switched to Entra ID SSO, some users log into a brand new empty Parcelo account instead of our team workspace.', 27);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1028', 'cust-02', 'Authenticator codes rejected', 'Codes from my Android authenticator are rejected but my colleague''s work. Same account settings.', 28);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1029', 'cust-16', 'Missing orders from Shopify', 'Orders from Shopify are missing since the Parcelo app updated itself. Fulfillment status also doesn''t sync back.', 29);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1030', 'cust-07', 'Need corrected invoice with tax ID', 'Please reissue invoice INV-20931 with our VAT number, it was added to the account after the invoice was created.', 30);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1031', 'cust-21', 'Mac: label file empty', 'Since updating macOS, label PDFs downloaded from Parcelo open empty in Preview.', 31);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1032', 'cust-12', 'Signature check fails on one server only', 'Our webhook endpoint runs on 3 servers. One of them rejects every Parcelo event with ''signature mismatch'', the other two are fine.', 32);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1033', 'cust-03', 'Webhooks failing: invalid signature', 'After our dev rotated the webhook secret yesterday all events fail with invalid signature on our side.', 33);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1034', 'cust-17', 'Empty PDF in Safari', 'Safari 18: clicking Download label opens an empty preview and the saved file has no content.', 34);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1035', 'cust-08', '2FA code always invalid', 'I can''t log in, every code from Google Authenticator is ''invalid code''. Tried 10 times.', 35);
INSERT INTO tickets (id, customer_id, subject, body, received_seq) VALUES ('T-1036', 'cust-22', 'Wrong workspace via SSO', 'Two of our warehouse staff land in a different workspace when signing in with Microsoft. Others are fine.', 36);
