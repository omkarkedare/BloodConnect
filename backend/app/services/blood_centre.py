"""Centralized Blood Centre Integration (BCI) domain service (Phase 9)."""

from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.blood_centre import (
    BloodCentre,
    BloodCentreStaff,
    BloodInventoryBatch,
    DonorAppointment,
    LowStockAppeal,
    StockReservation,
)
from app.models.blood_request import BloodRequest
from app.models.donation_record import DonationRecord
from app.models.donor_profile import DonorProfile
from app.models.notification import Notification
from app.models.user import User
from app.services.donor_eligibility import (
    COMPATIBLE_DONORS,
    evaluate_donor_eligibility,
    sync_donor_last_donation_date,
)
from app.utils.enums import (
    AppealStatus,
    AppointmentStatus,
    BloodCentreStatus,
    BloodGroup,
    DonationStatus,
    InventoryUnitStatus,
    NotificationType,
    RequestStatus,
    ReservationStatus,
    ScreeningStatus,
    UrgencyLevel,
)

# Owner-approved locked policy constants (Phase 9 / 9.11)
URGENT_TIMEOUT_MINUTES = 15
NORMAL_TIMEOUT_MINUTES = 20
NEAR_EXPIRY_DAYS = 7


def _to_date(val) -> Optional[date]:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date()
    return val


def _strip_tz(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=None) if dt.tzinfo else dt


def compute_batch_freshness(
    batch: BloodInventoryBatch,
    *,
    as_of_date: Optional[date] = None,
) -> Tuple[int, bool, bool, int]:
    """
    Compute (days_to_expiry, is_near_expiry, is_expired, usable_units).
    Rule 5: Unscreened/failed/expired batches NEVER count as usable stock.
    Owner policy: Near-expiry warning at <= 7 days; expired (< today) blocked.
    """
    today = as_of_date or date.today()
    exp = _to_date(batch.expiry_date) or today
    days_to_expiry = (exp - today).days
    is_expired = days_to_expiry < 0
    is_near_expiry = (not is_expired) and (days_to_expiry <= NEAR_EXPIRY_DAYS)

    usable = 0
    if (
        not is_expired
        and batch.screening_status == ScreeningStatus.PASSED.value
        and batch.status in (InventoryUnitStatus.AVAILABLE.value, InventoryUnitStatus.RESERVED.value)
    ):
        usable = max(0, int(batch.units_available or 0))
    return days_to_expiry, is_near_expiry, is_expired, usable


def refresh_batch_status(batch: BloodInventoryBatch, *, as_of_date: Optional[date] = None) -> None:
    """Keep batch status consistent with screening, expiry, and unit counts."""
    today = as_of_date or date.today()
    exp = _to_date(batch.expiry_date) or today

    if batch.screening_status == ScreeningStatus.FAILED.value:
        batch.status = InventoryUnitStatus.QUARANTINED.value
        batch.units_available = 0
        return
    if batch.screening_status == ScreeningStatus.UNSCREENED.value:
        batch.status = InventoryUnitStatus.UNSCREENED.value
        return
    if exp < today and batch.units_available > 0:
        batch.status = InventoryUnitStatus.EXPIRED.value
        batch.units_available = 0
        return
    if batch.units_available == 0 and batch.units_reserved == 0 and batch.units_issued > 0:
        batch.status = InventoryUnitStatus.ISSUED.value
    elif batch.units_available == 0 and batch.units_reserved > 0:
        batch.status = InventoryUnitStatus.RESERVED.value
    elif batch.units_available > 0:
        batch.status = InventoryUnitStatus.AVAILABLE.value


