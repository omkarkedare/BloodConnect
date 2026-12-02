from datetime import date, datetime, timedelta, timezone
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload, joinedload

from app.core.config import get_settings
from app.core.deps import get_current_active_user, get_current_requester_user
from app.core.rate_limiter import (
    blood_request_critical_ip_limiter,
    blood_request_critical_user_limiter,
    blood_request_dedupe_limiter,
    blood_request_ip_limiter,
    blood_request_user_limiter,
    extract_client_ip,
)
from app.database.database import get_db
from app.models.user import User
from app.models.blood_request import BloodRequest
from app.models.donation_record import DonationRecord
from app.schemas.blood_request import BloodRequestCreate, BloodRequestUpdate, BloodRequestResponse
from app.schemas.blood_centre import (
    MatchingCentreSummary,
    SelectCentreRequest,
    StockReservationResponse,
)
from app.services.blood_request import build_blood_request_response
from app.services.blood_centre import (
    get_matching_centres_for_request,
    notify_eligible_donors_for_request,
    route_blood_request_blood_centre_first,
    select_centre_for_request,
    sync_request_routing_fallback,
)
from app.services.donor_eligibility import evaluate_donor_eligibility
from app.utils.enums import BloodGroup, UrgencyLevel, RequestStatus, UserRole

COMPATIBLE_DONORS = {
    BloodGroup.A_POSITIVE: [BloodGroup.A_POSITIVE, BloodGroup.A_NEGATIVE, BloodGroup.O_POSITIVE, BloodGroup.O_NEGATIVE],
    BloodGroup.A_NEGATIVE: [BloodGroup.A_NEGATIVE, BloodGroup.O_NEGATIVE],
    BloodGroup.B_POSITIVE: [BloodGroup.B_POSITIVE, BloodGroup.B_NEGATIVE, BloodGroup.O_POSITIVE, BloodGroup.O_NEGATIVE],
    BloodGroup.B_NEGATIVE: [BloodGroup.B_NEGATIVE, BloodGroup.O_NEGATIVE],
    BloodGroup.AB_POSITIVE: [BloodGroup.A_POSITIVE, BloodGroup.A_NEGATIVE, BloodGroup.B_POSITIVE, BloodGroup.B_NEGATIVE, BloodGroup.AB_POSITIVE, BloodGroup.AB_NEGATIVE, BloodGroup.O_POSITIVE, BloodGroup.O_NEGATIVE],
    BloodGroup.AB_NEGATIVE: [BloodGroup.A_NEGATIVE, BloodGroup.B_NEGATIVE, BloodGroup.AB_NEGATIVE, BloodGroup.O_NEGATIVE],
    BloodGroup.O_POSITIVE: [BloodGroup.O_POSITIVE, BloodGroup.O_NEGATIVE],
    BloodGroup.O_NEGATIVE: [BloodGroup.O_NEGATIVE],
}

router = APIRouter()

