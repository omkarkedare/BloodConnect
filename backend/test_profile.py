import sys, os
sys.path.append(os.getcwd())
from app.core.config import settings
from app.utils.test_db_guard import assert_isolated_test_database
assert_isolated_test_database(settings.DATABASE_URL, context="test_profile.py")
from app.database.database import SessionLocal
from app.models.donor_profile import DonorProfile

db = SessionLocal()
profiles = db.query(DonorProfile).all()
for p in profiles:
    print(f"User ID: {p.user_id}, Blood Group: {p.blood_group}")
