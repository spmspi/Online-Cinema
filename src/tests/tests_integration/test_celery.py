from datetime import datetime, timezone, timedelta
import pytest
from sqlalchemy import select

from src.database.models.order import OrdersModel, OrderItemModel, StatusOrderEnum
from src.celery_app.tasks import (
    check_status_order_task_async,
    cleanup_tokens_task_async,
)
from src.database.models.accounts import UserGroupEnum, RefreshTokenModel
from src.tests.service_tests import AuthTestHelper


@pytest.mark.asyncio
async def test_check_status_order_task(
    celery_session_worker, db_session, seed_database
):
    """
    Verifying order status changes using a Celery task (change status PENDING -> CANCELED)
    Steps:
    - Creation of an unpaid order that remains in the database for 25 hours
    - Creating a non-expired order
    - Running the celery check_status_order_task_async task
    - Verification that the order remains in the database, but its status has changed to 'CANCELED'
    - verifying that the task has not affected an existing, non-expired order that is still awaiting payment
    """
    order_item = OrderItemModel(
        movie_id=1,
        price_at_order=5,
    )

    order_exp = OrdersModel(
        user_id=1,
        total_amount=5,
        status=StatusOrderEnum.PENDING,
        order_items=[order_item],
        created_at=datetime.now() - timedelta(hours=25),
    )

    db_session.add(order_exp)
    await db_session.commit()
    await db_session.refresh(order_exp)

    order_valid = OrdersModel(user_id=2, total_amount=7, order_items=[order_item])

    db_session.add(order_valid)
    await db_session.commit()
    await db_session.refresh(order_valid)

    result = check_status_order_task_async.delay()
    result.get(timeout=10)

    await db_session.refresh(order_exp)

    stmt = select(OrdersModel).where(OrdersModel.id == order_exp.id)
    result = await db_session.execute(stmt)
    order_exp = result.scalar_one_or_none()

    stmt = select(OrdersModel).where(OrdersModel.id == order_valid.id)
    result = await db_session.execute(stmt)
    order_valid = result.scalar_one_or_none()

    assert order_exp is not None
    assert order_exp.status == StatusOrderEnum.CANCELED, (
        f"The order was expected to be canceled after remaining unpaid "
        f"for more than 24 hours, but as of now, its status is {order_exp.status}"
    )

    assert order_valid is not None
    assert (
        order_valid.status == StatusOrderEnum.PENDING
    ), "A valid order was change status after the task was completed. Status: "


@pytest.mark.asyncio
async def test_check_delete_overdue_refresh_token_task(
    celery_session_worker, client, db_session, seed_database
):
    """
    Verification of a Celery task for removing expired refresh tokens from the database
    Steps:
    - Creating a valid token
    - Running a task cleanup_tokens_task_async
    - Verification that a valid token remains in the database, while an expired one has been deleted
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)

    new_token = RefreshTokenModel(
        user_id=1,
        expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
    )

    db_session.add(new_token)
    await db_session.commit()
    await db_session.refresh(new_token)

    result = cleanup_tokens_task_async.delay()
    result.get(timeout=10)

    stmt = select(RefreshTokenModel).where(RefreshTokenModel.user_id == 1)
    result = await db_session.execute(stmt)
    token_valid = result.scalar_one_or_none()

    assert (
        token_valid is not None
    ), "The valid token was deleted after the task was completed."

    stmt = select(RefreshTokenModel).where(RefreshTokenModel.user_id == new_token.id)
    result = await db_session.execute(stmt)
    token_exp = result.scalar_one_or_none()

    assert (
        token_exp is None
    ), "The refresh token was expected to be canceled after remaining "