def get_centre_dashboard_metrics(centre_id: int, db: Session) -> Dict[str, int]:
    """Compute operational metrics for an approved or pending blood centre."""
    today = date.today()
    now_utc = datetime.utcnow()

    batches = db.query(BloodInventoryBatch).filter(BloodInventoryBatch.centre_id == centre_id).all()
    usable_units_total = 0
    unscreened_units_total = 0
    near_expiry_batches = 0
    expired_batches = 0

    for b in batches:
        _, is_near, is_exp, usable = compute_batch_freshness(b, as_of_date=today)
        usable_units_total += usable
        if b.screening_status == ScreeningStatus.UNSCREENED.value:
            unscreened_units_total += max(0, int(b.units_total or 0) - int(b.units_issued or 0))
        if is_exp:
            expired_batches += 1
        elif is_near and usable > 0:
            near_expiry_batches += 1

    reservations = db.query(StockReservation).filter(StockReservation.centre_id == centre_id).all()
    pending_reservations = sum(1 for r in reservations if r.status == ReservationStatus.PENDING_CENTRE.value)
    active_reservations = sum(
        1
        for r in reservations
        if r.status in (ReservationStatus.PENDING_CENTRE.value, ReservationStatus.RESERVED.value)
        or (r.status == ReservationStatus.PARTIALLY_ISSUED.value and int(r.units_reserved or 0) > 0)
    )
    completed_reservations = sum(
        1
        for r in reservations
        if r.status == ReservationStatus.ISSUED.value
        or (r.status == ReservationStatus.PARTIALLY_ISSUED.value and int(r.units_reserved or 0) == 0 and int(r.units_issued or 0) > 0)
    )
    partial_issues_count = sum(1 for r in reservations if r.status == ReservationStatus.PARTIALLY_ISSUED.value)
    cancelled_reservations_count = sum(1 for r in reservations if r.status == ReservationStatus.CANCELLED.value)
    expired_reservations_count = sum(1 for r in reservations if r.status == ReservationStatus.EXPIRED.value)
    active_reserved_units = sum(
        int(r.units_reserved or 0)
        for r in reservations
        if r.status in (ReservationStatus.RESERVED.value, ReservationStatus.PARTIALLY_ISSUED.value)
    )
    issued_units_total = sum(int(r.units_issued or 0) for r in reservations)

    open_appeals = (
        db.query(LowStockAppeal)
        .filter(LowStockAppeal.centre_id == centre_id, LowStockAppeal.status == AppealStatus.OPEN.value)
        .count()
    )
    pending_appointments = (
        db.query(DonorAppointment)
        .filter(
            DonorAppointment.centre_id == centre_id,
            DonorAppointment.status == AppointmentStatus.SCHEDULED.value,
        )
        .count()
    )
    accepted_appointments = (
        db.query(DonorAppointment)
        .filter(
            DonorAppointment.centre_id == centre_id,
            DonorAppointment.status == AppointmentStatus.ACCEPTED.value,
        )
        .count()
    )
    upcoming_appointments = pending_appointments + accepted_appointments
    centre = db.query(BloodCentre).filter(BloodCentre.id == centre_id).first()
    pending_donations_to_verify = 0
    verified_donations_count = 0
    matching_open_requests = 0
    eligible_donors_count = 0
    if centre:
        pending_donations_to_verify = (
            db.query(DonationRecord)
            .filter(
                DonationRecord.status == DonationStatus.PENDING.value,
                (DonationRecord.centre_id == centre_id)
                | (DonationRecord.hospital_name == centre.name),
            )
            .count()
        )
        verified_donations_count = (
            db.query(DonationRecord)
            .filter(
                DonationRecord.status == DonationStatus.VERIFIED.value,
                (DonationRecord.centre_id == centre_id)
                | (DonationRecord.hospital_name == centre.name),
            )
            .count()
        )
        centre_city = (centre.city or "").strip().lower()
        res_req_ids = {r.request_id for r in reservations}
        open_reqs = (
            db.query(BloodRequest)
            .filter(BloodRequest.status.in_([RequestStatus.OPEN.value, RequestStatus.IN_PROGRESS.value]))
            .all()
        )
        matching_open_requests = sum(
            1
            for req in open_reqs
            if req.id in res_req_ids or (centre_city and (req.city or "").strip().lower() == centre_city)
        )
        donor_rows = (
            db.query(User, DonorProfile)
            .join(DonorProfile, DonorProfile.user_id == User.id)
            .filter(User.is_active == True, DonorProfile.is_available == True)
            .all()
        )
        for u, profile in donor_rows:
            if not getattr(profile, "centre_appeal_consent", True):
                continue
            elig = evaluate_donor_eligibility(u, db)
            if elig.can_respond:
                eligible_donors_count += 1

    return {
        "usable_units_total": usable_units_total,
        "unscreened_units_total": unscreened_units_total,
        "near_expiry_batches": near_expiry_batches,
        "expired_batches": expired_batches,
        "pending_reservations": pending_reservations,
        "active_reserved_units": active_reserved_units,
        "issued_units_total": issued_units_total,
        "open_appeals": open_appeals,
        "upcoming_appointments": upcoming_appointments,
        "pending_appointments": pending_appointments,
        "accepted_appointments": accepted_appointments,
        "pending_donations_to_verify": pending_donations_to_verify,
        "matching_open_requests": matching_open_requests,
        "eligible_donors_count": eligible_donors_count,
        "verified_donations_count": verified_donations_count,
        "issued_certificates_count": verified_donations_count,
        "active_reservations": active_reservations,
        "completed_reservations": completed_reservations,
        "partial_issues_count": partial_issues_count,
        "cancelled_reservations_count": cancelled_reservations_count,
        "expired_reservations_count": expired_reservations_count,
    }


def _find_matching_approved_centres(
    blood_req: BloodRequest,
    db: Session,
) -> List[Tuple[BloodCentre, int]]:
    """
    City-level matching (same city first, then state/all approved centres) for centres
    carrying usable screened non-expired stock for the compatible blood group & component.
    """
    today = date.today()
    recipient_group = BloodGroup(blood_req.blood_group)
    compatible_groups = [g.value for g in COMPATIBLE_DONORS.get(recipient_group, [recipient_group])]
    component = getattr(blood_req, "component", None) or "whole_blood"

    centres = (
        db.query(BloodCentre)
        .filter(
            BloodCentre.status == BloodCentreStatus.APPROVED.value,
            BloodCentre.is_active == True,
        )
        .all()
    )
    req_city = (blood_req.city or "").strip().lower()
    declined_centre_ids = {
        row[0]
        for row in db.query(StockReservation.centre_id)
        .filter(
            StockReservation.request_id == blood_req.id,
            StockReservation.status == ReservationStatus.DECLINED.value,
        )
        .all()
    }

    ranked: List[Tuple[int, int, int, BloodCentre, int]] = []
    for c in centres:
        if c.id in declined_centre_ids:
            continue
        if c.licence_expiry_date is not None and c.licence_expiry_date < today:
            continue
        batches = (
            db.query(BloodInventoryBatch)
            .filter(
                BloodInventoryBatch.centre_id == c.id,
                BloodInventoryBatch.blood_group.in_(compatible_groups),
                BloodInventoryBatch.component == component,
                BloodInventoryBatch.screening_status == ScreeningStatus.PASSED.value,
                BloodInventoryBatch.expiry_date >= today,
                BloodInventoryBatch.units_available > 0,
            )
            .all()
        )
        usable = sum(compute_batch_freshness(b, as_of_date=today)[3] for b in batches)
        if usable <= 0:
            continue
        c_city = (c.city or "").strip().lower()
        same_city = 0 if (req_city and c_city == req_city) else 1
        exact_group = 0 if any(b.blood_group == blood_req.blood_group for b in batches) else 1
        ranked.append((same_city, exact_group, -usable, c, usable))

    ranked.sort(key=lambda row: (row[0], row[1], row[2], row[3].id))
    return [(row[3], row[4]) for row in ranked]


