from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload
from starlette import status

from src.database import get_db
from src.database.models.accounts import UserGroupModel, UserModel
from src.database.models.cart import CartItemModel, CartModel
from src.database.models.movies import (
    CertificationModel,
    DirectorModel,
    GenreModel,
    MovieModel,
    StarModel,
)
from src.database.models.order import OrderItemModel, OrdersModel, StatusOrderEnum
from src.database.models.payments import PaymentsModel, StatusPaymentsEnum
from src.dependencies.cart import get_cart_admin
from src.dependencies.movies import get_movie_or_404, get_or_create
from src.dependencies.user import get_admin_user_group
from src.schemas.accounts import (
    ActivateAccountRequestSchema,
    ChangeGroupSchema,
    MessageResponseSchema,
)
from src.schemas.admin import AdminOrderDetailSchema
from src.schemas.cart import CartListResponseSchema
from src.schemas.movies import (
    GenreUpdateRequestSchema,
    GenreUpdateResponseSchema,
    MovieCreateRequestSchema,
    MovieDetailResponseSchema,
    MovieListSchema,
    MovieUpdateSchema,
    StarUpdateRequestSchema,
    StarUpdateResponseSchema,
)
from src.schemas.order import OrderSchema
from src.schemas.payments import PaymentListsSchema, PaymentsSchema

router = APIRouter(
    prefix="/admin", tags=["Admin Panel"], dependencies=[Depends(get_admin_user_group)]
)


@router.post(
    "/movies/",
    response_model=MovieDetailResponseSchema,
    summary="Create Movie",
    description="Create a movie. Certification, genres, stars and directors are created if missing.",
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"description": "Unauthorized - Missing or invalid access token."},
        404: {"description": "insufficient permissions for these actions"},
        409: {
            "description": "Conflict - A movie with the same name, year and duration already exists.",
            "content": {
                "application/json": {
                    "example": {
                        "detail": "A movie with the name 'Inception', release date '2010', and 148 minute already exists."
                    }
                }
            },
        },
        400: {
            "description": "Bad Request - The movie could not be created (error text in `detail`)."
        },
    },
)
async def create_movie(
    movie_data: MovieCreateRequestSchema,
    db: AsyncSession = Depends(get_db),
):
    movie_stmt = select(MovieModel).where(
        (MovieModel.name == movie_data.name),
        (MovieModel.year == movie_data.year),
        (MovieModel.time == movie_data.time),
    )
    result = await db.execute(movie_stmt)
    duplicate = result.scalar()
    if duplicate:
        raise HTTPException(
            status_code=409,
            detail=(
                f"A movie with the name '{movie_data.name}', release date "
                f"'{movie_data.year}', and {movie_data.time} minute already exists."
            ),
        )

    certification = await get_or_create(
        db, CertificationModel, movie_data.certification
    )

    genres = [
        await get_or_create(db, GenreModel, name) for name in movie_data.genres
    ]
    stars = [await get_or_create(db, StarModel, name) for name in movie_data.stars]
    directors = [
        await get_or_create(db, DirectorModel, name)
        for name in movie_data.directors
    ]

    movie = MovieModel(
        name=movie_data.name,
        year=movie_data.year,
        time=movie_data.time,
        imdb=movie_data.imdb,
        votes=movie_data.votes,
        meta_score=movie_data.meta_score,
        gross=movie_data.gross,
        description=movie_data.description,
        price=movie_data.price,
        certification=certification,
        genres=genres,
        stars=stars,
        directors=directors,
    )
    db.add(movie)
    await db.commit()
    await db.refresh(movie, ["genres", "stars", "directors"])
    return MovieDetailResponseSchema.model_validate(movie)


