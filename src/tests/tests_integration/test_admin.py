import pytest
from aiohttp import payload
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from database import UserGroupModel
from src.database import (
    CertificationModel,
    DirectorModel,
    GenreModel,
    MovieModel,
    StarModel,
    UserGroupEnum,
    UserModel,
)
from src.dependencies.cart import get_cart_admin
from src.schemas.accounts import UserRoleEnum
from src.tests.service_tests import AuthTestHelper


@pytest.mark.asyncio
async def test_create_movie_and_related_models(client, db_session):
    """
    Test that a new movie is created successfully and related models
    (genres, stars, certification, ) are created if they do not exist.
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)

    movie_data = {
        "name": "New Movie",
        "year": 2025,
        "time": 120,
        "imdb": 4.5,
        "meta_score": 85.5,
        "votes": 1000,
        "description": "An amazing movie.",
        "price": 500.00,
        "gross": 1000000.00,
        "certification": "PG",
        "genres": ["Action", "Adventure"],
        "stars": ["John Doe", "Jane Doe"],
        "directors": ["Christopher Nolan", "Quentin Tarantino"],
    }

    response = await client.post("/admin/movies/", json=movie_data, headers=headers)
    assert response.status_code == 201, (
        f"Expected status code 201, but got {response.status_code}"
    )

    response_data = response.json()
    assert response_data["name"] == movie_data["name"], "Movie name does not match."
    assert response_data["year"] == movie_data["year"], "Movie year does not match."
    assert response_data["meta_score"] == movie_data["meta_score"], (
        "Movie meta_score does not match."
    )
    assert response_data["time"] == movie_data["time"], "Movie time does not match."
    assert response_data["imdb"] == movie_data["imdb"], "Movie imdb does not match."
    assert response_data["votes"] == movie_data["votes"], "Movie votes does not match."
    assert response_data["price"] == movie_data["price"], "Movie price does not match."
    assert response_data["gross"] == movie_data["gross"], "Movie gross does not match."

    for genre_name in movie_data["genres"]:
        stmt = select(GenreModel).where(GenreModel.name == genre_name)
        result = await db_session.execute(stmt)
        genre = result.scalars().first()
        assert genre is not None, f"Genre '{genre_name}' was not created."

    for star_name in movie_data["stars"]:
        stmt = select(StarModel).where(StarModel.name == star_name)
        result = await db_session.execute(stmt)
        star = result.scalars().first()
        assert star is not None, f"Actor '{star_name}' was not created."

    for director_name in movie_data["directors"]:
        stmt = select(DirectorModel).where(DirectorModel.name == director_name)
        result = await db_session.execute(stmt)
        director = result.scalars().first()
        assert director is not None, f"Language '{director_name}' was not created."

    stmt = select(CertificationModel).where(
        CertificationModel.name == movie_data["certification"]
    )
    result = await db_session.execute(stmt)
    director = result.scalars().first()
    assert director is not None, (
        f"Certification: '{movie_data['certification']}' was not created."
    )


@pytest.mark.asyncio
async def test_delete_movie_success(client, db_session, seed_database):
    """
    Test the `/movies/{movie_id}/` endpoint for successful movie deletion.
    """

    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)

    stmt = select(MovieModel).limit(1)
    result = await db_session.execute(stmt)
    movie = result.scalars().first()
    assert movie is not None, "No movies found in the database to delete."

    movie_id = movie.id

    response = await client.delete(f"/admin/movies/{movie_id}/", headers=headers)
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )

    stmt_check = select(MovieModel).where(MovieModel.id == movie_id)
    result_check = await db_session.execute(stmt_check)
    deleted_movie = result_check.scalars().first()
    assert deleted_movie is None, f"Movie with ID {movie_id} was not deleted."


@pytest.mark.asyncio
async def test_delete_movie_not_found(client, db_session):
    """
    Test the `/admin/movies/{movie_id}/` endpoint with a non-existent movie ID.
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)

    non_existent_id = 99999

    response = await client.delete(f"/admin/movies/{non_existent_id}/", headers=headers)
    assert response.status_code == 404, (
        f"Expected status code 404, but got {response.status_code}"
    )

    response_data = response.json()
    expected_detail = "Movie with the given ID was not found."
    assert response_data["detail"] == expected_detail, (
        f"Expected detail message: {expected_detail}, but got: {response_data['detail']}"
    )


