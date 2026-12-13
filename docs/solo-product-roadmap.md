# BeautyOS Solo — architecture contract

- Commercial product tier is independent of membership roles and salon business type.
- Existing plans remain Salon. Solo prices and publication require operator approval.
- Owner remains OWNER; a single StaffProfile will represent the owner as provider.
- Future entitlements must be enforced server-side, not merely hidden navigation.
- Guest providers and recurring staff are distinct; guest limits are not yet approved.
- Existing subscriptions, orders, customers and appointments must remain intact on upgrade.
- UI must extend the shared app shell and reuse existing editorial headers, modal, cards,
  partitions, sidebar, mobile navigation, Jalali calendar and customer picker.
- S01 implements product classification only. Do not advertise Solo as ready until
  entitlement, onboarding, operations, finance and browser quality gates pass.

S02: commercial capability resolver, one permanent seat, invitation create/accept guards, eligibility checks at checkout, settlement and operator assignment. Legacy/unassigned salons unchanged. Guest provider workflow and commission enforcement are not released; no automatic deactivation or entitlement expiry lockout. S03 must expose owner profile activation before Solo is published.

S03: explicit owner provider activation uses the existing membership and profile; no invitation or second identity. Existing services and hours preserved. New profiles stay non-bookable until configured. Reuse staff directory, profile editor and working-hours screens. Owner providers enter the specialist directory when bookable.

S04: subscription-derived Solo wizard reuses the six existing steps and shared shells. Owner profile and at least one service plus valid working hours required before completion. Solo setup initializes provider and salon hours together; public booking remains opt-in. New users without an assigned subscription retain the existing flow; commercial checkout/onboarding linkage remains a later phase.

S05: owner-only Solo home uses the existing overview shell, editorial header, mini-stat cards, analytics and appointment cards. Daily schedule and upcoming appointment, setup readiness and read-only due tasks. Financial values reuse existing recorded-receipts summary, not estimated profit. Booking opens existing booking route; in-place booking and auto-lock are S07. Navigation remains S06.

S06: adaptive owner navigation uses shared executive sidebar and five-slot mobile bar (More, Customers, Home, Calendar, Appointments). Shared More sheet retains account and business operations. Management hub omits team-only shortcuts; existing authorization remains unchanged. Fix missing legacy owner/manager mobile branch. Personal task editing and direct booking remain future phases.

S07: shared booking modal on Solo home, server-side owner provider lock and service scoping, bound-form error return to Solo home, existing customer picker/time selector and transactional booking validation. Guest selection remains deferred to S10. Successful booking uses existing POST/redirect flow; opening and cancellation do not reload the page.

S08: shared customer directory and profile remain authoritative; improve normalized search and stable pagination, expose existing history, last completed service, current completed-service receivables using shared refund/package-aware calculation, scoped follow-up shortcuts and shared booking modal. No new CRM tables or duplicate contact records.

S09: existing receipt, invoice, expense, inventory, material-cost and operating-estimate projections remain the only financial source. Solo owner completion records zero commission with a mode snapshot for lifecycle compatibility; prior recognition and settlement history remains intact. New permanent staff agreements and new monthly obligations blocked for Solo; prior settlement remains available. Hide empty staff-cost panels only when no recorded obligations/costs remain. Guest financial agreements remain S10. No new accounting ledger or migration.

S10a: separate owner-managed GuestProvider and dated GuestVisit registry, no login or membership, scoped service assignments, overlapping-visit prevention and commercial terms per presence. Cancellation/archive retain history. This is planning only: do not enable guest booking or settlement until StaffProfile's mandatory membership dependency is safely decoupled across scheduling, public booking, finance and authorization. No guest quota is chosen or advertised yet. S10 remains incomplete.

S10.2a: StaffProfile supports exactly one identity (membership OR guest) with a database constraint, no synthetic user. Idempotent preparation and exact-date presence resolver implemented and tested in source. Prepared profiles are not bookable; existing booking explicitly excludes guest identities, and commission recognition fails closed for guests. No automatic profile backfill or activation. Remaining S10.2b: internal booking selection and appointment-to-visit association, coordinated with S10.3/S10.4 before release. S10 is not complete.

S10.2b: appointment now references the exact GuestVisit (protected FK). Internal owner booking service validates the gate, actor, assigned service, presence, salon hours and existing overlaps under the salon lock; public guest bookings remain rejected. Shared form supports provider selection when eligible guest profiles exist, and presence cancellation refuses linked noncancelled visits. Feature gate BEAUTYOS_GUEST_BOOKING_ENABLED defaults false; do not enable in production until calendar, settlement and QA gates are complete. Guest profiles still require explicit preparation by the service; no automatic activation or backfill. S10.3 next.

S10.3: automatically prepare non-login guest profiles on registration/visit creation; existing guest profiles are prepared on their next presence registration. Month cells show separate dated presence indicators, day and week show scheduled presence with remaining time clipped to opening hours and existing appointments, owner-only scoped projection. Shared booking modal pre-rendered on Solo calendar; no public availability or booking gate activation. Remaining capacity is time, not guaranteed service-sized slots. Finance and browser QA remain pending.

S10.4a: guest percentage recognition uses booked service price at completion (not net receipts), with visit snapshot and existing commission reversal/settlement lifecycle. Fixed and rental visits use an explicit owner-confirmed one-time obligation after scheduled end, partial payments and idempotency, shared account posting source and operating estimate integration. No cash is fabricated from a scheduled visit. Financial UI, guest-specific balance reporting, percentage lifecycle tests, and end-to-end QA remain S10.4b/S10.5. Gate remains off; percentage discount/refund policy requires product approval before release.

S10.4b: owner-only shared-style guest finance workspace with separate liability and rental receivable KPIs, explicit confirmation after scheduled presence, partial fixed/rental payment dialogs, paginated history and net percentage balance per guest. Percentage payment delegates to existing commission UI; actual account allocation uses the existing ledger. Historical guest obligations remain accessible after plan change. No new migration. Production guest booking remains disabled pending S10.5 QA; dedicated percentage-per-visit attribution and browser testing remain open.

S10.5a: harden guest finance tenant joins, disallow monthly agreements for guest profiles regardless of tier, reject zero fixed/rent agreements, restore locked owner initial selection, and add security regression tests. CI on f06172e passed Django check, migration drift check, migrations, build, production preflight, syntax checks and Docker safety; PostgreSQL suite was still running at review. Browser verification, concurrent booking/settlement testing, discount/refund policy approval, and full regression remain release blockers. Keep guest booking gate off. S10 is not yet release-certified.

S11.1: adapt the existing public editorial storefront for Solo, expose only active owner-assigned public services and eligible permanent identities (never guests), adjust headings and hide reservation CTA if owner setup is incomplete. Existing salon branding and templates remain shared. S11.2 must enforce owner-only booking across all public session transitions and skip redundant provider selection. No migration; browser and regression tests not yet verified.

S11.2: centralized public provider eligibility, Solo requires exactly one eligible owner and shows only assigned public services. Selecting service sets owner server-side and skips specialist screen; datetime ignores forged staff query for Solo, finalization revalidates under salon lock, guest accounts excluded even if erroneously marked bookable. Five-step progress UI. Tests added but not executed. Existing customer portal rescheduling and public booking concurrency still need end-to-end audit in S11.3/S11.7.
