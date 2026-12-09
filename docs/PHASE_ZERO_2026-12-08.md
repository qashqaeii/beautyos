# Phase zero — stabilization, 2026-12-08

Baseline b0b6499; Actions run 48076766877: migration check, production preflight, Python/JS compilation and Docker safety passed. PostgreSQL: 689 passed, 6 failed, 5 warnings; browser suite skipped.

Changes: invalid operations-record resolution now returns HTTP 400 and preserves the form; regression checks no mutation. Align assertions with current subscription tabs, explicit SaaS revenue separation, approved Champagne/Mocha tokens and interactive/static hero branches. Enable DB access in UTM test because form validates stored campaign channels. Preserve compact overview on short laptop screens. No test is skipped or marked xfail.

Next gate: verify complete PostgreSQL suite and Playwright on this commit; fix actual failures, review warnings and verify release environment. Phase zero is not complete until these checks pass. No production deployment.

Follow-up: run 48104129015 on 5448b3a passed all 696 PostgreSQL tests (5 warnings). Browser cancelled at the job time boundary (25m22s elapsed); increase job timeout to 60 minutes and log individual browser tests and slowest durations. No browser pass claimed.

2026-12-09: CI 48257687025 on 38fc8e3: 705 passed, 1 failed, 5 warnings; migration check, migration execution, preflight, Python/JS syntax and Docker safety passed. Browser skipped after PostgreSQL failure. Root cause: unordered grouped customer history queryset called first(), raising TypeError. Explicit ordering by grouped customer_id preserves aggregation and tenant scope. Existing regression retained and strengthened for aggregate count, history count and invalid ID. Await fresh PostgreSQL and browser evidence; phase 0 remains open. No deployment.
