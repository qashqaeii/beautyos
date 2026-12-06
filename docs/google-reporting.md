# Google reporting setup

Enable Search Console API and Google Analytics Data API in a Google Cloud project. Create a service account, grant it read access to the exact verified Search Console property and Viewer access to the GA4 property. Keep its JSON key outside the repository with restrictive filesystem permissions; do not send it through chat or commit it. Configure the three BEAUTYOS_GOOGLE_* / GSC / GA4 variables shown in .env.example. GA4 uses the numeric property ID.

Install requirements/base.txt, then run:

    python manage.py sync_google_reports --source all --days 90

For daily refresh, schedule the same command with --days 7 using the server's existing scheduler. Example cron (replace paths and run under the application's service user):

    0 6 * * * cd /srv/beautyos && /srv/beautyos/.venv/bin/python manage.py sync_google_reports --days 7

Use a single scheduler instance and prevent overlapping runs (e.g. flock on Linux). On Windows use Task Scheduler. The command has no paid API dependency, but Google quotas apply. Reports use the date as returned by Google; GSC dates follow Pacific time and GA4 follows its property timezone. We deliberately leave the most recent three days out. Missing rows are not zero. Site totals are fetched separately and must not be added to page rows. GSC page reports may omit lower-volume rows. GA4 page reports are landing-page sessions. Fractional key event values are not rounded into the legacy integer field.

The UI does not claim a healthy live connection merely from configuration. It displays the latest saved automatic report. No actual Google credentials are supplied by this commit. URL Inspection, query-level analysis, sitemap checks, alert automation and editorial suggestions are not yet implemented.
