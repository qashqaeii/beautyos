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
