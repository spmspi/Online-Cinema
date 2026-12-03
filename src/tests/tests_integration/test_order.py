from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from dependencies.cart import get_cart_in_current_user
from dependencies.comments import get_comment_or_404
from dependencies.order import clear_cart_db, get_order_by_id, check_unpaid_order
from src.database import MovieModel, UserGroupEnum, UserModel
from src.database.models.cart import CartItemModel, CartModel
from src.database.models.order import OrdersModel, StatusOrderEnum, OrderItemModel
from src.tests.service_tests import AuthTestHelper


@pytest.mark.asyncio
async def test_create_order(client, db_session, seed_database, seed_cart_movies):
    """
    Order creation cycle test

    Steps:
    - User registration using a helper class
    - Retrieving a header using a helper class
    - Creating a shopping cart with 5 movies
    - Calculating the cost of the films added to the cart
    - Sending a GET request to an endpoint '/cart/' and verifying the response
    - Verification that there are indeed 5 films after the order is created
    - Verifying the fields returned in the GET request for detailed information after an order is created
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)
    await seed_cart_movies(headers=headers, count=5)

    stmt = select(MovieModel).limit(5)
    res = await db_session.execute(stmt)
    movie_list = res.scalars().all()
    total_price = 0
    for movie in movie_list:
        total_price += movie.price

    response = await client.get("/cart/", headers=headers)
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )

    response_data = response.json()

    assert len(response_data["movies"]) == 5, (
        "Expected 5 movies in the response, but got a different count"
    )

    response = await client.post("/order/", headers=headers)

    assert response.status_code == 201, (
        "Expected status code 201, but got a different value"
    )

    user = await auth.get_user()
    stmt_cart = (
        select(UserModel)
        .filter(UserModel.email == user.email)
        .options(
            selectinload(UserModel.cart)
            .selectinload(CartModel.cart_items)
            .selectinload(CartItemModel.movie)
        )
    )

    result_cart = await db_session.execute(stmt_cart)
    user_cart = result_cart.scalars().one()

    assert len(user_cart.cart.cart_items) == 0, (
        "After an order is created, the cart should be cleared."
    )

    response_data = response.json()

    assert response_data["id"] is not None
    assert response_data["user_id"] is not None
    assert response_data["created_at"] is not None
    assert response_data["status"] == StatusOrderEnum.PENDING.value
    assert Decimal(response_data["total_amount"]) == total_price


@pytest.mark.asyncio
async def test_get_order(client, db_session, seed_database, seed_cart_movies):
    """
    Testing a GET request to an endpoint '/order/'
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)
    await seed_cart_movies(headers=headers, count=5)

    stmt = select(MovieModel).limit(5)
    res = await db_session.execute(stmt)
    movie_list = res.scalars().all()
    total_price = 0
    for movie in movie_list:
        total_price += movie.price

    response = await client.get("/cart/", headers=headers)
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )

    response_data = response.json()

    assert len(response_data["movies"]) == 5, (
        "Expected 5 movies in the response, but got a different count"
    )

    response = await client.post("/order/", headers=headers)

    assert response.status_code == 201, (
        "Expected status code 201, but got a different value"
    )

    response_data = response.json()

    assert response_data["id"] is not None
    assert response_data["user_id"] is not None
    assert response_data["created_at"] is not None
    assert response_data["status"] == StatusOrderEnum.PENDING.value
    assert Decimal(response_data["total_amount"]) == total_price

    response = await client.get("/order/", headers=headers)
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )

    response_data = response.json()

    assert response_data["user_id"] is not None
    assert response_data["orders"] is not None


@pytest.mark.asyncio
async def test_create_the_same_order(
    client, db_session, seed_database, seed_cart_movies
):
    """
    Error check during order creation: triggered if the user already has an unpaid order.
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)
    await seed_cart_movies(headers=headers, count=5)

    response = await client.get("/cart/", headers=headers)
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )

    response = await client.post("/order/", headers=headers)
    assert response.status_code == 201, (
        "Expected status code 201, but got a different value"
    )

    await seed_cart_movies(headers=headers, count=5)
    response = await client.post("/order/", headers=headers)
    assert response.status_code == 404, (
        "Expected status code 404, but got a different value"
    )

    expected_detail = {"detail": "You have unpaid orders."}
    assert response.json() == expected_detail, (
        f"Expected {expected_detail}, got {response.json()}"
    )


@pytest.mark.asyncio
async def test_cart_for_paid_movie(client, db_session, seed_database, seed_cart_movies):
    """
    Verifying the addition of a movie to the cart when it has already been purchased
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)
    await seed_cart_movies(headers=headers, count=5)

    response = await client.post("/order/", headers=headers)
    assert response.status_code == 201, (
        "Expected status code 201, but got a different value"
    )

    stmt = select(OrdersModel)
    result = await db_session.execute(stmt)
    order = result.scalars().first()
    order.status = StatusOrderEnum.PAID
    await db_session.commit()

    movie_id = 1

    response = await client.post(f"/cart/{movie_id}/", headers=headers)
    assert response.status_code == 409, (
        "Expected status code 409, but got a different value"
    )

    expected_detail = {"detail": "This film has already been purchased."}
    assert response.json() == expected_detail, (
        f"Expected {expected_detail}, got {response.json()}"
    )


