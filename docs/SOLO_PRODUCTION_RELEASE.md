# BeautyOS Solo — S19 release gate

Status: release candidate; not a production approval. PR #10 must remain unmerged until the exact head passes all quality jobs.

## Gate checklist
- S19.1: GitHub Actions PostgreSQL, Chromium and Docker jobs green on the exact PR head. No skipped required jobs. Review test artifacts and regressions.
- S19.2: production release_check succeeds on staging with real PostgreSQL, explicit hosts, HTTPS, secure cookies and authorized SMS transport; no demo seed or debug.
- S19.3: migration dry run and plan reviewed; backup database and media, verify restore on isolated PostgreSQL. No destructive reverse migration without DBA approval.
- S19.4: exercise purchase with an authorized test account and actual configured payment provider; verify server-side order, payment confirmation, correct Solo plan, owner profile and one permanent seat. Reject replayed callbacks; no live charges for testing without authorization.
- S19.5: exercise upgrade via real subscription workflow, verify customer/appointment/finance/inventory counts and tenant permissions before and after. Expiry must not unlock team features.
- S19.6: stage deployment and rehearse rollback (see below).
- S19.7: merge only when all gates pass on current head and base is current. Retain PR audit trail.
- S19.8: smoke-test staging and production health, owner workflow, booking OTP, concurrent reservation, checkout/refund, materials and mobile. Confirm operational monitoring and rollback readiness before advertising the product.

## Deployment sequence (operator, existing environment)
Use existing production supervisor/reverse proxy; service names and host paths must come from actual server configuration. Do not execute example commands against an unidentified database.

1. Record running commit and artifact, freeze incompatible writes during schema change if required, securely back up database and persistent media; test restoration separately.
2. Prepare clean candidate in isolated release directory with existing secrets supplied securely. Build CSS using npm ci / npm run build:css; install pinned runtime requirements using isolated venv.
3. With DJANGO_SETTINGS_MODULE=config.settings.production, run:
   - python manage.py check --deploy
   - python manage.py makemigrations --check --dry-run
   - python manage.py migrate --plan
4. After reviewing plan and backups, migrate --noinput and collectstatic --noinput in the candidate release, then python manage.py release_check.
5. Switch the existing application supervisor to the verified release. Verify /health/ and /health/ready/ plus HTTPS and authorized OTP test. Keep marketing automation off until explicitly approved.
6. Roll back application artifact to the recorded revision if health or critical workflow fails and schema compatibility is confirmed. Otherwise hold writes and coordinate recovery; do not blindly reverse migrations or restore over live data.

## Known launch limitations
Online payment of appointment deposits is not implemented by the Solo booking flow; it records a pending request without collecting money. Guest-provider functionality is gated. Do not advertise either as available without separate verification. Production server access, real gateway purchase, staging smoke tests and restore are not established by CI alone.

See also QA_RELEASE_PHASE_6.md. The release candidate remains blocked until required evidence exists.
