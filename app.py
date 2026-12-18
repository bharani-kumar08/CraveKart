"""CraveKart — Self-Contained Single-File Python Backend (Zero External Dependencies)."""

from __future__ import annotations

import base64
import copy
import hashlib
import hmac
import json
import os
import re
import tempfile
import time
import uuid
from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, RLock
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
FRONTEND_HTML = next(
    (
        p.resolve()
        for p in (
            BASE_DIR / "templates" / "index.html",
            BASE_DIR / "CraveKart" / "frontend" / "index.html",
            BASE_DIR / "frontend" / "index.html",
            BASE_DIR.parent / "frontend" / "index.html",
            BASE_DIR / "index.html",
        )
        if p.exists()
    ),
    (BASE_DIR / "templates" / "index.html").resolve(),
)
DATA_FILE = Path(os.getenv("CRAVEKART_DATA_FILE", str(Path(tempfile.gettempdir()) / "cravekart_data.json")))
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "5000"))
JWT_SECRET = os.getenv("JWT_SECRET_KEY", "cravekart-dev-secret-change-in-prod")
JWT_EXPIRES_HOURS = int(os.getenv("JWT_EXPIRES_HOURS", "24"))
AUTH_RATE_LIMIT = int(os.getenv("AUTH_RATE_LIMIT_PER_MINUTE", "30"))

# ---------------------------------------------------------------------------
# Domain Constants & Helpers
# ---------------------------------------------------------------------------
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^[0-9+\-\s()]{7,20}$")

PUBLIC_ROLES = {"CUSTOMER", "RESTAURANT", "DELIVERY_PARTNER"}
ROLE_ALIASES = {
    "customer": "CUSTOMER",
    "restaurant": "RESTAURANT",
    "delivery": "DELIVERY_PARTNER",
    "delivery_partner": "DELIVERY_PARTNER",
    "delivery partner": "DELIVERY_PARTNER",
    "admin": "ADMIN",
}

ORDER_STATUSES = [
    "PLACED", "CONFIRMED", "PREPARING", "READY_FOR_PICKUP",
    "PICKED_UP", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED",
]
ALLOWED_TRANSITIONS = {
    "PLACED": {"CONFIRMED", "CANCELLED"},
    "CONFIRMED": {"PREPARING", "CANCELLED"},
    "PREPARING": {"READY_FOR_PICKUP", "CANCELLED"},
    "READY_FOR_PICKUP": {"PICKED_UP"},
    "PICKED_UP": {"OUT_FOR_DELIVERY"},
    "OUT_FOR_DELIVERY": {"DELIVERED"},
    "DELIVERED": set(),
    "CANCELLED": set(),
}
ROLE_ALLOWED_TARGETS = {
    "CUSTOMER": {"CANCELLED"},
    "RESTAURANT": {"CONFIRMED", "PREPARING", "READY_FOR_PICKUP", "CANCELLED"},
    "DELIVERY_PARTNER": {"PICKED_UP", "OUT_FOR_DELIVERY", "DELIVERED"},
    "ADMIN": set(ORDER_STATUSES),
}
COUPONS = {
    "WELCOME50": {"type": "percent", "value": 50.0, "max_discount": 15.0, "min_order": 10.0, "label": "50% off up to $15"},
    "CRAVE20": {"type": "percent", "value": 20.0, "max_discount": 10.0, "min_order": 15.0, "label": "20% off up to $10"},
    "FREEDEL": {"type": "free_delivery", "value": 0.0, "max_discount": 10.0, "min_order": 12.0, "label": "Free delivery"},
}
TAX_RATE = 0.08
ALLOWED_PAYMENT_METHODS = {"COD", "TEST_PAYMENT", "DEMO_CARD", "DEMO_UPI", "DEMO_WALLET"}
ONLINE_DEMO_METHODS = {"TEST_PAYMENT", "DEMO_CARD", "DEMO_UPI", "DEMO_WALLET"}

DEFAULT_SITE_SETTINGS = {
    "setting_key": "global",
    "site_name": "CraveKart",
    "tagline": "Good Food. Great Mood.",
    "announcement_enabled": True,
    "announcement_text": "GET 50% OFF ON YOUR FIRST ORDER with code WELCOME50 — Delivered fresh in 30 mins!",
    "promo_headline": "GET 50% OFF ON YOUR FIRST ORDER",
    "promo_code": "WELCOME50",
    "maintenance_mode": False,
    "tax_rate": 0.08,
    "default_delivery_fee": 2.99,
    "support_email": "support@cravekart.app",
    "support_phone": "+1 (800) 555-CRAVE",
}

DEFAULT_CATEGORIES = [
    {"category_id": "burgers", "name": "Burgers", "slug": "burgers", "description": "Flame-grilled & gourmet burgers", "image_url": "https://images.unsplash.com/photo-1568901346375-23c9450c58cd?auto=format&fit=crop&w=400&q=80"},
    {"category_id": "pizza", "name": "Pizza", "slug": "pizza", "description": "Wood-fired & artisan crust pizzas", "image_url": "https://images.unsplash.com/photo-1565299624946-b28f40a0ae38?auto=format&fit=crop&w=400&q=80"},
    {"category_id": "indian", "name": "Indian", "slug": "indian", "description": "Rich curries, tandoori & naan", "image_url": "https://images.unsplash.com/photo-1585937421612-70a008356fbe?auto=format&fit=crop&w=400&q=80"},
    {"category_id": "biryani", "name": "Biryani", "slug": "biryani", "description": "Slow-cooked layered biryani", "image_url": "https://images.unsplash.com/photo-1563379091339-03b21ab4a4f8?auto=format&fit=crop&w=400&q=80"},
    {"category_id": "chinese", "name": "Chinese", "slug": "chinese", "description": "Wok-tossed noodles & dim sum", "image_url": "https://images.unsplash.com/photo-1585032226651-759b368d7246?auto=format&fit=crop&w=400&q=80"},
    {"category_id": "desserts", "name": "Desserts", "slug": "desserts", "description": "Cakes, pastries & sweets", "image_url": "https://images.unsplash.com/photo-1551024601-bec78aea704b?auto=format&fit=crop&w=400&q=80"},
    {"category_id": "beverages", "name": "Beverages", "slug": "beverages", "description": "Fresh shakes, coolers & coffee", "image_url": "https://images.unsplash.com/photo-1544145945-f90425340c7e?auto=format&fit=crop&w=400&q=80"},
    {"category_id": "healthy", "name": "Healthy Food", "slug": "healthy", "description": "Crisp salads & grain bowls", "image_url": "https://images.unsplash.com/photo-1512621776951-a57141f2eefd?auto=format&fit=crop&w=400&q=80"},
]


def clean_str(val: object, limit: int = 500) -> str:
    return "" if val is None else str(val).strip()[:limit]


def to_float(val: object, default: float = 0.0) -> float:
    try:
        return float(val)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def to_int(val: object, default: int = 0) -> int:
    try:
        return int(val)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def validate_password(password: str) -> str | None:
    if not password or len(password) < 8:
        return "Password must be at least 8 characters long."
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        return "Password must contain both letters and numbers."
    return None


def hash_password(password: str) -> str:
    salt = os.urandom(16).hex()
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000).hex()
    return f"pbkdf2_sha256${salt}${dk}"


def verify_password(password: str, stored: str) -> bool:
    if not stored or "$" not in stored:
        return False
    parts = stored.split("$")
    if len(parts) != 3 or parts[0] != "pbkdf2_sha256":
        return False
    _, salt, expected = parts
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000).hex()
    return hmac.compare_digest(actual, expected)


