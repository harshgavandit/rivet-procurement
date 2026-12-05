from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Comment = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Quantity = Annotated[int, Field(strict=True, gt=0, le=1_000_000)]
Money = Annotated[Decimal, Field(ge=0, le=100_000_000, max_digits=11, decimal_places=2)]
Days = Annotated[int, Field(strict=True, ge=0, le=365)]
Role = Literal["super_admin", "org_admin", "manager", "employee", "approver"]
TenantRole = Literal["org_admin", "manager", "employee", "approver"]
OrganizationSlug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{1,39}$")]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Login(Payload):
    email: Short
    password: Annotated[str, Field(min_length=1, max_length=150)]
    organization: OrganizationSlug | None = None


class RequestItem(Payload):
    sku: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")]
    name: Short
    quantity: Quantity

    @field_validator("sku")
    @classmethod
    def uppercase(cls, value):
        return value.upper()


class RequestInput(Payload):
    title: Short
    department: Short
    priority: Literal["low", "normal", "high", "urgent"]
    budget: Annotated[Money, Field(gt=0)]
    delivery_date: date
    items: Annotated[list[RequestItem], Field(min_length=1, max_length=30)]

    @field_validator("items")
    @classmethod
    def unique_items(cls, items):
        if len({item.sku for item in items}) != len(items):
            raise ValueError("Each requested SKU must be unique")
        return items


class SupplierInput(Payload):
    name: Short
    category: Short
    email: Annotated[str, StringConstraints(max_length=160, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
    contact: Short
    products: Annotated[list[Short], Field(min_length=1, max_length=50)]
    on_time_pct: Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)]
    rating: Annotated[Decimal, Field(ge=0, le=5, decimal_places=2)]
    payment_days: Days
    active: bool = True


class Weights(Payload):
    cost: Annotated[int, Field(ge=0, le=100)]
    delivery: Annotated[int, Field(ge=0, le=100)]
    availability: Annotated[int, Field(ge=0, le=100)]
    payment: Annotated[int, Field(ge=0, le=100)]
    performance: Annotated[int, Field(ge=0, le=100)]

    @model_validator(mode="after")
    def add_to_hundred(self):
        if sum(self.model_dump().values()) != 100:
            raise ValueError("Weights must add up to 100")
        return self


class Settings(Payload):
    weights: Weights
    minimum_quotes: Annotated[int, Field(ge=2, le=8)]
    minimum_payment_days: Days
    maximum_tax_pct: Annotated[int, Field(ge=0, le=100)]


class QuoteLine(RequestItem):
    unit_price: Money


class QuoteData(Payload):
    currency: Literal["USD"]
    items: Annotated[list[QuoteLine], Field(min_length=1, max_length=30)]
    tax_pct: Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)]
    shipping: Money
    delivery_days: Days
    payment_days: Days
    conditions: Annotated[list[Comment], Field(max_length=15)]

    _unique_items = field_validator("items")(RequestInput.unique_items.__func__)


class Correction(Payload):
    data: QuoteData
    comment: Comment


class Review(Payload):
    action: Literal["approve", "reject", "comment", "request_changes", "return_to_draft"]
    comment: Comment
    quote_id: UUID | None = None
    policy_checked: bool = False


class Question(Payload):
    question: Annotated[str, StringConstraints(min_length=3, max_length=700)]


class MemberInput(Payload):
    name: Short
    email: Annotated[str, StringConstraints(max_length=160, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
    password: Annotated[str, Field(min_length=10, max_length=150)]
    role: TenantRole


class OrganizationInput(Payload):
    name: Short
    slug: OrganizationSlug
    admin: MemberInput


def money(value):
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def price(quote: QuoteData):
    subtotal = money(sum(line.unit_price * line.quantity for line in quote.items))
    tax = money(subtotal * quote.tax_pct / 100)
    return {key: str(value) for key, value in {
        "subtotal": subtotal, "tax": tax, "shipping": money(quote.shipping), "total": subtotal + tax + quote.shipping
    }.items()}