@router.delete(
    "/movies/{movie_id}/",
    summary="Delete Movie",
    description="Delete a movie unless it belongs to an order with status PENDING or PAID.",
    status_code=status.HTTP_200_OK,
    responses={
        401: {"description": "Unauthorized - Missing or invalid access token."},
        404: {
            "description": "Not Found - Movie does not exist.",
            "content": {
                "application/json": {
                    "example": {"detail": "Movie with the given ID was not found."}
                }
            },
        },
        400: {
            "description": "Bad Request - Movie is part of an active order or in user carts.",
            "content": {
                "application/json": {
                    "example": {
                        "detail": "The film cannot be deleted because it is part of an order with a status of 'PAID'."
                    }
                }
            },
        },
    },
)
async def delete_movie(
    movie_id: int,
    confirmation: bool = False,
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(MovieModel)
        .where(MovieModel.id == movie_id)
        .options(
            selectinload(MovieModel.order_items).selectinload(OrderItemModel.order)
        )
    )
    result = await db.execute(stmt)
    movie = result.scalar_one_or_none()

    if not movie:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Movie with the given ID was not found.",
        )

    for item in movie.order_items:
        order = item.order
        if order and order.status in (StatusOrderEnum.PENDING, StatusOrderEnum.PAID):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"The film cannot be deleted because it is part of an order with a status of '{order.status.name}'.",
            )

    stmt = (
        select(CartItemModel)
        .where(CartItemModel.movie_id == movie.id)
        .options(selectinload(CartItemModel.cart).selectinload(CartModel.user))
    )
    result = await db.execute(stmt)
    cart_items = result.scalars().all()

    users_in_cart = []
    seen_user_id = set()

    for item in cart_items:
        user = item.cart.user if item.cart else None
        if user and user.id not in seen_user_id:
            seen_user_id.add(user.id)
            users_in_cart.append({"id": user.id, "email": user.email})

    if users_in_cart and not confirmation:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "message": (
                    "The film cannot be deleted because it is currently in users' carts. "
                    "If you really want to delete the film, add it to the request 'confirmation = True'."
                ),
                "users": users_in_cart,
            },
        )

    await db.delete(movie)
    await db.commit()

    return {"detail": "Movie deleted successfully."}

@router.patch(
    "/movies/{movie_id}/",
    summary="Update Movie",
    description="Partially update a movie. Only the fields that are sent are changed.",
    status_code=status.HTTP_200_OK,
    responses={
        401: {"description": "Unauthorized - Missing or invalid access token."},
        404: {"description": "Not Found - Movie does not exist."},
        400: {
            "description": "Bad Request - Invalid input data.",
            "content": {
                "application/json": {"example": {"detail": "Invalid input data."}}
            },
        },
    },
)
async def update_movie(
    movie_data: MovieUpdateSchema,
    movie: MovieModel = Depends(get_movie_or_404),
    db: AsyncSession = Depends(get_db),
):

    for field, value in movie_data.model_dump(exclude_unset=True).items():
        setattr(movie, field, value)

    try:
        await db.commit()
        await db.refresh(movie)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=400, detail="Invalid input data.")

    return {"detail": "Movie updated successfully."}


@router.post(
    "/activate_account/",
    response_model=MessageResponseSchema,
    summary="Activate User Account",
    description="Activate a user's account by email, without an activation token.",
    status_code=status.HTTP_200_OK,
    responses={
        401: {"description": "Unauthorized - Missing or invalid access token."},
        404: {
            "description": "Not Found - User does not exist.",
            "content": {"application/json": {"example": {"detail": "User not found"}}},
        },
        400: {
            "description": "Bad Request - Account is already active.",
            "content": {
                "application/json": {
                    "example": {"detail": "This account is already activated."}
                }
            },
        },
    },
)
async def activate_account(
    email: ActivateAccountRequestSchema,
    db: AsyncSession = Depends(get_db),
):
    stmt = select(UserModel).filter_by(email=email.email)
    result = await db.execute(stmt)
    user = result.scalars().first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    if user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This account is already activated.",
        )
    user.is_active = True
    await db.commit()
    return MessageResponseSchema(message="Activated successfully.")


@router.post(
    "/group_change/",
    response_model=MessageResponseSchema,
    summary="Change User Group",
    description="Move an active user to another group (role).",
    status_code=status.HTTP_200_OK,
    responses={
        401: {"description": "Unauthorized - Missing or invalid access token."},
        404: {
            "description": "Not Found - User does not exist.",
            "content": {"application/json": {"example": {"detail": "User not found"}}},
        },
        400: {
            "description": "Bad Request - Account is not active or the group does not exist.",
            "content": {
                "application/json": {
                    "examples": {
                        "not_active": {
                            "summary": "Inactive account",
                            "value": {"detail": "This account has not been activated."},
                        },
                        "no_group": {
                            "summary": "Unknown group",
                            "value": {"detail": "Specified group not found."},
                        },
                    }
                }
            },
        },
    },
)
async def group_change(
    data: ChangeGroupSchema,
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(UserModel)
        .where(UserModel.email == data.email)
        .options(joinedload(UserModel.group))
    )
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This account has not been activated.",
        )

    stmt_group = select(UserGroupModel).filter_by(name=data.role)
    group_result = await db.execute(stmt_group)
    group_obj = group_result.scalar_one_or_none()

    if not group_obj:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Specified group not found.",
        )
    user.group = group_obj

    await db.commit()
    return MessageResponseSchema(message="Changed successfully.")


