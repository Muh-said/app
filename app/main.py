import random
from datetime import datetime, timedelta

import jwt
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.orm import Session

from .config import settings
from .database import Base, engine, get_db
from .models import CourierLocation, OTPCode, Order, Product, User
from .schemas import (
    AdminLogin,
    AdminUserOut,
    AnalyticsOut,
    CourierCreate,
    CourierLocationIn,
    CourierLocationOut,
    CourierLogin,
    OrderCreate,
    OrderOut,
    OTPRequest,
    OTPResponse,
    OTPVerify,
    ProductCreate,
    ProductOut,
    StatusUpdate,
    TokenResponse,
    UserCreate,
)
from .security import (
    create_access_token,
    decode_access_token,
    hash_otp,
    hash_password,
    normalize_phone,
    verify_password,
)
from .sms import send_sms

app = FastAPI(title="AttarAlii API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

bearer = HTTPBearer(auto_error=True)


def _ensure_admin(db: Session) -> None:
    password_hash = settings.admin_password_hash or hash_password("AttarAlii2026")
    admin = db.query(User).filter(User.username == settings.admin_username).first()
    if admin is None:
        admin = User(
            name="AttarAlii Admin",
            phone=f"admin-{settings.admin_username}",
            username=settings.admin_username,
            password_hash=password_hash,
            role="admin",
        )
        db.add(admin)
    else:
        admin.password_hash = password_hash
        admin.is_active = True
    db.commit()


@app.on_event("startup")
def startup() -> None:
    settings.validate()
    Base.metadata.create_all(bind=engine)
    if settings.database_url.startswith("postgres"):
        with engine.begin() as connection:
            connection.execute(
                text(
                    "ALTER TABLE products ALTER COLUMN image_asset TYPE TEXT"
                )
            )
    db = next(get_db())
    try:
        _ensure_admin(db)
    finally:
        db.close()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    try:
        payload = decode_access_token(credentials.credentials)
        user = db.get(User, int(payload["sub"]))
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive user")
    return user


def require_roles(*roles: str):
    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied")
        return user

    return dependency


def _product_out(product: Product) -> ProductOut:
    return ProductOut(
        id=product.id,
        name=product.name,
        audience=product.audience,
        prices=product.prices_json,
        image_asset=product.image_asset,
        accent=product.accent,
        is_available=product.is_available,
        view_count=product.view_count,
    )


def _order_out(order: Order) -> OrderOut:
    return OrderOut(
        id=order.id,
        buyer_phone=order.buyer_phone,
        courier_id=order.courier_id,
        status=order.status,
        items=order.items_json,
        delivery_lat=order.delivery_lat,
        delivery_lng=order.delivery_lng,
        created_at=order.created_at,
        arrived_at=order.arrived_at,
    )


@app.post("/auth/otp/request", response_model=OTPResponse)
async def request_otp(payload: OTPRequest, db: Session = Depends(get_db)) -> OTPResponse:
    try:
        phone = normalize_phone(payload.phone)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    now = datetime.utcnow()
    existing = db.query(OTPCode).filter(OTPCode.phone == phone).first()
    if existing and (now - existing.created_at).total_seconds() < settings.otp_cooldown_seconds:
        raise HTTPException(status_code=429, detail="Please wait before requesting another code")

    code = f"{random.randint(100000, 999999)}"
    if existing:
        db.delete(existing)
        db.flush()
    otp = OTPCode(
        phone=phone,
        code_hash=hash_otp(code),
        attempts=0,
        created_at=now,
        expires_at=now + timedelta(minutes=settings.otp_ttl_minutes),
    )
    db.add(otp)
    db.commit()
    await send_sms(phone, f"Your AttarAlii login code is {code}")
    return OTPResponse(sent=True, dev_otp=code if settings.sms_mode == "demo" else None)


@app.post("/auth/otp/verify", response_model=TokenResponse)
def verify_otp(payload: OTPVerify, db: Session = Depends(get_db)) -> TokenResponse:
    try:
        phone = normalize_phone(payload.phone)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    otp = db.query(OTPCode).filter(OTPCode.phone == phone).first()
    if otp is None or otp.expires_at < datetime.utcnow():
        raise HTTPException(status_code=400, detail="Code expired")
    if otp.attempts >= 5:
        raise HTTPException(status_code=429, detail="Too many attempts")
    if otp.code_hash != hash_otp(payload.code):
        otp.attempts += 1
        db.commit()
        raise HTTPException(status_code=400, detail="Invalid code")

    db.delete(otp)
    user = db.query(User).filter(User.phone == phone).first()
    if user is None:
        user = User(name=f"Buyer {phone[-4:]}", phone=phone, role="buyer")
        db.add(user)
    db.commit()
    db.refresh(user)
    return TokenResponse(
        access_token=create_access_token(str(user.id), user.role),
        role=user.role,
    )


@app.post("/auth/admin/login", response_model=TokenResponse)
def admin_login(payload: AdminLogin, db: Session = Depends(get_db)) -> TokenResponse:
    admin = db.query(User).filter(User.username == payload.username).first()
    if admin is None or admin.role != "admin" or not admin.is_active:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if not verify_password(payload.password, admin.password_hash or ""):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return TokenResponse(
        access_token=create_access_token(str(admin.id), "admin"),
        role="admin",
    )


@app.post("/auth/courier/login", response_model=TokenResponse)
def courier_login(payload: CourierLogin, db: Session = Depends(get_db)) -> TokenResponse:
    try:
        phone = normalize_phone(payload.phone)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    courier = db.query(User).filter(User.phone == phone, User.role == "courier").first()
    if courier is None or not courier.is_active:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if not verify_password(payload.password, courier.password_hash or ""):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return TokenResponse(
        access_token=create_access_token(str(courier.id), "courier"),
        role="courier",
    )


@app.get("/users/me", response_model=AdminUserOut)
def users_me(user: User = Depends(get_current_user)) -> AdminUserOut:
    return AdminUserOut.model_validate(user)


@app.get("/products", response_model=list[ProductOut])
def products(db: Session = Depends(get_db)) -> list[ProductOut]:
    rows = db.query(Product).filter(Product.is_available.is_(True)).order_by(Product.created_at.desc()).all()
    return [_product_out(row) for row in rows]


@app.post("/products/{product_id}/view")
def product_view(product_id: int, db: Session = Depends(get_db)) -> dict[str, int]:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    product.view_count += 1
    db.commit()
    return {"view_count": product.view_count}


@app.post("/admin/products", response_model=ProductOut)
def create_product(
    payload: ProductCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> ProductOut:
    product = Product(
        name=payload.name,
        audience=payload.audience,
        prices_json=payload.prices,
        image_asset=payload.image_asset,
        accent=payload.accent,
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    return _product_out(product)


@app.patch("/admin/products/{product_id}/availability", response_model=ProductOut)
def update_product_availability(
    product_id: int,
    available: bool,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> ProductOut:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    product.is_available = available
    db.commit()
    db.refresh(product)
    return _product_out(product)


@app.delete("/admin/products/{product_id}")
def delete_product(
    product_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> dict[str, bool]:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    db.delete(product)
    db.commit()
    return {"deleted": True}


@app.get("/admin/users", response_model=list[AdminUserOut])
def admin_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> list[AdminUserOut]:
    return db.query(User).filter(User.role != "admin").order_by(User.created_at.desc()).all()


@app.post("/admin/users", response_model=AdminUserOut)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> AdminUserOut:
    try:
        phone = normalize_phone(payload.phone)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if db.query(User).filter(User.phone == phone).first():
        raise HTTPException(status_code=409, detail="Phone already registered")
    user = User(
        name=payload.name,
        phone=phone,
        password_hash=hash_password(payload.password),
        role="buyer",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return AdminUserOut.model_validate(user)


@app.post("/admin/couriers", response_model=AdminUserOut)
def create_courier(
    payload: CourierCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> AdminUserOut:
    try:
        phone = normalize_phone(payload.phone)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if db.query(User).filter(User.phone == phone).first():
        raise HTTPException(status_code=409, detail="Phone already registered")
    courier = User(
        name=payload.name,
        phone=phone,
        password_hash=hash_password(payload.password),
        role="courier",
    )
    db.add(courier)
    db.commit()
    db.refresh(courier)
    return AdminUserOut.model_validate(courier)


@app.delete("/admin/users/{user_id}")
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> dict[str, bool]:
    user = db.get(User, user_id)
    if user is None or user.role == "admin":
        raise HTTPException(status_code=404, detail="User not found")
    db.delete(user)
    db.commit()
    return {"deleted": True}


@app.post("/orders", response_model=OrderOut)
def create_order(
    payload: OrderCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("buyer")),
) -> OrderOut:
    if payload.delivery and (payload.delivery_lat is None or payload.delivery_lng is None):
        raise HTTPException(status_code=400, detail="Delivery location is required")
    order = Order(
        buyer_id=user.id,
        buyer_phone=user.phone,
        status="new",
        items_json=payload.items,
        delivery_lat=payload.delivery_lat if payload.delivery else None,
        delivery_lng=payload.delivery_lng if payload.delivery else None,
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    return _order_out(order)


@app.get("/orders/mine", response_model=list[OrderOut])
def my_orders(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("buyer")),
) -> list[OrderOut]:
    rows = db.query(Order).filter(Order.buyer_id == user.id).order_by(Order.created_at.desc()).all()
    return [_order_out(row) for row in rows]


@app.get("/courier/orders", response_model=list[OrderOut])
def courier_orders(
    db: Session = Depends(get_db),
    courier: User = Depends(require_roles("courier")),
) -> list[OrderOut]:
    rows = db.query(Order).filter(
        (Order.courier_id == courier.id) | ((Order.courier_id.is_(None)) & (Order.status == "new"))
    ).order_by(Order.created_at.desc()).all()
    return [_order_out(row) for row in rows]


@app.post("/courier/orders/{order_id}/accept", response_model=OrderOut)
def accept_order(
    order_id: int,
    db: Session = Depends(get_db),
    courier: User = Depends(require_roles("courier")),
) -> OrderOut:
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.courier_id not in (None, courier.id):
        raise HTTPException(status_code=409, detail="Order already assigned")
    order.courier_id = courier.id
    order.status = "in transit"
    db.commit()
    db.refresh(order)
    return _order_out(order)


@app.patch("/courier/orders/{order_id}/status", response_model=OrderOut)
def courier_status(
    order_id: int,
    payload: StatusUpdate,
    db: Session = Depends(get_db),
    courier: User = Depends(require_roles("courier")),
) -> OrderOut:
    order = db.get(Order, order_id)
    if order is None or order.courier_id != courier.id:
        raise HTTPException(status_code=404, detail="Order not found")
    if payload.status not in {"in transit", "delivered"}:
        raise HTTPException(status_code=400, detail="Invalid status")
    order.status = payload.status
    db.commit()
    db.refresh(order)
    return _order_out(order)


@app.post("/courier/location", response_model=CourierLocationOut)
def courier_location(
    payload: CourierLocationIn,
    db: Session = Depends(get_db),
    courier: User = Depends(require_roles("courier")),
) -> CourierLocationOut:
    order = db.get(Order, payload.order_id)
    if order is None or order.courier_id != courier.id:
        raise HTTPException(status_code=404, detail="Order not found")
    location = db.query(CourierLocation).filter(
        CourierLocation.order_id == payload.order_id,
        CourierLocation.courier_id == courier.id,
    ).first()
    if location is None:
        location = CourierLocation(
            courier_id=courier.id,
            order_id=payload.order_id,
            latitude=payload.latitude,
            longitude=payload.longitude,
        )
        db.add(location)
    else:
        location.latitude = payload.latitude
        location.longitude = payload.longitude
        location.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(location)
    return CourierLocationOut.model_validate(location)


@app.get("/orders/{order_id}/courier-location", response_model=CourierLocationOut)
def order_location(
    order_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> CourierLocationOut:
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if user.role == "buyer" and order.buyer_id != user.id:
        raise HTTPException(status_code=403, detail="Permission denied")
    location = db.query(CourierLocation).filter(CourierLocation.order_id == order_id).first()
    if location is None:
        raise HTTPException(status_code=404, detail="Location not shared")
    return CourierLocationOut.model_validate(location)


@app.get("/admin/orders", response_model=list[OrderOut])
def admin_orders(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> list[OrderOut]:
    rows = db.query(Order).order_by(Order.created_at.desc()).all()
    return [_order_out(row) for row in rows]


@app.post("/admin/orders/{order_id}/assign/{courier_id}", response_model=OrderOut)
def assign_courier(
    order_id: int,
    courier_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> OrderOut:
    order = db.get(Order, order_id)
    courier = db.get(User, courier_id)
    if order is None or courier is None or courier.role != "courier":
        raise HTTPException(status_code=404, detail="Order or courier not found")
    order.courier_id = courier.id
    db.commit()
    db.refresh(order)
    return _order_out(order)


@app.post("/admin/orders/{order_id}/arrived", response_model=OrderOut)
async def mark_arrived(
    order_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> OrderOut:
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    order.status = "arrived"
    order.arrived_at = datetime.utcnow()
    db.commit()
    db.refresh(order)
    await send_sms(order.buyer_phone, "Your AttarAlii product has arrived.")
    return _order_out(order)


@app.get("/admin/analytics", response_model=AnalyticsOut)
def analytics(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> AnalyticsOut:
    products = db.query(Product).order_by(Product.view_count.desc()).limit(10).all()
    return AnalyticsOut(
        users=db.query(User).filter(User.role != "admin").count(),
        orders=db.query(Order).count(),
        products=db.query(Product).count(),
        top_products=[
            {"id": product.id, "name": product.name, "views": product.view_count}
            for product in products
        ],
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