def route_blood_request_blood_centre_first(
    blood_req: BloodRequest,
    db: Session,
) -> Dict[str, object]:
    """
    Phase 9.5 / 9.10 / 9.11 Blood Centre First routing with urgency-based donor fallback:
    - CRITICAL: activates BOTH approved Blood Centres AND Smart Finder donors in parallel immediately.
    - URGENT: Blood Centre First with 15-minute response timeout from request creation before donor fallback.
    - NORMAL: Blood Centre First with 20-minute response timeout from request creation before donor fallback.
    - Shows matching Blood Centres first without auto-reserving stock; requester explicitly selects
      a centre to create a reservation. If no approved centre has usable stock at creation, falls back immediately.
    """
    now_utc = _strip_tz(getattr(blood_req, "created_at", None)) or datetime.utcnow()
    urgency_val = blood_req.urgency.value if hasattr(blood_req.urgency, "value") else str(blood_req.urgency)
    component = getattr(blood_req, "component", None) or "whole_blood"

    if urgency_val == UrgencyLevel.CRITICAL.value:
        blood_req.routing_mode = "parallel"
        blood_req.centre_fallback_at = now_utc
    elif urgency_val == UrgencyLevel.URGENT.value:
        blood_req.routing_mode = "blood_centre_first"
        blood_req.centre_fallback_at = now_utc + timedelta(minutes=URGENT_TIMEOUT_MINUTES)
    else:
        blood_req.routing_mode = "blood_centre_first"
        blood_req.centre_fallback_at = now_utc + timedelta(minutes=NORMAL_TIMEOUT_MINUTES)

    matched_centres = _find_matching_approved_centres(blood_req, db)
    notified_centres = 0

    for centre, _usable in matched_centres[:5]:
        db.add(
            Notification(
                user_id=centre.owner_user_id,
                type=NotificationType.CENTRE_REQUEST_RECEIVED.value,
                title=f"Matching {urgency_val.upper()} Blood Request",
                message=(
                    f"{blood_req.units_needed} unit(s) of {blood_req.blood_group} ({component}) "
                    f"needed in {blood_req.city}. Requester can select your centre to reserve stock."
                ),
                link="/blood-centre/requests",
            )
        )
        notified_centres += 1

    if notified_centres == 0:
        # No approved centre currently has usable stock -> enable donor fallback immediately
        blood_req.routing_mode = "parallel" if urgency_val == UrgencyLevel.CRITICAL.value else "donor_fallback"
        blood_req.centre_fallback_at = now_utc

    db.add(blood_req)
    return {
        "routing_mode": blood_req.routing_mode,
        "centres_notified": notified_centres,
        "fallback_at": blood_req.centre_fallback_at,
    }


def get_matching_centres_for_request(
    blood_req: BloodRequest,
    db: Session,
) -> List[Dict[str, object]]:
    """Return approved, licence-valid blood centres with usable compatible stock for a request."""
    today = date.today()
    recipient_group = BloodGroup(blood_req.blood_group)
    compatible_groups = [g.value for g in COMPATIBLE_DONORS.get(recipient_group, [recipient_group])]
    component = getattr(blood_req, "component", None) or "whole_blood"
    req_city = (blood_req.city or "").strip().lower()

    matched = _find_matching_approved_centres(blood_req, db)
    results: List[Dict[str, object]] = []
    for centre, usable in matched:
        batches = (
            db.query(BloodInventoryBatch)
            .filter(
                BloodInventoryBatch.centre_id == centre.id,
                BloodInventoryBatch.blood_group.in_(compatible_groups),
                BloodInventoryBatch.component == component,
                BloodInventoryBatch.screening_status == ScreeningStatus.PASSED.value,
                BloodInventoryBatch.expiry_date >= today,
                BloodInventoryBatch.units_available > 0,
            )
            .all()
        )
        exact_units = sum(
            compute_batch_freshness(b, as_of_date=today)[3]
            for b in batches
            if b.blood_group == blood_req.blood_group
        )
        results.append(
            {
                "centre_id": centre.id,
                "centre_name": centre.name,
                "city": centre.city,
                "state": centre.state,
                "address": centre.address,
                "contact_phone": centre.contact_phone,
                "email": centre.email,
                "centre_status": centre.status,
                "usable_units": usable,
                "exact_group_units": exact_units,
                "compatible_units": usable,
                "same_city": bool(req_city and (centre.city or "").strip().lower() == req_city),
                "fee_policy_status": "no_charge_policy_pending",
                "estimated_fee_inr": None,
            }
        )
    return results


def select_centre_for_request(
    blood_req: BloodRequest,
    centre_id: int,
    units: Optional[int],
    notes: Optional[str],
    db: Session,
) -> StockReservation:
    """Explicitly select an approved matching blood centre and create a pending stock reservation."""
    req_status = blood_req.status.value if hasattr(blood_req.status, "value") else str(blood_req.status)
    if req_status in (RequestStatus.CANCELLED.value, RequestStatus.EXPIRED.value, RequestStatus.FULFILLED.value):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot reserve stock for a blood request with status '{req_status}'.",
        )

    centre = db.query(BloodCentre).filter(BloodCentre.id == centre_id).first()
    if not centre or not centre.is_active or centre.status != BloodCentreStatus.APPROVED.value:
        raise HTTPException(status_code=404, detail="Approved active blood centre not found.")
    if centre.licence_expiry_date is not None and centre.licence_expiry_date < date.today():
        raise HTTPException(status_code=400, detail="Selected blood centre licence has expired.")

    matching = dict((c.id, usable) for c, usable in _find_matching_approved_centres(blood_req, db))
    if centre_id not in matching or matching[centre_id] <= 0:
        raise HTTPException(
            status_code=400,
            detail="Selected blood centre does not currently have usable compatible stock.",
        )

    existing = (
        db.query(StockReservation)
        .filter(
            StockReservation.request_id == blood_req.id,
            StockReservation.centre_id == centre_id,
            StockReservation.status.in_([
                ReservationStatus.PENDING_CENTRE.value,
                ReservationStatus.RESERVED.value,
                ReservationStatus.PARTIALLY_ISSUED.value,
            ]),
        )
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=400,
            detail="An active reservation with this blood centre already exists for this request.",
        )

    existing_rows = db.query(StockReservation).filter(StockReservation.request_id == blood_req.id).all()
    covered = sum(
        int(r.units_reserved or 0) + int(r.units_issued or 0)
        for r in existing_rows
        if r.status in (ReservationStatus.RESERVED.value, ReservationStatus.PARTIALLY_ISSUED.value, ReservationStatus.ISSUED.value)
    )
    remaining_needed = max(1, int(blood_req.units_needed or 1) - covered)
    req_units = units if units is not None else remaining_needed
    if req_units > int(blood_req.units_needed or 1):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot request more than total request units ({blood_req.units_needed}).",
        )

    now_utc = datetime.utcnow()
    urgency_val = blood_req.urgency.value if hasattr(blood_req.urgency, "value") else str(blood_req.urgency)
    timeout_mins = URGENT_TIMEOUT_MINUTES if urgency_val in (UrgencyLevel.CRITICAL.value, UrgencyLevel.URGENT.value) else NORMAL_TIMEOUT_MINUTES
    component = getattr(blood_req, "component", None) or "whole_blood"

    res = StockReservation(
        request_id=blood_req.id,
        centre_id=centre.id,
        blood_group=blood_req.blood_group,
        component=component,
        units_requested=req_units,
        units_reserved=0,
        units_issued=0,
        status=ReservationStatus.PENDING_CENTRE.value,
        response_deadline_at=now_utc + timedelta(minutes=timeout_mins),
        notes=notes.strip() if notes and notes.strip() else None,
    )
    db.add(res)
    db.flush()

    db.add(
        Notification(
            user_id=centre.owner_user_id,
            type=NotificationType.CENTRE_REQUEST_RECEIVED.value,
            title=f"Reservation Request Confirmed ({urgency_val.upper()})",
            message=(
                f"Requester selected {centre.name} to reserve {req_units} unit(s) of "
                f"{blood_req.blood_group} ({component}) for patient {blood_req.patient_name}."
            ),
            link="/blood-centre/reservations",
        )
    )
    return res


