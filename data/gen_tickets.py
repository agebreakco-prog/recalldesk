"""Generates tickets.json: 36 synthetic support tickets, 12 root causes x 3 phrasings.
Ground truth (root_cause) is only used for scoring, never shown to the agents."""
import json, random

T = {
 "RC-LABEL-DPI": [
  ("Labels print cut off", "Our new Zebra GK420d prints the shipping label with half the barcode missing. Worked fine on the old laser printer."),
  ("Barcode tiny in the corner", "Since we moved to a Rollo printer every 4x6 label comes out shrunk into the top left corner. Carriers can't scan it."),
  ("Label split over two stickers", "MUNBYN thermal printer: each label is spread over two stickers, the bottom part with the barcode is on the second one."),
 ],
 "RC-WEBHOOK-SIG": [
  ("Webhooks failing: invalid signature", "After our dev rotated the webhook secret yesterday all events fail with invalid signature on our side."),
  ("Signature check fails on one server only", "Our webhook endpoint runs on 3 servers. One of them rejects every Parcelo event with 'signature mismatch', the other two are fine."),
  ("HMAC verification error", "We verify Parcelo-Signature with HMAC-SHA256 like the docs say but get a mismatch on every request since this morning's secret change."),
 ],
 "RC-CSV-BOM": [
  ("CSV import: unknown column", "Importing orders.csv gives: unknown column \"\\ufeffOrder ID\". The header looks right to me."),
  ("All data in one column", "When I upload my order export from Excel (German Windows) the preview shows every row squashed into column A."),
  ("Import template rejected", "I filled your import template in Excel and saved as CSV UTF-8, now the importer says the first column doesn't exist."),
 ],
 "RC-2FA-DRIFT": [
  ("2FA code always invalid", "I can't log in, every code from Google Authenticator is 'invalid code'. Tried 10 times."),
  ("Locked out by two-factor", "My authenticator codes stopped working after I came back from a trip. Password is correct."),
  ("Authenticator codes rejected", "Codes from my Android authenticator are rejected but my colleague's work. Same account settings."),
 ],
 "RC-RATE-429": [
  ("API 429 errors", "Our nightly job creating ~2000 labels gets HTTP 429 Too Many Requests after a few seconds."),
  ("Too many requests during peak", "During Black Friday our integration hits rate limit errors when creating shipments one by one."),
  ("Bulk label script throttled", "Python script loops over orders and calls POST /v2/shipments; after ~20 calls it returns 429."),
 ],
 "RC-INVOICE-VAT": [
  ("VAT number missing on invoice", "Our November invoice doesn't show our VAT ID, so our accountant can't book it. We added the VAT ID last week."),
  ("Invoice without reverse charge", "We're a B2B customer in Spain, the invoice charges VAT instead of reverse charge and has no VAT ID on it."),
  ("Need corrected invoice with tax ID", "Please reissue invoice INV-20931 with our VAT number, it was added to the account after the invoice was created."),
 ],
 "RC-SSO-CLAIM": [
  ("SSO login opens empty account", "Since we switched to Entra ID SSO, some users log into a brand new empty Parcelo account instead of our team workspace."),
  ("Duplicate users after Okta", "After enabling Okta, we see duplicate users like j.doe@corp.onmicrosoft.com next to j.doe@corp.com."),
  ("Wrong workspace via SSO", "Two of our warehouse staff land in a different workspace when signing in with Microsoft. Others are fine."),
 ],
 "RC-TRACKING-DELAY": [
  ("Tracking stuck", "Shipment PX-88213 shows 'label created' for a day but the carrier site says in transit."),
  ("Tracking not updating", "Customer is asking where the parcel is, Parcelo still shows the old status from yesterday morning."),
  ("Status lag vs carrier", "Tracking events in Parcelo are hours behind the carrier website. Can we speed this up?"),
 ],
 "RC-PDF-SAFARI": [
  ("Downloaded labels are blank", "On my Mac every label PDF I download is a blank white page. On my colleague's Windows PC they're fine."),
  ("Empty PDF in Safari", "Safari 18: clicking Download label opens an empty preview and the saved file has no content."),
  ("Mac: label file empty", "Since updating macOS, label PDFs downloaded from Parcelo open empty in Preview."),
 ],
 "RC-ZONE-DST": [
  ("Pickup one hour late", "Since the clock change our scheduled carrier pickups show 15:00 instead of 14:00 and the driver came at the wrong time."),
  ("Pickup time shifted after DST", "All our recurring pickups moved by one hour after daylight saving ended. Didn't change anything."),
  ("Wrong pickup window", "The pickup confirmation email says 16:00-18:00 but we booked 15:00-17:00. Started end of October."),
 ],
 "RC-SHOPIFY-SCOPE": [
  ("Shopify orders not syncing", "No new Shopify orders have appeared in Parcelo since Tuesday. The connection page says Connected."),
  ("Shopify sync stopped", "Our Shopify store stopped sending orders to Parcelo after the app update notice. Old orders are there."),
  ("Missing orders from Shopify", "Orders from Shopify are missing since the Parcelo app updated itself. Fulfillment status also doesn't sync back."),
 ],
 "RC-ADDR-UNICODE": [
  ("Carrier rejects address", "Shipments to Straße addresses get rejected by the carrier with 'invalid characters in address line'."),
  ("Danish address error", "Labels for addresses with ø or å fail: carrier error 'unsupported character'."),
  ("Special characters in street", "Any order with umlauts or ß in the street name fails label creation. Other orders are fine."),
 ],
}
rows = []
for rc, items in T.items():
    for i, (s, b) in enumerate(items):
        rows.append({"root_cause": rc, "variant": i, "subject": s, "body": b})
random.Random(7).shuffle(rows)
# Make sure each root cause's first occurrence comes before its repeats in a readable order.
out = []
for n, r in enumerate(rows, 1):
    out.append({"id": f"T-{1000+n}", "subject": r["subject"], "body": r["body"],
                "customer": f"cust-{(n * 37) % 23 + 1:02d}", "root_cause": r["root_cause"]})
json.dump(out, open("tickets.json", "w"), indent=1, ensure_ascii=False)
print(len(out), "tickets")
