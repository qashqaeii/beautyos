# Owner salon QA dataset

This command is for an offline, disposable local SQLite database only. It is not a production data import. Back up the SQLite database while all application processes are stopped before using it. Never point local settings at a live database. The target owner must already exist and belong to exactly one active women's beauty salon as owner. Existing operational records cause the command to refuse execution.

## Preflight

Use the project's activated virtual environment and local settings. Disable outbound communications. Replace OWNER_PHONE below with the registered owner's phone. Do not commit actual phone numbers or database backups.

    python manage.py check
    python manage.py seed_owner_salon --phone OWNER_PHONE --dry-run
    python manage.py seed_owner_salon --phone OWNER_PHONE --validate-only

The dry run checks eligibility, not full execution. Validate-only runs the full transaction, then rolls it back. It is not a substitute for a database backup. Do not proceed if either command fails.

## Generate

    python manage.py seed_owner_salon --phone OWNER_PHONE

Defaults: 200 customers, 1200 historical appointments across three previous Jalali months, 80 future appointments, and a separate current-day schedule on open days. Financial and inventory records are linked to their sources. Package purchases are posted to the bank account; covered visits do not receive a second invoice. Generated staff users cannot log in; contacts use non-dialable QA identifiers. Campaigns are drafts. Public bookings and SMS settings are disabled on the target salon. Actual counts are printed on successful completion.

## Cleanup

    python manage.py cleanup_owner_salon --phone OWNER_PHONE --dry-run
    python manage.py cleanup_owner_salon --phone OWNER_PHONE --confirm

Cleanup is intentionally conservative. It requires an exact batch manifest and unchanged records; it refuses changed or protected dependencies. The dry run checks the manifest, but does not guarantee the actual deletion can complete. If cleanup fails or the data has been edited, restore the pre-seed offline backup instead. Never run a global flush or delete a salon to remove a QA batch.

## Tests

    python -m pytest tests/test_owner_salon_seed.py --create-db -vv

The dedicated Owner salon SQLite QA workflow runs these tests independently of the PostgreSQL regression suite. A successful system check is not a successful integration test. Require a green integration run before using the seed command.

## Known limitations

Production and non-SQLite databases are deliberately blocked. The service worker is represented as a non-bookable staff profile rather than a new permission role. Independent attendance and review records are not included. Package definitions include 60 synthetic purchases and linked session consumption without duplicate checkout receipts. Referral rewards and vouchers are generated as QA scenarios. Actual counts vary with the calendar; the latest integration run must pass before execution. This is synthetic demonstration data, not a source of actual salon analytics.