def notify_eligible_donors_for_request(
    blood_req: BloodRequest,
    db: Session,
) -> int:
    """
    Notify eligible compatible donors for a BloodRequest with duplicate prevention.
    Reused by initial routing (CRITICAL/immediate fallback) and the 60s fallback scheduler.
    """
    recipient_group = BloodGroup(blood_req.blood_group)
    compatible_groups = [g.value for g in COMPATIBLE_DONORS.get(recipient_group, [recipient_group])]
    req_link = f"/donor/requests/{blood_req.id}"

    eligible_donors = (
        db.query(DonorProfile)
        .join(User, DonorProfile.user_id == User.id)
        .filter(
            DonorProfile.blood_group.in_(compatible_groups),
            DonorProfile.is_available == True,
            User.is_active == True,
            DonorProfile.user_id != blood_req.requester_id,
        )
        .all()
    )

    notified = 0
    for donor_profile in eligible_donors:
        eligibility = evaluate_donor_eligibility(donor_profile.user, db)
        if not eligibility.can_respond:
            continue
        already = (
            db.query(Notification.id)
            .filter(
                Notification.user_id == donor_profile.user_id,
                Notification.type == NotificationType.REQUEST_CREATED.value,
                Notification.link == req_link,
            )
            .first()
        )
        if already:
            continue
        db.add(
            Notification(
                user_id=donor_profile.user_id,
                type=NotificationType.REQUEST_CREATED.value,
                title="New Blood Request Match",
                message=f"A new blood request for {blood_req.blood_group} blood matches your profile in {blood_req.city}.",
                link=req_link,
            )
        )
        notified += 1
    return notified


def sync_request_routing_fallback(blood_req: BloodRequest, db: Session) -> str:
    """
    Evaluate whether donor fallback should activate for a BloodRequest:
    - 'parallel' (Critical): always active.
    - 'donor_fallback': already active.
    - 'blood_centre_first': activates 'donor_fallback' strictly once centre_fallback_at
      (calculated from original request creation time: 20m Normal, 15m Urgent) passes,
      and dispatches donor notifications once without premature triggers on single-centre decline.
    """
    mode = getattr(blood_req, "routing_mode", "blood_centre_first") or "blood_centre_first"
    if mode in ("parallel", "donor_fallback"):
        return mode

    now_utc = datetime.utcnow()
    fallback_at = _strip_tz(getattr(blood_req, "centre_fallback_at", None))
    reservations = db.query(StockReservation).filter(StockReservation.request_id == blood_req.id).all()

    total_issued = sum(int(r.units_issued or 0) for r in reservations)
    if total_issued >= blood_req.units_needed:
        return mode

    changed = False
    for r in reservations:
        dl = _strip_tz(r.response_deadline_at)
        if r.status == ReservationStatus.PENDING_CENTRE.value and dl is not None and dl <= now_utc:
            r.status = ReservationStatus.EXPIRED.value
            db.add(r)
            changed = True

    should_fallback = fallback_at is not None and now_utc >= fallback_at

    if should_fallback:
        locked_req = (
            db.query(BloodRequest)
            .filter(BloodRequest.id == blood_req.id)
            .with_for_update()
            .first()
        )
        if locked_req and locked_req.routing_mode == "blood_centre_first":
            locked_req.routing_mode = "donor_fallback"
            db.add(locked_req)
            db.flush()
            notify_eligible_donors_for_request(locked_req, db)
            blood_req.routing_mode = "donor_fallback"
            changed = True

    if changed:
        db.flush()
    return blood_req.routing_mode


def process_due_centre_fallbacks(db: Session) -> int:
    """
    Scheduler pass (runs at startup for restart recovery and every 60s):
    Transitions overdue blood_centre_first requests to donor_fallback transaction-safely
    with duplicate-notification prevention even when all users are offline.
    """
    now_utc = datetime.utcnow()
    due_requests = (
        db.query(BloodRequest)
        .filter(
            BloodRequest.status == RequestStatus.OPEN.value,
            BloodRequest.routing_mode == "blood_centre_first",
            BloodRequest.centre_fallback_at != None,
            BloodRequest.centre_fallback_at <= now_utc,
        )
        .all()
    )
    transitioned = 0
    for req in due_requests:
        prev_mode = req.routing_mode
        new_mode = sync_request_routing_fallback(req, db)
        if prev_mode == "blood_centre_first" and new_mode == "donor_fallback":
            transitioned += 1
    if due_requests:
        db.commit()
    return transitioned