@pytest.mark.asyncio
async def test_update_price_for_movie_and_create_order(
    client, db_session, seed_database, seed_cart_movies
):
    """
    Verification of the recalculated payment amount prior to order creation
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)
    await seed_cart_movies(headers=headers, count=5)

    stmt = select(MovieModel).limit(5)
    res = await db_session.execute(stmt)
    movie_list = res.scalars().all()
    old_price = 0
    for movie in movie_list:
        old_price += movie.price

    response = await client.get("/cart/", headers=headers)
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )

    stmt = select(MovieModel).where(MovieModel.id == 1)
    result = await db_session.execute(stmt)
    movie = result.scalar_one_or_none()
    movie.price = Decimal(10000)
    await db_session.commit()
    await db_session.refresh(movie)

    stmt = select(MovieModel).limit(5)
    res = await db_session.execute(stmt)
    new_movie_list = res.scalars().all()

    new_price = 0
    for movie in new_movie_list:
        new_price += movie.price

    response = await client.post("/order/", headers=headers)
    assert response.status_code == 201, (
        "Expected status code 201, but got a different value"
    )
    response_data = response.json()
    assert response_data["id"] is not None
    assert response_data["user_id"] is not None
    assert response_data["created_at"] is not None
    assert response_data["status"] == StatusOrderEnum.PENDING.value
    assert Decimal(response_data["total_amount"]) == new_price
    assert new_price != old_price


@pytest.mark.asyncio
async def test_cancel_order(client, db_session, seed_database, seed_cart_movies):
    """
    Order cancellation tests
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)
    await seed_cart_movies(headers=headers, count=5)

    response = await client.post("/order/", headers=headers)
    assert response.status_code == 201, (
        "Expected status code 201, but got a different value"
    )

    order_id = 1

    response = await client.patch(f"/order/{order_id}/cancel/", headers=headers)
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )
    expected_detail = {"message": "order canceled"}
    assert response.json() == expected_detail, (
        f"Expected {expected_detail}, got {response.json()}"
    )
    stmt = select(OrdersModel).where(OrdersModel.id == order_id)
    res = await db_session.execute(stmt)
    order = res.scalar_one_or_none()
    assert order.status == StatusOrderEnum.CANCELED.value


@pytest.mark.asyncio
async def test_cancel_order_not_found(
    client, db_session, seed_database, seed_cart_movies
):
    """
    Attempting to cancel an order that does not exist
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)

    order_id = 1

    response = await client.patch(f"/order/{order_id}/cancel/", headers=headers)
    assert response.status_code == 404, (
        "Expected status code 404, but got a different value"
    )

    expected_detail = {"detail": "Order not found."}
    assert response.json() == expected_detail, (
        f"Expected {expected_detail}, got {response.json()}"
    )


@pytest.mark.asyncio
async def test_detail_order_not_found(
    client, db_session, seed_database, seed_cart_movies
):
    """
    Test: retrieving information for an order that does not exist
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)

    order_id = 1

    response = await client.get(f"/order/{order_id}/", headers=headers)
    assert response.status_code == 404, (
        "Expected status code 404, but got a different value"
    )
    expected_detail = {"detail": "Order not found."}
    assert response.json() == expected_detail, (
        f"Expected {expected_detail}, got {response.json()}"
    )


@pytest.mark.asyncio
async def test_detail_order(client, db_session, seed_database, seed_cart_movies):
    """
    Test for retrieving detailed information about an existing order, including verification of the number of films returned in the response.
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)
    await seed_cart_movies(headers=headers, count=5)

    response = await client.post("/order/", headers=headers)
    assert response.status_code == 201, (
        "Expected status code 201, but got a different value"
    )

    order_id = 1
    response = await client.get(f"/order/{order_id}/", headers=headers)
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )

    response_data = response.json()

    assert response_data["id"] is not None
    assert response_data["user_id"] is not None
    assert response_data["created_at"] is not None
    assert len(response_data["movies"]) == 5, (
        f"was added to the order 5 movies, but got {len(response_data['movies'])}"
    )


@pytest.mark.asyncio
async def test_get_my_orders(client, db_session, seed_database, seed_cart_movies):
    """
    Test for viewing orders created by a specific user
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)
    await seed_cart_movies(headers=headers, count=5)

    response = await client.post("/order/", headers=headers)
    assert response.status_code == 201, (
        "Expected status code 201, but got a different value"
    )

    order_id = 1
    response = await client.patch(f"/order/{order_id}/cancel/", headers=headers)
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )

    await seed_cart_movies(headers=headers, count=5)

    response = await client.post("/order/", headers=headers)
    assert response.status_code == 201, (
        "Expected status code 201, but got a different value"
    )

    response = await client.get("/order/", headers=headers)
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )

    response_data = response.json()

    assert response_data["user_id"] == 1
    assert len(response_data["orders"]) == 2, (
        f"2 orders were created, but via a GET request but got {len(response_data['orders'])}"
    )


