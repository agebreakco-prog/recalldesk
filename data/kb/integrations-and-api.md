# Parcelo Runbook: Integrations and API

## Webhook signature verification fails (RB-201)
Symptom: the customer's endpoint rejects Parcelo webhooks with "invalid signature", usually right
after someone rotated the signing secret, or only on some servers.
Cause: (a) the endpoint still uses the old secret, or (b) the server clock is more than 5 minutes
off, so the timestamp check in `Parcelo-Signature` fails.
Fix:
1. Developers > Webhooks > Reveal signing secret; update the endpoint's secret (both old and new
   are accepted for 24 h after rotation).
2. Sync the server clock with NTP; the tolerance is 300 seconds.
3. Verify against the raw request body, not re-serialized JSON.

## API returns 429 Too Many Requests (RB-202)
Limit: 10 requests/second per API key, bursts of 20. Bulk label creation must use
`POST /v2/shipments/batch` (up to 100 shipments per call).
Fix: switch loops to the batch endpoint, honour the `Retry-After` header and use exponential
backoff with jitter. Rate limits are per key, so separate keys per integration help.

## Tracking status not updating (RB-203)
Carriers are polled every 4 hours; some (regional posts) only every 12 hours.
Fix: wait for the next sync, or Shipments > select > "Refresh tracking" (max once per hour).
If nothing changes in 48 h, open a carrier trace from the shipment page.
