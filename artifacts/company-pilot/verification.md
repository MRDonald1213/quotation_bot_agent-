# Local pilot verification

Chromium was used with a fresh loopback-only installation and fictional company details. The browser registered an owner, previewed and applied both setup files, joined through a separate invite session, created a freight request, opened the workspace pages and completed the guided demo through reset. Browser checks included HTTP 500 responses, JavaScript errors and document-width overflow.

Comparison was captured at 2048×1523, 1440×900, 1280×720, 768×1024 and 390×844. The mobile demo uses a vertical offer list. Other workspace screenshots show the company pilot after setup and before importing real quotations.

The two-page sample PDF was rendered and inspected. The workbook was reopened to verify confirmed totals of USD 2,500, USD 2,850 and USD 2,450. The USD 400 difference is fictional. The customer price preview for USD 2,450 at 20% gross margin displayed USD 3,062.50.

API tests cover company and report isolation, invalid imports, requirement revisions, same-route request separation, invitation lifecycle, permission revocation and stale offer confirmation. Gmail, a live model provider and internet access were unnecessary for this verification.
