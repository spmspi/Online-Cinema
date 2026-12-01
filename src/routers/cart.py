from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status
from sqlalchemy import select

from src.database.models.order import OrdersModel
from src.database.models.order import OrderItemModel, StatusOrderEnum
from src.dependencies.order import clear_cart_db
from src.schemas.movies import MovieListSchema
from src.schemas.accounts import MessageResponseSchema
from src.database.models.cart import CartItemModel
from src.database.models.movies import MovieModel
from src.dependencies.movies import get_movie_or_404
from src.dependencies.cart import get_cart_in_current_user
from src.schemas.cart import CartListResponseSchema
from src.database import get_db
from src.database.models.cart import CartModel

router = APIRouter(tags=["Cart"])


@router.get(
    "/cart/",
    response_model=CartListResponseSchema,
    summary="Cart list",
    description="Display cart items for current user",
    status_code=status.HTTP_200_OK,
    responses={
        401: {
            "description": "Unauthorized - missing or invalid access token",
            "content": {"application/json": {"example": {"detail": "User not found"}}},
        },
        403: {
            "description": "Account is not activated",
            "content": {
                "application/json": {
                    "example": {"detail": "This account is already activated."}
                }
            },
        },
        404: {
            "description": "Security error",
            "content": {
                "application/json": {"example": {"detail": "Insufficient permissions"}}
            },
        },
    },
)
async def get_cart(
    cart: CartModel = Depends(get_cart_in_current_user),
    db: AsyncSession = Depends(get_db),
):
    movie_list = [
        MovieListSchema.model_validate(item.movie) for item in cart.cart_items
    ]
    return CartListResponseSchema(
        cart_id=cart.id,
        movies=movie_list,
    )


@router.post(
    "/cart/{movie_id}/",
    response_model=MessageResponseSchema,
    summary="Add Movie to Cart",
    description="Add a movie to the cart of the current user.",
    status_code=status.HTTP_200_OK,
    responses={
        401: {
            "description": "Unauthorized - Missing or invalid credentials, or the user does not exist.",
            "content": {
                "application/json": {
                    "examples": {
                        "not_authenticated": {
                            "summary": "No Authorization header",
                            "value": {"detail": "Not authenticated"},
                        },
                        "user_not_found": {
                            "summary": "User from token not found",
                            "value": {"detail": "User not found"},
                        },
                    }
                }
            },
        },
        403: {
            "description": "Forbidden - The access token is invalid or expired.",
            "content": {
                "application/json": {"example": {"detail": "Insufficient permissions"}}
            },
        },
        404: {
            "description": "Not Found - The movie or the cart does not exist, or the account is not active.",
            "content": {
                "application/json": {
                    "examples": {
                        "inactive_account": {
                            "summary": "Account is not active",
                            "value": {"detail": "This account is already activated."},
                        },
                        "movie_not_found": {
                            "summary": "Movie does not exist",
                            "value": {"detail": "Movie not found."},
                        },
                    }
                }
            },
        },
        409: {
            "description": "Conflict - The movie is already purchased or already in the cart.",
            "content": {
                "application/json": {
                    "examples": {
                        "already_purchased": {
                            "summary": "Movie is in a PAID order",
                            "value": {
                                "detail": "This film has already been purchased."
                            },
                        },
                        "already_in_cart": {
                            "summary": "Movie is already in the cart",
                            "value": {"detail": "This movie is already in the cart."},
                        },
                    }
                }
            },
        },
    },
)
async def add_movie_in_cart(
    cart: CartModel = Depends(get_cart_in_current_user),
    movie: MovieModel = Depends(get_movie_or_404),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(OrderItemModel)
        .join(OrderItemModel.order)
        .where(
            OrderItemModel.movie_id == movie.id,
            OrdersModel.user_id == cart.user_id,
            OrdersModel.status == StatusOrderEnum.PAID,
        )
    )
    result = await db.execute(stmt)
    order = result.scalar_one_or_none()
    if order:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This film has already been purchased.",
        )
    try:
        cart_item = CartItemModel(cart_id=cart.id, movie_id=movie.id)
        db.add(cart_item)
        await db.commit()
        await db.refresh(cart_item)
    except IntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This movie is already in the cart.",
        )
    return {"message": "movie added to cart"}


@router.delete(
    "/cart/{movie_id}/",
    response_model=MessageResponseSchema,
    summary="deleted movie from cart",
    description="deleted movie from cart in current user",
    status_code=status.HTTP_200_OK,
    responses={
        401: {
            "description": "Unauthorized - Missing or invalid credentials, or the user does not exist.",
            "content": {
                "application/json": {
                    "examples": {
                        "not_authenticated": {
                            "summary": "No Authorization header",
                            "value": {"detail": "Not authenticated"},
                        },
                        "user_not_found": {
                            "summary": "User from token not found",
                            "value": {"detail": "User not found"},
                        },
                    }
                }
            },
        },
        403: {
            "description": "Forbidden - The access token is invalid or expired.",
            "content": {
                "application/json": {"example": {"detail": "Insufficient permissions"}}
            },
        },
        404: {
            "description": "Not Found - The movie or the account is not active.",
            "content": {
                "application/json": {
                    "examples": {
                        "inactive_account": {
                            "summary": "Account is not active",
                            "value": {"detail": "This account is already activated."},
                        },
                        "movie_not_found": {
                            "summary": "Movie does not exist",
                            "value": {"detail": "Movie not found."},
                        },
                    }
                }
            },
        },
    },
)
async def remove_movie_in_cart(
    cart: CartModel = Depends(get_cart_in_current_user),
    movie: MovieModel = Depends(get_movie_or_404),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(CartItemModel).where(
        CartItemModel.cart_id == cart.id, CartItemModel.movie_id == movie.id
    )
    result = await db.execute(stmt)
    cart_item = result.scalar_one_or_none()
    if not cart_item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No cart with that id exists.",
        )
    await db.delete(cart_item)
    await db.commit()
    return {"message": "movie removed from cart"}


@router.delete(
    "/cart/",
    response_model=MessageResponseSchema,
    summary="Clear cart",
    description="deleted all movie from cart in current user",
    status_code=status.HTTP_200_OK,
    responses={
        401: {
            "description": "Unauthorized - Missing or invalid credentials, or the user does not exist.",
            "content": {
                "application/json": {
                    "examples": {
                        "not_authenticated": {
                            "summary": "No Authorization header",
                            "value": {"detail": "Not authenticated"},
                        },
                        "user_not_found": {
                            "summary": "User from token not found",
                            "value": {"detail": "User not found"},
                        },
                    }
                }
            },
        },
        403: {
            "description": "Forbidden - The access token is invalid or expired.",
            "content": {
                "application/json": {"example": {"detail": "Insufficient permissions"}}
            },
        },
    },
)
async def clear_cart(
    cart: CartModel = Depends(get_cart_in_current_user),
    db: AsyncSession = Depends(get_db),
):
    await clear_cart_db(cart, db)
    return {"message": "item removed from cart"}