@pytest.mark.asyncio
async def test_delete_movie_no_permissions(client, db_session, seed_database):
    """Test the `/admin/movies/{movie_id}/` endpoint with a non-existent permissions."""
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)

    stmt = select(MovieModel).limit(1)
    result = await db_session.execute(stmt)
    movie = result.scalars().first()
    assert movie is not None, "No movies found in the database to delete."

    movie_id = movie.id

    response = await client.delete(f"/admin/movies/{movie_id}/", headers=headers)
    assert response.status_code == 404, (
        f"Expected status code 404, but got {response.status_code}"
    )

    stmt_check = select(MovieModel).where(MovieModel.id == movie_id)
    result_check = await db_session.execute(stmt_check)
    deleted_movie = result_check.scalars().first()
    assert deleted_movie is not None, f"Movie with ID {movie_id} deleted."

@pytest.mark.asyncio
async def test_delete_movie_in_cart_error(client, db_session, seed_database, seed_cart_movies):
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)

    new_user_headers = await auth.get_auth_headers(email="new_user@example.com", group_name=UserGroupEnum.USER)
    new_user = await auth.get_user(email="new_user@example.com")
    await seed_cart_movies(headers=new_user_headers, count=5)
    stmt = select(MovieModel).limit(1)
    result = await db_session.execute(stmt)
    movie = result.scalars().first()
    assert movie is not None, "No movies found in the database to delete."

    movie_id = movie.id

    response = await client.delete(f"/admin/movies/{movie_id}/", headers=headers)
    assert response.status_code == 400, (
        f"Expected status code 400, but got {response.status_code}"
    )

    response_data = response.json()
    expected_detail = {
                "message": (
                    "The film cannot be deleted because it is currently in users' carts. "
                    "If you really want to delete the film, add it to the request 'confirmation = True'."
                ),
                "users": [{"id": new_user.id, "email": new_user.email}]
            }
    assert response_data["detail"] == expected_detail, (
        f"Expected detail message: {expected_detail}, but got: {response_data['detail']}"
    )



@pytest.mark.asyncio
async def test_delete_movie_in_cart_confirmation(client, db_session, seed_database, seed_cart_movies):
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)
    new_user_headers = await auth.get_auth_headers(email="new_user@example.com", group_name=UserGroupEnum.USER)
    await seed_cart_movies(headers=new_user_headers, count=5)
    stmt = select(MovieModel).limit(1)
    result = await db_session.execute(stmt)
    movie = result.scalars().first()
    assert movie is not None, "No movies found in the database to delete."
    movie_id = movie.id

    response = await client.delete(f"/admin/movies/{movie_id}/?confirmation=True", headers=headers)
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )



@pytest.mark.asyncio
async def test_update_movie_success(client, db_session, seed_database):
    """
    Test the `/movies/{movie_id}/` endpoint for successfully updating a movie's details.
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)

    stmt = select(MovieModel).limit(1)
    result = await db_session.execute(stmt)
    movie = result.scalars().first()
    assert movie is not None, "No movies found in the database to update."

    movie_id = movie.id
    update_data = {
        "name": "Updated Movie Name",
        "year": 2000,
    }

    response = await client.patch(
        f"/admin/movies/{movie_id}/", json=update_data, headers=headers
    )
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )

    response_data = response.json()
    assert response_data["detail"] == "Movie updated successfully.", (
        f"Expected detail message: 'Movie updated successfully.', but got: {response_data['detail']}"
    )

    await db_session.rollback()

    stmt_check = select(MovieModel).where(MovieModel.id == movie_id)
    result_check = await db_session.execute(stmt_check)
    updated_movie = result_check.scalars().first()

    assert updated_movie.name == update_data["name"], "Movie name was not updated."
    assert updated_movie.year == update_data["year"], "Movie year was not updated."


@pytest.mark.asyncio
async def test_update_movie_not_permissions(client, db_session, seed_database):
    """
    Test the `/movies/{movie_id}/` endpoint for successfully updating a movie's details.
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)

    stmt = select(MovieModel).limit(1)
    result = await db_session.execute(stmt)
    movie = result.scalars().first()
    assert movie is not None, "No movies found in the database to update."

    movie_id = movie.id
    update_data = {
        "name": "Updated Movie Name",
        "year": 1899,
    }

    response = await client.patch(
        f"/admin/movies/{movie_id}/", json=update_data, headers=headers
    )
    assert response.status_code == 404, (
        f"Expected status code 404, but got {response.status_code}"
    )

    await db_session.rollback()

    stmt_check = select(MovieModel).where(MovieModel.id == movie_id)
    result_check = await db_session.execute(stmt_check)
    updated_movie = result_check.scalars().first()

    assert updated_movie.name != update_data["name"], "Movie name was not updated."
    assert updated_movie.year != update_data["year"], "Movie year was not updated."


