from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator


class MovieListItemSchema(BaseModel):
    id: int
    name: str
    year: int
    meta_score: float
    description: str

    model_config = ConfigDict(from_attributes=True)


class MovieListResponseSchema(BaseModel):
    movies: list[MovieListItemSchema]
    prev_page: str | None
    next_page: str | None
    total_pages: int
    total_items: int

    model_config = ConfigDict(from_attributes=True)


class CertificationSchema(BaseModel):
    id: int
    name: str

    model_config = ConfigDict(from_attributes=True)


class GenresSchema(BaseModel):
    id: int
    name: str

    model_config = ConfigDict(from_attributes=True)


class StarsSchema(BaseModel):
    id: int
    name: str

    model_config = ConfigDict(from_attributes=True)


class DirectorsSchema(BaseModel):
    id: int
    name: str

    model_config = ConfigDict(from_attributes=True)


class MovieCreateRequestSchema(BaseModel):
    name: str
    year: int
    time: int
    imdb: float
    votes: int
    meta_score: float
    gross: float
    description: str
    price: float
    certification: str
    genres: list[str]
    stars: list[str]
    directors: list[str]
    model_config = ConfigDict(from_attributes=True)


class MovieDetailResponseSchema(MovieCreateRequestSchema):
    id: int
    uuid_movie: UUID
    likes_count: int | None = 0
    dislikes_count: int | None = 0
    certification: CertificationSchema
    genres: list[GenresSchema]
    stars: list[StarsSchema]
    directors: list[DirectorsSchema]

    model_config = ConfigDict(from_attributes=True)


class MovieUpdateSchema(BaseModel):
    name: str | None = None
    year: int | None = None
    time: int | None = None
    imdb: float | None = None
    votes: int | None = None
    meta_score: float | None = None
    gross: float | None = None
    description: str | None = None
    price: float | None = None


class MovieRatingResponseSchema(BaseModel):
    movie_id: int
    meta_score: float


class MovieRatingRequestSchema(BaseModel):
    score: float

    @field_validator("score")
    @classmethod
    def validate_email(cls, value):
        if value <= 0:
            raise ValueError("Score must be positive.")
        elif value > 10:
            raise ValueError("Score must be less than 10.")
        return value


class MovieLikeRequestSchema(BaseModel):
    is_like: bool


class MovieLikeResponseSchema(BaseModel):
    movie_id: int
    like: int
    dislike: int


class GetFavoriteMoviesSchema(BaseModel):
    movies: list[MovieListItemSchema]
    prev_page: str | None
    next_page: str | None
    total_pages: int
    total_items: int


class MovieListSchema(BaseModel):
    id: int
    name: str
    year: int
    meta_score: float
    price: float

    model_config = ConfigDict(from_attributes=True)


class StarUpdateRequestSchema(BaseModel):
    new_name: str

    model_config = ConfigDict(from_attributes=True)

class StarUpdateResponseSchema(BaseModel):
    id: int
    name: str

    model_config = ConfigDict(from_attributes=True)


class GenreUpdateRequestSchema(BaseModel):
    new_name: str

    model_config = ConfigDict(from_attributes=True)

class GenreUpdateResponseSchema(BaseModel):
    id: int
    name: str

    model_config = ConfigDict(from_attributes=True)