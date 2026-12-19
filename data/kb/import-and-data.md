# Parcelo Runbook: Orders import

## CSV import fails with "unknown column" or everything in one column (RB-301)
Symptom: the importer says `unknown column "﻿Order ID"` or puts the whole row in column A.
Cause: the file was saved by Excel as "CSV UTF-8" with a byte-order mark (BOM), or with a
semicolon delimiter (common with German, French and Spanish regional settings).
Fix:
1. In the importer, pick Delimiter: auto (or semicolon), Encoding: UTF-8.
2. Or re-save the file: Google Sheets > Download > CSV, which has no BOM and uses commas.
3. Column headers must match the template exactly (Orders > Import > Download template).
