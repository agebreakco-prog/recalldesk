# Parcelo Runbook: Account and security

## Two-factor codes are rejected (RB-401)
Symptom: "invalid code" for every 6-digit code from the authenticator app.
Cause: the phone clock has drifted; TOTP codes are time-based (30-second window, +/- 1 step).
Fix: turn on automatic date and time on the phone (Android: Google Authenticator > Settings >
Time correction for codes > Sync now). Backup codes still work while the clock is fixed.

## SSO users land in the wrong workspace or get a new empty account (RB-402)
Cause: the identity provider sends the user principal name (UPN, e.g. j.doe@corp.onmicrosoft.com)
instead of the primary email, so Parcelo cannot match the existing user.
Fix: in the IdP (Entra ID / Okta) map the `email` claim to the user's primary email address, not
the UPN. Then Settings > SSO > "Re-link accounts" merges the duplicate empty accounts.
