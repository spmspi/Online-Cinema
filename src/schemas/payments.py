from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_serializer


class PaymentsSchema(BaseModel):
    id: int
    user_id: int
    status: str
    created_at: datetime
    amount: float
    external_payment_id: str

    model_config = ConfigDict(from_attributes=True)

    @field_serializer("created_at")
    def read_created_at(self, value: datetime) -> str:
        return value.strftime("%d.%m.%Y %H:%M")


class PaymentListsSchema(BaseModel):
    payments: list[PaymentsSchema]