def confirm_request_by_centre(
    request_id: int,
    staff: BloodCentreStaff,
    notes: Optional[str],
    db: Session,
    reservation_id: Optional[int] = None,
) -> StockReservation:
    """
    Separate Step A (Confirm Request):
    Centre acknowledges/confirms an incoming blood request WITHOUT reserving or deducting any stock.
    Protected by SELECT ... FOR UPDATE and duplicate-confirmation checks.
    """
    now_utc = datetime.utcnow()
    blood_req = (
        db.query(BloodRequest)
        .filter(BloodRequest.id == request_id)
        .with_for_update()
        .first()
    )
    if not blood_req or blood_req.status in (
        RequestStatus.CANCELLED.value,
        RequestStatus.EXPIRED.value,
        RequestStatus.FULFILLED.value,
    ):
        raise HTTPException(status_code=400, detail="Blood request is no longer active.")

    res_query = db.query(StockReservation).filter(
        StockReservation.request_id == blood_req.id,
        StockReservation.centre_id == staff.centre_id,
    )
    if reservation_id is not None:
        res_query = res_query.filter(StockReservation.id == reservation_id)
    res = res_query.with_for_update().first()

    if res:
        if res.status in (
            ReservationStatus.RESERVED.value,
            ReservationStatus.PARTIALLY_ISSUED.value,
            ReservationStatus.ISSUED.value,
        ):
            raise HTTPException(
                status_code=400,
                detail=f"ALREADY_RESERVED: Request already has status '{res.status}'.",
            )
        if res.status in (ReservationStatus.DECLINED.value, ReservationStatus.EXPIRED.value, ReservationStatus.CANCELLED.value):
            raise HTTPException(
                status_code=400,
                detail=f"Cannot confirm reservation in '{res.status}' state.",
            )
        if res.handled_by is not None or (res.notes and "[CONFIRMED_BY_CENTRE" in res.notes):
            raise HTTPException(
                status_code=400,
                detail="ALREADY_CONFIRMED: Blood centre has already confirmed this request.",
            )
        res.handled_by = staff.user_id
    else:
        urgency_val = blood_req.urgency.value if hasattr(blood_req.urgency, "value") else str(blood_req.urgency)
        timeout_mins = (
            URGENT_TIMEOUT_MINUTES
            if urgency_val in (UrgencyLevel.CRITICAL.value, UrgencyLevel.URGENT.value)
            else NORMAL_TIMEOUT_MINUTES
        )
        component = getattr(blood_req, "component", None) or "whole_blood"
        res = StockReservation(
            request_id=blood_req.id,
            centre_id=staff.centre_id,
            blood_group=blood_req.blood_group,
            component=component,
            units_requested=int(blood_req.units_needed or 1),
            units_reserved=0,
            units_issued=0,
            status=ReservationStatus.PENDING_CENTRE.value,
            response_deadline_at=now_utc + timedelta(minutes=timeout_mins),
            handled_by=staff.user_id,
        )
        db.add(res)

    confirm_tag = f"[CONFIRMED_BY_CENTRE by Staff #{staff.user_id} at {now_utc.strftime('%Y-%m-%d %H:%M')} UTC]"
    extra_note = notes.strip() if notes and notes.strip() else None
    parts = [p for p in [res.notes, confirm_tag, extra_note] if p]
    res.notes = "\n".join(parts)

    if blood_req.status == RequestStatus.OPEN.value:
        blood_req.status = RequestStatus.IN_PROGRESS.value

    db.add(
        Notification(
            user_id=blood_req.requester_id,
            type=NotificationType.CENTRE_REQUEST_RECEIVED.value,
            title="Blood Centre Accepted Request",
            message=(
                f"{staff.centre.name} accepted your request for {blood_req.patient_name} "
                f"({blood_req.blood_group}). Stock reservation is a separate step."
            ),
            link=f"/requester/requests/{blood_req.id}",
        )
    )
    db.add_all([res, blood_req])
    db.flush()
    return res


def reject_request_by_centre(
    request_id: int,
    staff: BloodCentreStaff,
    reason: str,
    db: Session,
) -> StockReservation:
    """
    Centre explicitly rejects/declines a blood request with a mandatory reason.
    Preserves rejection history in notes, notifies requester, and triggers donor fallback.
    """
    cleaned_reason = (reason or "").strip()
    if len(cleaned_reason) < 3:
        raise HTTPException(status_code=400, detail="Rejection reason is required (min 3 characters).")

    now_utc = datetime.utcnow()
    blood_req = (
        db.query(BloodRequest)
        .filter(BloodRequest.id == request_id)
        .with_for_update()
        .first()
    )
    if not blood_req or blood_req.status in (
        RequestStatus.CANCELLED.value,
        RequestStatus.EXPIRED.value,
        RequestStatus.FULFILLED.value,
    ):
        raise HTTPException(status_code=400, detail="Blood request is no longer active.")

    res = (
        db.query(StockReservation)
        .filter(
            StockReservation.request_id == blood_req.id,
            StockReservation.centre_id == staff.centre_id,
        )
        .with_for_update()
        .first()
    )
    if res and res.status in (
        ReservationStatus.RESERVED.value,
        ReservationStatus.PARTIALLY_ISSUED.value,
        ReservationStatus.ISSUED.value,
    ):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot reject request after stock has been '{res.status}'.",
        )
    if res and res.status == ReservationStatus.DECLINED.value:
        raise HTTPException(status_code=400, detail="ALREADY_REJECTED: Request was already rejected by this centre.")

    if not res:
        component = getattr(blood_req, "component", None) or "whole_blood"
        res = StockReservation(
            request_id=blood_req.id,
            centre_id=staff.centre_id,
            blood_group=blood_req.blood_group,
            component=component,
            units_requested=int(blood_req.units_needed or 1),
            units_reserved=0,
            units_issued=0,
            status=ReservationStatus.DECLINED.value,
            handled_by=staff.user_id,
        )
        db.add(res)
    else:
        res.status = ReservationStatus.DECLINED.value
        res.handled_by = staff.user_id

    reject_tag = f"[REJECTED_BY_CENTRE by Staff #{staff.user_id} at {now_utc.strftime('%Y-%m-%d %H:%M')} UTC]: {cleaned_reason}"
    res.notes = "\n".join([p for p in [res.notes, reject_tag] if p])

    db.add(
        Notification(
            user_id=blood_req.requester_id,
            type=NotificationType.RESPONSE_REJECTED.value,
            title="Blood Centre Rejected Request",
            message=(
                f"{staff.centre.name} could not fulfill your request for {blood_req.patient_name}. "
                f"Reason: {cleaned_reason}"
            ),
            link=f"/requester/requests/{blood_req.id}",
        )
    )
    db.flush()
    sync_request_routing_fallback(blood_req, db)
    return res


