from pydantic import BaseModel

from src.schemas.movies import MovieListSchema


class CartBaseSchema(BaseModel):
    pass


class CartListResponseSchema(BaseModel):
    cart_id: int
    movies: list[MovieListSchema]
