from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload
from starlette import status

from src.database import StarModel, get_db
from src.database.models.accounts import UserModel
from src.database.models.movies import (
    GenreModel,
    MovieLikeModel,
    MovieModel,
    MovieRatingModel,
)
from src.dependencies.movies import (
    Pagination,
    build_page_url,
    get_movie_or_404,
    logic_like,
    search_favorite_movie,
    search_movies,
)
from src.dependencies.sort import MovieSortParams
from src.dependencies.user import get_current_user
from src.schemas.accounts import MessageResponseSchema
from src.schemas.movies import (
    GetFavoriteMoviesSchema,
    MovieDetailResponseSchema,
    MovieLikeRequestSchema,
    MovieLikeResponseSchema,
    MovieListItemSchema,
    MovieListResponseSchema,
    MovieRatingRequestSchema,
    MovieRatingResponseSchema,
)

router = APIRouter(tags=["Movies"])


@router.get(
    "/movies/genres/",
    status_code=status.HTTP_200_OK,
    summary="Get all genres",
    description="a list of genres with the number of films in each genre",
)
async def get_movie_genre(
    db: AsyncSession = Depends(get_db),
):
    stmt = select(GenreModel).options(selectinload(GenreModel.movies))
    result = await db.execute(stmt)
    genres = result.scalars().all()

    genres_dict = {}
    for genre in genres:
        genres_dict[genre.name] = len(genre.movies)

    return genres_dict


@router.get(
    "/movies/stars/",
    status_code=status.HTTP_200_OK,
    summary="Get all stars",
    description="a list of stars with the number of films in each stars",
)
async def get_movie_stars(
    db: AsyncSession = Depends(get_db),
):
    stmt = select(StarModel).options(selectinload(StarModel.movies))
    result = await db.execute(stmt)
    stars = result.scalars().all()

    star_dict = {}
    for star in stars:
        star_dict[star.name] = len(star.movies)
    return star_dict

@router.get(
    "/movies/",
    response_model=MovieListResponseSchema,
    summary="Get a paginated list of movies",
    description=(
        "<h3>This endpoint retrieves a paginated list of movies from the database. "
        "Clients can specify the `page` number and the number of items per page using `per_page`. "
        "The response includes details about the movies, total pages, and total items, "
        "along with links to the previous and next pages if applicable, There is also a search "
        "feature for descriptions, actors, and titles.</h3>"
    ),
    responses={
        404: {
            "description": "No movies found.",
            "content": {
                "application/json": {"example": {"detail": "No movies found."}}
            },
        }
    },
)
async def get_movies_list(
    pagination: Pagination = Depends(),
    sort: MovieSortParams = Depends(),
    base_query=Depends(search_movies),
    search: str | None = Query(
        None, description="Search by title, description, actor, or director"
    ),
    db: AsyncSession = Depends(get_db),
):
    base_query = sort.sort(base_query)
    total_items = await pagination.get_total_items(db, base_query)
    if total_items == 0:
        raise HTTPException(status_code=404, detail="No movies found.")

    movies = await pagination.get_paginated_items(db, base_query)

    if not movies:
        raise HTTPException(status_code=404, detail="No movies found for this page.")

    movie_list = [MovieListItemSchema.model_validate(movie) for movie in movies]

    total_pages = (total_items + pagination.limit - 1) // pagination.limit

    response = MovieListResponseSchema(
        movies=movie_list,
        prev_page=(
            build_page_url("movies", pagination.page - 1, pagination.limit, search)
            if pagination.page > 1
            else None
        ),
        next_page=(
            build_page_url("movies", pagination.page + 1, pagination.limit, search)
            if pagination.page < total_pages
            else None
        ),
        total_pages=total_pages,
        total_items=total_items,
    )
    return response


