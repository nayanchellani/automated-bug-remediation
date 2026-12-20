from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.future import select
from app.models.user import User
from app.models.project import Project
from app.schemas.user import UserCreate
from app.core.security import get_password_hash, verify_password

async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    result = await db.execute(select(User).where(User.email == email))
    return result.scalar_one_or_none()

async def create_user(db: AsyncSession, user_in: UserCreate) -> User | None:
    try:
        statement = insert(User).values(
            email=user_in.email, password_hash=get_password_hash(user_in.password)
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
    if not user:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user
