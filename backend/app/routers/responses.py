from datetime import date, datetime
from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_current_active_user, get_current_donor_user
from app.database.database import get_db
from app.models.user import User
from app.models.blood_request import BloodRequest
from app.models.donor_response import DonorResponse
from app.schemas.response import DonorResponseCreate, DonorResponseUpdate, DonorResponseModel
from app.models.notification import Notification
from app.services.donor_profile import validate_donor_can_respond
from app.services.donor_eligibility import (
    lock_donor_for_eligibility_update,
    validate_donor_eligibility_for_response,
)
from app.utils.enums import ResponseStatus, NotificationType, RequestStatus, DonationStatus

router = APIRouter()


@router.get("/me", response_model=list[DonorResponseModel])
def get_my_responses(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_donor_user),
) -> Any:
    """Get all responses for the current donor."""
    return db.query(DonorResponse).filter(DonorResponse.donor_id == current_user.id).all()


@router.post("/", response_model=DonorResponseModel)
def create_response(
    *,
    db: Session = Depends(get_db),
    response_in: DonorResponseCreate,
    current_user: User = Depends(get_current_donor_user),
) -> Any:
    """Donor creates a response to a blood request."""
    lock_donor_for_eligibility_update(
        donor_id=current_user.id,
        db=db,
        request_id=response_in.request_id,
    )
    blood_req = db.query(BloodRequest).filter(BloodRequest.id == response_in.request_id).first()
    if not blood_req:
        raise HTTPException(status_code=404, detail="Blood request not found.")

    # Lazy expiration check
    now_utc = datetime.utcnow()
    exp = blood_req.expires_at.replace(tzinfo=None) if blood_req.expires_at and blood_req.expires_at.tzinfo else blood_req.expires_at
    if blood_req.status == "open" and exp is not None and exp <= now_utc:
        blood_req.status = "expired"
        db.commit()
        db.refresh(blood_req)

    # Reject if request is not open
    if blood_req.status != "open":
        raise HTTPException(status_code=400, detail=f"Cannot respond to a {blood_req.status} request.")

    if blood_req.requester_id == current_user.id:
        raise HTTPException(status_code=400, detail="Cannot respond to your own request.")

    existing_response = db.query(DonorResponse).filter(
        DonorResponse.request_id == response_in.request_id,
        DonorResponse.donor_id == current_user.id,
    ).first()
    if existing_response:
        raise HTTPException(status_code=400, detail="You have already responded to this request.")

    # Validate profile completeness, cooldown, verification locks, active commitments,
    # availability, and ABO/Rh compatibility (never bypassed for emergency requests)
    validate_donor_can_respond(
        donor=current_user,
        blood_request=blood_req,
        db=db,
    )

    db_response = DonorResponse(
        request_id=response_in.request_id,
        donor_id=current_user.id,
        status=ResponseStatus.PENDING.value,
        message=response_in.message,
    )
    db.add(db_response)

    # Create notification for requester
    notification = Notification(
        user_id=blood_req.requester_id,
        type=NotificationType.RESPONSE_RECEIVED.value,
        title="New Donor Response",
        message=f"A donor has responded to your blood request for {blood_req.blood_group} blood.",
        link=f"/requester/requests/{blood_req.id}",
    )
    db.add(notification)

    db.commit()
    db.refresh(db_response)
    return db_response