@router.get(
    "/movies/{movie_id}/",
    response_model=MovieDetailResponseSchema,
    summary="Get movie details by ID",
    description=(
        "<h3>Fetch detailed information about a specific movie by its unique ID. "
        "This endpoint retrieves all available details for the movie. "
        "If the movie with the given "
        "ID is not found, a 404 error will be returned.</h3>"
    ),
    responses={
        404: {
            "description": "Movie not found.",
            "content": {
                "application/json": {
                    "example": {"detail": "Movie with the given ID was not found."}
                }
            },
        }
    },
)
async def get_movie(movie_id: int, db: AsyncSession = Depends(get_db)):
    stmt = (
        select(MovieModel)
        .where(MovieModel.id == movie_id)
        .options(
            joinedload(MovieModel.certification),
            joinedload(MovieModel.genres),
            joinedload(MovieModel.stars),
            joinedload(MovieModel.directors),
        )
    )

    result = await db.execute(stmt)
    movie = result.scalars().first()
    if not movie:
        raise HTTPException(
            status_code=404, detail="Movie with the given ID was not found."
        )

    return MovieDetailResponseSchema.model_validate(movie)


@router.post(
    "/movies/{movie_id}/rating/",
    response_model=MovieRatingResponseSchema,
    summary="Added score for rating movie",
    description=(
        "<h3>Adding a rating to a movie with calculation "
        "of the average rating for a specific movie by ID</h3>"
    ),
    responses={
        404: {
            "description": "Movie not found.",
            "content": {
                "application/json": {"example": {"detail": "Movie not found."}}
            },
        },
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
                        "token_not_found": {
                            "summary": "Token from token not found",
                            "value": {"detail": "Could not validate credentials"},
                        },
                    }
                }
            },
        },
    },
)
async def add_movie_rating(
    data: MovieRatingRequestSchema,
    movie: MovieModel = Depends(get_movie_or_404),
    db: AsyncSession = Depends(get_db),
    current_user: UserModel = Depends(get_current_user),
):

    stmt = select(MovieRatingModel).filter(
        MovieRatingModel.user_id == current_user.id,
        MovieRatingModel.movie_id == movie.id,
    )
    result = await db.execute(stmt)
    rating = result.scalar_one_or_none()
    if rating:
        rating.score = data.score
        await db.commit()
        await db.refresh(rating)

        avg_score_stmt = select(func.avg(MovieRatingModel.score)).where(
            MovieRatingModel.movie_id == movie.id
        )
        avg_score_result = await db.execute(avg_score_stmt)
        avg_score = avg_score_result.scalar_one_or_none()
        movie.meta_score = round(float(avg_score), 2)
        await db.commit()
        return MovieRatingResponseSchema(movie_id=movie.id, meta_score=movie.meta_score)

    else:
        rating = MovieRatingModel(
            movie_id=movie.id,
            user_id=current_user.id,
            score=data.score,
        )
        db.add(rating)
    await db.flush()

    avg_score_stmt = select(func.avg(MovieRatingModel.score)).where(
        MovieRatingModel.movie_id == movie.id
    )
    avg_score_result = await db.execute(avg_score_stmt)
    avg_score = avg_score_result.scalar_one_or_none()
    movie.meta_score = round(float(avg_score), 2)
    await db.commit()
    return MovieRatingResponseSchema(movie_id=movie.id, meta_score=movie.meta_score)


@router.post(
    "/{movie_id}/favorite/",
    response_model=MessageResponseSchema,
    status_code=status.HTTP_201_CREATED,
    summary="Added score for rating movie",
    description=("<h3>Adding a file to the favorites list for a specific user</h3>"),
    responses={
        400: {
            "description": "The film is already in your favorites.",
            "content": {
                "application/json": {"example": {"detail": "Movie already favorite."}}
            },
        },
        404: {
            "description": "Movie not found.",
            "content": {
                "application/json": {"example": {"detail": "Movie not found."}}
            },
        },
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
                        "token_not_found": {
                            "summary": "Token from token not found",
                            "value": {"detail": "Could not validate credentials"},
                        },
                    }
                }
            },
        },
    },
)
async def add_in_favorite_movie(
    movie: MovieModel = Depends(get_movie_or_404),
    db: AsyncSession = Depends(get_db),
    current_user: UserModel = Depends(get_current_user),
):
    stmt = (
        select(UserModel)
        .options(selectinload(UserModel.favorites))
        .where(UserModel.id == current_user.id)
    )
    await db.execute(stmt)
    if movie in current_user.favorites:
        raise HTTPException(status_code=400, detail="Movie already favorite")

    current_user.favorites.append(movie)
    await db.commit()
    return {"message": "Movie added to favorites"}


