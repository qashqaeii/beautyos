# BeautyOS central platform — release readiness

This document distinguishes implemented internal workflows from operational integrations. Do not infer readiness from a successful commit.

## Automated gate

GitHub Actions quality.yml executes Django checks, migration drift and application, production preflight, Python and JavaScript syntax, PostgreSQL tests, Chromium responsive/offline tests, and Docker context isolation. A release requires the checks for the **same** commit, not a prior green build. The browser suite checks real rendered pages at mobile and desktop widths.

## Production preflight

Run on the deployment candidate with the actual production environment configured:

- `python manage.py migrate --check`
- `python manage.py collectstatic --noinput`
- `python manage.py release_check`
- `python manage.py record_platform_health`

Run migrations only after reviewing a tested rollback plan and creating an encrypted, access-controlled backup. Never publish environment files, secrets or customer records. Verify restore on a separate isolated database before launch; record the evidence in Operations.

## Known operational gates

- Payment checkout and provider verification must be tested end to end with the selected provider.
- Platform SMS/email queue is preparation-only. Implement provider delivery, consent withdrawal, delivery receipts and retry/idempotency before enabling it.
- Social and SEO external reports are manually recorded; API connectivity is not asserted.
- Workflow scheduler needs controlled installation and verification.
- Central access remains active-superuser only; department RBAC is not operational.
- Operations records are not backup/restore executors or continuous monitoring.
- Validate privacy and retention policy, tenant isolation, incident response and real deployment health.
- Verify screenshots and actual flows on desktop and mobile with non-sensitive test data. Do not hide overflow at the expense of content accessibility.

No production launch is authorized by this document.