def reserve_stock_for_request(
    reservation: StockReservation,
    staff: BloodCentreStaff,
    units: int,
    batch_id: Optional[int],
    notes: Optional[str],
    db: Session,
) -> StockReservation:
    """Concurrency-safe stock reservation using row-level locks (SELECT ... FOR UPDATE)."""
    today = date.today()
    now_utc = datetime.utcnow()

    # Lock reservation and request
    res = (
        db.query(StockReservation)
        .filter(StockReservation.id == reservation.id)
        .with_for_update()
        .first()
    )
    if not res or res.centre_id != staff.centre_id:
        raise HTTPException(status_code=404, detail="Reservation not found for this blood centre.")
    if res.status == ReservationStatus.RESERVED.value:
        raise HTTPException(
            status_code=400,
            detail="ALREADY_RESERVED: Stock is already reserved for this reservation. Use Issue Blood separately.",
        )
    if res.status != ReservationStatus.PENDING_CENTRE.value:
        raise HTTPException(status_code=400, detail=f"Cannot reserve stock for reservation in '{res.status}' state.")

    blood_req = (
        db.query(BloodRequest)
        .filter(BloodRequest.id == res.request_id)
        .with_for_update()
        .first()
    )
    if not blood_req or blood_req.status in (RequestStatus.CANCELLED.value, RequestStatus.EXPIRED.value):
        raise HTTPException(status_code=400, detail="Blood request is no longer active.")

    # Select and lock eligible screened, non-expired batch (FEFO: earliest valid expiry first)
    recipient_group = BloodGroup(blood_req.blood_group)
    compatible_groups = [g.value for g in COMPATIBLE_DONORS.get(recipient_group, [recipient_group])]
    batch_query = db.query(BloodInventoryBatch).filter(
        BloodInventoryBatch.centre_id == staff.centre_id,
        BloodInventoryBatch.blood_group.in_(compatible_groups),
        BloodInventoryBatch.component == res.component,
        BloodInventoryBatch.screening_status == ScreeningStatus.PASSED.value,
        BloodInventoryBatch.expiry_date >= today,
        BloodInventoryBatch.units_available > 0,
    )
    if batch_id is not None:
        batch_query = batch_query.filter(BloodInventoryBatch.id == batch_id)
    batch = batch_query.order_by(BloodInventoryBatch.expiry_date.asc(), BloodInventoryBatch.id.asc()).with_for_update().first()

    if not batch:
        raise HTTPException(
            status_code=400,
            detail="UNUSABLE_OR_INSUFFICIENT_STOCK: No screened, non-expired compatible batch available.",
        )

    if units > batch.units_available:
        raise HTTPException(
            status_code=400,
            detail=f"INSUFFICIENT_STOCK: Requested {units} unit(s), but batch only has {batch.units_available} available.",
        )

    remaining_needed = max(1, blood_req.units_needed - res.units_issued - res.units_reserved)
    reserve_units = min(units, remaining_needed)

    batch.units_available -= reserve_units
    batch.units_reserved += reserve_units
    batch.updated_by = staff.user_id
    refresh_batch_status(batch, as_of_date=today)

    res.batch_id = batch.id
    res.units_reserved += reserve_units
    res.status = ReservationStatus.RESERVED.value
    res.reserved_at = res.reserved_at or now_utc
    res.handled_by = staff.user_id
    if notes:
        res.notes = notes

    if blood_req.status == RequestStatus.OPEN.value:
        blood_req.status = RequestStatus.IN_PROGRESS.value

    db.add(
        Notification(
            user_id=blood_req.requester_id,
            type=NotificationType.STOCK_RESERVED.value,
            title="Blood Centre Reserved Stock",
            message=(
                f"{staff.centre.name} reserved {reserve_units} unit(s) of {batch.blood_group} "
                f"({res.component}) for {blood_req.patient_name}."
            ),
            link=f"/requester/requests/{blood_req.id}",
        )
    )
    db.add_all([batch, res, blood_req])
    db.flush()
    return res