def _b64u_enc(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64u_dec(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def make_token(user: dict, purpose: str = "access", minutes: int | None = None) -> str:
    now = int(time.time())
    exp = now + (minutes * 60 if minutes else JWT_EXPIRES_HOURS * 3600)
    hdr = _b64u_enc(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    pay = _b64u_enc(json.dumps({"sub": user["user_id"], "email": user["email"], "role": user["role"], "purpose": purpose, "iat": now, "exp": exp}, separators=(",", ":")).encode())
    sig = _b64u_enc(hmac.new(JWT_SECRET.encode(), f"{hdr}.{pay}".encode(), hashlib.sha256).digest())
    return f"{hdr}.{pay}.{sig}"


def read_token(token: str, purpose: str = "access") -> dict | None:
    try:
        hdr, pay, sig = token.split(".")
        expected = _b64u_enc(hmac.new(JWT_SECRET.encode(), f"{hdr}.{pay}".encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return None
        claims = json.loads(_b64u_dec(pay))
        if claims.get("purpose") != purpose or int(claims.get("exp", 0)) < int(time.time()):
            return None
        return claims
    except Exception:
        return None


def sanitize_user(u: dict) -> dict:
    if not u:
        return {}
    return {
        "user_id": u["user_id"],
        "full_name": u.get("full_name", ""),
        "email": u.get("email", ""),
        "phone": u.get("phone", ""),
        "role": u.get("role", "CUSTOMER"),
        "is_active": u.get("is_active", True),
        "is_available": u.get("is_available", True),
        "avatar_url": u.get("avatar_url", ""),
        "vehicle_info": u.get("vehicle_info", ""),
        "created_at": u.get("created_at", ""),
        "updated_at": u.get("updated_at", ""),
    }


def format_restaurant(r: dict) -> dict:
    return {
        "restaurant_id": r["restaurant_id"],
        "owner_id": r.get("owner_id", ""),
        "name": r.get("name", ""),
        "description": r.get("description", ""),
        "cuisine_type": r.get("cuisine_type", ""),
        "address": r.get("address", ""),
        "city": r.get("city", ""),
        "phone": r.get("phone", ""),
        "image_url": r.get("image_url", ""),
        "rating": float(r.get("rating", 4.5)),
        "review_count": int(r.get("review_count", 0)),
        "delivery_time": r.get("delivery_time", "25-35 min"),
        "delivery_fee": float(r.get("delivery_fee", 2.99)),
        "min_order": float(r.get("min_order", 10.0)),
        "is_open": bool(r.get("is_open", True)),
        "is_featured": bool(r.get("is_featured", False)),
        "status": r.get("status", "PENDING"),
        "created_at": r.get("created_at", ""),
        "updated_at": r.get("updated_at", ""),
    }


def format_food(f: dict) -> dict:
    price = float(f.get("price", 0.0))
    disc = float(f.get("discount_percent", 0.0))
    return {
        "food_id": f["food_id"],
        "restaurant_id": f.get("restaurant_id", ""),
        "restaurant_name": f.get("restaurant_name", ""),
        "name": f.get("name", ""),
        "description": f.get("description", ""),
        "category": f.get("category", "Burgers"),
        "price": price,
        "discount_percent": disc,
        "final_price": round(price * (1.0 - disc / 100.0), 2),
        "image_url": f.get("image_url", ""),
        "rating": float(f.get("rating", 4.5)),
        "review_count": int(f.get("review_count", 0)),
        "prep_time": f.get("prep_time", "15-20 min"),
        "is_veg": bool(f.get("is_veg", False)),
        "is_available": bool(f.get("is_available", True)),
        "is_popular": f.get("is_popular", "false"),
        "calories": int(f.get("calories", 450)),
        "created_at": f.get("created_at", ""),
        "updated_at": f.get("updated_at", ""),
    }


# ---------------------------------------------------------------------------
# Thread-Safe JSON Store (Temp Dir — Keeps backend/ Clean)
# ---------------------------------------------------------------------------
TABLE_KEYS = {
    "Users": ("user_id", None),
    "Restaurants": ("restaurant_id", None),
    "FoodItems": ("food_id", None),
    "Orders": ("order_id", None),
    "Cart": ("user_id", "food_id"),
    "Wishlist": ("user_id", "item_id"),
    "Addresses": ("user_id", "address_id"),
    "Notifications": ("user_id", "notification_id"),
    "DeliveryAssignments": ("assignment_id", None),
    "Reviews": ("target_id", "review_id"),
    "Categories": ("category_id", None),
    "SiteSettings": ("setting_key", None),
}

GSI_DEFS = {
    "Users": {"email-index": ("email", None), "role-index": ("role", "created_at")},
    "Restaurants": {"owner-index": ("owner_id", None), "status-index": ("status", "rating")},
    "FoodItems": {"restaurant-index": ("restaurant_id", "category"), "category-index": ("category", "rating"), "featured-index": ("is_popular", "rating")},
    "Orders": {"customer-index": ("customer_id", "created_at"), "restaurant-index": ("restaurant_id", "created_at"), "status-index": ("status", "created_at")},
    "DeliveryAssignments": {"partner-index": ("partner_id", "assigned_at"), "order-index": ("order_id", None), "status-index": ("status", "assigned_at")},
    "Reviews": {"user-index": ("user_id", "created_at")},
}


class Store:
    def __init__(self, path: Path):
        self.path = path
        self._lock = RLock()
        self._tables: dict[str, list[dict]] = {k: [] for k in TABLE_KEYS}
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                for tbl in TABLE_KEYS:
                    self._tables[tbl] = raw.get(tbl, [])
            except Exception:
                pass
        self._seed()

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._tables, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def get_item(self, table: str, key: dict) -> dict | None:
        with self._lock:
            pk, sk = TABLE_KEYS[table]
            for r in self._tables[table]:
                if r.get(pk) == key.get(pk) and (sk is None or r.get(sk) == key.get(sk)):
                    return copy.deepcopy(r)
            return None

    def put_item(self, table: str, item: dict) -> dict:
        clean = copy.deepcopy(item)
        with self._lock:
            pk, sk = TABLE_KEYS[table]
            rows = self._tables[table]
            idx = next((i for i, r in enumerate(rows) if r.get(pk) == clean.get(pk) and (sk is None or r.get(sk) == clean.get(sk))), None)
            if idx is not None:
                rows[idx] = clean
            else:
                rows.append(clean)
            self._save()
            return copy.deepcopy(clean)

    def delete_item(self, table: str, key: dict) -> bool:
        with self._lock:
            pk, sk = TABLE_KEYS[table]
            before = len(self._tables[table])
            self._tables[table] = [r for r in self._tables[table] if not (r.get(pk) == key.get(pk) and (sk is None or r.get(sk) == key.get(sk)))]
            if len(self._tables[table]) != before:
                self._save()
                return True
            return False

    def query_by_pk(self, table: str, pk_val: Any, forward: bool = True) -> list[dict]:
        with self._lock:
            pk, sk = TABLE_KEYS[table]
            rows = [copy.deepcopy(r) for r in self._tables[table] if r.get(pk) == pk_val]
            if sk:
                rows.sort(key=lambda r: r.get(sk, ""), reverse=not forward)
            return rows

    def query_gsi(self, table: str, index: str, pk_val: Any, forward: bool = True) -> list[dict]:
        with self._lock:
            pk, sk = GSI_DEFS[table][index]
            rows = [copy.deepcopy(r) for r in self._tables[table] if r.get(pk) == pk_val]
            if sk:
                rows.sort(key=lambda r: r.get(sk, ""), reverse=not forward)
            return rows

    def list_all(self, table: str) -> list[dict]:
        with self._lock:
            return copy.deepcopy(self._tables[table])

    def clear_user_cart(self, uid: str):
        for item in self.query_by_pk("Cart", uid):
            self.delete_item("Cart", {"user_id": uid, "food_id": item["food_id"]})

    def create_notif(self, user_id: str, title: str, message: str, event_type: str, order_id: str = ""):
        now = datetime.now(timezone.utc)
        self.put_item("Notifications", {
            "user_id": user_id,
            "notification_id": f"{now.strftime('%Y%m%dT%H%M%S%fZ')}#{uuid.uuid4().hex[:8]}",
            "title": title, "message": message, "event_type": event_type,
            "order_id": order_id, "is_read": False, "created_at": now.isoformat(),
        })

    def _seed(self):
        now = datetime.now(timezone.utc).isoformat()
        for c in DEFAULT_CATEGORIES:
            if not self.get_item("Categories", {"category_id": c["category_id"]}):
                self.put_item("Categories", c)
        demo_users = [
            {"user_id": "usr_customer_demo", "full_name": "Priya Sharma", "email": "customer@cravekart.demo", "phone": "+1-555-0101", "password_hash": hash_password("Customer@123"), "role": "CUSTOMER", "is_active": True, "is_available": True, "created_at": now, "updated_at": now},
            {"user_id": "usr_restaurant_demo", "full_name": "Marco Rossi", "email": "restaurant@cravekart.demo", "phone": "+1-555-0102", "password_hash": hash_password("Restaurant@123"), "role": "RESTAURANT", "is_active": True, "is_available": True, "created_at": now, "updated_at": now},
            {"user_id": "usr_delivery_demo", "full_name": "Rahul Verma", "email": "delivery@cravekart.demo", "phone": "+1-555-0103", "password_hash": hash_password("Delivery@123"), "role": "DELIVERY_PARTNER", "is_active": True, "is_available": True, "vehicle_info": "Honda Activa • DL-05-CK-4021", "created_at": now, "updated_at": now},
            {"user_id": "usr_admin_bootstrap", "full_name": "CraveKart Super Admin", "email": "superadmin@cravekart.demo", "phone": "+1-555-0100", "password_hash": hash_password("SuperAdmin@123"), "role": "ADMIN", "is_active": True, "is_available": True, "created_at": now, "updated_at": now},
        ]
        for u in demo_users:
            if not self.query_gsi("Users", "email-index", u["email"]):
                self.put_item("Users", u)

        restaurants = [
            {"restaurant_id": "rst_01_dominos", "owner_id": "usr_restaurant_demo", "name": "Artisan Woodfire Pizza", "description": "Hand-stretched sourdough crusts baked in a blistering stone oven.", "cuisine_type": "Pizza • Italian", "address": "42 Maple Avenue, Downtown", "city": "Metro City", "phone": "+1-555-0201", "image_url": "https://images.unsplash.com/photo-1513104890138-7c749659a591?auto=format&fit=crop&w=800&q=80", "rating": 4.7, "review_count": 1240, "delivery_time": "25-30 min", "delivery_fee": 1.99, "min_order": 12.0, "is_open": True, "is_featured": True, "status": "APPROVED", "created_at": now, "updated_at": now},
            {"restaurant_id": "rst_02_burgerhouse", "owner_id": "usr_restaurant_demo", "name": "Smokehouse Craft Burgers", "description": "Double-seared smash patties, aged cheddar, and brioche buns.", "cuisine_type": "Burgers • Fast Food", "address": "18 Oakridge Plaza", "city": "Metro City", "phone": "+1-555-0202", "image_url": "https://images.unsplash.com/photo-1568901346375-23c9450c58cd?auto=format&fit=crop&w=800&q=80", "rating": 4.6, "review_count": 890, "delivery_time": "20-30 min", "delivery_fee": 2.49, "min_order": 10.0, "is_open": True, "is_featured": True, "status": "APPROVED", "created_at": now, "updated_at": now},
            {"restaurant_id": "rst_03_paradisebiryani", "owner_id": "usr_restaurant_demo", "name": "Royal Spice & Biryani", "description": "Saffron-infused Hyderabadi dum biryani and creamy curries.", "cuisine_type": "Biryani • Indian", "address": "109 Spice Market Road", "city": "Metro City", "phone": "+1-555-0203", "image_url": "https://images.unsplash.com/photo-1563379091339-03b21ab4a4f8?auto=format&fit=crop&w=800&q=80", "rating": 4.8, "review_count": 1560, "delivery_time": "30-40 min", "delivery_fee": 2.99, "min_order": 14.0, "is_open": True, "is_featured": True, "status": "APPROVED", "created_at": now, "updated_at": now},
            {"restaurant_id": "rst_04_wokstreet", "owner_id": "usr_restaurant_demo", "name": "Wok Street Kitchen", "description": "High-flame Sichuan noodles, dumplings, and chili bowls.", "cuisine_type": "Chinese • Asian", "address": "74 Lantern Lane", "city": "Metro City", "phone": "+1-555-0204", "image_url": "https://images.unsplash.com/photo-1585032226651-759b368d7246?auto=format&fit=crop&w=800&q=80", "rating": 4.5, "review_count": 640, "delivery_time": "25-35 min", "delivery_fee": 1.99, "min_order": 11.0, "is_open": True, "is_featured": True, "status": "APPROVED", "created_at": now, "updated_at": now},
            {"restaurant_id": "rst_05_greenbowl", "owner_id": "usr_restaurant_demo", "name": "GreenBowl Harvest", "description": "Protein bowls, cold-pressed juices, and wholesome organic salads.", "cuisine_type": "Healthy Food • Salads", "address": "210 Wellness Boulevard", "city": "Metro City", "phone": "+1-555-0205", "image_url": "https://images.unsplash.com/photo-1512621776951-a57141f2eefd?auto=format&fit=crop&w=800&q=80", "rating": 4.7, "review_count": 430, "delivery_time": "20-25 min", "delivery_fee": 1.49, "min_order": 10.0, "is_open": True, "is_featured": False, "status": "APPROVED", "created_at": now, "updated_at": now},
            {"restaurant_id": "rst_06_sugarbloom", "owner_id": "usr_restaurant_demo", "name": "SugarBloom Patisserie", "description": "Belgian chocolate cakes, pastries, and cold brew milkshakes.", "cuisine_type": "Desserts • Beverages", "address": "55 Bakery Square", "city": "Metro City", "phone": "+1-555-0206", "image_url": "https://images.unsplash.com/photo-1551024601-bec78aea704b?auto=format&fit=crop&w=800&q=80", "rating": 4.9, "review_count": 780, "delivery_time": "20-30 min", "delivery_fee": 1.99, "min_order": 8.0, "is_open": True, "is_featured": False, "status": "APPROVED", "created_at": now, "updated_at": now},
        ]
        for r in restaurants:
            if not self.get_item("Restaurants", {"restaurant_id": r["restaurant_id"]}):
                self.put_item("Restaurants", r)

        foods = [
            {"food_id": "fd_01_smoky_burger", "restaurant_id": "rst_02_burgerhouse", "restaurant_name": "Smokehouse Craft Burgers", "name": "Double Smokehouse Cheddar Burger", "description": "Two flame-seared patties, melted aged cheddar, caramelized onions, and smoky house sauce.", "category": "Burgers", "price": 13.99, "discount_percent": 15, "image_url": "https://images.unsplash.com/photo-1568901346375-23c9450c58cd?auto=format&fit=crop&w=800&q=80", "rating": 4.8, "review_count": 320, "prep_time": "15-20 min", "is_veg": False, "is_available": True, "is_popular": "true", "calories": 690, "created_at": now, "updated_at": now},
            {"food_id": "fd_02_crispy_chicken_burger", "restaurant_id": "rst_02_burgerhouse", "restaurant_name": "Smokehouse Craft Burgers", "name": "Nashville Crispy Chicken Burger", "description": "Buttermilk crispy chicken tossed in honey-chili glaze with dill pickles and slaw.", "category": "Burgers", "price": 12.49, "discount_percent": 10, "image_url": "https://images.unsplash.com/photo-1615297928064-24977384d0da?auto=format&fit=crop&w=800&q=80", "rating": 4.6, "review_count": 185, "prep_time": "15-20 min", "is_veg": False, "is_available": True, "is_popular": "true", "calories": 610, "created_at": now, "updated_at": now},
            {"food_id": "fd_03_pepperoni_pizza", "restaurant_id": "rst_01_dominos", "restaurant_name": "Artisan Woodfire Pizza", "name": "Woodfired Classic Pepperoni", "description": "Crisp sourdough crust, San Marzano tomatoes, mozzarella, and cup pepperoni.", "category": "Pizza", "price": 16.99, "discount_percent": 20, "image_url": "https://images.unsplash.com/photo-1628840042765-356cda07504e?auto=format&fit=crop&w=800&q=80", "rating": 4.9, "review_count": 412, "prep_time": "20-25 min", "is_veg": False, "is_available": True, "is_popular": "true", "calories": 780, "created_at": now, "updated_at": now},
            {"food_id": "fd_04_margherita_pizza", "restaurant_id": "rst_01_dominos", "restaurant_name": "Artisan Woodfire Pizza", "name": "Burrata & Basil Margherita", "description": "Fresh creamy burrata, sweet basil leaves, cherry tomatoes, and olive oil.", "category": "Pizza", "price": 14.99, "discount_percent": 0, "image_url": "https://images.unsplash.com/photo-1574071318508-1cdbab80d002?auto=format&fit=crop&w=800&q=80", "rating": 4.7, "review_count": 290, "prep_time": "18-22 min", "is_veg": True, "is_available": True, "is_popular": "true", "calories": 640, "created_at": now, "updated_at": now},
            {"food_id": "fd_05_hyderabadi_biryani", "restaurant_id": "rst_03_paradisebiryani", "restaurant_name": "Royal Spice & Biryani", "name": "Royal Hyderabadi Chicken Biryani", "description": "Long-grain aged basmati rice slow-cooked on dum with saffron and mint.", "category": "Biryani", "price": 15.99, "discount_percent": 15, "image_url": "https://images.unsplash.com/photo-1563379091339-03b21ab4a4f8?auto=format&fit=crop&w=800&q=80", "rating": 4.9, "review_count": 520, "prep_time": "20-30 min", "is_veg": False, "is_available": True, "is_popular": "true", "calories": 720, "created_at": now, "updated_at": now},
            {"food_id": "fd_06_paneer_butter_masala", "restaurant_id": "rst_03_paradisebiryani", "restaurant_name": "Royal Spice & Biryani", "name": "Smoked Paneer Tikka Masala & Naan", "description": "Char-grilled cottage cheese in velvety tomato-cashew gravy with garlic naan.", "category": "Indian", "price": 14.49, "discount_percent": 10, "image_url": "https://images.unsplash.com/photo-1585937421612-70a008356fbe?auto=format&fit=crop&w=800&q=80", "rating": 4.8, "review_count": 340, "prep_time": "20-25 min", "is_veg": True, "is_available": True, "is_popular": "true", "calories": 650, "created_at": now, "updated_at": now},
            {"food_id": "fd_07_schezwan_noodles", "restaurant_id": "rst_04_wokstreet", "restaurant_name": "Wok Street Kitchen", "name": "Wok-Tossed Chili Garlic Noodles", "description": "Hand-pulled noodles stir-fried with charred peppers, scallions, and chili paste.", "category": "Chinese", "price": 11.99, "discount_percent": 10, "image_url": "https://images.unsplash.com/photo-1585032226651-759b368d7246?auto=format&fit=crop&w=800&q=80", "rating": 4.6, "review_count": 215, "prep_time": "15-20 min", "is_veg": True, "is_available": True, "is_popular": "true", "calories": 530, "created_at": now, "updated_at": now},
            {"food_id": "fd_08_steamed_dumplings", "restaurant_id": "rst_04_wokstreet", "restaurant_name": "Wok Street Kitchen", "name": "Crispy Pan-Seared Dim Sum (8 pcs)", "description": "Hand-folded dumplings with ginger, shiitake mushroom, and soy-scallion dip.", "category": "Chinese", "price": 10.49, "discount_percent": 0, "image_url": "https://images.unsplash.com/photo-1496116218417-1a781b1c416c?auto=format&fit=crop&w=800&q=80", "rating": 4.7, "review_count": 175, "prep_time": "15-18 min", "is_veg": True, "is_available": True, "is_popular": "false", "calories": 420, "created_at": now, "updated_at": now},
            {"food_id": "fd_09_avocado_quinoa_bowl", "restaurant_id": "rst_05_greenbowl", "restaurant_name": "GreenBowl Harvest", "name": "Mediterranean Avocado & Quinoa Bowl", "description": "Tri-color quinoa, roasted chickpeas, avocado, feta, and lemon-herb dressing.", "category": "Healthy Food", "price": 13.49, "discount_percent": 10, "image_url": "https://images.unsplash.com/photo-1512621776951-a57141f2eefd?auto=format&fit=crop&w=800&q=80", "rating": 4.8, "review_count": 260, "prep_time": "12-15 min", "is_veg": True, "is_available": True, "is_popular": "true", "calories": 440, "created_at": now, "updated_at": now},
            {"food_id": "fd_10_belgian_lava_cake", "restaurant_id": "rst_06_sugarbloom", "restaurant_name": "SugarBloom Patisserie", "name": "Molten Belgian Chocolate Cake", "description": "Warm dark chocolate sponge with liquid hazelnut-ganache and vanilla cream.", "category": "Desserts", "price": 8.99, "discount_percent": 0, "image_url": "https://images.unsplash.com/photo-1563805042-7684c019e1cb?auto=format&fit=crop&w=800&q=80", "rating": 4.9, "review_count": 395, "prep_time": "10-15 min", "is_veg": True, "is_available": True, "is_popular": "true", "calories": 490, "created_at": now, "updated_at": now},
            {"food_id": "fd_11_mango_smoothie", "restaurant_id": "rst_06_sugarbloom", "restaurant_name": "SugarBloom Patisserie", "name": "Alphonso Mango & Passionfruit Cooler", "description": "Chilled pureed Alphonso mango blended with sparkling passionfruit and mint.", "category": "Beverages", "price": 5.99, "discount_percent": 0, "image_url": "https://images.unsplash.com/photo-1544145945-f90425340c7e?auto=format&fit=crop&w=800&q=80", "rating": 4.7, "review_count": 140, "prep_time": "5-10 min", "is_veg": True, "is_available": True, "is_popular": "false", "calories": 190, "created_at": now, "updated_at": now},
            {"food_id": "fd_12_iced_caramel_latte", "restaurant_id": "rst_06_sugarbloom", "restaurant_name": "SugarBloom Patisserie", "name": "Artisan Iced Caramel Cold Brew", "description": "Slow-steeped Arabica cold brew over ice with salted caramel foam.", "category": "Beverages", "price": 5.49, "discount_percent": 15, "image_url": "https://images.unsplash.com/photo-1461023058943-07fcbe16d735?auto=format&fit=crop&w=800&q=80", "rating": 4.8, "review_count": 210, "prep_time": "5-10 min", "is_veg": True, "is_available": True, "is_popular": "false", "calories": 160, "created_at": now, "updated_at": now},
        ]
        for f in foods:
            if not self.get_item("FoodItems", {"food_id": f["food_id"]}):
                self.put_item("FoodItems", f)


DB = Store(DATA_FILE)
RATE_LOCK = Lock()
RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


# ---------------------------------------------------------------------------
# Business Helpers
# ---------------------------------------------------------------------------
def site_settings() -> dict:
    saved = DB.get_item("SiteSettings", {"setting_key": "global"}) or {}
    m = {**DEFAULT_SITE_SETTINGS, **saved}
    m["tax_rate"] = float(m.get("tax_rate", TAX_RATE))
    m["default_delivery_fee"] = float(m.get("default_delivery_fee", 2.99))
    m["announcement_enabled"] = bool(m.get("announcement_enabled", True))
    m["maintenance_mode"] = bool(m.get("maintenance_mode", False))
    return m


def compute_totals(items: list[dict], delivery_fee: float = 2.99, coupon_code: str | None = None, tax_rate: float = TAX_RATE) -> dict:
    subtotal = round(sum(float(i["unit_price"]) * int(i["quantity"]) for i in items), 2)
    discount = 0.0
    applied = None
    fee = round(float(delivery_fee), 2)
    if coupon_code:
        c_code = coupon_code.strip().upper()
        c = COUPONS.get(c_code)
        if c and subtotal >= c["min_order"]:
            applied = c_code
            if c["type"] == "percent":
                discount = round(min(subtotal * (c["value"] / 100.0), c["max_discount"]), 2)
            elif c["type"] == "free_delivery":
                discount = fee
                fee = 0.0
    taxable = max(0.0, subtotal - (discount if applied != "FREEDEL" else 0.0))
    tax = round(taxable * float(tax_rate), 2)
    return {"subtotal": subtotal, "discount": discount, "delivery_fee": fee, "tax": tax, "total": round(max(0.0, taxable + fee + tax), 2), "coupon_code": applied}


def process_demo_payment(method: str, raw_details: dict | None, amount: float) -> tuple[bool, str, dict]:
    details = raw_details if isinstance(raw_details, dict) else {}
    now = datetime.now(timezone.utc).isoformat()
    if method == "COD":
        return True, "", {"status": "PENDING_COD", "note": "Pay cash upon delivery", "details": {"mode": "CASH_ON_DELIVERY", "is_real_payment": False, "channel": "Cash on Delivery", "amount": round(amount, 2), "updated_at": now}}
    if bool(details.get("simulate_decline")) or clean_str(details.get("card_last4"), 4) == "0002":
        return False, "Demo payment declined by simulated test card (0002). Try card ending in 4242, Demo UPI, or COD.", {}
    label = {
        "DEMO_CARD": f"{clean_str(details.get('card_brand'), 20) or 'Visa'} •••• {clean_str(details.get('card_last4'), 4) or '4242'}",
        "DEMO_UPI": f"UPI ({clean_str(details.get('upi_id'), 80) or 'demo@cravekart'})",
        "DEMO_WALLET": f"Wallet ({clean_str(details.get('wallet_name'), 40) or 'CravePay Demo'})",
        "TEST_PAYMENT": "Test Checkout Sandbox",
    }.get(method, "Demo Sandbox")
    txn_id = f"txn_demo_{uuid.uuid4().hex[:12].upper()}"
    return True, "", {"status": "PAID_DEMO", "note": f"Simulated demo payment via {label}", "details": {"mode": "DEMO_SANDBOX", "is_real_payment": False, "transaction_id": txn_id, "channel": label, "card_holder": clean_str(details.get("card_holder"), 80), "amount": round(amount, 2), "paid_at": now}}


def cart_payload(uid: str, coupon: str | None = None) -> dict:
    rows = DB.query_by_pk("Cart", uid)
    enriched, rids = [], set()
    for row in rows:
        food = DB.get_item("FoodItems", {"food_id": row["food_id"]})
        if not food or not food.get("is_available", True):
            continue
        ff = format_food(food)
        qty = max(1, int(row.get("quantity", 1)))
        rids.add(ff["restaurant_id"])
        enriched.append({"food_id": ff["food_id"], "restaurant_id": ff["restaurant_id"], "restaurant_name": ff["restaurant_name"], "name": ff["name"], "image_url": ff["image_url"], "price": ff["price"], "discount_percent": ff["discount_percent"], "unit_price": ff["final_price"], "quantity": qty, "line_total": round(ff["final_price"] * qty, 2)})
    fee = 0.0
    if rids:
        r = DB.get_item("Restaurants", {"restaurant_id": next(iter(rids))})
        fee = float(r.get("delivery_fee", 2.99)) if r else 2.99
    totals = compute_totals(enriched, fee, coupon, site_settings()["tax_rate"]) if enriched else {"subtotal": 0.0, "discount": 0.0, "delivery_fee": 0.0, "tax": 0.0, "total": 0.0, "coupon_code": None}
    return {"items": enriched, "summary": totals}


def transition_order(order: dict, next_status: str, actor: dict, note: str = "") -> tuple[bool, str, dict]:
    cur = order["status"]
    if next_status not in ORDER_STATUSES or next_status == cur or next_status not in ALLOWED_TRANSITIONS.get(cur, set()) or next_status not in ROLE_ALLOWED_TARGETS.get(actor["role"], set()):
        return False, f"Cannot transition order from {cur} to {next_status} as {actor['role']}.", order
    if actor["role"] == "CUSTOMER" and cur not in {"PLACED", "CONFIRMED"}:
        return False, "Customers can only cancel before preparation.", order
    now = datetime.now(timezone.utc).isoformat()
    order["status"], order["updated_at"] = next_status, now
    order.setdefault("status_history", []).append({"status": next_status, "timestamp": now, "updated_by": actor["user_id"], "role": actor["role"], "note": note})
    DB.put_item("Orders", order)

    if next_status == "READY_FOR_PICKUP" and not DB.query_gsi("DeliveryAssignments", "order-index", order["order_id"]):
        partners = [p for p in DB.query_gsi("Users", "role-index", "DELIVERY_PARTNER") if p.get("is_active", True)]
        avail = [p for p in partners if p.get("is_available", True)] or partners
        if avail:
            p = avail[0]
            asg = {
                "assignment_id": f"asg_{uuid.uuid4().hex[:12]}", "order_id": order["order_id"], "partner_id": p["user_id"],
                "partner_name": p.get("full_name", "Rider"), "partner_phone": p.get("phone", ""),
                "restaurant_id": order["restaurant_id"], "restaurant_name": order.get("restaurant_name", ""),
                "restaurant_address": order.get("restaurant_address", ""), "customer_id": order["customer_id"],
                "customer_name": order.get("customer_name", ""), "customer_phone": order.get("customer_phone", ""),
                "delivery_address": order.get("delivery_address", {}), "order_total": float(order.get("total", 0)),
                "delivery_earning": round(max(3.5, float(order.get("delivery_fee", 2.99)) + 1.5), 2),
                "status": "ASSIGNED", "tracking_mode": "SIMULATED",
                "current_location": {"lat": 28.6139, "lng": 77.2090, "label": "Heading to restaurant", "updated_at": now},
                "assigned_at": now, "updated_at": now,
            }
            DB.put_item("DeliveryAssignments", asg)
            order["delivery_partner_id"], order["delivery_partner_name"], order["assignment_id"] = p["user_id"], p.get("full_name", "Rider"), asg["assignment_id"]
            DB.put_item("Orders", order)
            DB.create_notif(p["user_id"], "New Delivery Assignment", f"Assigned order #{order['order_id'][-6:].upper()}.", "DELIVERY_ASSIGNED", order["order_id"])

    if (asgs := DB.query_gsi("DeliveryAssignments", "order-index", order["order_id"])) and next_status in {"PICKED_UP", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"}:
        asg = asgs[0]
        asg["status"], asg["updated_at"] = next_status, now
        DB.put_item("DeliveryAssignments", asg)

    rest = DB.get_item("Restaurants", {"restaurant_id": order["restaurant_id"]})
    for uid in {order["customer_id"], rest.get("owner_id", "") if rest else "", order.get("delivery_partner_id", "")} - {""}:
        DB.create_notif(uid, f"Order {next_status.replace('_', ' ').title()}", f"Order #{order['order_id'][-6:].upper()} is now {next_status.replace('_', ' ')}.", f"ORDER_{next_status}", order["order_id"])
    return True, "", order


# ---------------------------------------------------------------------------
# HTTP Server & Router
# ---------------------------------------------------------------------------
class CraveKartHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[{self.log_date_time_string()}] {fmt % args}")

    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def _ok(self, data: Any = None, msg: str = "OK", status: int = 200) -> None:
        self._send_json({"success": True, "message": msg, "data": data}, status)

    def _err(self, msg: str, status: int = 400) -> None:
        self._send_json({"success": False, "message": msg}, status)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return {}

    def _auth_user(self, required: bool = True) -> dict | None:
        hdr = self.headers.get("Authorization", "")
        if not hdr.startswith("Bearer "):
            if required:
                self._err("Authentication token is missing.", 401)
            return None
        claims = read_token(hdr.split(" ", 1)[1].strip(), "access")
        if not claims:
            if required:
                self._err("Invalid or expired token.", 401)
            return None
        user = DB.get_item("Users", {"user_id": claims["sub"]})
        if not user:
            if required:
                self._err("Account not found.", 401)
            return None
        if not user.get("is_active", True):
            if required:
                self._err("Account suspended. Contact support.", 403)
            return None
        return user

    def _require_roles(self, *roles: str) -> dict | None:
        u = self._auth_user(True)
        if not u:
            return None
        if u.get("role") not in roles:
            self._err("Permission denied.", 403)
            return None
        return u

    def _rate_ok(self, endpoint: str) -> bool:
        ip = (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()
        key = f"{ip}:{endpoint}"
        now = time.time()
        with RATE_LOCK:
            q = RATE_BUCKETS[key]
            while q and q[0] < now - 60:
                q.popleft()
            if len(q) >= AUTH_RATE_LIMIT:
                self._err("Too many requests. Wait a minute and try again.", 429)
                return False
            q.append(now)
        return True

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PUT(self) -> None:
        self._dispatch("PUT")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def _dispatch(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        qs = {k: v[0] for k, v in parse_qs(parsed.query).items()}

        try:
            # Frontend HTML
            if method == "GET" and path == "/":
                if FRONTEND_HTML.exists():
                    html = FRONTEND_HTML.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(html)))
                    self.end_headers()
                    self.wfile.write(html)
                else:
                    self._ok({"service": "CraveKart API"}, "Frontend index.html not found.")
                return

            # Health & Config
            if method == "GET" and path == "/api/health":
                self._ok({"service": "CraveKart API", "database": {"storage_backend": "local", "connected": True, "data_file": str(DATA_FILE)}}, "CraveKart API is healthy.")
                return
            if method == "GET" and path == "/api/site/config":
                self._ok({"settings": site_settings()})
                return

            # Auth
            if method == "POST" and path == "/api/auth/register":
                if not self._rate_ok("register"):
                    return
                d = self._body()
                name, email, phone = clean_str(d.get("full_name"), 120), clean_str(d.get("email"), 180).lower(), clean_str(d.get("phone"), 30)
                pw, cpw = d.get("password") or "", d.get("confirm_password")
                role = ROLE_ALIASES.get(clean_str(d.get("role"), 40).lower(), clean_str(d.get("role"), 40).upper() or "CUSTOMER")
                if not name or not EMAIL_RE.match(email) or not PHONE_RE.match(phone):
                    return self._err("Valid full name, email, and phone number are required.", 400)
                if (pw_err := validate_password(pw)):
                    return self._err(pw_err, 400)
                if cpw is not None and pw != cpw:
                    return self._err("Passwords do not match.", 400)
                if role == "ADMIN" or role not in PUBLIC_ROLES:
                    return self._err("Invalid role. Allowed: Customer, Restaurant, Delivery Partner.", 403 if role == "ADMIN" else 400)
                if DB.query_gsi("Users", "email-index", email):
                    return self._err("An account with this email already exists.", 409)
                now = datetime.now(timezone.utc).isoformat()
                uid = f"usr_{uuid.uuid4().hex[:12]}"
                user = {"user_id": uid, "full_name": name, "email": email, "phone": phone, "password_hash": hash_password(pw), "role": role, "is_active": True, "is_available": True, "vehicle_info": clean_str(d.get("vehicle_info"), 120) if role == "DELIVERY_PARTNER" else "", "created_at": now, "updated_at": now}
                DB.put_item("Users", user)
                return self._ok({"token": make_token(user), "user": sanitize_user(user)}, "Account created successfully.", 201)

            if method == "POST" and path == "/api/auth/login":
                if not self._rate_ok("login"):
                    return
                d = self._body()
                email, pw = clean_str(d.get("email"), 180).lower(), d.get("password") or ""
                if not email or not pw:
                    return self._err("Email and password are required.", 400)
                matches = DB.query_gsi("Users", "email-index", email)
                u = matches[0] if matches else None
                if not u or not verify_password(pw, u.get("password_hash", "")):
                    return self._err("Invalid email or password.", 401)
                if not u.get("is_active", True):
                    return self._err("This account has been suspended.", 403)
                return self._ok({"token": make_token(u), "user": sanitize_user(u)}, "Signed in successfully.")

            if method == "GET" and path == "/api/auth/me":
                if (u := self._auth_user(True)):
                    self._ok({"user": sanitize_user(u)})
                return

            if method == "POST" and path == "/api/auth/forgot-password":
                d = self._body()
                email = clean_str(d.get("email"), 180).lower()
                if not EMAIL_RE.match(email):
                    return self._err("Please provide a valid email address.", 400)
                payload: dict[str, Any] = {"sent": True, "instructions": "Reset token generated."}
                if (matches := DB.query_gsi("Users", "email-index", email)):
                    u = matches[0]
                    DB.create_notif(u["user_id"], "Password Reset Requested", "A password reset was requested.", "PASSWORD_RESET")
                    payload["dev_reset_token"] = make_token(u, purpose="password_reset", minutes=30)
                return self._ok(payload)

            if method == "POST" and path == "/api/auth/reset-password":
                d = self._body()
                tok, npw, cpw = clean_str(d.get("token"), 1000), d.get("new_password") or "", d.get("confirm_password")
                if (pw_err := validate_password(npw)):
                    return self._err(pw_err, 400)
                if cpw is not None and npw != cpw:
                    return self._err("Passwords do not match.", 400)
                claims = read_token(tok, "password_reset")
                if not claims:
                    return self._err("Invalid or expired reset token.", 400)
                u = DB.get_item("Users", {"user_id": claims["sub"]})
                if not u:
                    return self._err("User not found.", 404)
                u["password_hash"], u["updated_at"] = hash_password(npw), datetime.now(timezone.utc).isoformat()
                DB.put_item("Users", u)
                return self._ok({"reset": True}, "Password reset successfully.")

            # Restaurants
            if method == "GET" and path == "/api/restaurants":
                s = clean_str(qs.get("search"), 100).lower()
                c = clean_str(qs.get("cuisine"), 100).lower()
                u = self._auth_user(False)
                if qs.get("mine", "").lower() == "true":
                    if not u:
                        return self._err("Authentication required.", 401)
                    items = DB.query_gsi("Restaurants", "owner-index", u["user_id"])
                else:
                    items = DB.query_gsi("Restaurants", "status-index", "APPROVED", forward=False)
                res = [format_restaurant(r) for r in items]
                if s:
                    res = [r for r in res if s in r["name"].lower() or s in r["cuisine_type"].lower() or s in r["description"].lower()]
                if c and c != "all":
                    res = [r for r in res if c in r["cuisine_type"].lower()]
                return self._ok({"restaurants": res})

            if method == "POST" and path == "/api/restaurants":
                if not (a := self._require_roles("RESTAURANT", "ADMIN")):
                    return
                d = self._body()
                name, cuisine, addr = clean_str(d.get("name"), 140), clean_str(d.get("cuisine_type"), 120), clean_str(d.get("address"), 240)
                if not name or not cuisine or not addr:
                    return self._err("Name, cuisine type, and address are required.", 400)
                now = datetime.now(timezone.utc).isoformat()
                rest = {"restaurant_id": f"rst_{uuid.uuid4().hex[:12]}", "owner_id": a["user_id"], "name": name, "description": clean_str(d.get("description"), 500), "cuisine_type": cuisine, "address": addr, "city": clean_str(d.get("city"), 80) or "Metro City", "phone": a.get("phone", ""), "image_url": clean_str(d.get("image_url"), 500) or "https://images.unsplash.com/photo-1517248135467-4c7edcad34c4?auto=format&fit=crop&w=800&q=80", "rating": 4.5, "review_count": 0, "delivery_time": "25-35 min", "delivery_fee": max(0.0, to_float(d.get("delivery_fee"), 2.99)), "min_order": 10.0, "is_open": True, "is_featured": False, "status": "APPROVED" if a["role"] == "ADMIN" else "PENDING", "created_at": now, "updated_at": now}
                DB.put_item("Restaurants", rest)
                return self._ok({"restaurant": format_restaurant(rest)}, "Restaurant created.", 201)

            if (m := re.fullmatch(r"/api/restaurants/([^/]+)/reviews", path)) and method == "POST":
                if not (u := self._auth_user(True)):
                    return
                rid = unquote(m.group(1))
                rest = DB.get_item("Restaurants", {"restaurant_id": rid})
                if not rest:
                    return self._err("Restaurant not found.", 404)
                d = self._body()
                rating, comment = to_float(d.get("rating"), 0), clean_str(d.get("comment"), 500)
                if rating < 1 or rating > 5 or not comment:
                    return self._err("Valid rating and comment required.", 400)
                now = datetime.now(timezone.utc).isoformat()
                rev = {"target_id": rid, "review_id": f"{now}#{uuid.uuid4().hex[:8]}", "user_id": u["user_id"], "user_name": u.get("full_name", "Customer"), "rating": round(rating, 1), "comment": comment, "created_at": now}
                DB.put_item("Reviews", rev)
                all_r = DB.query_by_pk("Reviews", rid)
                rest["rating"] = round(sum(float(x["rating"]) for x in all_r) / len(all_r), 1)
                rest["review_count"] = len(all_r)
                DB.put_item("Restaurants", rest)
                return self._ok({"review": rev}, "Review submitted!", 201)

            if (m := re.fullmatch(r"/api/restaurants/([^/]+)", path)):
                rid = unquote(m.group(1))
                item = DB.get_item("Restaurants", {"restaurant_id": rid})
                if not item:
                    return self._err("Restaurant not found.", 404)
                if method == "GET":
                    u = self._auth_user(False)
                    priv = u and (u.get("role") == "ADMIN" or u.get("user_id") == item.get("owner_id"))
                    foods = DB.query_gsi("FoodItems", "restaurant-index", rid)
                    if not priv:
                        foods = [f for f in foods if f.get("is_available", True)]
                    return self._ok({"restaurant": format_restaurant(item), "menu": [format_food(f) for f in foods], "reviews": DB.query_by_pk("Reviews", rid, forward=False)})
                if method == "PUT":
                    if not (a := self._require_roles("RESTAURANT", "ADMIN")):
                        return
                    if a["role"] != "ADMIN" and item.get("owner_id") != a["user_id"]:
                        return self._err("Forbidden.", 403)
                    d = self._body()
                    for f in ("name", "description", "cuisine_type", "address", "city", "phone", "image_url", "delivery_time"):
                        if f in d and d[f] is not None:
                            item[f] = clean_str(d[f], 500)
                    if "is_open" in d:
                        item["is_open"] = bool(d["is_open"])
                    item["updated_at"] = datetime.now(timezone.utc).isoformat()
                    DB.put_item("Restaurants", item)
                    return self._ok({"restaurant": format_restaurant(item)}, "Restaurant updated.")

            # Foods
            if method == "GET" and path == "/api/foods/categories":
                return self._ok({"categories": DB.list_all("Categories") or DEFAULT_CATEGORIES})

            if method == "GET" and path == "/api/foods":
                cat, rid, s = clean_str(qs.get("category"), 80), clean_str(qs.get("restaurant_id"), 80), clean_str(qs.get("search"), 120).lower()
                if rid:
                    items = DB.query_gsi("FoodItems", "restaurant-index", rid)
                elif cat and cat.lower() != "all":
                    items = DB.query_gsi("FoodItems", "category-index", cat, forward=False) or [f for f in DB.list_all("FoodItems") if f.get("category", "").lower() == cat.lower()]
                elif qs.get("popular", "").lower() == "true":
                    items = DB.query_gsi("FoodItems", "featured-index", "true", forward=False)
                else:
                    items = DB.list_all("FoodItems")
                foods = [format_food(f) for f in items]
                if qs.get("include_unavailable", "").lower() != "true":
                    foods = [f for f in foods if f["is_available"]]
                if qs.get("veg", "").lower() == "true":
                    foods = [f for f in foods if f["is_veg"]]
                if s:
                    foods = [f for f in foods if s in f["name"].lower() or s in f["description"].lower() or s in f["category"].lower() or s in f["restaurant_name"].lower()]
                return self._ok({"foods": foods})

            if method == "POST" and path == "/api/foods":
                if not (a := self._require_roles("RESTAURANT", "ADMIN")):
                    return
                d = self._body()
                rid, name, price = clean_str(d.get("restaurant_id"), 80), clean_str(d.get("name"), 140), to_float(d.get("price"), -1)
                if not name or price <= 0:
                    return self._err("Food name and positive price required.", 400)
                if not rid:
                    owned = DB.query_gsi("Restaurants", "owner-index", a["user_id"])
                    if not owned:
                        return self._err("Create a restaurant profile first.", 400)
                    rest, rid = owned[0], owned[0]["restaurant_id"]
                else:
                    rest = DB.get_item("Restaurants", {"restaurant_id": rid})
                    if not rest:
                        return self._err("Restaurant not found.", 404)
                if a["role"] != "ADMIN" and rest.get("owner_id") != a["user_id"]:
                    return self._err("Forbidden.", 403)
                now = datetime.now(timezone.utc).isoformat()
                food = {"food_id": f"fd_{uuid.uuid4().hex[:12]}", "restaurant_id": rid, "restaurant_name": rest.get("name", ""), "name": name, "description": clean_str(d.get("description"), 500), "category": clean_str(d.get("category"), 60) or "Burgers", "price": round(price, 2), "discount_percent": max(0.0, min(90.0, to_float(d.get("discount_percent"), 0))), "image_url": clean_str(d.get("image_url"), 500) or "https://images.unsplash.com/photo-1546069901-ba9599a7e63c?auto=format&fit=crop&w=800&q=80", "rating": 4.6, "review_count": 0, "prep_time": "15-20 min", "is_veg": bool(d.get("is_veg", False)), "is_available": bool(d.get("is_available", True)), "is_popular": "true" if d.get("is_popular") else "false", "calories": 450, "created_at": now, "updated_at": now}
                DB.put_item("FoodItems", food)
                return self._ok({"food": format_food(food)}, "Menu item added.", 201)

            if (m := re.fullmatch(r"/api/foods/([^/]+)", path)):
                fid = unquote(m.group(1))
                item = DB.get_item("FoodItems", {"food_id": fid})
                if not item:
                    return self._err("Food not found.", 404)
                if method == "GET":
                    return self._ok({"food": format_food(item), "restaurant": DB.get_item("Restaurants", {"restaurant_id": item["restaurant_id"]}), "reviews": DB.query_by_pk("Reviews", fid, forward=False)})
                if not (a := self._require_roles("RESTAURANT", "ADMIN")):
                    return
                rest = DB.get_item("Restaurants", {"restaurant_id": item["restaurant_id"]})
                if a["role"] != "ADMIN" and (not rest or rest.get("owner_id") != a["user_id"]):
                    return self._err("Forbidden.", 403)
                if method == "PUT":
                    d = self._body()
                    for f in ("name", "description", "category", "image_url"):
                        if f in d and d[f] is not None:
                            item[f] = clean_str(d[f], 500)
                    if "price" in d and to_float(d["price"], 0) > 0:
                        item["price"] = round(to_float(d["price"]), 2)
                    for b in ("is_veg", "is_available"):
                        if b in d:
                            item[b] = bool(d[b])
                    item["updated_at"] = datetime.now(timezone.utc).isoformat()
                    DB.put_item("FoodItems", item)
                    return self._ok({"food": format_food(item)}, "Updated.")
                if method == "DELETE":
                    DB.delete_item("FoodItems", {"food_id": fid})
                    return self._ok({"deleted": True}, "Deleted.")

            # Cart
            if path == "/api/cart":
                if not (u := self._auth_user(True)):
                    return
                if method == "GET":
                    return self._ok(cart_payload(u["user_id"], clean_str(qs.get("coupon"), 40) or None))
                if method == "POST":
                    d = self._body()
                    fid, qty, replace = clean_str(d.get("food_id"), 80), max(1, to_int(d.get("quantity"), 1)), bool(d.get("replace_restaurant", False))
                    food = DB.get_item("FoodItems", {"food_id": fid})
                    if not food or not food.get("is_available", True):
                        return self._err("Food unavailable.", 404)
                    rows = DB.query_by_pk("Cart", u["user_id"])
                    if rows and rows[0].get("restaurant_id") != food["restaurant_id"]:
                        if not replace:
                            return self._err("Cart contains items from another restaurant.", 409)
                        DB.clear_user_cart(u["user_id"])
                        rows = []
                    cur = next((r for r in rows if r["food_id"] == fid), None)
                    DB.put_item("Cart", {"user_id": u["user_id"], "food_id": fid, "restaurant_id": food["restaurant_id"], "quantity": min((int(cur["quantity"]) + qty) if cur else qty, 50), "updated_at": datetime.now(timezone.utc).isoformat()})
                    return self._ok(cart_payload(u["user_id"]), "Added to cart.")
                if method == "DELETE":
                    DB.clear_user_cart(u["user_id"])
                    return self._ok(cart_payload(u["user_id"]), "Cart cleared.")

            if (m := re.fullmatch(r"/api/cart/([^/]+)", path)):
                if not (u := self._auth_user(True)):
                    return
                fid = unquote(m.group(1))
                if method == "PUT":
                    qty = to_int(self._body().get("quantity"), 1)
                    ex = DB.get_item("Cart", {"user_id": u["user_id"], "food_id": fid})
                    if not ex:
                        return self._err("Cart item not found.", 404)
                    if qty <= 0:
                        DB.delete_item("Cart", {"user_id": u["user_id"], "food_id": fid})
                    else:
                        ex["quantity"] = min(qty, 50)
                        DB.put_item("Cart", ex)
                    return self._ok(cart_payload(u["user_id"]), "Cart updated.")
                if method == "DELETE":
                    DB.delete_item("Cart", {"user_id": u["user_id"], "food_id": fid})
                    return self._ok(cart_payload(u["user_id"]), "Removed.")

            # Orders
            if method == "GET" and path == "/api/orders/coupons":
                return self._ok({"coupons": [{"code": k, "label": v["label"], "min_order": v["min_order"]} for k, v in COUPONS.items()]})

            if path == "/api/orders":
                if not (u := self._auth_user(True)):
                    return
                if method == "GET":
                    if u["role"] == "ADMIN":
                        orders = DB.list_all("Orders")
                    elif u["role"] == "RESTAURANT":
                        orders = [o for r in DB.query_gsi("Restaurants", "owner-index", u["user_id"]) for o in DB.query_gsi("Orders", "restaurant-index", r["restaurant_id"], forward=False)]
                    elif u["role"] == "DELIVERY_PARTNER":
                        orders = [o for a in DB.query_gsi("DeliveryAssignments", "partner-index", u["user_id"], forward=False) if (o := DB.get_item("Orders", {"order_id": a["order_id"]}))]
                    else:
                        orders = DB.query_gsi("Orders", "customer-index", u["user_id"], forward=False)
                    orders.sort(key=lambda o: o.get("created_at", ""), reverse=True)
                    return self._ok({"orders": orders})
                if method == "POST":
                    d = self._body()
                    pm = clean_str(d.get("payment_method"), 30).upper() or "COD"
                    if pm not in ALLOWED_PAYMENT_METHODS:
                        return self._err("Unsupported payment method.", 400)
                    addr = d.get("delivery_address")
                    if not isinstance(addr, dict) or not clean_str(addr.get("street"), 200):
                        return self._err("Delivery street address is required.", 400)
                    clean_addr = {"label": clean_str(addr.get("label"), 40) or "Home", "street": clean_str(addr.get("street"), 200), "city": clean_str(addr.get("city"), 80) or "Metro City", "postal_code": clean_str(addr.get("postal_code"), 20)}
                    raw_items = d.get("items") or DB.query_by_pk("Cart", u["user_id"])
                    if not raw_items:
                        return self._err("Cart is empty.", 400)
                    items, rid = [], None
                    for row in raw_items:
                        food = DB.get_item("FoodItems", {"food_id": clean_str(row.get("food_id"), 80)})
                        if not food or not food.get("is_available", True):
                            return self._err("Selected item unavailable.", 400)
                        if rid is None:
                            rid = food["restaurant_id"]
                        elif food["restaurant_id"] != rid:
                            return self._err("Items must belong to one restaurant.", 400)
                        ff = format_food(food)
                        q = max(1, to_int(row.get("quantity"), 1))
                        items.append({"food_id": ff["food_id"], "name": ff["name"], "image_url": ff["image_url"], "unit_price": ff["final_price"], "quantity": q, "line_total": round(ff["final_price"] * q, 2)})
                    rest = DB.get_item("Restaurants", {"restaurant_id": rid})
                    if not rest or rest.get("status") != "APPROVED":
                        return self._err("Restaurant is not accepting orders.", 400)
                    totals = compute_totals(items, float(rest.get("delivery_fee", 2.99)), clean_str(d.get("coupon_code"), 40) or None, site_settings()["tax_rate"])
                    ok_pay, pay_err, pay_res = process_demo_payment(pm, d.get("payment_details"), totals["total"])
                    if not ok_pay:
                        return self._err(pay_err, 402)
                    now = datetime.now(timezone.utc).isoformat()
                    oid = f"ord_{uuid.uuid4().hex[:12]}"
                    order = {"order_id": oid, "customer_id": u["user_id"], "customer_name": u.get("full_name", "Customer"), "customer_phone": u.get("phone", ""), "restaurant_id": rid, "restaurant_name": rest.get("name", ""), "restaurant_address": rest.get("address", ""), "items": items, **totals, "coupon_code": totals["coupon_code"] or "", "payment_method": pm, "payment_status": pay_res["status"], "payment_note": pay_res["note"], "payment_details": pay_res["details"], "delivery_address": clean_addr, "status": "PLACED", "status_history": [{"status": "PLACED", "timestamp": now, "updated_by": u["user_id"], "role": u["role"], "note": "Order placed"}], "delivery_partner_id": "", "delivery_partner_name": "", "assignment_id": "", "created_at": now, "updated_at": now}
                    DB.put_item("Orders", order)
                    DB.clear_user_cart(u["user_id"])
                    for uid in {u["user_id"], rest.get("owner_id", "")} - {""}:
                        DB.create_notif(uid, "New Order Placed", f"Order #{oid[-6:].upper()} placed at {rest['name']} (${totals['total']:.2f}).", "ORDER_PLACED", oid)
                    return self._ok({"order": order}, "Order placed!", 201)

            if (m := re.fullmatch(r"/api/orders/([^/]+)/pay-demo", path)) and method == "POST":
                if not (u := self._auth_user(True)):
                    return
                oid = unquote(m.group(1))
                order = DB.get_item("Orders", {"order_id": oid})
                if not order:
                    return self._err("Order not found.", 404)
                if u["role"] != "ADMIN" and order.get("customer_id") != u["user_id"]:
                    return self._err("Forbidden.", 403)
                if order.get("status") == "CANCELLED" or order.get("payment_status") == "PAID_DEMO":
                    return self._err("Order cannot be paid.", 400)
                d = self._body()
                pm = clean_str(d.get("payment_method"), 30).upper() or "DEMO_CARD"
                if pm not in ONLINE_DEMO_METHODS:
                    return self._err("Choose DEMO_CARD, DEMO_UPI, or DEMO_WALLET.", 400)
                ok_pay, pay_err, pay_res = process_demo_payment(pm, d.get("payment_details"), float(order.get("total", 0.0)))
                if not ok_pay:
                    return self._err(pay_err, 402)
                order["payment_method"], order["payment_status"], order["payment_note"], order["payment_details"] = pm, pay_res["status"], pay_res["note"], pay_res["details"]
                order["updated_at"] = datetime.now(timezone.utc).isoformat()
                DB.put_item("Orders", order)
                DB.create_notif(order["customer_id"], "Demo Payment Receipt", f"Demo payment confirmed for #{oid[-6:].upper()} ({pay_res['details']['transaction_id']}).", "PAYMENT_DEMO_SUCCESS", oid)
                return self._ok({"order": order}, "Demo payment confirmed!")

            if (m := re.fullmatch(r"/api/orders/([^/]+)/status", path)) and method == "PUT":
                if not (u := self._auth_user(True)):
                    return
                oid = unquote(m.group(1))
                order = DB.get_item("Orders", {"order_id": oid})
                if not order:
                    return self._err("Order not found.", 404)
                d = self._body()
                ok_t, msg, updated = transition_order(order, clean_str(d.get("status"), 40).upper(), u, clean_str(d.get("note"), 200))
                return self._ok({"order": updated}) if ok_t else self._err(msg, 400)

            if (m := re.fullmatch(r"/api/orders/([^/]+)", path)) and method == "GET":
                if not (u := self._auth_user(True)):
                    return
                oid = unquote(m.group(1))
                order = DB.get_item("Orders", {"order_id": oid})
                if not order:
                    return self._err("Order not found.", 404)
                asgs = DB.query_gsi("DeliveryAssignments", "order-index", oid)
                return self._ok({"order": order, "delivery_assignment": asgs[0] if asgs else None})

            # Delivery
            if method == "GET" and path == "/api/delivery/assignments":
                if not (u := self._require_roles("DELIVERY_PARTNER", "ADMIN")):
                    return
                asgs = DB.list_all("DeliveryAssignments") if u["role"] == "ADMIN" else DB.query_gsi("DeliveryAssignments", "partner-index", u["user_id"], forward=False)
                avail = [o for o in DB.query_gsi("Orders", "status-index", "READY_FOR_PICKUP", forward=False) if not o.get("delivery_partner_id")]
                enriched = [{**asg, "order": DB.get_item("Orders", {"order_id": asg["order_id"]})} for asg in asgs]
                earn = round(sum(float(x.get("delivery_earning", 0)) for x in asgs if x.get("status") == "DELIVERED"), 2)
                return self._ok({"assignments": enriched, "available_orders": avail, "earnings": {"total": earn, "completed_deliveries": sum(1 for x in asgs if x.get("status") == "DELIVERED"), "active_deliveries": sum(1 for x in asgs if x.get("status") in {"ASSIGNED", "PICKED_UP", "OUT_FOR_DELIVERY"})}})

            if (m := re.fullmatch(r"/api/delivery/assignments/([^/]+)/accept", path)) and method == "POST":
                if not (u := self._require_roles("DELIVERY_PARTNER")):
                    return
                oid = unquote(m.group(1))
                order = DB.get_item("Orders", {"order_id": oid})
                if not order:
                    return self._err("Order not found.", 404)
                now = datetime.now(timezone.utc).isoformat()
                asg = {"assignment_id": f"asg_{uuid.uuid4().hex[:12]}", "order_id": oid, "partner_id": u["user_id"], "partner_name": u.get("full_name", "Rider"), "partner_phone": u.get("phone", ""), "restaurant_id": order["restaurant_id"], "restaurant_name": order.get("restaurant_name", ""), "restaurant_address": order.get("restaurant_address", ""), "customer_id": order["customer_id"], "customer_name": order.get("customer_name", ""), "customer_phone": order.get("customer_phone", ""), "delivery_address": order.get("delivery_address", {}), "order_total": float(order.get("total", 0)), "delivery_earning": round(max(3.5, float(order.get("delivery_fee", 2.99)) + 1.5), 2), "status": "ASSIGNED", "tracking_mode": "SIMULATED", "current_location": {"lat": 28.6139, "lng": 77.2090, "label": "Heading to restaurant", "updated_at": now}, "assigned_at": now, "updated_at": now}
                DB.put_item("DeliveryAssignments", asg)
                order["delivery_partner_id"], order["delivery_partner_name"], order["assignment_id"] = u["user_id"], u.get("full_name", "Rider"), asg["assignment_id"]
                DB.put_item("Orders", order)
                return self._ok({"assignment": asg}, "Delivery accepted.", 201)

            if (m := re.fullmatch(r"/api/delivery/assignments/([^/]+)/status", path)) and method == "PUT":
                if not (u := self._require_roles("DELIVERY_PARTNER", "ADMIN")):
                    return
                aid = unquote(m.group(1))
                asg = DB.get_item("DeliveryAssignments", {"assignment_id": aid})
                if not asg:
                    return self._err("Assignment not found.", 404)
                st = clean_str(self._body().get("status"), 40).upper()
                order = DB.get_item("Orders", {"order_id": asg["order_id"]})
                ok_t, msg, updated = transition_order(order, st, u)
                return self._ok({"assignment": DB.get_item("DeliveryAssignments", {"assignment_id": aid}), "order": updated}) if ok_t else self._err(msg, 400)

            if method == "POST" and path == "/api/delivery/location":
                if not (u := self._require_roles("DELIVERY_PARTNER", "ADMIN")):
                    return
                d = self._body()
                asg = DB.get_item("DeliveryAssignments", {"assignment_id": clean_str(d.get("assignment_id"), 80)})
                if not asg:
                    return self._err("Assignment not found.", 404)
                now = datetime.now(timezone.utc).isoformat()
                asg["tracking_mode"] = "SIMULATED"
                asg["current_location"] = {"lat": round(to_float(d.get("lat"), 28.6139), 6), "lng": round(to_float(d.get("lng"), 77.2090), 6), "label": clean_str(d.get("label"), 120) or "Simulated Rider Ping", "updated_at": now}
                DB.put_item("DeliveryAssignments", asg)
                return self._ok({"assignment_id": asg["assignment_id"], "current_location": asg["current_location"]})

            if method == "PUT" and path == "/api/delivery/availability":
                if not (u := self._require_roles("DELIVERY_PARTNER")):
                    return
                d = self._body()
                u["is_available"] = bool(d.get("is_available", not u.get("is_available", True)))
                u["updated_at"] = datetime.now(timezone.utc).isoformat()
                DB.put_item("Users", u)
                return self._ok({"user": sanitize_user(u)})

            # Profile, Addresses, Wishlist, Notifications
            if path == "/api/profile":
                if not (u := self._auth_user(True)):
                    return
                if method == "GET":
                    return self._ok({"user": sanitize_user(u), "addresses": DB.query_by_pk("Addresses", u["user_id"])})
                if method == "PUT":
                    d = self._body()
                    if clean_str(d.get("full_name"), 120):
                        u["full_name"] = clean_str(d["full_name"], 120)
                    if "phone" in d and PHONE_RE.match(clean_str(d["phone"], 30)):
                        u["phone"] = clean_str(d["phone"], 30)
                    u["updated_at"] = datetime.now(timezone.utc).isoformat()
                    DB.put_item("Users", u)
                    return self._ok({"user": sanitize_user(u)}, "Profile updated.")

            if path == "/api/profile/addresses":
                if not (u := self._auth_user(True)):
                    return
                if method == "GET":
                    return self._ok({"addresses": DB.query_by_pk("Addresses", u["user_id"])})
                if method == "POST":
                    d = self._body()
                    street, city = clean_str(d.get("street"), 220), clean_str(d.get("city"), 80)
                    if not street or not city:
                        return self._err("Street and city required.", 400)
                    rec = {"user_id": u["user_id"], "address_id": f"addr_{uuid.uuid4().hex[:10]}", "label": clean_str(d.get("label"), 40) or "Home", "street": street, "city": city, "postal_code": clean_str(d.get("postal_code"), 20), "created_at": datetime.now(timezone.utc).isoformat()}
                    DB.put_item("Addresses", rec)
                    return self._ok({"address": rec}, "Saved.", 201)

            if (m := re.fullmatch(r"/api/profile/addresses/([^/]+)", path)) and method == "DELETE":
                if not (u := self._auth_user(True)):
                    return
                DB.delete_item("Addresses", {"user_id": u["user_id"], "address_id": unquote(m.group(1))})
                return self._ok({"deleted": True})

            if path == "/api/profile/wishlist":
                if not (u := self._auth_user(True)):
                    return
                if method == "GET":
                    rows = DB.query_by_pk("Wishlist", u["user_id"])
                    foods = [format_food(x) for r in rows if r.get("item_type") != "restaurant" and (x := DB.get_item("FoodItems", {"food_id": r["item_id"]}))]
                    rests = [format_restaurant(x) for r in rows if r.get("item_type") == "restaurant" and (x := DB.get_item("Restaurants", {"restaurant_id": r["item_id"]}))]
                    return self._ok({"foods": foods, "restaurants": rests, "items": rows})
                if method == "POST":
                    d = self._body()
                    iid, itype = clean_str(d.get("item_id"), 80), clean_str(d.get("item_type"), 20) or "food"
                    if DB.get_item("Wishlist", {"user_id": u["user_id"], "item_id": iid}):
                        DB.delete_item("Wishlist", {"user_id": u["user_id"], "item_id": iid})
                        return self._ok({"wishlisted": False, "item_id": iid})
                    DB.put_item("Wishlist", {"user_id": u["user_id"], "item_id": iid, "item_type": itype, "created_at": datetime.now(timezone.utc).isoformat()})
                    return self._ok({"wishlisted": True, "item_id": iid}, status=201)

            if method == "GET" and path == "/api/notifications":
                if not (u := self._auth_user(True)):
                    return
                items = DB.query_by_pk("Notifications", u["user_id"], forward=False)
                return self._ok({"notifications": items, "unread_count": sum(1 for n in items if not n.get("is_read"))})

            if method == "PUT" and path == "/api/notifications/read-all":
                if not (u := self._auth_user(True)):
                    return
                items = DB.query_by_pk("Notifications", u["user_id"])
                for n in items:
                    if not n.get("is_read"):
                        n["is_read"] = True
                        DB.put_item("Notifications", n)
                return self._ok({"updated": len(items)})

            # Super Admin
            if method == "GET" and path == "/api/admin/dashboard":
                if not self._require_roles("ADMIN"):
                    return
                users, rests, orders, foods = DB.list_all("Users"), DB.list_all("Restaurants"), DB.list_all("Orders"), DB.list_all("FoodItems")
                partners = [u for u in users if u.get("role") == "DELIVERY_PARTNER"]
                rev = round(sum(float(o.get("total", 0)) for o in orders if o.get("status") != "CANCELLED"), 2)
                demo_rev = round(sum(float(o.get("total", 0)) for o in orders if o.get("status") != "CANCELLED" and o.get("payment_status") == "PAID_DEMO"), 2)
                orders.sort(key=lambda o: o.get("created_at", ""), reverse=True)
                return self._ok({"metrics": {"total_customers": sum(1 for u in users if u.get("role") == "CUSTOMER"), "total_restaurants": len(rests), "approved_restaurants": sum(1 for r in rests if r.get("status") == "APPROVED"), "pending_restaurants": sum(1 for r in rests if r.get("status") == "PENDING"), "total_delivery_partners": len(partners), "online_delivery_partners": sum(1 for p in partners if p.get("is_available", True) and p.get("is_active", True)), "total_orders": len(orders), "active_orders": sum(1 for o in orders if o.get("status") not in {"DELIVERED", "CANCELLED"}), "total_menu_items": len(foods), "total_revenue": rev, "paid_demo_revenue": demo_rev}, "recent_orders": orders[:10], "site_settings": site_settings()})

            if path == "/api/admin/site-settings":
                if not self._require_roles("ADMIN"):
                    return
                if method == "GET":
                    return self._ok({"settings": site_settings()})
                if method == "PUT":
                    d = self._body()
                    cur = site_settings()
                    for f in ("site_name", "tagline", "announcement_text", "promo_headline", "promo_code"):
                        if f in d and d[f] is not None:
                            cur[f] = clean_str(d[f], 240)
                    for b in ("announcement_enabled", "maintenance_mode"):
                        if b in d:
                            cur[b] = bool(d[b])
                    if "tax_rate" in d:
                        cur["tax_rate"] = max(0.0, min(0.35, to_float(d["tax_rate"], cur["tax_rate"])))
                    if "default_delivery_fee" in d:
                        cur["default_delivery_fee"] = max(0.0, to_float(d["default_delivery_fee"], cur["default_delivery_fee"]))
                    DB.put_item("SiteSettings", cur)
                    return self._ok({"settings": cur}, "Saved.")

            if method == "GET" and path == "/api/admin/users":
                if not self._require_roles("ADMIN"):
                    return
                rf = clean_str(qs.get("role"), 40).upper()
                users = DB.query_gsi("Users", "role-index", rf, forward=False) if rf and rf != "ALL" else DB.list_all("Users")
                return self._ok({"users": [sanitize_user(u) for u in users]})

            if (m := re.fullmatch(r"/api/admin/users/([^/]+)/password", path)) and method == "PUT":
                if not (adm := self._require_roles("ADMIN")):
                    return
                uid = unquote(m.group(1))
                u = DB.get_item("Users", {"user_id": uid})
                if not u:
                    return self._err("User not found.", 404)
                if u.get("role") == "ADMIN" and u["user_id"] != adm["user_id"]:
                    return self._err("Cannot overwrite another Admin password.", 403)
                d = self._body()
                npw, cpw = d.get("new_password") or "", d.get("confirm_password")
                if (pw_err := validate_password(npw)):
                    return self._err(pw_err, 400)
                if cpw is not None and npw != cpw:
                    return self._err("Passwords do not match.", 400)
                u["password_hash"], u["updated_at"] = hash_password(npw), datetime.now(timezone.utc).isoformat()
                DB.put_item("Users", u)
                DB.create_notif(u["user_id"], "Password Reassigned by Super Admin", "Your CraveKart password was updated by Super Admin.", "ADMIN_PASSWORD_RESET")
                return self._ok({"user": sanitize_user(u)}, f"Password updated for {u.get('full_name', u['email'])}.")

            if (m := re.fullmatch(r"/api/admin/users/([^/]+)", path)) and method == "PUT":
                if not self._require_roles("ADMIN"):
                    return
                u = DB.get_item("Users", {"user_id": unquote(m.group(1))})
                if not u:
                    return self._err("User not found.", 404)
                d = self._body()
                for b in ("is_active", "is_available"):
                    if b in d:
                        u[b] = bool(d[b])
                u["updated_at"] = datetime.now(timezone.utc).isoformat()
                DB.put_item("Users", u)
                return self._ok({"user": sanitize_user(u)})

            if method == "GET" and path == "/api/admin/delivery-partners":
                if not self._require_roles("ADMIN"):
                    return
                partners = DB.query_gsi("Users", "role-index", "DELIVERY_PARTNER", forward=False)
                by_p: dict[str, list] = defaultdict(list)
                for a in DB.list_all("DeliveryAssignments"):
                    by_p[a.get("partner_id", "")].append(a)
                res = []
                for p in partners:
                    asgs = by_p.get(p["user_id"], [])
                    comp = [a for a in asgs if a.get("status") == "DELIVERED"]
                    res.append({**sanitize_user(p), "completed_deliveries": len(comp), "active_deliveries": sum(1 for a in asgs if a.get("status") in {"ASSIGNED", "PICKED_UP", "OUT_FOR_DELIVERY"}), "total_earnings": round(sum(float(a.get("delivery_earning", 0)) for a in comp), 2)})
                return self._ok({"delivery_partners": res})

            if (m := re.fullmatch(r"/api/admin/delivery-partners/([^/]+)", path)) and method == "PUT":
                if not self._require_roles("ADMIN"):
                    return
                p = DB.get_item("Users", {"user_id": unquote(m.group(1))})
                if not p or p.get("role") != "DELIVERY_PARTNER":
                    return self._err("Delivery partner not found.", 404)
                d = self._body()
                for b in ("is_active", "is_available"):
                    if b in d:
                        p[b] = bool(d[b])
                p["updated_at"] = datetime.now(timezone.utc).isoformat()
                DB.put_item("Users", p)
                return self._ok({"delivery_partner": sanitize_user(p)})

            if method == "GET" and path == "/api/admin/restaurants":
                if not self._require_roles("ADMIN"):
                    return
                return self._ok({"restaurants": [format_restaurant(r) for r in DB.list_all("Restaurants")]})

            if (m := re.fullmatch(r"/api/admin/restaurants/([^/]+)/status", path)) and method == "PUT":
                if not self._require_roles("ADMIN"):
                    return
                r = DB.get_item("Restaurants", {"restaurant_id": unquote(m.group(1))})
                if not r:
                    return self._err("Not found.", 404)
                st = clean_str(self._body().get("status"), 30).upper()
                if st not in {"APPROVED", "PENDING", "SUSPENDED"}:
                    return self._err("Invalid status.", 400)
                r["status"], r["updated_at"] = st, datetime.now(timezone.utc).isoformat()
                DB.put_item("Restaurants", r)
                return self._ok({"restaurant": format_restaurant(r)})

            if (m := re.fullmatch(r"/api/admin/restaurants/([^/]+)", path)):
                if not self._require_roles("ADMIN"):
                    return
                rid = unquote(m.group(1))
                if method == "PUT":
                    r = DB.get_item("Restaurants", {"restaurant_id": rid})
                    if not r:
                        return self._err("Not found.", 404)
                    d = self._body()
                    for b in ("is_open", "is_featured"):
                        if b in d:
                            r[b] = bool(d[b])
                    r["updated_at"] = datetime.now(timezone.utc).isoformat()
                    DB.put_item("Restaurants", r)
                    return self._ok({"restaurant": format_restaurant(r)})
                if method == "DELETE":
                    for f in DB.query_gsi("FoodItems", "restaurant-index", rid):
                        DB.delete_item("FoodItems", {"food_id": f["food_id"]})
                    DB.delete_item("Restaurants", {"restaurant_id": rid})
                    return self._ok({"deleted": True})

            if method == "GET" and path == "/api/admin/foods":
                if not self._require_roles("ADMIN"):
                    return
                return self._ok({"foods": [format_food(f) for f in DB.list_all("FoodItems")]})

            if (m := re.fullmatch(r"/api/admin/foods/([^/]+)", path)):
                if not self._require_roles("ADMIN"):
                    return
                fid = unquote(m.group(1))
                if method == "PUT":
                    f = DB.get_item("FoodItems", {"food_id": fid})
                    if not f:
                        return self._err("Not found.", 404)
                    d = self._body()
                    if "is_available" in d:
                        f["is_available"] = bool(d["is_available"])
                    DB.put_item("FoodItems", f)
                    return self._ok({"food": format_food(f)})
                if method == "DELETE":
                    DB.delete_item("FoodItems", {"food_id": fid})
                    return self._ok({"deleted": True})

            if method == "GET" and path == "/api/admin/orders":
                if not self._require_roles("ADMIN"):
                    return
                orders = DB.list_all("Orders")
                orders.sort(key=lambda o: o.get("created_at", ""), reverse=True)
                return self._ok({"orders": orders})

            if (m := re.fullmatch(r"/api/admin/orders/([^/]+)/override", path)) and method == "PUT":
                if not (adm := self._require_roles("ADMIN")):
                    return
                oid = unquote(m.group(1))
                order = DB.get_item("Orders", {"order_id": oid})
                if not order:
                    return self._err("Not found.", 404)
                st = clean_str(self._body().get("status"), 40).upper()
                if st not in ORDER_STATUSES:
                    return self._err("Invalid status.", 400)
                now = datetime.now(timezone.utc).isoformat()
                order["status"], order["updated_at"] = st, now
                order.setdefault("status_history", []).append({"status": st, "timestamp": now, "updated_by": adm["user_id"], "role": "ADMIN", "note": "Super Admin override"})
                DB.put_item("Orders", order)
                if (asgs := DB.query_gsi("DeliveryAssignments", "order-index", oid)):
                    asg = asgs[0]
                    asg["status"], asg["updated_at"] = st, now
                    DB.put_item("DeliveryAssignments", asg)
                return self._ok({"order": order})

            if (m := re.fullmatch(r"/api/admin/orders/([^/]+)/assign-partner", path)) and method == "POST":
                if not self._require_roles("ADMIN"):
                    return
                oid = unquote(m.group(1))
                order = DB.get_item("Orders", {"order_id": oid})
                p = DB.get_item("Users", {"user_id": clean_str(self._body().get("partner_id"), 80)})
                if not order or not p or p.get("role") != "DELIVERY_PARTNER":
                    return self._err("Order or delivery partner not found.", 404)
                now = datetime.now(timezone.utc).isoformat()
                existing = DB.query_gsi("DeliveryAssignments", "order-index", oid)
                if existing:
                    asg = existing[0]
                    asg["partner_id"], asg["partner_name"], asg["partner_phone"], asg["updated_at"] = p["user_id"], p.get("full_name", "Rider"), p.get("phone", ""), now
                else:
                    asg = {"assignment_id": f"asg_{uuid.uuid4().hex[:12]}", "order_id": oid, "partner_id": p["user_id"], "partner_name": p.get("full_name", "Rider"), "partner_phone": p.get("phone", ""), "restaurant_id": order["restaurant_id"], "restaurant_name": order.get("restaurant_name", ""), "restaurant_address": order.get("restaurant_address", ""), "customer_id": order["customer_id"], "customer_name": order.get("customer_name", ""), "customer_phone": order.get("customer_phone", ""), "delivery_address": order.get("delivery_address", {}), "order_total": float(order.get("total", 0)), "delivery_earning": round(max(3.5, float(order.get("delivery_fee", 2.99)) + 1.5), 2), "status": "ASSIGNED", "tracking_mode": "SIMULATED", "current_location": {"lat": 28.6139, "lng": 77.2090, "label": "Assigned by Super Admin", "updated_at": now}, "assigned_at": now, "updated_at": now}
                DB.put_item("DeliveryAssignments", asg)
                order["delivery_partner_id"], order["delivery_partner_name"], order["assignment_id"], order["updated_at"] = p["user_id"], p.get("full_name", "Rider"), asg["assignment_id"], now
                DB.put_item("Orders", order)
                DB.create_notif(p["user_id"], "Delivery Assigned", f"Assigned order #{oid[-6:].upper()}.", "DELIVERY_ASSIGNED", oid)
                return self._ok({"order": order, "assignment": asg})

            if method == "GET" and path == "/api/admin/analytics":
                if not self._require_roles("ADMIN"):
                    return
                orders, rests, foods = DB.list_all("Orders"), DB.list_all("Restaurants"), DB.list_all("FoodItems")
                rest_rev: dict[str, float] = defaultdict(float)
                for o in orders:
                    if o.get("status") != "CANCELLED":
                        rest_rev[o.get("restaurant_name", "Unknown")] += float(o.get("total", 0))
                return self._ok({"top_restaurants": [{"name": n, "revenue": round(v, 2)} for n, v in sorted(rest_rev.items(), key=lambda x: x[1], reverse=True)[:5]], "category_counts": dict(Counter(f.get("category", "Other") for f in foods)), "total_menu_items": len(foods), "approved_restaurants": sum(1 for r in rests if r.get("status") == "APPROVED")})

            if method == "POST" and path == "/api/admin/categories":
                if not self._require_roles("ADMIN"):
                    return
                name = clean_str(self._body().get("name"), 60)
                if not name:
                    return self._err("Category name required.", 400)
                slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or uuid.uuid4().hex[:6]
                cat = {"category_id": slug, "name": name, "slug": slug, "description": f"Delicious {name}", "image_url": "https://images.unsplash.com/photo-1546069901-ba9599a7e63c?auto=format&fit=crop&w=400&q=80"}
                DB.put_item("Categories", cat)
                return self._ok({"category": cat}, status=201)

            if (m := re.fullmatch(r"/api/admin/categories/([^/]+)", path)) and method == "DELETE":
                if not self._require_roles("ADMIN"):
                    return
                DB.delete_item("Categories", {"category_id": unquote(m.group(1))})
                return self._ok({"deleted": True})

            if method == "POST" and path == "/api/admin/notifications/broadcast":
                if not self._require_roles("ADMIN"):
                    return
                d = self._body()
                title, msg, role = clean_str(d.get("title"), 100), clean_str(d.get("message"), 300), clean_str(d.get("role"), 40).upper()
                if not title or not msg:
                    return self._err("Title and message required.", 400)
                users = DB.query_gsi("Users", "role-index", role) if role and role != "ALL" else DB.list_all("Users")
                for u in users:
                    DB.create_notif(u["user_id"], title, msg, "ADMIN_BROADCAST")
                return self._ok({"sent_to": len(users)})

            self._err("Endpoint not found.", 404)
        except Exception as exc:
            self._err(f"Server error: {exc}", 500)


if __name__ == "__main__":
    server = ThreadingHTTPServer((HOST, PORT), CraveKartHandler)
    print(f"CraveKart running on http://{HOST}:{PORT}")
    print(f"Data store: {DATA_FILE}")
    server.serve_forever()