@router.post("/", response_model=BloodRequestResponse)
def create_blood_request(
    *,
    request: Request,
    db: Session = Depends(get_db),
    request_in: BloodRequestCreate,
    current_user: User = Depends(get_current_requester_user),
) -> Any:
    """Create a new blood request with emergency-safe persistent rate limiting and duplicate protection."""
    if request_in.units_needed < 1:
        raise HTTPException(status_code=400, detail="Units needed must be at least 1.")

    client_ip = extract_client_ip(request)
    is_critical = request_in.urgency == UrgencyLevel.CRITICAL
    if is_critical:
        blood_request_critical_ip_limiter.check_and_record(
            db,
            client_ip,
            "Too many critical blood request attempts from your network. Please try again shortly.",
        )
    else:
        blood_request_ip_limiter.check_and_record(
            db,
            client_ip,
            "Too many blood request attempts from your network. Please try again shortly.",
        )

    component_val = request_in.component.value if hasattr(request_in.component, "value") else str(request_in.component or "whole_blood")
    dedupe_seconds = int(get_settings().BLOOD_REQUEST_DUPLICATE_WINDOW_SECONDS)
    if dedupe_seconds > 0:
        patient_norm = request_in.patient_name.strip().lower()
        hospital_norm = request_in.hospital_name.strip().lower()
        dedupe_cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=dedupe_seconds)
        duplicate = (
            db.query(BloodRequest)
            .filter(
                BloodRequest.requester_id == current_user.id,
                BloodRequest.status == RequestStatus.OPEN.value,
                func.lower(BloodRequest.patient_name) == patient_norm,
                BloodRequest.blood_group == request_in.blood_group.value,
                BloodRequest.component == component_val,
                func.lower(BloodRequest.hospital_name) == hospital_norm,
                BloodRequest.required_date == request_in.required_date,
                BloodRequest.created_at >= dedupe_cutoff,
            )
            .first()
        )
        if duplicate is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A duplicate open blood request for this patient and hospital was recently submitted.",
            )
        dedupe_key = (
            f"{current_user.id}:{patient_norm}:{request_in.blood_group.value}:"
            f"{component_val}:{hospital_norm}:{request_in.required_date.isoformat()}"
        )
        blood_request_dedupe_limiter.check_and_record(
            db,
            dedupe_key,
            "A duplicate open blood request for this patient and hospital was recently submitted.",
            status_code=status.HTTP_409_CONFLICT,
        )

    if is_critical:
        blood_request_critical_user_limiter.check_and_record(
            db,
            str(current_user.id),
            "Critical blood request limit reached. Please wait before submitting another request.",
        )
    else:
        blood_request_user_limiter.check_and_record(
            db,
            str(current_user.id),
            "Blood request creation limit reached. Please wait before submitting another request.",
        )

    db_request = BloodRequest(
        requester_id=current_user.id,
        patient_name=request_in.patient_name,
        blood_group=request_in.blood_group.value,
        units_needed=request_in.units_needed,
        urgency=request_in.urgency.value,
        hospital_name=request_in.hospital_name,
        hospital_address=request_in.hospital_address,
        city=request_in.city,
        contact_phone=request_in.contact_phone,
        required_date=request_in.required_date,
        description=request_in.description,
        expires_at=request_in.expires_at,
        status=RequestStatus.OPEN.value,
        component=component_val,
    )
    db.add(db_request)
    db.flush()

    routing_info = route_blood_request_blood_centre_first(db_request, db)
    db.commit()
    db.refresh(db_request)

    # Notify eligible donors immediately when CRITICAL (parallel) or when no approved centre has usable stock
    if routing_info["routing_mode"] in ("parallel", "donor_fallback"):
        if notify_eligible_donors_for_request(db_request, db):
            db.commit()

    return build_blood_request_response(db_request)