@router.get(
    "/cart/{user_id}/",
    response_model=CartListResponseSchema,
    summary="Get User Cart",
    description="Return the cart of any user.",
    status_code=status.HTTP_200_OK,
    responses={
        401: {"description": "Unauthorized - Missing or invalid access token."},
        403: {"description": "Forbidden - Admin permissions required."},
        404: {"description": "Not Found - Cart or user does not exist."},
    },
)
async def get_cart_for_admin(
    user_id: int,
    cart: CartModel = Depends(get_cart_admin),
    current_user: UserModel = Depends(get_admin_user_group),
    db: AsyncSession = Depends(get_db),
):
    movie_list = [
        MovieListSchema.model_validate(item.movie) for item in cart.cart_items
    ]
    return CartListResponseSchema(
        cart_id=cart.id,
        movies=movie_list,
    )


@router.get(
    "/orders/",
    response_model=AdminOrderDetailSchema,
    summary="List Orders",
    description="List all orders, optionally filtered by `status_order` and `user_id`. Sorted by creation date.",
    status_code=status.HTTP_200_OK,
    responses={
        401: {"description": "Unauthorized - Missing or invalid access token."},
        403: {"description": "Forbidden - Admin permissions required."},
        400: {
            "description": "Bad Request - The user from `user_id` does not exist.",
            "content": {"application/json": {"example": {"detail": "User not found"}}},
        },
    },
)
async def get_orders_user(
    status_order: StatusOrderEnum | None = None,
    user_id: int | None = None,
    db: AsyncSession = Depends(get_db),
):
    stmt = select(OrdersModel)
    if status_order:
        stmt = stmt.where(OrdersModel.status == status_order)
    if user_id:
        stmt_user = select(UserModel).where(UserModel.id == user_id)
        res = await db.execute(stmt_user)
        user = res.scalar_one_or_none()
        if not user:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User not found",
            )
        stmt = stmt.where(OrdersModel.user_id == user_id)
    stmt = stmt.order_by(OrdersModel.created_at)

    result = await db.execute(stmt)
    orders = result.scalars().all()

    order_list = [OrderSchema.model_validate(order) for order in orders]

    return AdminOrderDetailSchema(
        total=len(order_list),
        orders=order_list,
    )


@router.get(
    "/payments/",
    response_model=PaymentListsSchema,
    summary="List payments",
    description="List all payments, optionally filtered by `StatusPaymentsEnum`",
    status_code=status.HTTP_200_OK,
    responses={
        401: {"description": "Unauthorized - Missing or invalid access token."},
        404: {"description": "insufficient permissions for these actions"},
    },
)
async def get_all_payments(
    status: StatusPaymentsEnum | None = None,
    db: AsyncSession = Depends(get_db),
):
    stmt = select(PaymentsModel)
    if status:
        stmt = stmt.where(PaymentsModel.status == status)
    stmt = stmt.order_by(PaymentsModel.created_at)
    result = await db.execute(stmt)
    payments = result.scalars().all()
    payments_list = [PaymentsSchema.model_validate(payment) for payment in payments]
    return PaymentListsSchema(payments=payments_list)

@router.post("/stars/", status_code=status.HTTP_201_CREATED, response_model=MessageResponseSchema,
            summary="Add star to movie",
            description="Add star to movie",
            responses={
        401: {"description": "Unauthorized - Missing or invalid access token."},
        403: {"description": "Forbidden - Admin permissions required."},
        409: {"description": "Condlict - Such an star already exists"}}

)
async def add_star(name: str, db: AsyncSession = Depends(get_db)):
    name = name.strip().capitalize()
    stmt = select(StarModel).where(StarModel.name == name)
    result = await db.execute(stmt)
    instance = result.scalars().first()
    if instance:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Such an star already exists",
        )
    await get_or_create(db, StarModel, name)
    await db.commit()
    return {"message": "Star successfully added"}

