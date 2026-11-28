"""Blood Centre Integration (BCI) API router (Phases 9.1-9.8)."""

from datetime import date, datetime, timezone
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core import security
from app.core.deps import (
    get_approved_blood_centre_staff,
    get_current_active_user,
    get_current_blood_centre_staff,
    get_current_donor_user,
    require_centre_admin,
    require_centre_permission,
)
from app.database.database import get_db
from app.models.blood_centre import (
    BloodCentre,
    BloodCentreStaff,
    BloodInventoryBatch,
    DonorAppointment,
    LowStockAppeal,
    StockReservation,
)
from app.models.donation_record import DonationRecord
from app.models.notification import Notification
from app.models.user import User
from app.schemas.blood_centre import (
    BloodCentreDashboardResponse,
    BloodCentreResponse,
    BloodCentreStaffCreateRequest,
    BloodCentreStaffResponse,
    BloodCentreStaffUpdateRequest,
    CentreDiscoveredDonorResponse,
    CentreDonationVerifyRequest,
    CentreRejectRequestSchema,
    CentreSettingsUpdateRequest,
    CompleteAppointmentDonationRequest,
    DeclineReservationRequest,
    DonorAppointmentCreateRequest,
    DonorAppointmentResponse,
    InventoryBatchCreateRequest,
    InventoryBatchResponse,
    InventoryBatchScreenRequest,
    IssueStockRequest,
    LowStockAppealCreateRequest,
    LowStockAppealResponse,
    RejectAppointmentRequest,
    ReserveStockRequest,
    StockReservationResponse,
)
from app.schemas.donation import AdminDonationRecordResponse
from app.services.blood_centre import (
    accept_donor_appointment,
    complete_appointment_donation,
    compute_batch_freshness,
    confirm_request_by_centre,
    create_low_stock_appeal_and_notify,
    get_centre_dashboard_metrics,
    issue_reserved_stock,
    refresh_batch_status,
    reject_donor_appointment,
    reject_request_by_centre,
    reserve_stock_for_request,
    verify_donation_by_centre_staff,
)
from app.services.donor_eligibility import evaluate_donor_eligibility
from app.utils.enums import (
    AppealStatus,
    AppointmentStatus,
    BloodCentreStaffRole,
    BloodCentreStatus,
    DonationStatus,
    InventoryUnitStatus,
    NotificationType,
    ReservationStatus,
    ScreeningStatus,
    UserRole,
)

router = APIRouter()


def _to_staff_response(s: BloodCentreStaff) -> BloodCentreStaffResponse:
    return BloodCentreStaffResponse(
        id=s.id,
        centre_id=s.centre_id,
        user_id=s.user_id,
        full_name=s.user.full_name if s.user else None,
        email=s.user.email if s.user else None,
        staff_role=s.staff_role,
        can_manage_inventory=s.can_manage_inventory,
        can_verify_donations=s.can_verify_donations,
        can_manage_requests=s.can_manage_requests,
        is_active=s.is_active,
        created_at=s.created_at,
    )


def _to_batch_response(b: BloodInventoryBatch) -> InventoryBatchResponse:
    days_to_exp, is_near, is_exp, usable = compute_batch_freshness(b)
    return InventoryBatchResponse(
        id=b.id,
        centre_id=b.centre_id,
        blood_group=b.blood_group,
        component=b.component,
        units_total=b.units_total,
        units_available=b.units_available,
        units_reserved=b.units_reserved,
        units_issued=b.units_issued,
        usable_units=usable,
        collection_date=b.collection_date,
        expiry_date=b.expiry_date,
        days_to_expiry=days_to_exp,
        is_near_expiry=is_near,
        is_expired=is_exp,
        screening_status=b.screening_status,
        status=b.status,
        batch_code=b.batch_code,
        source_donation_id=b.source_donation_id,
        created_at=b.created_at,
    )


def _to_reservation_response(r: StockReservation) -> StockReservationResponse:
    req = r.blood_request
    req_user = req.requester if req else None
    centre = r.centre
    patient_phone = req.contact_phone if req else None
    req_phone = req_user.phone if req_user else None
    contact_phone = patient_phone or req_phone
    return StockReservationResponse(
        id=r.id,
        request_id=r.request_id,
        centre_id=r.centre_id,
        centre_name=centre.name if centre else None,
        centre_city=centre.city if centre else None,
        centre_address=centre.address if centre else None,
        centre_state=centre.state if centre else None,
        centre_phone=centre.contact_phone if centre else None,
        centre_email=centre.email if centre else None,
        centre_status=centre.status if centre else None,
        batch_id=r.batch_id,
        blood_group=r.blood_group,
        component=r.component,
        units_requested=r.units_requested,
        units_reserved=r.units_reserved,
        units_issued=r.units_issued,
        status=r.status,
        response_deadline_at=r.response_deadline_at,
        reserved_at=r.reserved_at,
        issued_at=r.issued_at,
        notes=r.notes,
        created_at=r.created_at,
        patient_name=req.patient_name if req else None,
        requester_name=req_user.full_name if req_user else None,
        requester_phone=req_phone,
        patient_contact_phone=patient_phone,
        hospital_name=req.hospital_name if req else None,
        hospital_address=req.hospital_address if req else None,
        request_city=req.city if req else None,
        urgency=(req.urgency.value if hasattr(req.urgency, "value") else req.urgency) if req else None,
        contact_phone=contact_phone,
        is_confirmed=bool(
            r.handled_by is not None
            or (r.notes and "[CONFIRMED_BY_CENTRE" in r.notes)
            or r.status in ("reserved", "partially_issued", "issued")
        ),
        issued_by_name=r.handler.full_name if getattr(r, "handler", None) else None,
        fee_status="no_charge_policy_pending",
    )


# ── Phase 9.1 / 9.3: Centre Profile & Operational Dashboard ───────────────────