@router.put("/{response_id}", response_model=DonorResponseModel)
def update_response(
    response_id: int,
    *,
    db: Session = Depends(get_db),
    response_in: DonorResponseUpdate,
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """Accept, reject (requester only), or withdraw (donor only) a response."""
    db_resp = db.query(DonorResponse).filter(DonorResponse.id == response_id).first()
    if not db_resp:
        raise HTTPException(status_code=404, detail="Response not found.")

    blood_req = db.query(BloodRequest).filter(BloodRequest.id == db_resp.request_id).first()
    if not blood_req:
        raise HTTPException(status_code=404, detail="Blood request not found.")

    is_requester = current_user.id == blood_req.requester_id
    is_donor = current_user.id == db_resp.donor_id

    if not (is_requester or is_donor):
        raise HTTPException(status_code=403, detail="Not permitted to update this response.")

    if is_donor and not is_requester:
        if response_in.status != ResponseStatus.WITHDRAWN:
            raise HTTPException(
                status_code=403,
                detail="Donors can only withdraw their own pending response.",
            )
        if db_resp.status != ResponseStatus.PENDING.value:
            raise HTTPException(
                status_code=400,
                detail="Only pending responses can be withdrawn.",
            )

    if is_requester and response_in.status not in [ResponseStatus.ACCEPTED, ResponseStatus.REJECTED]:
        raise HTTPException(
            status_code=403,
            detail="Requesters can only accept or reject a donor response.",
        )

    # Enforce cooldown, pending verification, commitment, and request open checks on acceptance
    if is_requester and response_in.status == ResponseStatus.ACCEPTED:
        # Acquire InnoDB row locks (User -> DonorProfile -> BloodRequest -> Responses -> Donations)
        # before performing reads so concurrent acceptances serialize cleanly.
        donor_id_locked = db_resp.donor_id
        req_id_locked = blood_req.id
        lock_donor_for_eligibility_update(
            donor_id=donor_id_locked,
            db=db,
            request_id=req_id_locked,
        )
        db.expire_all()
        db_resp = db.query(DonorResponse).filter(DonorResponse.id == response_id).with_for_update().first()
        blood_req = db.query(BloodRequest).filter(BloodRequest.id == req_id_locked).with_for_update().first()

        now_utc = datetime.utcnow()
        exp = blood_req.expires_at.replace(tzinfo=None) if blood_req.expires_at and blood_req.expires_at.tzinfo else blood_req.expires_at
        if blood_req.status == RequestStatus.OPEN.value and exp is not None and exp <= now_utc:
            blood_req.status = RequestStatus.EXPIRED.value
            db.commit()
            db.refresh(blood_req)

        if blood_req.status != RequestStatus.OPEN.value:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot accept donor for a {blood_req.status} request.",
            )

        if db_resp.status != ResponseStatus.PENDING.value:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot accept a response with status '{db_resp.status}'.",
            )

        donor_user = db.query(User).filter(User.id == db_resp.donor_id).first()
        if not donor_user:
            raise HTTPException(status_code=404, detail="Donor user not found.")

        validate_donor_eligibility_for_response(
            donor=donor_user,
            blood_request=blood_req,
            db=db,
            exclude_response_id=db_resp.id,
            include_pending_commitments=False,
        )

    db_resp.status = response_in.status.value
    if response_in.message is not None:
        db_resp.message = response_in.message

    db.add(db_resp)

    # Notify donor if requester accepted/rejected
    if is_requester and response_in.status in [ResponseStatus.ACCEPTED, ResponseStatus.REJECTED]:
        notif_type = (
            NotificationType.RESPONSE_ACCEPTED
            if response_in.status == ResponseStatus.ACCEPTED
            else NotificationType.RESPONSE_REJECTED
        )
        notification = Notification(
            user_id=db_resp.donor_id,
            type=notif_type.value,
            title=f"Response {response_in.status.value.capitalize()}",
            message=f"Your response to the blood request for {blood_req.patient_name} has been {response_in.status.value}.",
            link=f"/donor/requests/{blood_req.id}",
        )
        db.add(notification)

        # If accepted, fulfill the request and create pending donation record
        if response_in.status == ResponseStatus.ACCEPTED:
            from app.models.donation_record import DonationRecord

            blood_req.status = RequestStatus.FULFILLED.value
            db.add(blood_req)

            existing_donation = db.query(DonationRecord).filter(
                DonationRecord.request_id == blood_req.id,
                DonationRecord.donor_id == db_resp.donor_id,
            ).first()

            if not existing_donation:
                req_date = blood_req.required_date
                if isinstance(req_date, datetime):
                    req_date = req_date.date()
                safe_donation_date = min(req_date, date.today()) if req_date else date.today()
                donation = DonationRecord(
                    donor_id=db_resp.donor_id,
                    request_id=blood_req.id,
                    blood_group=blood_req.blood_group,
                    units_donated=blood_req.units_needed,
                    donation_date=safe_donation_date,
                    hospital_name=blood_req.hospital_name,
                    status=DonationStatus.PENDING.value,
                )
                db.add(donation)

            # Withdraw any other legacy unaccepted pending responses for this donor
            other_pending = db.query(DonorResponse).filter(
                DonorResponse.donor_id == db_resp.donor_id,
                DonorResponse.id != db_resp.id,
                DonorResponse.status == ResponseStatus.PENDING.value,
            ).all()
            for op in other_pending:
                op.status = ResponseStatus.WITHDRAWN.value
                db.add(op)

    db.commit()
    db.refresh(db_resp)
    return db_resp
