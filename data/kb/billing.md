# Parcelo Runbook: Billing

## VAT ID missing on the invoice (RB-501)
Cause: the VAT ID was added after the invoice date. Invoices take the tax details that were in
place when they were issued.
Fix: Billing > Tax details > add the VAT ID (it is validated against VIES), then Billing >
Invoices > select > "Regenerate with current tax details". Reverse charge applies to EU B2B
customers outside the seller's country once the VAT ID validates.

## Card declined on renewal (RB-502)
Parcelo retries 3 times over 7 days. The customer can update the card under Billing > Payment
method; the open invoice is retried immediately.