@pytest.mark.asyncio
async def test_update_movie_not_found(client, db_session, seed_database):
    """
    Test the `/movies/{movie_id}/` endpoint with a non-existent movie ID.
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)

    non_existent_id = 99999
    update_data = {"name": "Non-existent Movie", "year": 2005}

    response = await client.patch(
        f"/admin/movies/{non_existent_id}/", json=update_data, headers=headers
    )
    assert response.status_code == 404, (
        f"Expected status code 404, but got {response.status_code}"
    )

    response_data = response.json()
    expected_detail = "Movie not found."
    assert response_data["detail"] == expected_detail, (
        f"Expected detail message: {expected_detail}, but got: {response_data['detail']}"
    )


@pytest.mark.asyncio
async def test_change_group_for_user(client, db_session):
    """
    Test the `/admin/group_change/` endpoint for successfully updating a user group for admin user.
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)

    await db_session.rollback()

    new_user = await auth.create_user(
        email="new_user_email@example.com",
        password="StroNGPassword@!!123",
        group_name=UserGroupEnum.USER,
    )

    data = {
        "email": "new_user_email@example.com",
        "role": UserRoleEnum.ADMIN,
    }

    response = await client.post("/admin/group_change/", json=data, headers=headers)
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )

    await db_session.refresh(new_user)

    stmt_check = (
        select(UserModel)
        .where(UserModel.id == new_user.id)
        .options(selectinload(UserModel.group))
    )
    result_check = await db_session.execute(stmt_check)
    new_user_check = result_check.scalar_one_or_none()

    assert data["role"] == new_user_check.group.name, "User role was not updated."


@pytest.mark.asyncio
async def test_change_group_for_user_not_permissions(client, db_session):
    """
    checking permissions for changing a user's group
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)

    new_user = await auth.create_user(
        email="new_user_email@example.com",
        password="StroNGPassword@!!123",
        group_name=UserGroupEnum.USER,
    )

    await db_session.rollback()

    data = {
        "email": "new_user_email@example.com",
        "role": UserRoleEnum.ADMIN,
    }
    await db_session.commit()

    response = await client.post("/admin/group_change/", json=data, headers=headers)
    assert response.status_code == 404, (
        f"Expected status code 404, but got {response.status_code}"
    )

    await db_session.refresh(new_user)

    stmt_check = (
        select(UserModel)
        .where(UserModel.id == new_user.id)
        .options(selectinload(UserModel.group))
    )
    result_check = await db_session.execute(stmt_check)
    new_user_check = result_check.scalars().first()

    assert data["role"] != new_user_check.group, "User role updated."


@pytest.mark.asyncio
async def test_activate_account_using_admin(client, db_session):
    """
    Manual activation of user account activation by an admin
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)

    await db_session.rollback()

    new_user = await auth.create_user(
        email="new_user_email@example.com",
        password="StroNGPassword@!!123",
        group_name=UserGroupEnum.USER,
        is_active=False,
    )

    data = {
        "email": "new_user_email@example.com",
    }

    response = await client.post("/admin/activate_account/", json=data, headers=headers)
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )

    await db_session.refresh(new_user)

    stmt_check = select(UserModel).where(UserModel.id == new_user.id)
    result_check = await db_session.execute(stmt_check)
    new_user_check = result_check.scalar_one_or_none()

    assert new_user_check.is_active, "The user was not activated by an admin."