def issue_reserved_stock(
    reservation: StockReservation,
    staff: BloodCentreStaff,
    units: int,
    notes: Optional[str],
    db: Session,
) -> StockReservation:
    """Confirm physical blood issuance from reserved stock; supports partial fulfillment."""
    today = date.today()
    now_utc = datetime.utcnow()

    res = (
        db.query(StockReservation)
        .filter(StockReservation.id == reservation.id)
        .with_for_update()
        .first()
    )
    if not res or res.centre_id != staff.centre_id:
        raise HTTPException(status_code=404, detail="Reservation not found for this blood centre.")
    if res.status == ReservationStatus.ISSUED.value or res.units_reserved <= 0:
        raise HTTPException(status_code=400, detail="ALREADY_ISSUED: Blood has already been issued for this reservation.")
    if res.status not in (ReservationStatus.RESERVED.value, ReservationStatus.PARTIALLY_ISSUED.value):
        raise HTTPException(status_code=400, detail="Only reserved stock can be confirmed for issuance.")
    if units > res.units_reserved:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot issue {units} unit(s); only {res.units_reserved} unit(s) currently reserved.",
        )

    batch = None
    if res.batch_id:
        batch = (
            db.query(BloodInventoryBatch)
            .filter(BloodInventoryBatch.id == res.batch_id)
            .with_for_update()
            .first()
        )
    if batch:
        batch.units_reserved = max(0, batch.units_reserved - units)
        batch.units_issued += units
        batch.updated_by = staff.user_id
        refresh_batch_status(batch, as_of_date=today)
        db.add(batch)

    res.units_reserved -= units
    res.units_issued += units
    res.issued_at = now_utc
    res.handled_by = staff.user_id
    issue_audit = f"[ISSUED {units} unit(s) by Staff #{staff.user_id} at {now_utc.strftime('%Y-%m-%d %H:%M')} UTC]"
    note_parts = [p for p in [res.notes, issue_audit, notes.strip() if notes and notes.strip() else None] if p]
    res.notes = "\n".join(note_parts)

    blood_req = db.query(BloodRequest).filter(BloodRequest.id == res.request_id).with_for_update().first()
    total_issued_for_req = sum(
        int(r.units_issued or 0)
        for r in db.query(StockReservation).filter(StockReservation.request_id == res.request_id).all()
    )
    # Include current delta if flush hasn't run yet
    if total_issued_for_req < res.units_issued:
        total_issued_for_req = res.units_issued

    if blood_req:
        if total_issued_for_req >= blood_req.units_needed:
            res.status = ReservationStatus.ISSUED.value
            blood_req.status = RequestStatus.FULFILLED.value
        else:
            res.status = (
                ReservationStatus.PARTIALLY_ISSUED.value
                if res.units_reserved > 0 or total_issued_for_req < res.units_requested
                else ReservationStatus.ISSUED.value
            )
            blood_req.status = RequestStatus.IN_PROGRESS.value
            # Activate donor fallback for remaining unfulfilled units
            blood_req.routing_mode = "donor_fallback"
        db.add(blood_req)

        db.add(
            Notification(
                user_id=blood_req.requester_id,
                type=NotificationType.BLOOD_ISSUED.value,
                title="Blood Units Issued by Blood Centre",
                message=(
                    f"{staff.centre.name} confirmed issuance of {units} unit(s) for {blood_req.patient_name}. "
                    f"Total issued: {total_issued_for_req}/{blood_req.units_needed}."
                ),
                link=f"/requester/requests/{blood_req.id}",
            )
        )

    db.add(res)
    db.flush()
    return res


def create_low_stock_appeal_and_notify(
    centre: BloodCentre,
    staff: BloodCentreStaff,
    blood_group: str,
    component: str,
    units_needed: int,
    message: Optional[str],
    db: Session,
) -> Tuple[LowStockAppeal, int]:
    """
    Phase 9.7: Create low-stock appeal and notify eligible donors in the centre's city
    who have opted in (`consent_low_stock_appeals == True`) and satisfy cooldown rules.
    """
    appeal = LowStockAppeal(
        centre_id=centre.id,
        blood_group=blood_group,
        component=component,
        units_needed=units_needed,
        city=centre.city,
        message=message,
        status=AppealStatus.OPEN.value,
        created_by=staff.user_id,
    )
    db.add(appeal)
    db.flush()

    recipient_group = BloodGroup(blood_group)
    compatible_groups = [g.value for g in COMPATIBLE_DONORS.get(recipient_group, [recipient_group])]
    centre_city = (centre.city or "").strip().lower()

    candidates = (
        db.query(DonorProfile)
        .join(User, DonorProfile.user_id == User.id)
        .filter(
            User.is_active == True,
            DonorProfile.is_available == True,
            DonorProfile.consent_low_stock_appeals == True,
            DonorProfile.blood_group.in_(compatible_groups),
        )
        .all()
    )

    notified = 0
    for prof in candidates:
        if centre_city and (prof.city or "").strip().lower() != centre_city:
            continue
        el = evaluate_donor_eligibility(prof.user, db)
        if not el.can_respond:
            continue
        db.add(
            Notification(
                user_id=prof.user_id,
                type=NotificationType.LOW_STOCK_APPEAL.value,
                title=f"Low-Stock Donation Appeal ({blood_group})",
                message=(
                    f"{centre.name} in {centre.city} needs {units_needed} unit(s) of {blood_group} "
                    f"({component}). Book an appointment if you wish to donate."
                ),
                link="/donor/appointments",
            )
        )
        notified += 1

    db.flush()
    return appeal, notified


def verify_donation_by_centre_staff(
    donation: DonationRecord,
    staff: BloodCentreStaff,
    blood_bank_reference: str,
    units_donated: int,
    notes: Optional[str],
    db: Session,
) -> Tuple[DonationRecord, str]:
    """
    Phase 9.8: Authorized blood centre staff verifies an actual donation,
    auto-generates certificate ID + QR compatibility, syncs donor history/cooldown/badges,
    and sends non-duplicate verification notification without routine admin approval.
    """
    from app.routers.donations import generate_certificate_id

    if donation.status != DonationStatus.PENDING.value:
        raise HTTPException(
            status_code=400,
            detail=f"Donation is already '{donation.status}' and cannot be re-verified.",
        )

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    audit_line = (
        f"[Verified by Blood Centre '{staff.centre.name}' (Staff #{staff.user_id}) on {now_str} "
        f"| Ref: {blood_bank_reference.strip()}]"
    )
    donation.status = DonationStatus.VERIFIED.value
    donation.verified_by = staff.user_id
    donation.centre_id = staff.centre_id
    donation.units_donated = units_donated
    if not donation.hospital_name:
        donation.hospital_name = staff.centre.name
    donation.notes = f"{donation.notes}\n{audit_line}".strip() if donation.notes else audit_line
    if notes:
        donation.notes = f"{donation.notes}\n{notes.strip()}"

    db.add(donation)
    db.flush()

    # Sync authoritative verified donation date to DonorProfile (Phase 10 cooldown & history floor)
    sync_donor_last_donation_date(donation.donor_id, db)

    cert_id = donation.certificate_id or generate_certificate_id(
        donation_id=donation.id,
        donor_id=donation.donor_id,
        donation_date=donation.donation_date.isoformat(),
    )
    if not donation.certificate_id:
        donation.certificate_id = cert_id
        db.add(donation)

    db.add(
        Notification(
            user_id=donation.donor_id,
            type=NotificationType.DONATION_VERIFIED.value,
            title="Donation Verified & Certificate Ready",
            message=(
                f"{staff.centre.name} verified your donation (Ref: {blood_bank_reference.strip()}). "
                f"Certificate {cert_id} is now available and your cooldown has been updated."
            ),
            link="/donor/donations",
        )
    )
    db.flush()
    return donation, cert_id