@router.get("/", response_model=List[BloodRequestResponse])
def search_blood_requests(
    *,
    db: Session = Depends(get_db),
    blood_group: Optional[BloodGroup] = None,
    city: Optional[str] = None,
    urgency: Optional[UrgencyLevel] = None,
    status: Optional[RequestStatus] = None,
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """Search and filter blood requests."""
    from datetime import datetime
    now = datetime.utcnow()

    # Lazy expiration: mark any OPEN requests whose expires_at has passed
    stale = db.query(BloodRequest).filter(
        BloodRequest.status == RequestStatus.OPEN.value,
        BloodRequest.expires_at != None,
        BloodRequest.expires_at <= now,
    ).all()
    for req in stale:
        req.status = RequestStatus.EXPIRED.value
    if stale:
        db.commit()

    query = db.query(BloodRequest).options(
        selectinload(BloodRequest.donation_records).joinedload(DonationRecord.donor),
        selectinload(BloodRequest.responses),
    )
    
    if current_user.role == UserRole.REQUESTER or current_user.role == UserRole.REQUESTER.value or current_user.role == "requester":
        query = query.filter(BloodRequest.requester_id == current_user.id)
    elif current_user.role == UserRole.DONOR or current_user.role == UserRole.DONOR.value or current_user.role == "donor":
        # Donor should see only open AND non-expired requests
        query = query.filter(BloodRequest.status == RequestStatus.OPEN.value)
        query = query.filter(
            (BloodRequest.expires_at == None) | (BloodRequest.expires_at > now)
        )
        # Apply standard compatibility rules
        if current_user.donor_profile:
            donor_bg = BloodGroup(current_user.donor_profile.blood_group)
            # Find which recipient groups the donor can donate TO
            recipient_groups = []
            for group, compatible_donors in COMPATIBLE_DONORS.items():
                if donor_bg in compatible_donors:
                    recipient_groups.append(group.value)
            
            if recipient_groups:
                query = query.filter(BloodRequest.blood_group.in_(recipient_groups))
            else:
                # If for some reason none match, return none
                query = query.filter(False)

    if blood_group:
        query = query.filter(BloodRequest.blood_group == blood_group.value)
    if city:
        query = query.filter(BloodRequest.city.ilike(f"%{city}%"))
    if urgency:
        query = query.filter(BloodRequest.urgency == urgency.value)
    if status:
        query = query.filter(BloodRequest.status == status.value)
        
    requests = query.all()
    return [build_blood_request_response(req) for req in requests]

@router.get("/{request_id}", response_model=BloodRequestResponse)
def get_blood_request(
    request_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """Get a specific blood request by ID."""
    blood_req = (
        db.query(BloodRequest)
        .options(
            selectinload(BloodRequest.donation_records).joinedload(DonationRecord.donor),
            selectinload(BloodRequest.responses),
        )
        .filter(BloodRequest.id == request_id)
        .first()
    )
    if not blood_req:
        raise HTTPException(status_code=404, detail="Blood request not found.")
    
    # Lazy expiration check
    from datetime import datetime
    if (blood_req.status == RequestStatus.OPEN.value 
        and blood_req.expires_at is not None 
        and blood_req.expires_at <= datetime.utcnow()):
        blood_req.status = RequestStatus.EXPIRED.value
        db.commit()
        db.refresh(blood_req)
        
    from app.utils.enums import UserRole
    role_val = current_user.role.value if hasattr(current_user.role, 'value') else current_user.role
    if role_val == UserRole.REQUESTER.value or role_val == "requester":
        if blood_req.requester_id != current_user.id:
            raise HTTPException(status_code=403, detail="Not enough permissions to view this request.")
            
    return build_blood_request_response(blood_req)

@router.put("/{request_id}", response_model=BloodRequestResponse)
def update_blood_request(
    request_id: int,
    *,
    db: Session = Depends(get_db),
    request_in: BloodRequestUpdate,
    current_user: User = Depends(get_current_requester_user),
) -> Any:
    """Update a blood request. Only the requester can modify it."""
    blood_req = db.query(BloodRequest).filter(BloodRequest.id == request_id).first()
    if not blood_req:
        raise HTTPException(status_code=404, detail="Blood request not found.")
    
    if blood_req.requester_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not enough permissions to modify this request.")

    if request_in.units_needed is not None and request_in.units_needed < 1:
        raise HTTPException(status_code=400, detail="Units needed must be at least 1.")

    update_data = request_in.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        if hasattr(blood_req, field):
            if hasattr(value, "value"):
                setattr(blood_req, field, value.value)
            else:
                setattr(blood_req, field, value)
                
    db.add(blood_req)
    
    # Check if status is updated to fulfilled or cancelled
    if request_in.status is not None and request_in.status.value != blood_req.status:
        if request_in.status.value in [RequestStatus.FULFILLED.value, RequestStatus.CANCELLED.value]:
            from app.models.donor_response import DonorResponse
            from app.models.notification import Notification
            from app.utils.enums import NotificationType, ResponseStatus
            
            accepted_responses = db.query(DonorResponse).filter(
                DonorResponse.request_id == blood_req.id,
                DonorResponse.status == ResponseStatus.ACCEPTED.value
            ).all()
            
            for resp in accepted_responses:
                notif = Notification(
                    user_id=resp.donor_id,
                    type=NotificationType.SYSTEM_ALERT.value,
                    title="Request Update",
                    message=f"The blood request you accepted for {blood_req.patient_name} has been {request_in.status.value}.",
                    link=f"/donor/requests/{blood_req.id}"
                )
                db.add(notif)
                
    db.commit()
    db.refresh(blood_req)
    return build_blood_request_response(blood_req)

from datetime import date
from app.models.donor_profile import DonorProfile
from app.schemas.donor import EmergencyDonorMatchResponse

@router.get("/{request_id}/matches", response_model=List[EmergencyDonorMatchResponse])
def get_eligible_matches(
    request_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """Find eligible available donors for this request's blood group using deterministic matching rules."""
    blood_req = db.query(BloodRequest).filter(BloodRequest.id == request_id).first()
    if not blood_req:
        raise HTTPException(status_code=404, detail="Blood request not found.")
    
    # Ownership and RBAC enforcement
    role_val = current_user.role.value if hasattr(current_user.role, 'value') else current_user.role
    if role_val == UserRole.REQUESTER.value or role_val == "requester":
        if blood_req.requester_id != current_user.id:
            raise HTTPException(status_code=403, detail="Not enough permissions to view matches for this request.")
    elif (
        (role_val == UserRole.ADMIN.value or role_val == "admin")
        and bool(current_user.is_active)
        and bool(current_user.is_verified)
    ):
        pass
    else:
        raise HTTPException(status_code=403, detail="The user doesn't have enough privileges.")
    
    # Recipient is the blood_req.blood_group
    sync_request_routing_fallback(blood_req, db)
    db.commit()
    # Retrieve the list of compatible donor groups
    recipient_group = BloodGroup(blood_req.blood_group)
    compatible_groups = [g.value for g in COMPATIBLE_DONORS.get(recipient_group, [recipient_group])]
    
    # Filter for compatible, available donors with active user accounts, excluding self-matching
    raw_donors = (
        db.query(DonorProfile)
        .join(User, DonorProfile.user_id == User.id)
        .filter(
            DonorProfile.blood_group.in_(compatible_groups),
            DonorProfile.is_available == True,
            User.is_active == True,
            DonorProfile.user_id != blood_req.requester_id,
            DonorProfile.user_id != current_user.id,
        )
        .all()
    )

    def normalize_city(c: Optional[str]) -> str:
        if not c or not isinstance(c, str):
            return ""
        return c.strip().lower()

    req_city_norm = normalize_city(blood_req.city)

    matched_candidates = []
    for donor in raw_donors:
        # Enforce centralized eligibility & cooldown rules (no emergency or admin bypass)
        eligibility = evaluate_donor_eligibility(donor.user, db, require_city=False)
        if not eligibility.can_respond:
            continue

        donor_city_norm = normalize_city(donor.city)
        is_same_city = bool(req_city_norm and donor_city_norm and req_city_norm == donor_city_norm)
        is_exact = (donor.blood_group == blood_req.blood_group)
        match_type = "EXACT" if is_exact else "COMPATIBLE"

        reasons = []
        if is_exact:
            reasons.append(f"Exact blood group match ({blood_req.blood_group})")
        else:
            reasons.append(f"Compatible blood group ({donor.blood_group} donor for {blood_req.blood_group} recipient)")
            if donor.blood_group in ["O-", BloodGroup.O_NEGATIVE.value]:
                reasons.append("Universal red cell donor (O-)")

        if is_same_city:
            clean_city = donor.city.strip() if donor.city else ""
            reasons.append(f"Donor located in the same city ({clean_city})")
        elif donor.city and donor.city.strip():
            reasons.append(f"Donor located in {donor.city.strip()}")
        else:
            reasons.append("Donor city not specified")

        reasons.append("Donor marked available")
        if eligibility.is_first_time_donor:
            reasons.append("First-time donor — eligible")
        elif eligibility.cooldown_completed:
            reasons.append(f"Cooldown completed ({eligibility.cooldown_days}-day rule)")

        effective_last_date = eligibility.latest_donation_date

        # Deterministic sorting priority:
        # 1. Same-city compatible donors first (is_same_city: True -> 0, False -> 1)
        # 2. Exact blood-group matches before other compatible matches within city tier
        # 3. Last donation date (older or None first)
        # 4. Donor profile ID as stable tie-breaker
        donation_rank_date = effective_last_date or date(1970, 1, 1)
        sort_key = (
            0 if is_same_city else 1,
            0 if is_exact else 1,
            donation_rank_date,
            donor.id,
        )

        match_item = EmergencyDonorMatchResponse(
            id=donor.id,
            user_id=donor.user_id,
            blood_group=donor.blood_group,
            gender=donor.gender,
            city=donor.city,
            state=donor.state,
            is_available=donor.is_available,
            last_donation_date=effective_last_date,
            is_same_city=is_same_city,
            match_type=match_type,
            match_reasons=reasons,
        )
        matched_candidates.append((sort_key, match_item))

    matched_candidates.sort(key=lambda x: x[0])
    return [item for _, item in matched_candidates]

from app.models.donor_response import DonorResponse
from app.schemas.response import DonorResponseModel

@router.get("/{request_id}/responses", response_model=List[DonorResponseModel])
def get_request_responses(
    request_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_requester_user),
) -> Any:
    """View all responses for a blood request (only requester)."""
    from app.utils.enums import ResponseStatus
    
    blood_req = db.query(BloodRequest).filter(BloodRequest.id == request_id).first()
    if not blood_req:
        raise HTTPException(status_code=404, detail="Blood request not found.")
    
    if blood_req.requester_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not enough permissions to view responses.")
        
    from sqlalchemy.orm import joinedload
    responses = db.query(DonorResponse).options(
        joinedload(DonorResponse.donor).joinedload(User.donor_profile)
    ).filter(DonorResponse.request_id == request_id).all()
    
    # Scrub contact details if not accepted
    result = []
    for resp in responses:
        resp_model = DonorResponseModel.model_validate(resp)
        if resp.status != ResponseStatus.ACCEPTED.value and resp_model.donor:
            resp_model.donor.email = ""
            resp_model.donor.phone = None
        result.append(resp_model)
        
    return result


@router.get("/{request_id}/matching-centres", response_model=List[MatchingCentreSummary])
def get_request_matching_centres(
    request_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """List approved blood centres with usable compatible stock for requester selection."""
    from app.core.deps import is_verified_admin

    blood_req = db.query(BloodRequest).filter(BloodRequest.id == request_id).first()
    if not blood_req:
        raise HTTPException(status_code=404, detail="Blood request not found.")
    if blood_req.requester_id != current_user.id and not is_verified_admin(current_user):
        raise HTTPException(status_code=403, detail="Not enough permissions to view matching centres.")

    return get_matching_centres_for_request(blood_req, db)


@router.post("/{request_id}/select-centre", response_model=StockReservationResponse, status_code=201)
def select_blood_centre_for_request(
    request_id: int,
    select_in: SelectCentreRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_requester_user),
) -> Any:
    """Explicitly select a matching blood centre and submit a stock reservation request."""
    from app.routers.blood_centres import _to_reservation_response

    blood_req = db.query(BloodRequest).filter(BloodRequest.id == request_id).first()
    if not blood_req:
        raise HTTPException(status_code=404, detail="Blood request not found.")
    if blood_req.requester_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not enough permissions to reserve stock for this request.")

    reservation = select_centre_for_request(
        blood_req=blood_req,
        centre_id=select_in.centre_id,
        units=select_in.units,
        notes=select_in.notes,
        db=db,
    )
    db.commit()
    db.refresh(reservation)
    return _to_reservation_response(reservation)


@router.get("/{request_id}/reservations", response_model=List[StockReservationResponse])
def get_request_centre_reservations(
    request_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """View blood centre reservations and routing fallback status for a blood request."""
    from app.models.blood_centre import StockReservation
    from app.core.deps import is_verified_admin
    from app.routers.blood_centres import _to_reservation_response

    blood_req = db.query(BloodRequest).filter(BloodRequest.id == request_id).first()
    if not blood_req:
        raise HTTPException(status_code=404, detail="Blood request not found.")
    if blood_req.requester_id != current_user.id and not is_verified_admin(current_user):
        raise HTTPException(status_code=403, detail="Not enough permissions to view reservations for this request.")

    sync_request_routing_fallback(blood_req, db)
    db.commit()

    rows = (
        db.query(StockReservation)
        .filter(StockReservation.request_id == request_id)
        .order_by(StockReservation.created_at.desc())
        .all()
    )
    return [_to_reservation_response(r) for r in rows]
