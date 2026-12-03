from types import SimpleNamespace

import pytest
import stripe
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from dependencies.payments import pay_order
from src.config.dependencies import get_settings
from src.database import UserGroupEnum
from src.database.models.order import OrdersModel, StatusOrderEnum
from src.database.models.payments import (
    PaymentsModel,
    StatusPaymentsEnum,
)
from tests.service_tests import AuthTestHelper, build_event, build_header

settings = get_settings()

STRIPE_WEBHOOK_KEY = settings.STRIPE_WEBHOOK_SECRET


@pytest.mark.asyncio
async def test_webhook_without_signature(client):
    """
    verifying that the webhook endpoint rejects a request that lacks a Stripe signature.
    """
    payload = build_event(order_id=1, user_id=1, amount_total=1000)

    response = await client.post(
        "/webhook/",
        content=payload.encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_webhook_with_invalid_signature_returns(client):
    """
    verifying that the webhook endpoint rejects a request that has an invalid signature
    """
    payload = build_event(order_id=1, user_id=1, amount_total=1000)
    bad_header = build_header(payload, secret="whsec_wrong_secret")

    response = await client.post(
        "/webhook/",
        content=payload.encode("utf-8"),
        headers={"stripe-signature": bad_header, "Content-Type": "application/json"},
    )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_webhook_marks_order_as_paid(
    client, db_session, seed_cart_movies, pending_order
):
    """
    Test for successful payment
    Steps:
    - Creating a user and generating an order for payment
    - sending a request to an endpoint /webhook/ with a valid signature
    - Check that after a successful payment the status has changed to SUCCESSFUL
    - Following a successful payment, the order status has also been updated to 'PAID'
    - Verification of the number of films that have been paid for
    """
    AuthTestHelper(client, db_session)
    order, headers, user = pending_order

    amount = int(order.total_amount * 100)

    payload = build_event(order_id=order.id, user_id=user.id, amount_total=amount)
    header_sig = build_header(payload, STRIPE_WEBHOOK_KEY)

    response = await client.post(
        "/webhook/",
        content=payload.encode("utf-8"),
        headers={"stripe-signature": header_sig, "Content-Type": "application/json"},
    )
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )

    stmt = select(PaymentsModel).where(PaymentsModel.user_id == user.id)
    result = await db_session.execute(stmt)
    payment = result.scalar_one_or_none()
    assert payment.status == StatusPaymentsEnum.SUCCESSFUL, (
        "Expected status payment SUCCESSFUL, but got a different value"
    )

    await db_session.refresh(order)
    stmt = select(OrdersModel).where(OrdersModel.user_id == user.id)
    result = await db_session.execute(stmt)
    order = result.scalar_one_or_none()
    assert order.status == StatusOrderEnum.PAID, (
        "Expected status order PAID, but got a different value"
    )

    stmt = (
        select(PaymentsModel)
        .where(PaymentsModel.id == payment.id)
        .options(selectinload(PaymentsModel.order_items))
    )
    result = await db_session.execute(stmt)
    count_order_item = result.scalar_one_or_none()
    assert count_order_item is not None
    assert len(count_order_item.order_items) == 5, (
        f"Expected 5 order items, got {len(count_order_item.order_items)}"
    )


@pytest.mark.asyncio
async def test_checkout_using_not_order(client, db_session, seed_cart_movies):
    """
    Check whether to create a session if there are no orders awaiting payment
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)
    await seed_cart_movies(headers=headers, count=5)

    response = await client.get("/cart/", headers=headers)
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )
    response_data = response.json()
    assert len(response_data["movies"]) == 5, (
        "Expected 5 movies in the response, but got a different count"
    )

    response = await client.post("/checkout/", headers=headers)
    assert response.status_code == 404, (
        "Expected status code 404, but got a different value"
    )

    expected_detail = {"detail": "Order not found"}
    assert response.json() == expected_detail, (
        f"Expected {expected_detail}, got {response.json()}"
    )


@pytest.mark.asyncio
async def test_repeat_webhook(client, db_session, seed_cart_movies, pending_order):
    """
    Verifying the sending of the same event to an endpoint
    Checking for the creation of duplicate payments in the database
    """
    AuthTestHelper(client, db_session)
    order, headers, user = pending_order

    amount = int(order.total_amount * 100)

    payload = build_event(order_id=order.id, user_id=user.id, amount_total=amount)
    header_sig = build_header(payload, STRIPE_WEBHOOK_KEY)

    response = await client.post(
        "/webhook/",
        content=payload.encode("utf-8"),
        headers={"stripe-signature": header_sig, "Content-Type": "application/json"},
    )
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )

    response_two = await client.post(
        "/webhook/",
        content=payload.encode("utf-8"),
        headers={"stripe-signature": header_sig, "Content-Type": "application/json"},
    )
    assert response_two.status_code == 400, (
        "Expected status code 400, but got a different value"
    )

    stmt = (
        select(func.count())
        .select_from(PaymentsModel)
        .where(PaymentsModel.user_id == user.id)
    )
    result = await db_session.execute(stmt)
    count = result.scalar_one_or_none()
    assert count == 1, (
        "After a payment that had already been settled was duplicated, an additional entry appeared in the database."
    )


@pytest.mark.asyncio
async def test_expired_session_webhook(
    client, db_session, seed_cart_movies, pending_order
):
    """
    Verifying that an expired session does not make changes to the database
    """
    AuthTestHelper(client, db_session)
    order, headers, user = pending_order

    amount = int(order.total_amount * 100)

    payload = build_event(
        order_id=order.id, user_id=user.id, amount_total=amount, status="expired"
    )
    header_sig = build_header(payload, STRIPE_WEBHOOK_KEY)

    response = await client.post(
        "/webhook/",
        content=payload.encode("utf-8"),
        headers={"stripe-signature": header_sig, "Content-Type": "application/json"},
    )
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )

    await db_session.refresh(order)
    assert order.status == StatusOrderEnum.PENDING, (
        f"The order was not paid, but the status changed to {order.status}"
    )


@pytest.mark.asyncio
async def test_not_found_payments(client, db_session):
    """
    Checking for the receipt of payments when none have been received
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)

    response = await client.get("/payments/", headers=headers)
    assert response.status_code == 404, (
        "Expected status code 404, but got a different value"
    )

    expected_detail = {"detail": "Payments not found"}
    assert response.json() == expected_detail, (
        f"Expected {expected_detail}, got {response.json()}"
    )


