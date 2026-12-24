# Specialist calendar — read-only release diagnostic

Run using a verified checkout and the existing environment (prefer staging or a read-only snapshot of the database). This tool supports the pre-release schema; it does not require the new travel-policy migration. It does not send SMS, change bookings, grant permissions, or expose customer names, phone numbers, notes, or identifiers.

```bash
python manage.py audit_specialist_calendar --days 30
python manage.py audit_specialist_calendar --days 30 --strict
```

The output is one aggregate JSON object. Counts represent **distinct accounts per category**, not conflict pairs. Appointment statuses considered are pending, confirmed, and checked in. Formal affiliations and accepted, non-revoked guest links share the same account. Personal appointments are represented by their busy-time rows, so they are not counted twice. Adjacent intervals (one starts exactly when the other ends) are not overlaps. Pending/revoked guest links and cancelled/completed salon appointments are excluded.

A positive conflict count is a review signal, not permission to delete, cancel, or automatically modify bookings. Strict mode exits nonzero if any account has an overlap. The audit does not evaluate working hours, leave, travel buffers, or availability outside the selected window, and concurrent changes can alter its result. Recheck on staging after migrations and arrange manual review through authorized tenant workflows.

This is complementary to `release_check`, migration planning, CI, and authenticated staging smoke checks. It is not a deployment or a production release approval.