@router.post("/genres/",
            status_code=status.HTTP_201_CREATED,
            response_model=MessageResponseSchema,
            summary="Add genre to movie",
            description="Add genre to movie",
            responses={
        401: {"description": "Unauthorized - Missing or invalid access token."},
        403: {"description": "Forbidden - Admin permissions required."},
        409: {"description": "Condlict - Such an genre already exists"}}
             )
async def add_genre(
        name: str,
        db: AsyncSession = Depends(get_db),
):
    name = name.strip().capitalize()
    stmt = select(GenreModel).where(GenreModel.name == name)
    result = await db.execute(stmt)
    instance = result.scalars().first()
    if instance:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Such an genre already exists",
        )
    await get_or_create(db, GenreModel, name)
    await db.commit()
    return {"message": "Genre successfully added"}

@router.delete(
    "/genres/",
    status_code=status.HTTP_200_OK,
    response_model=MessageResponseSchema,
    summary="Remove genre",
    description="Remove a genre using either `genre_id` or `name`.",
    responses={
        401: {"description": "Unauthorized - Missing or invalid access token."},
        403: {"description": "Forbidden - Admin permissions required."},
        404: {"description": "Genre not found"},
        409: {"description": "Genre is the only genre for one or more movies"},
    },
)
async def remove_genre(
    genre_id: int | None = None,
    name: str | None = None,
    db: AsyncSession = Depends(get_db),

):
    if genre_id is None and not name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide either genre_id or name.",
        )
    if genre_id is not None and name is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide only one of genre_id or name, not both.",
        )

    if genre_id is not None:
        stmt = select(GenreModel).where(GenreModel.id == genre_id)
    else:
        name = name.strip().capitalize()
        stmt = select(GenreModel).where(GenreModel.name == name)

    result = await db.execute(stmt)
    genre = result.scalar_one_or_none()
    if not genre:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Genre not found",
        )

    stmt = (
        select(MovieModel)
        .options(selectinload(MovieModel.genres))
        .where(MovieModel.genres.any(GenreModel.id == genre.id))
    )
    result = await db.execute(stmt)
    movies = result.scalars().all()

    for movie in movies:
        if len(movie.genres) <= 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "A film must have at least one genre; if you wish to delete it, "
                    "please first add a valid genre for the film."
                ),
            )

    await db.delete(genre)
    await db.commit()
    return {"message": "Genre successfully removed"}

@router.delete(
    "/stars/",
    status_code=status.HTTP_200_OK,
    response_model=MessageResponseSchema,
    summary="Remove star by ID or name",
    description="Remove a star using either `star_id` or `name`.",
    responses={
        400: {"description": "Provide either `star_id` or `name` (not neither or both)."},
        401: {"description": "Unauthorized - Missing or invalid access token."},
        403: {"description": "Forbidden - Admin permissions required."},
        404: {"description": "Star not found"},
        409: {"description": "Star is the only star for one or more movies"},
    },
)
async def remove_star(
    star_id: int | None = None,
    name: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    if star_id is None and not name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide either star_id or name.",
        )
    if star_id is not None and name is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide only one of star_id or name, not both.",
        )

    if star_id is not None:
        stmt = select(StarModel).where(StarModel.id == star_id)
    else:
        name = name.strip().capitalize()
        stmt = select(StarModel).where(StarModel.name == name)

    result = await db.execute(stmt)
    star = result.scalar_one_or_none()
    if not star:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Star not found",
        )

    stmt = (
        select(MovieModel)
        .options(selectinload(MovieModel.stars))
        .where(MovieModel.stars.any(StarModel.id == star.id))
    )
    result = await db.execute(stmt)
    movies = result.scalars().all()

    for movie in movies:
        if len(movie.stars) <= 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "A film must have at least one star; if you wish to delete it, "
                    "please first add a valid star for the film."
                ),
            )
    await db.delete(star)
    await db.commit()
    return {"message": "Star successfully removed"}