@pytest.mark.asyncio
async def test_create_order_for_empty_cart(
    client, db_session, seed_database, seed_cart_movies
):
    """
    Testing order creation from an empty cart
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)

    response = await client.post("/order/", headers=headers)
    assert response.status_code == 404, (
        "Expected status code 404, but got a different value"
    )

    expected_detail = {"detail": "The cart is empty"}
    assert response.json() == expected_detail, (
        f"Expected {expected_detail}, got {response.json()}"
    )


@pytest.mark.asyncio
async def test_dependencies_clear_cart_for_order(
    client, db_session, seed_database, seed_cart_movies
):
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)
    user = await auth.get_user()

    cart = await get_cart_in_current_user(current_user=user, db=db_session)

    with pytest.raises(HTTPException) as exp:
        await clear_cart_db(cart=cart, db=db_session)
    assert exp.value.status_code == 404, (
        "The cart dependencies returns the non-existent cart."
    )
    assert exp.value.detail == "The cart is empty"

    await seed_cart_movies(headers=headers, count=5)

    stmt = select(CartItemModel).where(CartItemModel.cart_id == cart.id)
    result = await db_session.execute(stmt)
    cart_item = result.scalars().all()

    assert cart_item is not None
    assert len(cart_item) == 5

    await clear_cart_db(cart=cart, db=db_session)

    result = await db_session.execute(stmt)
    cart_item = result.scalars().all()

    assert cart_item is not None
    assert len(cart_item) == 0


@pytest.mark.asyncio
async def test_dependencies_get_order_by_id_exp(client, db_session, seed_database):
    auth = AuthTestHelper(client, db_session)
    await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)
    user = await auth.get_user()

    with pytest.raises(HTTPException) as exp:
        await get_order_by_id(order_id=3, db=db_session, current_user=user)
    assert exp.value.status_code == 404, (
        "The order dependencies returns the non-existent order."
    )
    assert exp.value.detail == "Order not found."


@pytest.mark.asyncio
async def test_check_unpaid_order_no_pending_order(client, db_session):
    auth = AuthTestHelper(client, db_session)
    await auth.get_auth_headers(group_name=UserGroupEnum.USER)
    user = await auth.get_user()

    result = await check_unpaid_order(user=user, db=db_session)
    assert result is None


@pytest.mark.asyncio
async def test_dependencies_check_unpaid_order(client, db_session, seed_database):
    auth = AuthTestHelper(client, db_session)
    await auth.get_auth_headers(group_name=UserGroupEnum.USER)
    user = await auth.get_user()

    order = await check_unpaid_order(user=user, db=db_session)
    assert order is None

    stmt = select(MovieModel).limit(2)
    result = await db_session.execute(stmt)
    movies = result.scalars().all()
    assert len(movies) == 2

    old_price_1 = Decimal("10.00")
    old_price_2 = Decimal("20.00")
    movies[0].price = old_price_1
    movies[1].price = old_price_2
    await db_session.commit()

    new_order = OrdersModel(
        user_id=user.id,
        status=StatusOrderEnum.PENDING,
        total_amount=old_price_1 + old_price_2,
    )
    db_session.add(new_order)
    await db_session.flush()

    item_1 = OrderItemModel(
        order_id=new_order.id,
        movie_id=movies[0].id,
        price_at_order=old_price_1,
    )
    item_2 = OrderItemModel(
        order_id=new_order.id,
        movie_id=movies[1].id,
        price_at_order=old_price_2,
    )
    db_session.add_all([item_1, item_2])
    await db_session.commit()

    order_id = new_order.id
    item_1_id = item_1.id

    order = await check_unpaid_order(user=user, db=db_session)
    assert order is not None
    assert order.id == order_id
    assert order.total_amount == Decimal("30.00")

    new_price_1 = Decimal("15.50")
    movies[0].price = new_price_1
    await db_session.commit()

    order = await check_unpaid_order(user=user, db=db_session)
    assert order is not None
    assert order.id == order_id
    assert order.total_amount == new_price_1 + old_price_2

    stmt_item = select(OrderItemModel).where(OrderItemModel.id == item_1_id)
    result_item = await db_session.execute(stmt_item)
    updated_item_1 = result_item.scalar_one()

    assert updated_item_1.price_at_order == new_price_1
