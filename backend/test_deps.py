import sys, os
sys.path.append(os.getcwd())
from app.core.config import settings
from app.utils.test_db_guard import assert_isolated_test_database
assert_isolated_test_database(settings.DATABASE_URL, context="test_deps.py")
from app.database.database import SessionLocal
from app.models.user import User
from app.utils.enums import UserRole

db = SessionLocal()
user = db.query(User).filter(User.role == UserRole.REQUESTER.value).first()

if user:
    print("User role type:", type(user.role))
    print("user.role == UserRole.REQUESTER.value ?", user.role == UserRole.REQUESTER.value)
