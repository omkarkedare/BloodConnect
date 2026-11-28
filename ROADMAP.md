# BloodConnect — Project Roadmap

## Completed Phases
- **Phases 1–4**: Core FastAPI + React architecture, MySQL schema, RBAC authentication, donor/requester/admin workflows.
- **Phase 5**: Smart Emergency Donor Finder, Admin Donation Verification & Rejection, Donor Profile Completion Gate, Requester Multi-Unit Progress Sync.
- **Phase 6–7**: Mandatory Patient Operational Fields, Centralized Multilingual Human Name Validation, Profile Null-Safety.
- **Phase 8**: Tamper-Resistant Donation Appreciation Certificates (HMAC-SHA256, ISO/IEC 18004 SVG QR code, public anti-enumeration verification, sliding-window rate limiter).
- **Phase 8.5–9.x**: Donor Recognition & Verified Badges (`First Lifesaver` → `Gold Donor`), Admin Operations Dashboard & Advanced Reports, Admin Settings & Account Security.
- **Phases 10–10.3**: Donor Cooldown, Repeat Donation Safety, Automatic History Sync & Local Migration *(Completed & Migrated Locally)* — Indian 90/120-day whole blood cooldowns, authoritative verified `DonationRecord` auto-recovery & sync, explicit one-time confirmation (`unconfirmed` vs `first_time`), safe external donation reporting, MySQL InnoDB row-level concurrency locking, safety-violation donation record preservation, Donor Cooldown Card UI, Admin cooldown filters, atomic non-duplicate cooldown completion alerts, and live local MySQL migration (`c4e8a1b9f012`).

## Future / Postponed Phases
- **Institutional Blood Centre Integration** *(Postponed)*: Direct integration with certified blood banks, camp drives, and centralized blood stock registries.
- **Multi-Channel Notifications** *(Planned)*: Optional SMS / email / WebSocket push alerts beyond in-app notifications.
- **Geo-Coordinate Proximity Matching** *(Planned)*: Haversine / radius distance matching beyond city-level matching.
