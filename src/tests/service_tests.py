import hashlib
import hmac
import json
import time

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from httpx import AsyncClient

from src.database.models.accounts import UserModel, UserGroupModel, UserGroupEnum


class AuthTestHelper:
    """
    A helper class for creating a test user; it includes creating the user, retrieving a header, logging the user in, and obtaining the model object.
    create_user - creates a new user, accepts such data - email, password, group and is_active, If something has not been provided, default values will be used.
    login - a helper function for logging in a registered user and verifying the entered data in a test
    get_access_token - a helper function for getting an access token
    get_auth_headers - a helper function for getting an authorization header
    get_user - Returns a test user email - testuser@example.com, You can also provide a different email address.
    default parameters:
    email - testuser@example.com
    password - StrongPassword123!
    group_name - ADMIN
    is_active - Ture
    """

    def __init__(
        self, client: AsyncClient, db_session: AsyncSession, login_url: str = "/login/"
    ):
        self.client = client
        self.db_session = db_session
        self.login_url = login_url

    async def create_user(
        self,
        email: str = "testuser@example.com",
        password: str = "StrongPassword123!",
        group_name: UserGroupEnum = UserGroupEnum.ADMIN,
        is_active: bool = True,
    ) -> UserModel:
        stmt = select(UserGroupModel).where(UserGroupModel.name == group_name)
        result = await self.db_session.execute(stmt)
        group = result.scalars().first()
        assert group is not None, f"User group {group_name} should exist."

        user = UserModel.create(
            email=email,
            raw_password=password,
            group_id=group.id,
        )
        user.is_active = is_active
        self.db_session.add(user)
        await self.db_session.commit()
        return user

    async def login(self, email: str, password: str) -> dict:
        response = await self.client.post(
            self.login_url,
            json={"email": email, "password": password},
        )
        assert (
            response.status_code == 200
        ), f"Login failed: {response.status_code}, {response.text}"
        return response.json()

    async def get_access_token(self, email: str, password: str) -> str:
        data = await self.login(email, password)
        assert "access_token" in data, f"Missing 'access_token' in response: {data}"
        return data["access_token"]

    async def get_auth_headers(
        self,
        email: str = "testuser@example.com",
        password: str = "StrongPassword123!",
        group_name: UserGroupEnum = UserGroupEnum.ADMIN,
    ) -> dict[str, str]:
        await self.create_user(email=email, password=password, group_name=group_name)
        token = await self.get_access_token(email=email, password=password)
        return {"Authorization": f"Bearer {token}"}

    async def get_user(self, email: str = "testuser@example.com") -> UserModel:
        stmt = select(UserModel).where(UserModel.email == email)
        result = await self.db_session.execute(stmt)
        user = result.scalar_one_or_none()
        return user


def build_event(
        amount_total: int,
        user_id: int,
        order_id: int,
        status: str = "completed",
) -> str:
    """
   creates an "order creation" event for payment data processing
   accepts parameters: amount_total, user_id, order_id, status
   and returns a prepared dictionary for processing by the other side webhook
    """
    event = {
        "id": "evt_test_webhook",
        "object": "event",
        "type": f"checkout.session.{status}",
        "data": {
            "object": {
                "id": "cs_test_1",
                "object": "checkout.session",
                "payment_intent": "pi_test_123",
                "amount_total": amount_total,
                "currency": "usd",
                "metadata": {"user_id": str(user_id), "order_id": str(order_id)},
            }
        },
    }
    return json.dumps(event, separators=(",", ":"))


def build_header(payload: str, secret: str, timestamp: int | None = None) -> str:
    """Build a header, for testing webhooks"""
    timestamp = timestamp or int(time.time())
    signed = f"{timestamp}.{payload}".encode("utf-8")
    signature = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={signature}"