def accept_donor_appointment(
    appointment_id: int,
    staff: BloodCentreStaff,
    db: Session,
) -> DonorAppointment:
    """
    Accept a pending donor appointment without creating a DonationRecord,
    without generating a certificate, and without triggering donor cooldown.
    """
    appt = (
        db.query(DonorAppointment)
        .filter(
            DonorAppointment.id == appointment_id,
            DonorAppointment.centre_id == staff.centre_id,
        )
        .with_for_update()
        .first()
    )
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found for this blood centre.")
    if appt.status == AppointmentStatus.ACCEPTED.value:
        raise HTTPException(status_code=400, detail="ALREADY_ACCEPTED: Appointment is already accepted.")
    if appt.status != AppointmentStatus.SCHEDULED.value:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot accept appointment in '{appt.status}' status.",
        )

    appt.status = AppointmentStatus.ACCEPTED.value
    db.add(appt)
    db.add(
        Notification(
            user_id=appt.donor_id,
            type=NotificationType.DONATION_APPOINTMENT.value,
            title="Appointment Accepted by Blood Centre",
            message=(
                f"{staff.centre.name} accepted your donation appointment scheduled for "
                f"{appt.scheduled_at.strftime('%Y-%m-%d %H:%M')}."
            ),
            link="/donor/appointments",
        )
    )
    db.flush()
    return appt


def reject_donor_appointment(
    appointment_id: int,
    staff: BloodCentreStaff,
    reason: str,
    db: Session,
) -> DonorAppointment:
    """Reject a pending donor appointment with reason and notify the donor."""
    cleaned = (reason or "").strip()
    if len(cleaned) < 3:
        raise HTTPException(status_code=400, detail="Rejection reason is required (min 3 characters).")
    appt = (
        db.query(DonorAppointment)
        .filter(
            DonorAppointment.id == appointment_id,
            DonorAppointment.centre_id == staff.centre_id,
        )
        .with_for_update()
        .first()
    )
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found for this blood centre.")
    if appt.status != AppointmentStatus.SCHEDULED.value:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot reject appointment in '{appt.status}' status.",
        )

    appt.status = AppointmentStatus.REJECTED.value
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    note_line = f"[REJECTED_BY_CENTRE by Staff #{staff.user_id} at {now_str}]: {cleaned}"
    appt.notes = f"{appt.notes}\n{note_line}".strip() if appt.notes else note_line
    db.add(appt)
    db.add(
        Notification(
            user_id=appt.donor_id,
            type=NotificationType.DONATION_APPOINTMENT.value,
            title="Appointment Declined by Blood Centre",
            message=f"{staff.centre.name} could not accommodate your appointment. Reason: {cleaned}",
            link="/donor/appointments",
        )
    )
    db.flush()
    return appt


def complete_appointment_donation(
    appointment_id: int,
    staff: BloodCentreStaff,
    blood_bank_reference: str,
    blood_group: Optional[str],
    units_donated: int,
    donation_date: Optional[date],
    notes: Optional[str],
    db: Session,
) -> Tuple[DonorAppointment, DonationRecord, str]:
    """
    Complete an accepted appointment after actual blood donation:
    - Creates exactly one DonationRecord (preventing duplicate completion)
    - Marks appointment COMPLETED and links donation_record_id
    - Verifies donation via verify_donation_by_centre_staff (updates cooldown, history, badges, cert + QR)
    """
    appt = (
        db.query(DonorAppointment)
        .filter(
            DonorAppointment.id == appointment_id,
            DonorAppointment.centre_id == staff.centre_id,
        )
        .with_for_update()
        .first()
    )
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found for this blood centre.")
    if appt.status == AppointmentStatus.COMPLETED.value or appt.donation_record_id is not None:
        raise HTTPException(
            status_code=400,
            detail="ALREADY_COMPLETED: Donation has already been completed and verified for this appointment.",
        )
    if appt.status != AppointmentStatus.ACCEPTED.value:
        raise HTTPException(
            status_code=400,
            detail="Appointment must be accepted before completing and verifying donation.",
        )

    actual_date = donation_date or date.today()
    if actual_date > date.today():
        raise HTTPException(status_code=400, detail="Donation date cannot be in the future.")

    donor_profile = db.query(DonorProfile).filter(DonorProfile.user_id == appt.donor_id).first()
    actual_bg = blood_group or (donor_profile.blood_group if donor_profile else None)
    if not actual_bg:
        raise HTTPException(status_code=400, detail="Blood group is required to record donation.")

    donation = DonationRecord(
        donor_id=appt.donor_id,
        request_id=appt.request_id,
        centre_id=staff.centre_id,
        blood_group=actual_bg,
        units_donated=units_donated,
        donation_date=actual_date,
        hospital_name=staff.centre.name,
        status=DonationStatus.PENDING.value,
        notes=notes.strip() if notes and notes.strip() else None,
    )
    db.add(donation)
    db.flush()

    verified_donation, cert_id = verify_donation_by_centre_staff(
        donation=donation,
        staff=staff,
        blood_bank_reference=blood_bank_reference,
        units_donated=units_donated,
        notes=None,
        db=db,
    )

    appt.status = AppointmentStatus.COMPLETED.value
    appt.donation_record_id = verified_donation.id
    db.add(appt)
    db.flush()
    return appt, verified_donation, cert_id
