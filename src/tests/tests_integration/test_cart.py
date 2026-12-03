import pytest
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from src.database import UserGroupEnum, UserModel
from src.database.models.cart import CartItemModel, CartModel
from src.dependencies.cart import get_cart_in_current_user
from src.tests.service_tests import AuthTestHelper


@pytest.mark.asyncio
async def test_get_cart_empty(client, db_session, seed_cart_movies):
    """
    Check for the creation of a shopping cart: if it hasn't been created yet but the user wants to see its contents, an empty cart is returned.
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)
    user = await auth.get_user()
    stmt = select(CartModel).where(CartModel.user_id == user.id)
    ex = await db_session.execute(stmt)
    result = ex.scalar_one_or_none()
    assert result is None
    response = await client.get("/cart/", headers=headers)
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )

    stmt = select(CartModel).where(CartModel.user_id == user.id)
    ex = await db_session.execute(stmt)
    result = ex.scalar_one_or_none()

    assert result is not None
    response_data = response.json()
    assert response_data["cart_id"] is not None
    assert len(response_data["movies"]) == 0


@pytest.mark.asyncio
async def test_add_movie_in_cart(client, db_session, seed_database, seed_cart_movies):
    """
    testing the addition of movies to the cart, verifying the number of movies added
    Steps:
    - User registration using a helper class
    - Retrieving a header using a helper class
    - Checking what we get along the way /cart/ for get endpoint
    - checking the number of films that have been added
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


@pytest.mark.asyncio
async def test_delete_movie_from_cart(
    client, db_session, seed_database, seed_cart_movies
):
    """
    Verifying the removal of a film from the shopping cart
    Steps:
    - User registration using a helper class
    - Retrieving a header using a helper class
    - Checking what we get along the way /cart/ for get endpoint
    - Checking the number of films that have been added
    - removing an item from the shopping cart
    - verifying the message returned by the delete endpoint
    - checking the number of films in the cart
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)

    list_movie = await seed_cart_movies(headers=headers, count=5)

    response = await client.get("/cart/", headers=headers)
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )

    response_data = response.json()

    assert len(response_data["movies"]) == 5, (
        "Expected 5 movies in the response, but got a different count"
    )

    response = await client.delete(f"/cart/{list_movie[0]}/", headers=headers)
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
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

    assert len(user_cart.cart.cart_items) == 4, (
        "Expected 4 movies in the response, but got a different count"
    )

    expected_detail = {"message": "movie removed from cart"}
    assert response.json() == expected_detail, (
        f"Expected {expected_detail}, got {response.json()}"
    )


@pytest.mark.asyncio
async def test_clear_cart(client, db_session, seed_database, seed_cart_movies):
    """
    Full Recycle Bin cleanup test
    Steps:
    - User registration using a helper class
    - Retrieving a header using a helper class
    - Checking what we get along the way /cart/ for delete endpoint
    - Verifying the message returned by the endpoint after deletion
    - Verifying that no movies remain in the shopping cart
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)
    await seed_cart_movies(headers=headers, count=5)

    response = await client.delete("/cart/", headers=headers)
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )
    expected_detail = {"message": "item removed from cart"}
    assert response.json() == expected_detail, (
        f"Expected {expected_detail}, got {response.json()}"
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
        "Expected 0 movies in the response, but got a different count"
    )


@pytest.mark.asyncio
async def test_exceptions_cart(client, db_session, seed_cart_movies, seed_database):
    """
    Checking for errors that may occur in cart endpoints
    - Verify that the endpoint returns a 404 error if the movie does not exist
    - Verifying the addition of a film to the cart when it is already there
    - Checking the messages returned by these endpoints in the event of errors
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)

    movie_id = 1000

    response = await client.post(f"/cart/{movie_id}/", headers=headers)
    assert response.status_code == 404, (
        f"Expected status code 404 when adding movie {movie_id}, got {response.status_code}"
    )
    expected_detail = {"detail": "Movie not found."}
    assert response.json() == expected_detail, (
        f"Expected {expected_detail}, got {response.json()}"
    )

    response = await client.delete(f"/cart/{movie_id}/", headers=headers)
    assert response.status_code == 404, (
        f"Expected status code 404 when adding movie {movie_id}, got {response.status_code}"
    )
    expected_detail = {"detail": "Movie not found."}
    assert response.json() == expected_detail, (
        f"Expected {expected_detail}, got {response.json()}"
    )

    conflict_movie_id = 1

    response_one = await client.post(f"/cart/{conflict_movie_id}/", headers=headers)
    assert response_one.status_code == 200, (
        "Expected status code 200, but got a different value"
    )
    response_two = await client.post(f"/cart/{conflict_movie_id}/", headers=headers)
    assert response_two.status_code == 409, (
        f"Expected status code 409 when adding movie {movie_id}, got {response_two.status_code}"
    )

    expected_detail = {"detail": "This movie is already in the cart."}
    assert response_two.json() == expected_detail, (
        f"Expected {expected_detail}, got {response_two.json()}"
    )


@pytest.mark.asyncio
async def test_clear_cart_for_empty_cart(
    client, db_session, seed_database, seed_cart_movies
):
    """
    Checks for an error when emptying the trash if it is already empty
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)

    response = await client.delete("/cart/", headers=headers)
    assert response.status_code == 404, (
        "Expected status code 404, but got a different value"
    )

    expected_detail = {"detail": "The cart is empty"}
    assert response.json() == expected_detail, (
        f"Expected {expected_detail}, got {response.json()}"
    )


@pytest.mark.asyncio
async def test_get_cart(client, db_session, seed_cart_movies):
    """
    Verification of retrieving a cart containing 5 films, and verification of the number of films in the cart
    For '/cart/' get endpoint
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)
    await seed_cart_movies(headers=headers, count=5)

    response = await client.get("/cart/", headers=headers)
    assert response.status_code == 200, (
        "Expected status code 200, but got a different value"
    )

    response_data = response.json()

    assert response_data["cart_id"] is not None
    assert response_data["movies"] is not None
    assert len(response_data["movies"]) == 5


@pytest.mark.asyncio
async def test_dependencies_get_cart(client, db_session, seed_cart_movies):
    auth = AuthTestHelper(client, db_session)
    await auth.get_auth_headers(group_name=UserGroupEnum.USER)
    user = await auth.get_user()
    cart = await get_cart_in_current_user(current_user=user, db=db_session)
    assert cart is not None, (
        "dependence get_cart_in_current_user does not return the current user's cart"
    )