@router.get("/approved", response_model=List[BloodCentreResponse])
def list_approved_centres(
    city: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """List approved, active blood centres (for donors booking appointments or requesters)."""
    query = db.query(BloodCentre).filter(
        BloodCentre.status == BloodCentreStatus.APPROVED.value,
        BloodCentre.is_active == True,
    )
    if city:
        query = query.filter(BloodCentre.city.ilike(f"%{city.strip()}%"))
    return query.order_by(BloodCentre.city.asc(), BloodCentre.name.asc()).all()


@router.get("/me", response_model=BloodCentreResponse)
def get_my_blood_centre(
    staff: BloodCentreStaff = Depends(get_current_blood_centre_staff),
) -> Any:
    return staff.centre


@router.get("/dashboard", response_model=BloodCentreDashboardResponse)
def get_blood_centre_dashboard(
    staff: BloodCentreStaff = Depends(get_current_blood_centre_staff),
    db: Session = Depends(get_db),
) -> Any:
    metrics = get_centre_dashboard_metrics(staff.centre_id, db)
    return BloodCentreDashboardResponse(
        centre=BloodCentreResponse.model_validate(staff.centre),
        staff_permissions=_to_staff_response(staff),
        **metrics,
    )


# ── Phase 9.2: Authorized Staff Management ────────────────────────────────────

@router.get("/staff", response_model=List[BloodCentreStaffResponse])
def list_centre_staff(
    staff: BloodCentreStaff = Depends(get_approved_blood_centre_staff),
    db: Session = Depends(get_db),
) -> Any:
    rows = db.query(BloodCentreStaff).filter(BloodCentreStaff.centre_id == staff.centre_id).all()
    return [_to_staff_response(r) for r in rows]


@router.post("/staff", response_model=BloodCentreStaffResponse, status_code=status.HTTP_201_CREATED)
def add_centre_staff(
    staff_in: BloodCentreStaffCreateRequest,
    admin_staff: BloodCentreStaff = Depends(require_centre_admin),
    db: Session = Depends(get_db),
) -> Any:
    if db.query(User).filter(User.email == staff_in.email).first():
        raise HTTPException(status_code=400, detail="Email is already registered.")

    role_val = staff_in.staff_role.value
    default_inv = role_val in (BloodCentreStaffRole.CENTRE_ADMIN.value, BloodCentreStaffRole.INVENTORY_MANAGER.value)
    default_ver = role_val in (BloodCentreStaffRole.CENTRE_ADMIN.value, BloodCentreStaffRole.VERIFICATION_OFFICER.value)
    default_req = role_val in (BloodCentreStaffRole.CENTRE_ADMIN.value, BloodCentreStaffRole.INVENTORY_MANAGER.value)

    new_user = User(
        email=staff_in.email,
        password_hash=security.get_password_hash(staff_in.password),
        full_name=staff_in.full_name,
        phone=staff_in.phone,
        role=UserRole.BLOOD_CENTRE.value,
        is_active=True,
        is_verified=True,
    )
    db.add(new_user)
    db.flush()

    new_staff = BloodCentreStaff(
        centre_id=admin_staff.centre_id,
        user_id=new_user.id,
        staff_role=role_val,
        can_manage_inventory=staff_in.can_manage_inventory if staff_in.can_manage_inventory is not None else default_inv,
        can_verify_donations=staff_in.can_verify_donations if staff_in.can_verify_donations is not None else default_ver,
        can_manage_requests=staff_in.can_manage_requests if staff_in.can_manage_requests is not None else default_req,
        is_active=True,
        created_by=admin_staff.user_id,
    )
    db.add(new_staff)
    db.commit()
    db.refresh(new_staff)
    return _to_staff_response(new_staff)


@router.put("/staff/{staff_id}", response_model=BloodCentreStaffResponse)
def update_centre_staff(
    staff_id: int,
    staff_in: BloodCentreStaffUpdateRequest,
    admin_staff: BloodCentreStaff = Depends(require_centre_admin),
    db: Session = Depends(get_db),
) -> Any:
    target = (
        db.query(BloodCentreStaff)
        .filter(BloodCentreStaff.id == staff_id, BloodCentreStaff.centre_id == admin_staff.centre_id)
        .first()
    )
    if not target:
        raise HTTPException(status_code=404, detail="Staff member not found.")
    if target.user_id == admin_staff.user_id and staff_in.is_active is False:
        raise HTTPException(status_code=400, detail="Cannot deactivate your own primary centre admin account.")

    if staff_in.staff_role is not None:
        target.staff_role = staff_in.staff_role.value
    if staff_in.can_manage_inventory is not None:
        target.can_manage_inventory = staff_in.can_manage_inventory
    if staff_in.can_verify_donations is not None:
        target.can_verify_donations = staff_in.can_verify_donations
    if staff_in.can_manage_requests is not None:
        target.can_manage_requests = staff_in.can_manage_requests
    if staff_in.is_active is not None:
        target.is_active = staff_in.is_active
        if target.user:
            target.user.is_active = staff_in.is_active

    db.add(target)
    db.commit()
    db.refresh(target)
    return _to_staff_response(target)


# ── Phase 9.4: Component Inventory & Screening ────────────────────────────────

@router.get("/inventory", response_model=List[InventoryBatchResponse])
def list_centre_inventory(
    component: Optional[str] = None,
    blood_group: Optional[str] = None,
    staff: BloodCentreStaff = Depends(get_approved_blood_centre_staff),
    db: Session = Depends(get_db),
) -> Any:
    query = db.query(BloodInventoryBatch).filter(BloodInventoryBatch.centre_id == staff.centre_id)
    if component:
        query = query.filter(BloodInventoryBatch.component == component)
    if blood_group:
        query = query.filter(BloodInventoryBatch.blood_group == blood_group)
    batches = query.order_by(BloodInventoryBatch.expiry_date.asc(), BloodInventoryBatch.id.desc()).all()
    return [_to_batch_response(b) for b in batches]


@router.post("/inventory", response_model=InventoryBatchResponse, status_code=status.HTTP_201_CREATED)
def add_inventory_batch(
    batch_in: InventoryBatchCreateRequest,
    staff: BloodCentreStaff = Depends(require_centre_permission("can_manage_inventory")),
    db: Session = Depends(get_db),
) -> Any:
    if batch_in.expiry_date < batch_in.collection_date:
        raise HTTPException(status_code=400, detail="Expiry date cannot be earlier than collection date.")
    existing = (
        db.query(BloodInventoryBatch)
        .filter(
            BloodInventoryBatch.centre_id == staff.centre_id,
            BloodInventoryBatch.batch_code == batch_in.batch_code.strip(),
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="Batch code already exists for this blood centre.")

    # Rule 5: Unscreened or failed batches NEVER count as usable available stock
    avail = batch_in.units_total if batch_in.screening_status == ScreeningStatus.PASSED else 0
    batch = BloodInventoryBatch(
        centre_id=staff.centre_id,
        blood_group=batch_in.blood_group.value,
        component=batch_in.component.value,
        units_total=batch_in.units_total,
        units_available=avail,
        units_reserved=0,
        units_issued=0,
        collection_date=batch_in.collection_date,
        expiry_date=batch_in.expiry_date,
        screening_status=batch_in.screening_status.value,
        status=InventoryUnitStatus.AVAILABLE.value if avail > 0 else InventoryUnitStatus.UNSCREENED.value,
        batch_code=batch_in.batch_code.strip(),
        source_donation_id=batch_in.source_donation_id,
        updated_by=staff.user_id,
    )
    refresh_batch_status(batch)
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return _to_batch_response(batch)


@router.put("/inventory/{batch_id}/screen", response_model=InventoryBatchResponse)
def screen_inventory_batch(
    batch_id: int,
    screen_in: InventoryBatchScreenRequest,
    staff: BloodCentreStaff = Depends(require_centre_permission("can_manage_inventory")),
    db: Session = Depends(get_db),
) -> Any:
    batch = (
        db.query(BloodInventoryBatch)
        .filter(BloodInventoryBatch.id == batch_id, BloodInventoryBatch.centre_id == staff.centre_id)
        .with_for_update()
        .first()
    )
    if not batch:
        raise HTTPException(status_code=404, detail="Inventory batch not found.")

    batch.screening_status = screen_in.screening_status.value
    if screen_in.screening_status == ScreeningStatus.PASSED:
        if batch.expiry_date < date.today():
            raise HTTPException(status_code=400, detail="Cannot mark an expired batch as usable.")
        batch.units_available = max(0, batch.units_total - batch.units_reserved - batch.units_issued)
    else:
        batch.units_available = 0
    batch.updated_by = staff.user_id
    refresh_batch_status(batch)
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return _to_batch_response(batch)


# ── Phase 9.5 / 9.6: Reservations & Blood Issuance ────────────────────────────

@router.get("/reservations", response_model=List[StockReservationResponse])
def list_centre_reservations(
    status_filter: Optional[str] = Query(None, alias="status"),
    staff: BloodCentreStaff = Depends(get_approved_blood_centre_staff),
    db: Session = Depends(get_db),
) -> Any:
    query = db.query(StockReservation).filter(StockReservation.centre_id == staff.centre_id)
    if status_filter:
        query = query.filter(StockReservation.status == status_filter)
    rows = query.order_by(StockReservation.created_at.desc()).all()
    return [_to_reservation_response(r) for r in rows]


@router.post("/reservations/{reservation_id}/confirm", response_model=StockReservationResponse)
def confirm_reservation_request(
    reservation_id: int,
    staff: BloodCentreStaff = Depends(require_centre_permission("can_manage_requests")),
    db: Session = Depends(get_db),
) -> Any:
    """Confirm/acknowledge an incoming reservation request without reserving or deducting stock."""
    res = db.query(StockReservation).filter(
        StockReservation.id == reservation_id,
        StockReservation.centre_id == staff.centre_id,
    ).first()
    if not res:
        raise HTTPException(status_code=404, detail="Reservation not found.")
    updated = confirm_request_by_centre(
        request_id=res.request_id,
        staff=staff,
        notes=None,
        db=db,
        reservation_id=res.id,
    )
    db.commit()
    db.refresh(updated)
    return _to_reservation_response(updated)


@router.post("/requests/{request_id}/confirm", response_model=StockReservationResponse)
def confirm_incoming_blood_request(
    request_id: int,
    staff: BloodCentreStaff = Depends(require_centre_permission("can_manage_requests")),
    db: Session = Depends(get_db),
) -> Any:
    """Confirm/accept an incoming blood request without reserving or deducting stock."""
    updated = confirm_request_by_centre(
        request_id=request_id,
        staff=staff,
        notes=None,
        db=db,
    )
    db.commit()
    db.refresh(updated)
    return _to_reservation_response(updated)


@router.post("/requests/{request_id}/reject", response_model=StockReservationResponse)
def reject_incoming_blood_request(
    request_id: int,
    req_in: CentreRejectRequestSchema,
    staff: BloodCentreStaff = Depends(require_centre_permission("can_manage_requests")),
    db: Session = Depends(get_db),
) -> Any:
    """Reject an incoming blood request with mandatory reason, preserving rejection history."""
    updated = reject_request_by_centre(
        request_id=request_id,
        staff=staff,
        reason=req_in.reason,
        db=db,
    )
    db.commit()
    db.refresh(updated)
    return _to_reservation_response(updated)


@router.post("/reservations/{reservation_id}/reserve", response_model=StockReservationResponse)
def reserve_stock(
    reservation_id: int,
    req_in: ReserveStockRequest,
    staff: BloodCentreStaff = Depends(require_centre_permission("can_manage_requests")),
    db: Session = Depends(get_db),
) -> Any:
    res = db.query(StockReservation).filter(StockReservation.id == reservation_id).first()
    if not res:
        raise HTTPException(status_code=404, detail="Reservation not found.")
    updated = reserve_stock_for_request(
        reservation=res,
        staff=staff,
        units=req_in.units,
        batch_id=req_in.batch_id,
        notes=req_in.notes,
        db=db,
    )
    db.commit()
    db.refresh(updated)
    return _to_reservation_response(updated)


@router.post("/reservations/{reservation_id}/issue", response_model=StockReservationResponse)
def issue_stock(
    reservation_id: int,
    req_in: IssueStockRequest,
    staff: BloodCentreStaff = Depends(require_centre_permission("can_manage_requests")),
    db: Session = Depends(get_db),
) -> Any:
    res = db.query(StockReservation).filter(StockReservation.id == reservation_id).first()
    if not res:
        raise HTTPException(status_code=404, detail="Reservation not found.")
    updated = issue_reserved_stock(
        reservation=res,
        staff=staff,
        units=req_in.units,
        notes=req_in.notes,
        db=db,
    )
    db.commit()
    db.refresh(updated)
    return _to_reservation_response(updated)


@router.post("/reservations/{reservation_id}/decline", response_model=StockReservationResponse)
def decline_reservation(
    reservation_id: int,
    req_in: DeclineReservationRequest,
    staff: BloodCentreStaff = Depends(require_centre_permission("can_manage_requests")),
    db: Session = Depends(get_db),
) -> Any:
    res = (
        db.query(StockReservation)
        .filter(StockReservation.id == reservation_id, StockReservation.centre_id == staff.centre_id)
        .first()
    )
    if not res:
        raise HTTPException(status_code=404, detail="Reservation not found.")
    updated = reject_request_by_centre(
        request_id=res.request_id,
        staff=staff,
        reason=(req_in.reason or "Declined by blood centre").strip(),
        db=db,
    )
    db.commit()
    db.refresh(updated)
    return _to_reservation_response(updated)


# ── Phase 9.7: Low-Stock Appeals & Donor Appointments ─────────────────────────

@router.get("/appeals/open", response_model=List[LowStockAppealResponse])
def list_open_appeals(
    city: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
) -> Any:
    query = db.query(LowStockAppeal).filter(LowStockAppeal.status == AppealStatus.OPEN.value)
    if city:
        query = query.filter(LowStockAppeal.city.ilike(f"%{city.strip()}%"))
    rows = query.order_by(LowStockAppeal.created_at.desc()).all()
    return [
        LowStockAppealResponse(
            id=a.id,
            centre_id=a.centre_id,
            centre_name=a.centre.name if a.centre else None,
            blood_group=a.blood_group,
            component=a.component,
            units_needed=a.units_needed,
            city=a.city,
            message=a.message,
            status=a.status,
            created_at=a.created_at,
        )
        for a in rows
    ]


@router.get("/appeals", response_model=List[LowStockAppealResponse])
def list_centre_appeals(
    staff: BloodCentreStaff = Depends(get_approved_blood_centre_staff),
    db: Session = Depends(get_db),
) -> Any:
    rows = (
        db.query(LowStockAppeal)
        .filter(LowStockAppeal.centre_id == staff.centre_id)
        .order_by(LowStockAppeal.created_at.desc())
        .all()
    )
    return [
        LowStockAppealResponse(
            id=a.id,
            centre_id=a.centre_id,
            centre_name=staff.centre.name,
            blood_group=a.blood_group,
            component=a.component,
            units_needed=a.units_needed,
            city=a.city,
            message=a.message,
            status=a.status,
            created_at=a.created_at,
        )
        for a in rows
    ]


@router.post("/appeals", response_model=LowStockAppealResponse, status_code=status.HTTP_201_CREATED)
def create_low_stock_appeal(
    appeal_in: LowStockAppealCreateRequest,
    staff: BloodCentreStaff = Depends(require_centre_permission("can_manage_inventory")),
    db: Session = Depends(get_db),
) -> Any:
    appeal, notified = create_low_stock_appeal_and_notify(
        centre=staff.centre,
        staff=staff,
        blood_group=appeal_in.blood_group.value,
        component=appeal_in.component.value,
        units_needed=appeal_in.units_needed,
        message=appeal_in.message,
        db=db,
    )
    db.commit()
    db.refresh(appeal)
    return LowStockAppealResponse(
        id=appeal.id,
        centre_id=appeal.centre_id,
        centre_name=staff.centre.name,
        blood_group=appeal.blood_group,
        component=appeal.component,
        units_needed=appeal.units_needed,
        city=appeal.city,
        message=appeal.message,
        status=appeal.status,
        notified_donors=notified,
        created_at=appeal.created_at,
    )


@router.post("/appointments", response_model=DonorAppointmentResponse, status_code=status.HTTP_201_CREATED)
def book_donor_appointment(
    appt_in: DonorAppointmentCreateRequest,
    current_user: User = Depends(get_current_donor_user),
    db: Session = Depends(get_db),
) -> Any:
    centre = (
        db.query(BloodCentre)
        .filter(
            BloodCentre.id == appt_in.centre_id,
            BloodCentre.status == BloodCentreStatus.APPROVED.value,
            BloodCentre.is_active == True,
        )
        .first()
    )
    if not centre:
        raise HTTPException(status_code=404, detail="Approved blood centre not found.")

    el = evaluate_donor_eligibility(current_user, db)
    if not el.can_respond:
        reason = el.reasons[0] if el.reasons else "Donor is not currently eligible to book an appointment."
        raise HTTPException(status_code=400, detail=f"{el.block_code or 'NOT_ELIGIBLE'}: {reason}")

    appt = DonorAppointment(
        donor_id=current_user.id,
        centre_id=centre.id,
        request_id=appt_in.request_id,
        appeal_id=appt_in.appeal_id,
        scheduled_at=appt_in.scheduled_at,
        status=AppointmentStatus.SCHEDULED.value,
        notes=appt_in.notes,
    )
    db.add(appt)
    db.add(
        Notification(
            user_id=centre.owner_user_id,
            type=NotificationType.DONATION_APPOINTMENT.value,
            title="New Donor Appointment Booked",
            message=f"A donor scheduled an appointment at {centre.name}.",
            link="/blood-centre/appointments",
        )
    )
    db.commit()
    db.refresh(appt)
    return DonorAppointmentResponse(
        id=appt.id,
        donor_id=appt.donor_id,
        centre_id=appt.centre_id,
        centre_name=centre.name,
        centre_city=centre.city,
        request_id=appt.request_id,
        appeal_id=appt.appeal_id,
        scheduled_at=appt.scheduled_at,
        status=appt.status,
        notes=appt.notes,
        donation_record_id=appt.donation_record_id,
        created_at=appt.created_at,
    )


@router.get("/appointments/me", response_model=List[DonorAppointmentResponse])
def list_my_appointments(
    current_user: User = Depends(get_current_donor_user),
    db: Session = Depends(get_db),
) -> Any:
    rows = (
        db.query(DonorAppointment)
        .filter(DonorAppointment.donor_id == current_user.id)
        .order_by(DonorAppointment.scheduled_at.desc())
        .all()
    )
    return [
        DonorAppointmentResponse(
            id=a.id,
            donor_id=a.donor_id,
            centre_id=a.centre_id,
            centre_name=a.centre.name if a.centre else None,
            centre_city=a.centre.city if a.centre else None,
            request_id=a.request_id,
            appeal_id=a.appeal_id,
            scheduled_at=a.scheduled_at,
            status=a.status,
            notes=a.notes,
            donation_record_id=a.donation_record_id,
            created_at=a.created_at,
        )
        for a in rows
    ]


def _to_appointment_response(a: DonorAppointment, centre_name: Optional[str], centre_city: Optional[str]) -> DonorAppointmentResponse:
    donor_user = a.donor
    donor_profile = donor_user.donor_profile if donor_user else None
    return DonorAppointmentResponse(
        id=a.id,
        donor_id=a.donor_id,
        donor_name=donor_user.full_name if donor_user else None,
        donor_blood_group=donor_profile.blood_group if donor_profile else None,
        donor_phone=donor_user.phone if donor_user else None,
        donor_city=donor_profile.city if donor_profile else None,
        centre_id=a.centre_id,
        centre_name=centre_name,
        centre_city=centre_city,
        request_id=a.request_id,
        appeal_id=a.appeal_id,
        scheduled_at=a.scheduled_at,
        status=a.status,
        notes=a.notes,
        donation_record_id=a.donation_record_id,
        created_at=a.created_at,
    )


@router.get("/appointments", response_model=List[DonorAppointmentResponse])
def list_centre_appointments(
    staff: BloodCentreStaff = Depends(get_approved_blood_centre_staff),
    db: Session = Depends(get_db),
) -> Any:
    rows = (
        db.query(DonorAppointment)
        .filter(DonorAppointment.centre_id == staff.centre_id)
        .order_by(DonorAppointment.scheduled_at.asc())
        .all()
    )
    return [_to_appointment_response(a, staff.centre.name, staff.centre.city) for a in rows]


@router.get("/appointments/{appointment_id}", response_model=DonorAppointmentResponse)
def get_centre_appointment_detail(
    appointment_id: int,
    staff: BloodCentreStaff = Depends(get_approved_blood_centre_staff),
    db: Session = Depends(get_db),
) -> Any:
    """Read-only detail view of a donor appointment at this blood centre."""
    appt = (
        db.query(DonorAppointment)
        .filter(
            DonorAppointment.id == appointment_id,
            DonorAppointment.centre_id == staff.centre_id,
        )
        .first()
    )
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found.")
    return _to_appointment_response(appt, staff.centre.name, staff.centre.city)


@router.post("/appointments/{appointment_id}/accept", response_model=DonorAppointmentResponse)
def accept_centre_appointment(
    appointment_id: int,
    staff: BloodCentreStaff = Depends(get_approved_blood_centre_staff),
    db: Session = Depends(get_db),
) -> Any:
    appt = accept_donor_appointment(appointment_id=appointment_id, staff=staff, db=db)
    db.commit()
    db.refresh(appt)
    return _to_appointment_response(appt, staff.centre.name, staff.centre.city)


@router.post("/appointments/{appointment_id}/reject", response_model=DonorAppointmentResponse)
def reject_centre_appointment(
    appointment_id: int,
    req_in: RejectAppointmentRequest,
    staff: BloodCentreStaff = Depends(get_approved_blood_centre_staff),
    db: Session = Depends(get_db),
) -> Any:
    appt = reject_donor_appointment(appointment_id=appointment_id, staff=staff, reason=req_in.reason, db=db)
    db.commit()
    db.refresh(appt)
    return _to_appointment_response(appt, staff.centre.name, staff.centre.city)


@router.post("/appointments/{appointment_id}/complete-donation")
def complete_centre_appointment_donation(
    appointment_id: int,
    req_in: CompleteAppointmentDonationRequest,
    staff: BloodCentreStaff = Depends(require_centre_permission("can_verify_donations")),
    db: Session = Depends(get_db),
) -> Any:
    """Mark an accepted appointment as actually donated, verify it, update cooldown/badges, and issue certificate."""
    appt, verified_donation, cert_id = complete_appointment_donation(
        appointment_id=appointment_id,
        staff=staff,
        blood_bank_reference=req_in.blood_bank_reference,
        blood_group=req_in.blood_group.value if req_in.blood_group else None,
        units_donated=req_in.units_donated,
        donation_date=req_in.donation_date,
        notes=req_in.notes,
        db=db,
    )
    db.commit()
    db.refresh(appt)
    db.refresh(verified_donation)
    return {
        "appointment_id": appt.id,
        "appointment_status": appt.status,
        "donation_id": verified_donation.id,
        "donation_status": verified_donation.status,
        "certificate_id": cert_id,
        "message": f"Donation #{verified_donation.id} verified and certificate {cert_id} generated.",
    }


# ── Phase 9.8: Blood Centre Staff Donation Verification & Auto Certificate ────

@router.get("/donations/pending", response_model=List[AdminDonationRecordResponse])
def list_centre_pending_donations(
    staff: BloodCentreStaff = Depends(require_centre_permission("can_verify_donations")),
    db: Session = Depends(get_db),
) -> Any:
    rows = (
        db.query(DonationRecord)
        .filter(
            DonationRecord.status == DonationStatus.PENDING.value,
            (DonationRecord.centre_id == staff.centre_id)
            | (DonationRecord.hospital_name == staff.centre.name),
        )
        .order_by(DonationRecord.created_at.desc())
        .all()
    )
    return [
        AdminDonationRecordResponse(
            id=d.id,
            donor_id=d.donor_id,
            request_id=d.request_id,
            blood_group=d.blood_group,
            units_donated=d.units_donated,
            donation_date=d.donation_date,
            hospital_name=d.hospital_name,
            notes=d.notes,
            verified_by=d.verified_by,
            status=d.status,
            created_at=d.created_at,
            donor_name=d.donor.full_name if d.donor else None,
            donor_email=d.donor.email if d.donor else None,
            patient_name=d.blood_request.patient_name if d.blood_request else None,
            verifier_name=d.verifier.full_name if d.verifier else None,
        )
        for d in rows
    ]


@router.put("/donations/{donation_id}/verify")
def verify_donation_as_centre_staff(
    donation_id: int,
    verify_in: CentreDonationVerifyRequest,
    staff: BloodCentreStaff = Depends(require_centre_permission("can_verify_donations")),
    db: Session = Depends(get_db),
) -> Any:
    donation = db.query(DonationRecord).filter(DonationRecord.id == donation_id).with_for_update().first()
    if not donation:
        raise HTTPException(status_code=404, detail="Donation record not found.")

    updated, cert_id = verify_donation_by_centre_staff(
        donation=donation,
        staff=staff,
        blood_bank_reference=verify_in.blood_bank_reference,
        units_donated=verify_in.units_donated,
        notes=verify_in.notes,
        db=db,
    )
    db.commit()
    db.refresh(updated)
    return {
        "id": updated.id,
        "status": updated.status,
        "centre_id": updated.centre_id,
        "verified_by": updated.verified_by,
        "certificate_id": cert_id,
        "message": f"Donation verified and certificate {cert_id} generated.",
    }


@router.get("/donations")
def list_centre_donations(
    status_filter: Optional[str] = Query(None, alias="status"),
    staff: BloodCentreStaff = Depends(get_approved_blood_centre_staff),
    db: Session = Depends(get_db),
) -> Any:
    """List all donations (pending, verified, rejected) associated with this blood centre."""
    from app.routers.donations import generate_certificate_id

    query = db.query(DonationRecord).filter(
        (DonationRecord.centre_id == staff.centre_id)
        | (DonationRecord.hospital_name == staff.centre.name)
    )
    if status_filter:
        query = query.filter(DonationRecord.status == status_filter)
    rows = query.order_by(DonationRecord.created_at.desc()).all()
    results = []
    for d in rows:
        cert_id = (
            generate_certificate_id(
                donation_id=d.id,
                donor_id=d.donor_id,
                donation_date=str(d.donation_date),
            )
            if d.status == DonationStatus.VERIFIED.value
            else None
        )
        results.append(
            {
                "id": d.id,
                "donor_id": d.donor_id,
                "donor_name": d.donor.full_name if d.donor else None,
                "request_id": d.request_id,
                "patient_name": d.blood_request.patient_name if d.blood_request else None,
                "blood_group": d.blood_group,
                "units_donated": d.units_donated,
                "donation_date": d.donation_date,
                "hospital_name": d.hospital_name,
                "notes": d.notes,
                "status": d.status,
                "verified_by": d.verified_by,
                "verifier_name": d.verifier.full_name if d.verifier else None,
                "certificate_id": cert_id,
                "created_at": d.created_at,
            }
        )
    return results


@router.get("/donors/discover", response_model=List[CentreDiscoveredDonorResponse])
def discover_eligible_donors(
    blood_group: Optional[str] = None,
    city: Optional[str] = None,
    staff: BloodCentreStaff = Depends(get_approved_blood_centre_staff),
    db: Session = Depends(get_db),
) -> Any:
    """Discover eligible, available donors for outreach while preserving cooldown, consent, and PII privacy."""
    from app.models.donor_profile import DonorProfile

    query = (
        db.query(DonorProfile)
        .join(User, DonorProfile.user_id == User.id)
        .filter(
            User.is_active == True,
            User.role == UserRole.DONOR.value,
            DonorProfile.is_available == True,
        )
    )
    if blood_group:
        query = query.filter(DonorProfile.blood_group == blood_group.strip())
    if city:
        query = query.filter(DonorProfile.city.ilike(f"%{city.strip()}%"))

    profiles = query.all()
    centre_city = (staff.centre.city or "").strip().lower()
    ranked = []
    for profile in profiles:
        elig = evaluate_donor_eligibility(profile.user, db)
        if not elig.can_respond:
            continue
        same_city = 0 if (centre_city and (profile.city or "").strip().lower() == centre_city) else 1
        full = (profile.user.full_name or "Donor").strip()
        parts = full.split()
        display_name = parts[0] + (f" {parts[-1][0]}." if len(parts) > 1 else "")
        ranked.append(
            (
                same_city,
                profile.user_id,
                CentreDiscoveredDonorResponse(
                    donor_id=profile.user_id,
                    display_name=display_name,
                    blood_group=profile.blood_group,
                    city=profile.city,
                    is_available=profile.is_available,
                    eligibility_status=elig.eligibility_status,
                    days_remaining=elig.days_remaining,
                    last_donation_date=elig.latest_donation_date,
                ),
            )
        )
    ranked.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in ranked]


@router.get("/requests/matching")
def list_matching_open_requests(
    staff: BloodCentreStaff = Depends(get_approved_blood_centre_staff),
    db: Session = Depends(get_db),
) -> Any:
    """List open blood requests in matching blood groups/cities where this centre has usable stock or city proximity."""
    from app.models.blood_request import BloodRequest
    from app.utils.enums import RequestStatus

    open_reqs = (
        db.query(BloodRequest)
        .filter(BloodRequest.status.in_([RequestStatus.OPEN.value, RequestStatus.IN_PROGRESS.value]))
        .order_by(BloodRequest.created_at.desc())
        .all()
    )
    my_reservations = {
        r.request_id: r
        for r in db.query(StockReservation).filter(StockReservation.centre_id == staff.centre_id).all()
    }
    centre_city = (staff.centre.city or "").strip().lower()
    results = []
    for req in open_reqs:
        req_city = (req.city or "").strip().lower()
        res = my_reservations.get(req.id)
        if res or (centre_city and req_city == centre_city):
            results.append(
                {
                    "id": req.id,
                    "patient_name": req.patient_name,
                    "blood_group": req.blood_group,
                    "component": getattr(req, "component", "whole_blood"),
                    "units_needed": req.units_needed,
                    "urgency": req.urgency.value if hasattr(req.urgency, "value") else req.urgency,
                    "status": req.status.value if hasattr(req.status, "value") else req.status,
                    "hospital_name": req.hospital_name,
                    "hospital_address": req.hospital_address,
                    "city": req.city,
                    "routing_mode": getattr(req, "routing_mode", "blood_centre_first"),
                    "reservation_id": res.id if res else None,
                    "reservation_status": res.status if res else None,
                    "is_confirmed": bool(
                        res and res.status != ReservationStatus.DECLINED.value and (
                            res.handled_by is not None
                            or (res.notes and "[CONFIRMED_BY_CENTRE" in res.notes)
                            or res.status in ("reserved", "partially_issued", "issued")
                        )
                    ),
                    "is_rejected": bool(res and res.status == ReservationStatus.DECLINED.value),
                    "created_at": req.created_at,
                }
            )
    return results


@router.get("/requests/{request_id}")
def get_matching_request_detail(
    request_id: int,
    staff: BloodCentreStaff = Depends(get_approved_blood_centre_staff),
    db: Session = Depends(get_db),
) -> Any:
    """Read-only detail view of an incoming blood request and live usable stock at this centre."""
    from app.models.blood_request import BloodRequest
    from app.services.donor_eligibility import COMPATIBLE_DONORS
    from app.utils.enums import BloodGroup

    req = db.query(BloodRequest).filter(BloodRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Blood request not found.")

    res = (
        db.query(StockReservation)
        .filter(
            StockReservation.request_id == req.id,
            StockReservation.centre_id == staff.centre_id,
        )
        .first()
    )
    centre_city = (staff.centre.city or "").strip().lower()
    req_city = (req.city or "").strip().lower()
    if not res and (not centre_city or req_city != centre_city):
        raise HTTPException(status_code=403, detail="Not authorized to view requests outside your centre/city.")

    today = date.today()
    component = getattr(req, "component", None) or "whole_blood"
    recipient_group = BloodGroup(req.blood_group)
    compatible_groups = [g.value for g in COMPATIBLE_DONORS.get(recipient_group, [recipient_group])]
    batches = (
        db.query(BloodInventoryBatch)
        .filter(
            BloodInventoryBatch.centre_id == staff.centre_id,
            BloodInventoryBatch.blood_group.in_(compatible_groups),
            BloodInventoryBatch.component == component,
            BloodInventoryBatch.screening_status == ScreeningStatus.PASSED.value,
            BloodInventoryBatch.expiry_date >= today,
            BloodInventoryBatch.units_available > 0,
        )
        .all()
    )
    usable_stock = sum(compute_batch_freshness(b, as_of_date=today)[3] for b in batches)
    exact_stock = sum(
        compute_batch_freshness(b, as_of_date=today)[3]
        for b in batches
        if b.blood_group == req.blood_group
    )
    req_user = req.requester
    return {
        "id": req.id,
        "patient_name": req.patient_name,
        "patient_contact_phone": req.contact_phone,
        "requester_name": req_user.full_name if req_user else None,
        "requester_phone": req_user.phone if req_user else None,
        "blood_group": req.blood_group,
        "component": component,
        "units_needed": req.units_needed,
        "urgency": req.urgency.value if hasattr(req.urgency, "value") else req.urgency,
        "status": req.status.value if hasattr(req.status, "value") else req.status,
        "routing_mode": getattr(req, "routing_mode", "blood_centre_first"),
        "hospital_name": req.hospital_name,
        "hospital_address": req.hospital_address,
        "city": req.city,
        "required_date": req.required_date,
        "description": req.description,
        "created_at": req.created_at,
        "centre_usable_stock": usable_stock,
        "centre_exact_stock": exact_stock,
        "reservation": _to_reservation_response(res) if res else None,
    }


@router.get("/reports")
def get_centre_operational_reports(
    timeframe: str = Query(default="all", description="all, 30d, 90d, year, custom"),
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    staff: BloodCentreStaff = Depends(get_approved_blood_centre_staff),
    db: Session = Depends(get_db),
) -> Any:
    """Operational summary report by blood group, reservations, requests, appointments, and verified donations."""
    from datetime import timedelta
    from app.models.blood_request import BloodRequest
    from app.utils.enums import RequestStatus

    today = date.today()
    tf = (timeframe or "all").strip().lower()
    cutoff_start: Optional[date] = start_date
    cutoff_end: Optional[date] = end_date
    if tf == "30d" and not cutoff_start:
        cutoff_start = today - timedelta(days=30)
    elif tf == "90d" and not cutoff_start:
        cutoff_start = today - timedelta(days=90)
    elif tf == "year" and not cutoff_start:
        cutoff_start = today - timedelta(days=365)

    def _in_range(dt_or_date: Any) -> bool:
        if dt_or_date is None:
            return cutoff_start is None and cutoff_end is None
        d_val = dt_or_date.date() if hasattr(dt_or_date, "date") else dt_or_date
        if cutoff_start and d_val < cutoff_start:
            return False
        if cutoff_end and d_val > cutoff_end:
            return False
        return True

    batches = [
        b for b in db.query(BloodInventoryBatch).filter(BloodInventoryBatch.centre_id == staff.centre_id).all()
        if _in_range(b.collection_date or b.created_at)
    ]
    stock_by_group: dict[str, dict[str, int]] = {}
    total_usable = 0
    total_reserved = 0
    total_issued = 0
    total_unscreened = 0
    total_expired = 0
    near_expiry_batches = 0

    for b in batches:
        _, is_near, is_exp, usable = compute_batch_freshness(b, as_of_date=today)
        entry = stock_by_group.setdefault(b.blood_group, {"usable": 0, "reserved": 0, "issued": 0, "unscreened": 0})
        entry["usable"] += usable
        entry["reserved"] += int(b.units_reserved or 0)
        entry["issued"] += int(b.units_issued or 0)
        total_usable += usable
        total_reserved += int(b.units_reserved or 0)
        total_issued += int(b.units_issued or 0)
        if b.screening_status == ScreeningStatus.UNSCREENED.value:
            held = max(0, int(b.units_total or 0) - int(b.units_issued or 0))
            entry["unscreened"] += held
            total_unscreened += held
        if is_exp:
            total_expired += max(0, int(b.units_total or 0) - int(b.units_issued or 0))
        elif is_near and usable > 0:
            near_expiry_batches += 1

    total_stock_pool = total_usable + total_reserved + total_issued
    utilization_rate_pct = round(((total_reserved + total_issued) / total_stock_pool) * 100) if total_stock_pool > 0 else 0

    all_reservations = [
        r for r in db.query(StockReservation).filter(StockReservation.centre_id == staff.centre_id).all()
        if _in_range(r.created_at)
    ]
    reservation_counts: dict[str, int] = {}
    for r in all_reservations:
        reservation_counts[r.status] = reservation_counts.get(r.status, 0) + 1
    active_reservations = sum(
        1
        for r in all_reservations
        if r.status in (ReservationStatus.PENDING_CENTRE.value, ReservationStatus.RESERVED.value)
        or (r.status == ReservationStatus.PARTIALLY_ISSUED.value and int(r.units_reserved or 0) > 0)
    )
    completed_reservations = sum(
        1
        for r in all_reservations
        if r.status == ReservationStatus.ISSUED.value
        or (r.status == ReservationStatus.PARTIALLY_ISSUED.value and int(r.units_reserved or 0) == 0 and int(r.units_issued or 0) > 0)
    )
    partial_issues_count = reservation_counts.get(ReservationStatus.PARTIALLY_ISSUED.value, 0)
    cancelled_reservations = reservation_counts.get(ReservationStatus.CANCELLED.value, 0)
    expired_reservations = reservation_counts.get(ReservationStatus.EXPIRED.value, 0)
    declined_reservations = reservation_counts.get(ReservationStatus.DECLINED.value, 0)
    fulfilled_reservations = completed_reservations

    centre_city = (staff.centre.city or "").strip().lower()
    res_req_ids = {r.request_id for r in all_reservations}
    all_requests = [
        req for req in db.query(BloodRequest).all()
        if _in_range(req.created_at)
        and (req.id in res_req_ids or (centre_city and (req.city or "").strip().lower() == centre_city))
    ]
    requests_by_urgency: dict[str, int] = {"normal": 0, "urgent": 0, "critical": 0}
    open_matching_requests = 0
    for req in all_requests:
        urg = req.urgency.value if hasattr(req.urgency, "value") else str(req.urgency or "normal")
        requests_by_urgency[urg] = requests_by_urgency.get(urg, 0) + 1
        st = req.status.value if hasattr(req.status, "value") else str(req.status or "")
        if st in (RequestStatus.OPEN.value, RequestStatus.IN_PROGRESS.value):
            open_matching_requests += 1

    centre_donations = [
        d for d in db.query(DonationRecord).filter(
            (DonationRecord.centre_id == staff.centre_id)
            | (DonationRecord.hospital_name == staff.centre.name)
        ).all()
        if _in_range(d.donation_date or d.created_at)
    ]
    verified_donations = sum(1 for d in centre_donations if d.status == DonationStatus.VERIFIED.value)
    pending_donations = sum(1 for d in centre_donations if d.status == DonationStatus.PENDING.value)

    appointments_total = sum(
        1 for a in db.query(DonorAppointment).filter(DonorAppointment.centre_id == staff.centre_id).all()
        if _in_range(a.scheduled_at or a.created_at)
    )
    open_appeals = (
        db.query(LowStockAppeal)
        .filter(LowStockAppeal.centre_id == staff.centre_id, LowStockAppeal.status == AppealStatus.OPEN.value)
        .count()
    )

    monthly_map: dict[str, dict[str, Any]] = {}
    for d in centre_donations:
        if d.status == DonationStatus.VERIFIED.value:
            dt_val = d.donation_date or (d.created_at.date() if d.created_at else today)
            key = dt_val.strftime("%Y-%m")
            bucket = monthly_map.setdefault(key, {"month": key, "donations": 0, "reservations": 0, "issued_units": 0})
            bucket["donations"] += 1
    for r in all_reservations:
        dt_val = r.created_at.date() if r.created_at else today
        key = dt_val.strftime("%Y-%m")
        bucket = monthly_map.setdefault(key, {"month": key, "donations": 0, "reservations": 0, "issued_units": 0})
        bucket["reservations"] += 1
        if int(r.units_issued or 0) > 0:
            iss_dt = (r.issued_at.date() if r.issued_at else dt_val)
            iss_key = iss_dt.strftime("%Y-%m")
            iss_bucket = monthly_map.setdefault(iss_key, {"month": iss_key, "donations": 0, "reservations": 0, "issued_units": 0})
            iss_bucket["issued_units"] += int(r.units_issued or 0)
    monthly_activity = [monthly_map[k] for k in sorted(monthly_map.keys())[-6:]]

    return {
        "centre_name": staff.centre.name,
        "timeframe": tf,
        "date_range": {
            "start_date": cutoff_start.isoformat() if cutoff_start else None,
            "end_date": cutoff_end.isoformat() if cutoff_end else None,
        },
        "stock_by_group": stock_by_group,
        "reservation_counts": reservation_counts,
        "verified_donations": verified_donations,
        "summary": {
            "total_batches": len(batches),
            "usable_units": total_usable,
            "reserved_units": total_reserved,
            "issued_units": total_issued,
            "unscreened_units": total_unscreened,
            "expired_units": total_expired,
            "near_expiry_batches": near_expiry_batches,
            "utilization_rate_pct": utilization_rate_pct,
            "total_reservations": len(all_reservations),
            "active_reservations": active_reservations,
            "completed_reservations": completed_reservations,
            "partial_issues_count": partial_issues_count,
            "cancelled_reservations": cancelled_reservations,
            "expired_reservations": expired_reservations,
            "declined_reservations": declined_reservations,
            "fulfilled_reservations": fulfilled_reservations,
            "matching_requests_count": len(all_requests),
            "open_matching_requests": open_matching_requests,
            "verified_donations": verified_donations,
            "pending_donations": pending_donations,
            "certificates_issued": verified_donations,
            "appointments_total": appointments_total,
            "open_appeals": open_appeals,
        },
        "requests_by_urgency": requests_by_urgency,
        "monthly_activity": monthly_activity,
    }


@router.put("/me", response_model=BloodCentreResponse)
def update_my_blood_centre_settings(
    settings_in: CentreSettingsUpdateRequest,
    staff: BloodCentreStaff = Depends(require_centre_admin),
    db: Session = Depends(get_db),
) -> Any:
    """Update operational contact/address settings for the blood centre (licence fields remain immutable)."""
    centre = staff.centre
    if settings_in.contact_phone is not None:
        centre.contact_phone = settings_in.contact_phone.strip()
    if settings_in.address is not None:
        centre.address = settings_in.address.strip()
    if settings_in.city is not None:
        centre.city = settings_in.city.strip()
    if settings_in.state is not None:
        centre.state = settings_in.state.strip() if settings_in.state.strip() else None
    db.add(centre)
    db.commit()
    db.refresh(centre)
    return centre
