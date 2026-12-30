from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
import json

from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
from jwt.algorithms import RSAAlgorithm
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import scrub_dict
from app.core.security import (
    ExternalJWKSClient,
    create_csrf_token,
    create_staff_jwt,
    decode_local_staff_jwt,
    hash_password,
    verify_csrf_token,
    verify_password,
)
from app.domains.products.models import ProductUnit
from app.domains.products.schemas import ProductCreate, quantize_money, validate_quantity_for_unit
import uuid


def test_piece_and_pack_reject_fractional_quantities() -> None:
    assert validate_quantity_for_unit(Decimal("10"), ProductUnit.PIECE, 0) == Decimal("10")
    assert validate_quantity_for_unit(Decimal("5"), ProductUnit.PACK, 0) == Decimal("5")

    with pytest.raises(AppError) as exc_info:
        validate_quantity_for_unit(Decimal("1.5"), ProductUnit.PIECE, 0)
    assert exc_info.value.code == "INVALID_QUANTITY_UNIT"

    with pytest.raises(AppError) as exc_info2:
        validate_quantity_for_unit(Decimal("0.5"), ProductUnit.PACK, 0)
    assert exc_info2.value.code == "INVALID_QUANTITY_UNIT"


def test_kg_supports_configured_decimal_precision() -> None:
    assert validate_quantity_for_unit(Decimal("2.50"), ProductUnit.KG, 2) == Decimal("2.50")
    assert validate_quantity_for_unit(Decimal("1.250"), ProductUnit.KG, 3) == Decimal("1.250")

    with pytest.raises(AppError) as exc_info:
        validate_quantity_for_unit(Decimal("1.255"), ProductUnit.KG, 2)
    assert exc_info.value.code == "INVALID_QUANTITY_PRECISION"


def test_product_create_schema_enforces_unit_and_money_rounding() -> None:
    p = ProductCreate(
        category_id=uuid.uuid4(),
        sku="HN-TEST-1",
        name_ru="Лепешка",
        name_kk="Нан",
        unit=ProductUnit.PIECE,
        qty_precision=0,
        base_price=Decimal("180.555"),
        min_order_qty=Decimal("10"),
        qty_step=Decimal("5"),
    )
    assert p.base_price == Decimal("180.56")
    assert quantize_money(Decimal("10.005")) == Decimal("10.01")

    with pytest.raises(ValidationError):
        ProductCreate(
            category_id=uuid.uuid4(),
            sku="HN-BAD-1",
            name_ru="Ошибка",
            name_kk="Қате",
            unit=ProductUnit.PIECE,
            qty_precision=0,
            base_price=Decimal("100"),
            min_order_qty=Decimal("1.5"),
            qty_step=Decimal("1"),
        )


def test_production_fail_fast_rejects_insecure_config() -> None:
    with pytest.raises(ValidationError, match="Production fail-fast"):
        Settings(
            environment="production",
            debug=True,
            cookie_secure=False,
            cors_origins="*",
        )

    strong = "A" * 48 + "9z8y7x6w"
    valid_prod = Settings(
        environment="production",
        debug=False,
        cookie_secure=True,
        cors_origins="https://tandyropt.kz",
        app_public_url="https://tandyropt.kz",
        secret_key=strong,
        token_pepper=strong + "p",
        csrf_secret=strong + "c",
        database_url="postgresql+asyncpg://produser:Str0ngP@ss!@db:5432/tandyropt",
    )
    assert valid_prod.environment == "production"


def test_log_pii_scrubber_masks_secrets_and_order_tokens() -> None:
    dirty = {
        "password": "MySecretPassword",
        "authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig",
        "phone": "+77011234567",
        "path": "/order/aBcDeFgHiJkLmNoPqRsTuVwXyZ123456",
        "nested": {"token": "raw_token_val", "note": "Bearer xyz12345"},
    }
    cleaned = scrub_dict(dirty)
    assert cleaned["password"] == "[REDACTED]"
    assert cleaned["authorization"] == "[REDACTED]"
    assert cleaned["phone"] == "[REDACTED]"
    assert cleaned["path"] == "/order/[REDACTED]"
    assert cleaned["nested"]["token"] == "[REDACTED]"
    assert cleaned["nested"]["note"] == "Bearer [REDACTED]"


def test_argon2_jwt_and_csrf_roundtrip() -> None:
    hashed = hash_password("HanNanSecret!123")
    assert verify_password("HanNanSecret!123", hashed) is True
    assert verify_password("WrongPass", hashed) is False

    token = create_staff_jwt(
        user_id=str(uuid.uuid4()),
        tenant_id=str(uuid.uuid4()),
        role="OWNER",
        email="owner@han-nan.kz",
    )
    decoded = decode_local_staff_jwt(token)
    assert decoded["role"] == "OWNER"

    csrf = create_csrf_token("user-123")
    assert verify_csrf_token(csrf, "user-123") is True
    assert verify_csrf_token(csrf, "user-999") is False


@pytest.mark.asyncio
async def test_external_auth_service_rs256_jwks_verification() -> None:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = json.loads(RSAAlgorithm.to_jwk(private_key.public_key()))
    public_jwk["kid"] = "test-kid-1"
    public_jwk["use"] = "sig"
    public_jwk["alg"] = "RS256"

    client = ExternalJWKSClient(
        jwks_url="http://unused.local/.well-known/jwks.json",
        issuer="auth-service",
        audience="tandyropt",
    )
    client.load_keys_from_jwks({"keys": [public_jwk]})

    now = datetime.now(UTC)
    valid_token = jwt.encode(
        {
            "iss": "auth-service",
            "aud": "tandyropt",
            "sub": "ext-user-42",
            "sid": "sess-99",
            "jti": "jti-123",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "test-kid-1"},
    )
    claims = await client.verify_rs256_token(valid_token)
    assert claims["sub"] == "ext-user-42"

    # Reject algorithm downgrade (HS256)
    hs_token = jwt.encode({"sub": "ext-user-42"}, "secret", algorithm="HS256")
    with pytest.raises(jwt.InvalidAlgorithmError):
        await client.verify_rs256_token(hs_token)