@pytest.mark.asyncio
async def test_get_my_payments(client, db_session, seed_cart_movies, pending_order):
    """
    Verifying receipt of your payments
    """
    AuthTestHelper(client, db_session)
    order, headers, user = pending_order

    amount = int(order.total_amount * 100)

    payload = build_event(order_id=order.id, user_id=user.id, amount_total=amount)
    header_sig = build_header(payload, STRIPE_WEBHOOK_KEY)

    response = await client.post(
        "/webhook/",
        content=payload.encode("utf-8"),
        headers={"stripe-signature": header_sig, "Content-Type": "application/json"},
    )
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )

    response = await client.get("/payments/", headers=headers)
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )


@pytest.mark.asyncio
async def test_get_my_payments_for_new_user(
    client, db_session, seed_cart_movies, pending_order
):
    """
    Verification that another user can access information only regarding their own payments
    """
    auth = AuthTestHelper(client, db_session)
    order, headers, user = pending_order

    amount = int(order.total_amount * 100)

    payload = build_event(order_id=order.id, user_id=user.id, amount_total=amount)
    header_sig = build_header(payload, STRIPE_WEBHOOK_KEY)

    response = await client.post(
        "/webhook/",
        content=payload.encode("utf-8"),
        headers={"stripe-signature": header_sig, "Content-Type": "application/json"},
    )
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )

    new_headers = await auth.get_auth_headers(email="newuser@example.com")
    response = await client.get("/payments/", headers=new_headers)
    assert response.status_code == 404, (
        "Expected status code 404, but got a different value"
    )

    expected_detail = {"detail": "Payments not found"}
    assert response.json() == expected_detail, (
        f"Expected {expected_detail}, got {response.json()}"
    )


@pytest.mark.asyncio
async def test_checkout_stripe_error(client, pending_order, monkeypatch):
    """
    Verification of session creation with a spoofed request results in an error
    """

    def fake_create(*args, **kwargs):
        raise stripe.error.StripeError("error")

    order, headers, user = pending_order

    monkeypatch.setattr(stripe.checkout.Session, "create", fake_create)

    response = await client.post("/checkout/", headers=headers)
    assert response.status_code == 500


@pytest.mark.asyncio
async def test_refund_payment(
    client, db_session, seed_cart_movies, pending_order, monkeypatch
):
    """
    Testing the refund request endpoint, with substitution of the Stripe session
    """

    def fake_create(*args, **kwargs):
        return SimpleNamespace(id="re_test_123")

    monkeypatch.setattr(stripe.Refund, "create", fake_create)

    order, headers, user = pending_order
    new_user_auth = AuthTestHelper(client, db_session)
    new_user_headers = await new_user_auth.get_auth_headers(email="newuser@example.com")
    amount = int(order.total_amount * 100)

    payload = build_event(order_id=order.id, user_id=user.id, amount_total=amount)
    header_sig = build_header(payload, STRIPE_WEBHOOK_KEY)

    response = await client.post(
        "/webhook/",
        content=payload.encode("utf-8"),
        headers={"stripe-signature": header_sig, "Content-Type": "application/json"},
    )
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )

    stmt = select(PaymentsModel).where(PaymentsModel.order_id == order.id)
    res = await db_session.execute(stmt)
    payment = res.scalars().first()

    response = await client.post(f"/{payment.id}/refund/", headers=new_user_headers)
    assert response.status_code == 404, (
        "Expected status code 200, but got a different value"
    )
    expected_detail = {"detail": "Payment not found"}
    assert response.json() == expected_detail, (
        f"Expected {expected_detail}, got {response.json()}"
    )

    await db_session.refresh(payment)

    assert payment.status != StatusPaymentsEnum.REFUNDED, (
        "Upon another user's request, the payment status changed to refund."
    )

    response = await client.post(f"/{payment.id}/refund/", headers=headers)
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )
    await db_session.refresh(payment)
    await db_session.refresh(order)

    assert payment.status == StatusPaymentsEnum.REFUNDED, (
        "For a specific user, the payment status did not change to refunded."
    )
    assert order.status == StatusOrderEnum.CANCELED


@pytest.mark.asyncio
async def test_dependencies_pay_order(client, db_session, seed_database):
    auth = AuthTestHelper(client, db_session)
    await auth.get_auth_headers(group_name=UserGroupEnum.USER)
    user = await auth.get_user()

    # 1. Нет заказа в статусе PENDING -> 404
    with pytest.raises(HTTPException) as exp:
        await pay_order(user=user, db=db_session)
    assert exp.value.status_code == 404, (
        "pay_order did not raise 404 when no pending order exists."
    )
    assert exp.value.detail == "Order not found"