@pytest.mark.asyncio
async def test_activate_account_using_user_not_permission(client, db_session):
    """
    checking restrictions on manual activation if the user lacks the necessary permissions
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)

    new_user = await auth.create_user(
        email="new_user_email@example.com",
        password="StroNGPassword@!!123",
        group_name=UserGroupEnum.USER,
        is_active=False,
    )

    data = {
        "email": "new_user_email@example.com",
    }

    response = await client.post("/admin/activate_account/", json=data, headers=headers)
    assert response.status_code == 404, (
        f"Expected status code 404, but got {response.status_code}"
    )

    await db_session.refresh(new_user)

    stmt_check = select(UserModel).where(UserModel.id == new_user.id)
    result_check = await db_session.execute(stmt_check)
    new_user_check = result_check.scalar_one_or_none()

    assert not new_user_check.is_active, "The user was activated by an user."


@pytest.mark.asyncio
async def test_get_cart_for_user(client, db_session, seed_cart_movies):
    """
    verifying restrictions on a regular user's ability to retrieve other users' shopping carts
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.USER)

    headers_user_two = await auth.get_auth_headers(
        email="new_test_user@example.com",
        password="Password123@@!!ABC",
        group_name=UserGroupEnum.USER,
    )
    await seed_cart_movies(headers=headers_user_two, count=5)
    user_id = 2

    response = await client.get(f"/admin/cart/{user_id}/", headers=headers)
    assert response.status_code == 404, (
        f"Expected status code 404, but got {response.status_code}"
    )

    response_data = response.json()
    expected_detail = "insufficient permissions for these actions"
    assert response_data["detail"] == expected_detail, (
        f"Expected detail message: {expected_detail}, but got: {response_data['detail']}"
    )

    user_id = 5

    response = await client.get(f"/admin/cart/{user_id}/", headers=headers)
    assert response.status_code == 404, (
        f"Expected status code 404, but got {response.status_code}"
    )

    response_data = response.json()
    expected_detail = "insufficient permissions for these actions"
    assert response_data["detail"] == expected_detail, (
        f"Expected detail message: {expected_detail}, but got: {response_data['detail']}"
    )


@pytest.mark.asyncio
async def test_get_cart_for_admin(client, db_session, seed_cart_movies):
    """
    checking other users' shopping carts (for admin)
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)

    user_id = 5

    response = await client.get(f"/admin/cart/{user_id}/", headers=headers)
    assert response.status_code == 404, (
        f"Expected status code 404, but got {response.status_code}"
    )

    response_data = response.json()
    expected_detail = "Cart or user not found"
    assert response_data["detail"] == expected_detail, (
        f"Expected detail message: {expected_detail}, but got: {response_data['detail']}"
    )

    headers_user_two = await auth.get_auth_headers(
        email="new_test_user@example.com",
        password="Password123@@!!ABC",
        group_name=UserGroupEnum.USER,
    )

    await seed_cart_movies(headers=headers_user_two, count=5)

    user_id = 2

    response = await client.get(f"/admin/cart/{user_id}/", headers=headers)
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )

    response_data = response.json()
    assert response_data["cart_id"] is not None
    assert len(response_data["movies"]) == 5


@pytest.mark.asyncio
async def test_get_order_for_user_admin(client, db_session, seed_cart_movies):
    """
    A test for retrieving orders belonging to other users, as well as a check to ensure that regular users are prohibited from accessing such orders.
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)

    headers_user_two = await auth.get_auth_headers(
        email="new_test_user@example.com",
        password="Password123@@!!ABC",
        group_name=UserGroupEnum.USER,
    )

    await seed_cart_movies(headers=headers_user_two, count=5)

    response = await client.post("/order/", headers=headers_user_two)
    assert response.status_code == 201, (
        "Expected status code 201, but got a different value"
    )

    response = await client.get("/admin/orders/", headers=headers_user_two)
    assert response.status_code == 404, (
        f"Expected status code 404, but got {response.status_code}"
    )

    response_data = response.json()
    expected_detail = "insufficient permissions for these actions"
    assert response_data["detail"] == expected_detail, (
        f"Expected detail message: {expected_detail}, but got: {response_data['detail']}"
    )

    response = await client.get("/admin/orders/", headers=headers)
    response_data = response.json()

    assert response_data["total"] == 1
    assert len(response_data["orders"]) == 1, (
        f"2 orders were created, but via a GET request but got {len(response_data['orders'])}"
    )


