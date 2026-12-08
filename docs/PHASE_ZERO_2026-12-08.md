# Phase zero — stabilization, 2026-12-08

Baseline b0b6499; Actions run 48076766877: migration check, production preflight, Python/JS compilation and Docker safety passed. PostgreSQL: 689 passed, 6 failed, 5 warnings; browser suite skipped.

Changes: invalid operations-record resolution now returns HTTP 400 and preserves the form; regression checks no mutation. Align assertions with current subscription tabs, explicit SaaS revenue separation, approved Champagne/Mocha tokens and interactive/static hero branches. Enable DB access in UTM test because form validates stored campaign channels. Preserve compact overview on short laptop screens. No test is skipped or marked xfail.

Next gate: verify complete PostgreSQL suite and Playwright on this commit; fix actual failures, review warnings and verify release environment. Phase zero is not complete until these checks pass. No production deployment.