@router.get(
    "/favorites/",
    summary="Get favorites for a user",
    description=(
        "<h3>returns a paginated list of movies "
        "that have been added to the favorites list</h3>"
    ),
    responses={
        400: {
            "description": "The film not in favorites list",
            "content": {
                "application/json": {
                    "example": {
                        "detail": "You haven't added any movies to your favorites yet."
                    }
                }
            },
        },
        404: {
            "description": "Movie not found.",
            "content": {
                "application/json": {"example": {"detail": "Movie not found."}}
            },
        },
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
                        "token_not_found": {
                            "summary": "Token from token not found",
                            "value": {"detail": "Could not validate credentials"},
                        },
                    }
                }
            },
        },
    },
)
async def get_favorite_movies(
    current_user: UserModel = Depends(get_current_user),
    base_query=Depends(search_favorite_movie),
    sort: MovieSortParams = Depends(),
    search: str | None = Query(
        None, description="Search by title, description, actor, or director"
    ),
    pagination: Pagination = Depends(),
    db: AsyncSession = Depends(get_db),
):
    base_query = sort.sort(base_query)
    total_items = await pagination.get_total_items(db, base_query)
    total_pages = (
        (total_items + pagination.limit - 1) // pagination.limit
        if total_items > 0
        else 1
    )

    paginated_stmt = base_query.limit(pagination.limit).offset(pagination.offset)

    result = await db.execute(paginated_stmt)
    movies = result.scalars().all()
    if not movies:
        raise HTTPException(
            status_code=400, detail="You haven't added any movies to your favorites yet"
        )

    movie_list = [MovieListItemSchema.model_validate(movie) for movie in movies]

    return GetFavoriteMoviesSchema(
        movies=movie_list,
        prev_page=(
            build_page_url("/favorites/", pagination.page - 1, pagination.limit, search)
            if pagination.page > 1
            else None
        ),
        next_page=(
            build_page_url("/favorites/", pagination.page + 1, pagination.limit, search)
            if pagination.page < total_pages
            else None
        ),
        total_pages=total_pages,
        total_items=total_items,
    )


@router.delete(
    "/{movie_id}/favorite/",
    response_model=MessageResponseSchema,
    summary="Delete movie in favorites list",
    description="<h3>delete movie in favorites in user</h3>",
    responses={
        400: {
            "description": "Movie not found.",
            "content": {
                "application/json": {
                    "example": {"detail": "Movie with the given ID was not found."}
                }
            },
        },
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
                        "token_not_found": {
                            "summary": "Token from token not found",
                            "value": {"detail": "Could not validate credentials"},
                        },
                    }
                }
            },
        },
        404: {
            "description": "Movie not found.",
            "content": {
                "application/json": {"example": {"detail": "Movie not found."}}
            },
        },
    },
)
async def remove_favorite_movie(
    movie: MovieModel = Depends(get_movie_or_404),
    current_user: UserModel = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(UserModel)
        .options(selectinload(UserModel.favorites))
        .where(UserModel.id == current_user.id)
    )
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()
    if not user or not current_user:
        raise HTTPException(
            status_code=401, detail="Unauthorized - Missing or invalid credentials"
        )
    if movie not in user.favorites:
        raise HTTPException(status_code=400, detail="Movie not found.")
    current_user.favorites.remove(movie)
    await db.commit()
    return {"message": "Movie removed from favorites"}


@router.post(
    "/movies/{movie_id}/like",
    response_model=MovieLikeResponseSchema,
    summary="Added like for movie",
    description="Added like for movie using current user",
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
                        "token_not_found": {
                            "summary": "Token from token not found",
                            "value": {"detail": "Could not validate credentials"},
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
            "description": "Movie not found.",
            "content": {
                "application/json": {"example": {"detail": "Movie not found."}}
            },
        },
    },
)
async def add_movie_like(
    request_like: MovieLikeRequestSchema,
    movie: MovieModel = Depends(get_movie_or_404),
    db: AsyncSession = Depends(get_db),
    current_user: UserModel = Depends(get_current_user),
):
    movie = await logic_like(
        db=db,
        model_in_db=movie,
        user=current_user,
        request_like=request_like.is_like,
        like_model=MovieLikeModel,
        name_relation="movie_id",
    )

    return MovieLikeResponseSchema(
        movie_id=movie.id,
        like=movie.likes_count,
        dislike=movie.dislikes_count,
    )