@pytest.mark.asyncio
async def test_dependencies_get_cart_for_admin_exception(
    client, db_session, seed_cart_movies
):
    auth = AuthTestHelper(client, db_session)
    await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)

    with pytest.raises(HTTPException) as exp:
        await get_cart_admin(user_id=5, db=db_session)
    assert exp.value.status_code == 404, (
        "The admin router returns the cart of a non-existent user."
    )
    assert exp.value.detail == "Cart or user not found"

    headers = await auth.get_auth_headers(
        email="new_test_user@example.com",
        password="Password123@@!!ABC",
    )
    await seed_cart_movies(headers=headers, count=5)

    user = await auth.get_user(email="new_test_user@example.com")

    cart = await get_cart_admin(user_id=user.id, db=db_session)
    assert cart is not None, (
        "The admin router does not return the cart for an existing user."
    )
    assert cart.user_id == user.id
    assert len(cart.cart_items) == 5

@pytest.mark.asyncio
async def test_create_movie_except_duplicate(client, db_session):
    """
    A test for creating a film that already exists
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)

    movie_data = {
        "name": "New Movie",
        "year": 2025,
        "time": 120,
        "imdb": 4.5,
        "meta_score": 85.5,
        "votes": 1000,
        "description": "An amazing movie.",
        "price": 500.00,
        "gross": 1000000.00,
        "certification": "PG",
        "genres": ["Action", "Adventure"],
        "stars": ["John Doe", "Jane Doe"],
        "directors": ["Christopher Nolan", "Quentin Tarantino"],
    }

    response = await client.post("/admin/movies/", json=movie_data, headers=headers)
    assert response.status_code == 201, (
        f"Expected status code 201, but got {response.status_code}"
    )

    response = await client.post("/admin/movies/", json=movie_data, headers=headers)
    assert response.status_code == 409, (
        f"Expected status code 409, but got {response.status_code}"
    )

    response_data = response.json()
    expected_detail = (f"A movie with the name '{movie_data["name"]}', "
                       f"release date '{movie_data["year"]}', "
                       f"and {movie_data["time"]} minute already exists.")
    assert response_data["detail"] == expected_detail, (
        f"Expected detail message: {expected_detail}, but got: {response_data['detail']}"
    )

@pytest.mark.asyncio
async def test_change_group_for_user_exceptions(client, db_session):
    """
    Test the `/admin/group_change/` endpoint for exceptions updating a user group for admin user.
    """
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)

    await db_session.rollback()

    new_user = await auth.create_user(
        email="new_user_email@example.com",
        password="StroNGPassword@!!123",
        group_name=UserGroupEnum.USER,
    )

    data_excp = {
        "email": "not_user_email@example.com",
        "role": UserRoleEnum.ADMIN,
    }


    response = await client.post("/admin/group_change/", json=data_excp, headers=headers)
    assert response.status_code == 404, (
        f"Expected status code 404, but got {response.status_code}"
    )

    response_data = response.json()
    expected_detail = "User not found"
    assert response_data["detail"] == expected_detail, (
        f"Expected detail message: {expected_detail}, but got: {response_data['detail']}"
    )

    data = {
        "email": "new_user_email@example.com",
        "role": UserRoleEnum.ADMIN,
    }

    new_user.is_active = False
    await db_session.commit()
    response = await client.post("/admin/group_change/", json=data, headers=headers)
    assert response.status_code == 400, (
        f"Expected status code 400, but got {response.status_code}"
    )

    response_data = response.json()
    expected_detail = "This account has not been activated."
    assert response_data["detail"] == expected_detail, (
        f"Expected detail message: {expected_detail}, but got: {response_data['detail']}"
    )

    new_user.is_active = True
    await db_session.commit()

    stmt = select(UserGroupModel).where(UserGroupModel.name == UserGroupEnum.MODERATOR)
    res = await db_session.execute(stmt)
    admin_role_ib_db = res.scalar()

    await db_session.delete(admin_role_ib_db)
    await db_session.commit()

    data_group_not_found = {
        "email": "new_user_email@example.com",
        "role": UserRoleEnum.MODERATOR,
    }

    response = await client.post("/admin/group_change/", json=data_group_not_found, headers=headers)
    assert response.status_code == 400, (
        f"Expected status code 400, but got {response.status_code}"
    )

    response_data = response.json()
    expected_detail = "Specified group not found."
    assert response_data["detail"] == expected_detail, (
        f"Expected detail message: {expected_detail}, but got: {response_data['detail']}"
    )

@pytest.mark.asyncio
async def test_create_genre_and_excep(client, db_session, seed_database):
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)
    payload = {
        "name": "New Genre",
    }
    response = await client.post("/admin/genres/", headers=headers, params=payload)
    assert response.status_code == 201, (
        f"Expected status code 201, but got {response.status_code}"
    )
    response_data = response.json()
    expected_detail = "Genre successfully added"
    assert response_data["message"] == expected_detail, (
        f"Expected detail message: {expected_detail}, but got: {response_data['detail']}"
    )

    response = await client.post("/admin/genres/", headers=headers, params=payload)
    assert response.status_code == 409, (
        f"Expected status code 409, but got {response.status_code}"
    )
    response_data = response.json()
    expected_detail = "Such an genre already exists"
    assert response_data["detail"] == expected_detail, (
        f"Expected detail message: {expected_detail}, but got: {response_data['message']}"
    )



@pytest.mark.asyncio
async def test_create_stars_and_excep(client, db_session, seed_database):
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)
    payload = {
        "name": "new star",
    }
    response = await client.post("/admin/stars/", headers=headers, params=payload)
    assert response.status_code == 201, (
        f"Expected status code 201, but got {response.status_code}"
    )
    response_data = response.json()
    expected_detail = "Star successfully added"
    assert response_data["message"] == expected_detail, (
        f"Expected detail message: {expected_detail}, but got: {response_data['message']}"
    )

    response = await client.post("/admin/stars/", headers=headers, params=payload)
    assert response.status_code == 409, (
        f"Expected status code 409, but got {response.status_code}"
    )
    response_data = response.json()
    expected_detail = "Such an star already exists"
    assert response_data["detail"] == expected_detail, (
        f"Expected detail message: {expected_detail}, but got: {response_data['detail']}"
    )


@pytest.mark.asyncio
async def test_delete_movie_stars_with_movies(client, db_session):
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)

    star_a = StarModel(name="Actor A")
    star_b = StarModel(name="Actor B")
    star_c = StarModel(name="Actor C")
    cert = CertificationModel(name="PG-13")
    db_session.add(cert)
    await db_session.flush()

    movie_1 = MovieModel(
        name="Movie 1",
        year=2024,
        time=120,
        imdb=8.0,
        gross=5,
        votes=100,
        price=9.99,
        meta_score=2,
        description="New movie",
        certification=cert,
        stars=[star_a, star_b],
    )
    movie_2 = MovieModel(
        name="Movie 2",
        year=2025,
        time=110,
        imdb=7.5,
        gross=5,
        votes=50,
        price=7.99,
        meta_score=2,
        description="New movie",
        certification=cert,
        stars=[star_a],
    )

    db_session.add_all([star_a, star_b, star_c, movie_1, movie_2])
    await db_session.commit()

    response = await client.get("/movies/stars/")
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )
    assert response.json() == {
        "Actor A": 2,
        "Actor B": 1,
        "Actor C": 0,
    }, (
        f"expected a dictionary with 3 elements, but received {response.json()}"
    )

    payload = {"star_id": "2"}

    response = await client.delete("/admin/stars/", headers=headers, params=payload)
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )

    response = await client.get("/movies/stars/")
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )
    assert response.json() == {
        "Actor A": 2,
        "Actor C": 0,
    }, (
        f"expected a dictionary with 2 elements, but received {response.json()}"
    )

    response = await client.delete("/admin/stars/", headers=headers, params=payload)
    assert response.status_code == 404, (
        f"Expected status code 404, but got {response.status_code}"
    )

    response_data = response.json()

    expected_detail = "Star not found"
    assert response_data["detail"] == expected_detail, (
        f"Expected detail message: {expected_detail}, but got: {response_data['detail']}"
    )

    response = await client.get("/movies/stars/")
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )
    assert response.json() == {
        "Actor A": 2,
        "Actor C": 0,
    }, (
        f"expected a dictionary with 2 elements, but received {response.json()}"
    )


@pytest.mark.asyncio
async def test_update_star(client, db_session):
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)

    star_a = StarModel(name="Actor A")
    star_b = StarModel(name="Actor B")
    star_c = StarModel(name="Actor C")

    db_session.add_all([star_a, star_b, star_c])
    await db_session.commit()

    response = await client.get("/movies/stars/")
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )
    assert response.json() == {
        "Actor A": 0,
        "Actor B": 0,
        "Actor C": 0,
    }, (
        f"expected a dictionary with 3 elements, but received {response.json()}"
    )

    payload_param= {"star_id": "1"}
    payload = {"new_name": "new name"}

    response = await client.patch("/admin/stars/", headers=headers, params=payload_param, json=payload)
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )

    response = await client.get("/movies/stars/")
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )

    assert response.json() == {
        "New Name": 0,
        "Actor B": 0,
        "Actor C": 0,
    }

    payload_param = {"star_name": "new"}
    payload = {"new_name": "Star"}

    response = await client.patch("/admin/stars/", headers=headers, params=payload_param, json=payload)
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )
    response = await client.get("/movies/stars/")
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )

    assert response.json() == {
        "Star": 0,
        "Actor B": 0,
        "Actor C": 0,
    }

    star_id = 2
    payload = {"new_name": "new star"}

    response = await client.put(f"/admin/stars/{star_id}/", headers=headers, json=payload)
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )

    response = await client.get("/movies/stars/")
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )

    assert response.json() == {
        "Star": 0,
        "New Star": 0,
        "Actor C": 0,
    }

@pytest.mark.asyncio
async def test_update_genre(client, db_session):
    auth = AuthTestHelper(client, db_session)
    headers = await auth.get_auth_headers(group_name=UserGroupEnum.ADMIN)

    genre_a = GenreModel(name="Genre A")
    genre_b = GenreModel(name="Genre B")
    genre_c = GenreModel(name="Genre C")

    db_session.add_all([genre_a, genre_b, genre_c])
    await db_session.commit()

    response = await client.get("/movies/genres/")
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )
    assert response.json() == {
        "Genre A": 0,
        "Genre B": 0,
        "Genre C": 0,
    }, (
        f"expected a dictionary with 3 elements, but received {response.json()}"
    )

    payload_param_id= {"genre_id": "1"}
    payload = {"new_name": "new name"}

    response = await client.patch("/admin/genres/", headers=headers, params=payload_param_id, json=payload)
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )

    response = await client.get("/movies/genres/")
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )

    assert response.json() == {
        "New name": 0,
        "Genre B": 0,
        "Genre C": 0,
    }

    payload_param = {"genre_name": "new"}
    payload = {"new_name": "new name for genre"}

    response = await client.patch("/admin/genres/", headers=headers, params=payload_param, json=payload)
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )
    response = await client.get("/movies/genres/")
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )

    assert response.json() == {
        "New name for genre": 0,
        "Genre B": 0,
        "Genre C": 0,
    }

    genre_id = 2
    payload = {"new_name": "new genre"}

    response = await client.put(f"/admin/genres/{genre_id}/", headers=headers, json=payload)
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )

    response = await client.get("/movies/genres/")
    assert response.status_code == 200, (
        f"Expected status code 200, but got {response.status_code}"
    )

    assert response.json() == {
        "New name for genre": 0,
        "New genre": 0,
        "Genre C": 0,
    }