@router.patch(
    "/stars/",
    status_code=status.HTTP_200_OK,
    response_model=StarUpdateResponseSchema,
)
async def update_star(
    payload: StarUpdateRequestSchema,
    star_name: str | None = None,
    star_id: int | None = None,
    db: AsyncSession = Depends(get_db),
):
    new_name = payload.new_name.strip().title()
    if not new_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The field cannot be empty",
        )
    if star_id is not None:
        stmt = select(StarModel).where(StarModel.id == star_id)
    elif star_name:
        stmt = select(StarModel).where(StarModel.name.ilike(f"%{star_name.strip()}%"))
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide either star_id or star_name.",
        )

    res = await db.execute(stmt)
    stars = res.scalars().all()
    if not stars or len(stars) > 1:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                "No actors found, or multiple actors found; please use the ID-based "
                "search or check the values you entered."
            ),
        )
    star = stars[0]

    stmt_dup = select(StarModel).where(StarModel.name.ilike(f"{new_name}"), StarModel.id != star.id)
    res = await db.execute(stmt_dup)
    result_dup = await db.execute(stmt_dup)
    duplicate = result_dup.scalars().all()
    if len(duplicate) >= 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Such an actor already exists."
        )

    star.name = new_name
    await db.commit()
    await db.refresh(star)
    return StarUpdateResponseSchema.model_validate(star)


@router.patch(
    "/genres/",
    status_code=status.HTTP_200_OK,
    response_model=GenreUpdateResponseSchema,
)
async def update_genres(
    payload: GenreUpdateRequestSchema,
    genre_name: str | None = None,
    genre_id: int | None = None,
    db: AsyncSession = Depends(get_db),
):
    new_name = payload.new_name.strip().capitalize()
    if not new_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The field cannot be empty",
        )
    if genre_id is not None:
        stmt = select(GenreModel).where(GenreModel.id == genre_id)
    elif genre_name:
        stmt = select(GenreModel).where(GenreModel.name.ilike(f"%{genre_name.strip()}%"))
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide either genre_id or genre_name.",
        )

    res = await db.execute(stmt)
    genres = res.scalars().all()
    if not genres or len(genres) > 1:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                "No genres found, or multiple genres found; please use the ID-based "
                "search or check the values you entered."
            ),
        )
    genre = genres[0]

    stmt_dup = select(GenreModel).where(GenreModel.name.ilike(f"{new_name}"), GenreModel.id != genre.id)
    result_dup = await db.execute(stmt_dup)
    duplicate = result_dup.scalars().all()
    if len(duplicate) >= 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Such an genre already exists."
        )

    genre.name = new_name
    await db.commit()
    await db.refresh(genre)
    return GenreUpdateResponseSchema.model_validate(genre)


@router.put(
    "/genres/{genre_id}/",
    status_code=status.HTTP_200_OK, )
async def update_all_field_genre(
    payload: GenreUpdateRequestSchema,
    genre_id: int,
    db: AsyncSession = Depends(get_db),
):
    new_name = payload.new_name.strip().capitalize()
    if not new_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The field cannot be empty",
        )
    stmt = select(GenreModel).where(GenreModel.id == genre_id)
    res = await db.execute(stmt)
    genre = res.scalar_one_or_none()

    stmt_dup = select(GenreModel).where(GenreModel.name.ilike(f"{new_name}"), GenreModel.id != genre.id)
    result_dup = await db.execute(stmt_dup)
    duplicate = result_dup.scalars().all()
    if len(duplicate) >= 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Such an genre already exists."
        )

    genre.name = new_name
    await db.commit()
    await db.refresh(genre)
    return GenreUpdateResponseSchema.model_validate(genre)


@router.put(
    "/stars/{star_id}/",
    status_code=status.HTTP_200_OK,
    response_model=StarUpdateResponseSchema,

)
async def update_all_field_star(
        payload: StarUpdateRequestSchema,
        star_id: int,
        db: AsyncSession = Depends(get_db),
):
    new_name = payload.new_name.strip().title()
    if not new_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The field cannot be empty",
        )
    stmt = select(StarModel).where(StarModel.id == star_id)
    res = await db.execute(stmt)
    star = res.scalar_one_or_none()

    stmt_dup = select(StarModel).where(StarModel.name.ilike(f"{new_name}"), StarModel.id != star.id)
    result_dup = await db.execute(stmt_dup)
    duplicate = result_dup.scalars().all()
    if len(duplicate) >= 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Such an star already exists."
        )

    star.name = new_name
    await db.commit()
    await db.refresh(star)
    return StarUpdateResponseSchema.model_validate(star)
