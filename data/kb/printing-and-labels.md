# Parcelo Runbook: Printing and labels

## Labels cut off or scaled wrong on thermal printers (RB-101)
Symptom: 4x6 labels print with the barcode cut off, shrunk to a corner, or split over two labels.
Cause: the printer profile is set to 300 DPI while most desktop thermal printers (Zebra GK420d,
Rollo, MUNBYN) are 203 DPI. Parcelo renders the label for the profile's DPI.
Fix:
1. Settings > Printers > select the printer > Resolution: set **203 DPI**.
2. Paper size: 4x6 in (102x152 mm). Turn off "Fit to page" in the system print dialog.
3. Reprint from Shipments > Labels. Old PDFs keep the wrong scale; download them again.

## Label PDF fails to generate (RB-102)
If the label shows "Generating..." for more than 2 minutes, the carrier rejected the shipment.
Open the shipment, read the carrier message under Events, fix the address or weight, and retry.
