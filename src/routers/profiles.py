from typing import cast

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import HttpUrl
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.dependencies.service import get_s3_storage_client, get_jwt_auth_manager
from src.database import get_db
from src.database.models.accounts import (
    UserModel,
    UserProfileModel,
    GenderEnum,
    UserGroupModel,
    UserGroupEnum,
)
from src.exceptions.security import BaseSecurityError
from src.exceptions.storage import S3FileUploadError
from src.schemas.profiles import ProfileCreateSchema, ProfileResponseSchema
from src.security.interface_token import JWTAuthManagerInterface
from src.security.secret_token import get_token
from src.storage.interfaces import S3StorageInterface

router = APIRouter(tags=["Profiles"], prefix="/profiles")


@router.post(
    "/users/{user_id}/profile/",
    response_model=ProfileResponseSchema,
    status_code=status.HTTP_201_CREATED,
    summary="Creates a user profile.",
    description="<h3>Creating a user profile, uploading the "
    "avatar to S3 storage, and saving profile details to the database</h3>",
    responses={
        400: {
            "description": "Bad Request - Profile already exists for this user.",
            "content": {
                "application/json": {
                    "examples": {
                        "profile_already_exists": {
                            "summary": "Profile already exists",
                            "value": {"detail": "User already has a profile."},
                        }
                    }
                }
            },
        },
        401: {
            "description": "Unauthorized - Invalid token, inactive user, or user not found.",
            "content": {
                "application/json": {
                    "examples": {
                        "invalid_token": {
                            "summary": "Invalid or expired token",
                            "value": {"detail": "Could not validate credentials"},
                        },
                        "user_not_found_or_inactive": {
                            "summary": "Target user not found or inactive",
                            "value": {"detail": "User not found or not active."},
                        },
                    }
                }
            },
        },
        403: {
            "description": "Forbidden - Insufficient permissions to create profile for another user.",
            "content": {
                "application/json": {
                    "examples": {
                        "permission_denied": {
                            "summary": "Permission denied",
                            "value": {
                                "detail": "You don't have permission to edit this profile."
                            },
                        }
                    }
                }
            },
        },
        500: {
            "description": "Internal Server Error - Failed to upload avatar to S3.",
            "content": {
                "application/json": {
                    "examples": {
                        "s3_upload_error": {
                            "summary": "Avatar upload failed",
                            "value": {
                                "detail": "Failed to upload avatar. Please try again later."
                            },
                        }
                    }
                }
            },
        },
    },
)
async def create_profile(
    user_id: int,
    token: str = Depends(get_token),
    jwt_manager: JWTAuthManagerInterface = Depends(get_jwt_auth_manager),
    db: AsyncSession = Depends(get_db),
    s3_client: S3StorageInterface = Depends(get_s3_storage_client),
    profile_data: ProfileCreateSchema = Depends(ProfileCreateSchema.from_form),
) -> ProfileResponseSchema:
    """
    Creates a user profile.

    Steps:
    - Validate user authentication token.
    - Check if the user already has a profile.
    - Upload avatar to S3 storage.
    - Store profile details in the database.

    Args:
        user_id (int): The ID of the user for whom the profile is being created.
        token (str): The authentication token.
        jwt_manager (JWTAuthManagerInterface): JWT manager for decoding tokens.
        db (AsyncSession): The asynchronous database session.
        s3_client (S3StorageInterface): The asynchronous S3 storage client.
        profile_data (ProfileCreateSchema): The profile data from the form.

    Returns:
        ProfileResponseSchema: The created user profile details.

    Raises:
        HTTPException: If authentication fails, if the user is not found or inactive,
                       or if the profile already exists, or if S3 upload fails.
    """
    try:
        payload = jwt_manager.decode_access_token(token)
        token_user_id = payload.get("user_id")
    except BaseSecurityError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))

    if user_id != token_user_id:
        stmt = (
            select(UserGroupModel).join(UserModel).where(UserModel.id == token_user_id)
        )
        result = await db.execute(stmt)
        user_group = result.scalars().first()
        if not user_group or user_group.name == UserGroupEnum.USER:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You don't have permission to edit this profile.",
            )

    stmt = select(UserModel).where(UserModel.id == user_id)
    result = await db.execute(stmt)
    user = result.scalars().first()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or not active.",
        )

    stmt_profile = select(UserProfileModel).where(UserProfileModel.user_id == user.id)
    result_profile = await db.execute(stmt_profile)
    existing_profile = result_profile.scalars().first()
    if existing_profile:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User already has a profile.",
        )

    avatar_bytes = await profile_data.avatar.read()
    avatar_key = f"avatars/{user.id}_{profile_data.avatar.filename}"

    try:
        await s3_client.upload_file(file_name=avatar_key, file_data=avatar_bytes)
    except S3FileUploadError as e:
        print(f"Error uploading avatar to S3: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to upload avatar. Please try again later.",
        )

    new_profile = UserProfileModel(
        user_id=cast(int, user.id),
        first_name=profile_data.first_name,
        last_name=profile_data.last_name,
        gender=cast(GenderEnum, profile_data.gender),
        date_of_birth=profile_data.date_of_birth,
        info=profile_data.info,
        avatar=avatar_key,
    )

    db.add(new_profile)
    await db.commit()
    await db.refresh(new_profile)

    avatar_url = await s3_client.get_file_url(new_profile.avatar)

    return ProfileResponseSchema(
        id=new_profile.id,
        user_id=new_profile.user_id,
        first_name=new_profile.first_name,
        last_name=new_profile.last_name,
        gender=new_profile.gender,
        date_of_birth=new_profile.date_of_birth,
        info=new_profile.info,
        avatar=cast(HttpUrl, avatar_url),
    )
