import asyncio
from datetime import datetime, timedelta, timezone
from sqlalchemy import delete, select

from src.database.models.order import OrdersModel, StatusOrderEnum
from src.database.models.accounts import RefreshTokenModel
from src.celery_app.celery_app import celery_app
from src.database import get_db_contextmanager

async def cleanup_tokens_task():
    async with get_db_contextmanager() as session:
        stmt = delete(RefreshTokenModel).where(
            RefreshTokenModel.expires_at < datetime.now(timezone.utc)
        )
        await session.execute(stmt)
        await session.commit()


async def check_status_order_task():
    async with get_db_contextmanager() as session:
        time = datetime.now(timezone.utc) - timedelta(hours=24)
        stmt = (
            select(OrdersModel)
            .where(OrdersModel.status == StatusOrderEnum.PENDING)
            .where(OrdersModel.created_at <= time)
        )
        result = await session.execute(stmt)
        expired = result.scalars().all()

        for order in expired:
            order.status = StatusOrderEnum.CANCELED

        if expired:
            await session.commit()



@celery_app.task(name="src.celery_app.tasks.cleanup_tokens_task")
def cleanup_tokens_task_async() -> None:
    asyncio.run(cleanup_tokens_task())



@celery_app.task(name="src.celery_app.tasks.check_status_order_task")
def check_status_order_task_async() -> None:
    asyncio.run(check_status_order_task())
