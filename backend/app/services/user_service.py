from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.future import select
from app.models.user import User
from app.models.project import Project
from app.schemas.user import UserCreate
from app.core.security import get_password_hash, verify_password

# Verified when the email is unknown, so response time does not reveal which emails exist.
_UNKNOWN_USER_HASH = get_password_hash("unknown-user")

async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    """Match without case. Accounts that differ only by case predate this rule: prefer the exact one."""
    result = await db.execute(
        select(User).where(func.lower(User.email) == email.lower())
        .order_by((User.email == email).desc(), User.id).limit(1)
    )
    return result.scalar_one_or_none()

async def create_user(db: AsyncSession, user_in: UserCreate) -> User | None:
    if await get_user_by_email(db, user_in.email):
        return None
    password_hash = await run_in_threadpool(get_password_hash, user_in.password)
    try:
        statement = insert(User).values(
            email=user_in.email.lower(), password_hash=password_hash
        ).on_conflict_do_nothing(index_elements=[User.email]).returning(User)
        db_user = (await db.execute(statement)).scalar_one_or_none()
        if db_user is None:
            await db.rollback()
            return None

        default_project = Project(
            name="Default Project",
            user_id=db_user.id
        )
        db.add(default_project)
        await db.commit()
        await db.refresh(db_user)
        return db_user
    except Exception:
        await db.rollback()
        raise

async def authenticate_user(db: AsyncSession, email: str, password: str) -> User | None:
    user = await get_user_by_email(db, email)
    password_hash = user.password_hash if user else _UNKNOWN_USER_HASH
    valid = await run_in_threadpool(verify_password, password, password_hash)
    return user if user and valid else None
