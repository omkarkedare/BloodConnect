import sys, os
sys.path.append(os.getcwd())
from app.core.config import settings
from app.utils.test_db_guard import assert_isolated_test_database
assert_isolated_test_database(settings.DATABASE_URL, context="test_req.py")
from app.database.database import SessionLocal
from app.models.blood_request import BloodRequest
from app.schemas.blood_request import BloodRequestResponse
import json

db = SessionLocal()
req = db.query(BloodRequest).first()
if req:
    model = BloodRequestResponse.model_validate(req)
    print(model.model_dump_json(indent=2))
