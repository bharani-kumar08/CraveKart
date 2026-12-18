+# CraveKart — Beginner's Codebase Documentation

Welcome to **CraveKart**! This guide explains how the project is structured, where every feature lives in the code, and how the frontend and backend work together—written in plain, beginner-friendly language.

---

## 1. Big Picture: How CraveKart Works

CraveKart is a full-stack food delivery web app built with **zero external dependencies** (no Flask, Django, React, or npm packages required to run):

- **Backend ([app.py](file:///c:/Users/hp/Downloads/CraveKart/app.py))**: A single Python file using Python's built-in `http.server` (`ThreadingHTTPServer`). It serves the webpage and handles all `/api/...` requests.
- **Frontend ([templates/index.html](file:///c:/Users/hp/Downloads/CraveKart/templates/index.html))**: A single HTML file containing all CSS styles and vanilla JavaScript. It works as a **Single-Page Application (SPA)**—clicking links changes the URL hash (like `#/menu` or `#/cart`) and updates the page in place without reloading the browser.
- **Database**: Instead of requiring an external database server, data is stored in a JSON file inside your system's temporary folder (by default `%TEMP%\cravekart_data.json` on Windows), managed by the `Store` class in `app.py`.

```text
Browser (templates/index.html)
   │
   ├── Loads page ──────────▶ GET /  (returns templates/index.html)
   │
   └── Fetches / sends data ─▶ /api/* (JSON requests to CraveKartHandler in app.py)
                                    │
                                    ▼
                              Store (app.py) ──▶ Local JSON file (%TEMP%/cravekart_data.json)
```

---

## 2. Project Files & Folders

| Path | What it is |
| :--- | :--- |
| [app.py](file:///c:/Users/hp/Downloads/CraveKart/app.py) | The complete Python backend server, data store, authentication, business logic, and REST API routes. |
| [templates/index.html](file:///c:/Users/hp/Downloads/CraveKart/templates/index.html) | The entire frontend UI (HTML + CSS + JavaScript SPA router, storefront, and 4 role dashboards). |
| [templates/package-lock.json](file:///c:/Users/hp/Downloads/CraveKart/templates/package-lock.json) | An empty npm metadata placeholder (`"packages": {}`); not needed to run the Python app. |
| [documentation.md](file:///c:/Users/hp/Downloads/CraveKart/documentation.md) | This documentation file. |

---

## 3. How to Run the App

1. Open a terminal in the `CraveKart` folder.
2. Run:
   ```powershell
   python app.py
   ```
   *(Optional tip: use `python -B app.py` if you want to avoid generating a `__pycache__` folder.)*
3. Open your browser and visit: **`http://127.0.0.1:5000`**

### Demo Accounts (Pre-seeded Automatically)
When `app.py` starts for the first time, `Store._seed()` automatically creates 4 demo accounts, 6 restaurants, 8 food categories, and 12 menu items:

| Role | Email | Password | What they can do |
| :--- | :--- | :--- | :--- |
| **Customer** | `customer@cravekart.demo` | `Customer@123` | Browse food, manage cart, place orders, track orders, review restaurants |
| **Restaurant** | `restaurant@cravekart.demo` | `Restaurant@123` | Manage restaurant profile, add/edit menu items, accept & prepare orders |
| **Delivery Partner** | `delivery@cravekart.demo` | `Delivery@123` | Go online/offline, accept deliveries, update GPS & delivery status |
| **Super Admin** | `superadmin@cravekart.demo` | `SuperAdmin@123` | Control site settings, approve/suspend restaurants, override orders, reset user passwords |

---

## 4. Inside `app.py` (Backend Code Map)

Here is where each part of the backend lives inside [app.py](file:///c:/Users/hp/Downloads/CraveKart/app.py):

### A. Configuration (Lines 23–45)
- `BASE_DIR`: The folder containing `app.py`.
- `FRONTEND_HTML`: Searches for `templates/index.html` (and fallback paths) so `GET /` knows which HTML file to send.
- `DATA_FILE`: Where the JSON database file is saved (defaults to `cravekart_data.json` in your OS temp folder, or `CRAVEKART_DATA_FILE` env var).
- `PORT`, `JWT_SECRET`, `JWT_EXPIRES_HOURS`, `AUTH_RATE_LIMIT`: Server port (`5000`), login token settings, and rate limiting (`30` requests/min on login/register).

### B. Rules, Roles, Coupons & Defaults (Lines 46–115)
- `PUBLIC_ROLES` & `ROLE_ALIASES`: Defines valid user roles (`CUSTOMER`, `RESTAURANT`, `DELIVERY_PARTNER`, `ADMIN`). Note that `ADMIN` cannot be chosen on public signup.
- `ORDER_STATUSES`, `ALLOWED_TRANSITIONS`, `ROLE_ALLOWED_TARGETS`: Controls the order lifecycle (`PLACED` → `CONFIRMED` → `PREPARING` → `READY_FOR_PICKUP` → `PICKED_UP` → `OUT_FOR_DELIVERY` → `DELIVERED`, or `CANCELLED`) and which role is allowed to trigger each step.
- `COUPONS`: Promo codes (`WELCOME50`, `CRAVE20`, `FREEDEL`) with minimum order amounts and discount rules.
- `ALLOWED_PAYMENT_METHODS` & `ONLINE_DEMO_METHODS`: Demo payment channels (`COD`, `DEMO_CARD`, `DEMO_UPI`, `DEMO_WALLET`, `TEST_PAYMENT`).
- `DEFAULT_SITE_SETTINGS` & `DEFAULT_CATEGORIES`: Default banner text, tax rate (`0.08`), and the 8 starter food categories.

### C. Security & Formatting Helpers (Lines 118–258)
- **Input cleaning**: `clean_str()`, `to_float()`, `to_int()` safely clean user input so bad values don't crash the server.
- **Passwords**: `validate_password()`, `hash_password()`, `verify_password()` enforce strong passwords (8+ characters with letters and numbers) and hash them with PBKDF2-SHA256 (`120,000` iterations).
- **Login Tokens (JWT)**: `make_token()` and `read_token()` create and verify signed HS256 tokens stored by the browser so the server knows who is logged in.
- **Output formatters**: `sanitize_user()` removes `password_hash` before sending user data to the frontend; `format_restaurant()` and `format_food()` calculate fields like `final_price` after discounts.

### D. The JSON Database (`Store` class, Lines 261–421)
Modeled like DynamoDB tables with primary keys (`TABLE_KEYS`) and secondary indexes (`GSI_DEFS`):
- **12 Tables**: `Users`, `Restaurants`, `FoodItems`, `Orders`, `Cart`, `Wishlist`, `Addresses`, `Notifications`, `DeliveryAssignments`, `Reviews`, `Categories`, `SiteSettings`.
- **Thread safety**: Uses `RLock()` so multiple simultaneous browser requests don't corrupt the JSON file.
- **CRUD methods**: `get_item()`, `put_item()`, `delete_item()`, `query_by_pk()`, `query_gsi()`, `list_all()`, `clear_user_cart()`, and `create_notif()`.
- **`_seed()`**: Populates starter categories, demo users, restaurants, and menu items if they don't exist yet.

### E. Business Logic (Lines 424–535)
- `site_settings()`: Loads global site configuration (`SiteSettings`) merged with defaults.
- `compute_totals()`: Computes subtotal, coupon discount, delivery fee, tax, and final order total.
- `process_demo_payment()`: Simulates card/UPI/wallet/COD payments (cards ending in `0002` intentionally simulate a declined payment for testing).
- `cart_payload()`: Enriches a user's cart items with food details and live totals.
- `transition_order()`: Moves an order to its next status, automatically assigns an active delivery partner when an order reaches `READY_FOR_PICKUP`, updates `DeliveryAssignments`, and creates notifications for the customer, restaurant owner, and rider.

### F. HTTP Server & API Routes (`CraveKartHandler`, Lines 537–1415)
All incoming HTTP requests enter `do_GET`, `do_POST`, `do_PUT`, or `do_DELETE` and are routed in `_dispatch()` (lines 637–1414):

| Feature Area | Lines | Main Endpoints |
| :--- | :--- | :--- |
| **Frontend & Health** | 644–662 | `GET /`, `GET /api/health`, `GET /api/site/config` |
| **Auth & Passwords** | 665–735 | `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`, `POST /api/auth/forgot-password`, `POST /api/auth/reset-password` |
| **Restaurants & Reviews** | 738–812 | `GET/POST /api/restaurants`, `GET/PUT /api/restaurants/<id>`, `POST /api/restaurants/<id>/reviews` |
| **Menu & Categories** | 815–887 | `GET /api/foods/categories`, `GET/POST /api/foods`, `GET/PUT/DELETE /api/foods/<id>` |
| **Shopping Cart** | 890–931 | `GET/POST/DELETE /api/cart`, `PUT/DELETE /api/cart/<food_id>` |
| **Orders & Demo Pay** | 934–1034 | `GET /api/orders/coupons`, `GET/POST /api/orders`, `GET /api/orders/<id>`, `PUT /api/orders/<id>/status`, `POST /api/orders/<id>/pay-demo` |
| **Delivery Partner** | 1037–1092 | `GET /api/delivery/assignments`, `POST /api/delivery/assignments/<order_id>/accept`, `PUT /api/delivery/assignments/<id>/status`, `POST /api/delivery/location`, `PUT /api/delivery/availability` |
| **Profile & Alerts** | 1095–1161 | `GET/PUT /api/profile`, `GET/POST /api/profile/addresses`, `DELETE /api/profile/addresses/<id>`, `GET/POST /api/profile/wishlist`, `GET /api/notifications`, `PUT /api/notifications/read-all` |
| **Super Admin** | 1164–1410 | `/api/admin/dashboard`, `/api/admin/site-settings`, `/api/admin/users`, `/api/admin/users/<id>/password`, `/api/admin/restaurants`, `/api/admin/foods`, `/api/admin/orders`, `/api/admin/delivery-partners`, `/api/admin/analytics`, `/api/admin/categories`, `/api/admin/notifications/broadcast` |

---

## 5. Inside `templates/index.html` (Frontend Code Map)

Everything the user sees and clicks lives in [templates/index.html](file:///c:/Users/hp/Downloads/CraveKart/templates/index.html):

### A. Styling & Layout (Lines 12–895)
- Uses CSS variables (`--orange`, `--cream`, `--dark`, etc.) for the theme.
- Defines responsive grid classes (`.grid-2` through `.grid-8`, `.split-7-5`, `.split-6-6`), cards (`.card`, `.panel`), buttons (`.btn-primary`, `.btn-outline`), dashboard sidebar layout (`.dash-shell`), modals (`.modal-backdrop`), and toast alerts (`.toast`).

### B. State & API Helper (Lines 901–1040)
- `API_BASE` (line 905): Automatically points to `/api` when served over HTTP.
- `state` (lines 907–923): Holds the current logged-in `user`, JWT `token` (persisted in `localStorage`), `cart`, `wishlistIds`, `siteConfig`, and `payState`.
- `esc()` (line 925): Escapes HTML characters to prevent XSS when inserting data into templates.
- `api(path, opts)` (lines 927–938): Wrapper around `fetch()` that attaches the `Authorization: Bearer <token>` header and throws readable errors when requests fail.
- `navigate(path)` (lines 970–975): Updates `window.location.hash` to switch pages cleanly.
- `refreshCart()` & `addToCart()` (lines 984–1032): Supports both **guest carts** (saved in `localStorage`) and **logged-in carts** (synced with `/api/cart`).

### C. Reusable UI Components (Lines 1045–1266)
- `mainLayout()` & `dashLayout()`: Renders either the public storefront header/footer or the role dashboard sidebar shell.
- `restaurantCard()` & `foodCard()`: Renders restaurant and dish cards with wishlist hearts and "Add to Cart" buttons.
- `demoPaymentHtml()` & `getPayPayload()`: Renders the interactive CravePay Demo Checkout tabs (Demo Card, Demo UPI, Demo Wallet, Cash on Delivery).
- `openPwModal()`: Modal used by Super Admin to generate/assign a new password for any user.

### D. SPA Router & Pages (`renderRoute()`, Lines 1271–1811)
`renderRoute()` reads the current hash route and renders the matching screen:

- **Role Guards (lines 1278–1282)**: Redirects users away if they try to open `/checkout` without logging in, or try to visit another role's dashboard.
- **Public Storefront**:
  - `/` (lines 1284–1344): Hero section, categories, top restaurants, promo banner, popular dishes, testimonials.
  - `/restaurants` & `/restaurants/<id>` (lines 1346–1374): Restaurant directory, menu, and review form.
  - `/menu` & `/foods/<id>` (lines 1376–1411): Search, category filters, Pure Veg filter, and dish details.
  - `/cart` & `/checkout` (lines 1413–1489): Cart management, coupon codes, address selection, and order placement.
  - `/track-order` (lines 1491–1517): Step-by-step live order progress and simulated GPS tracker (auto-refreshes every 5 seconds).
  - `/login`, `/register`, `/forgot-password`, `/about`, `/contact` (lines 1519–1589): Authentication and info pages.
- **Role Dashboards**:
  - **Customer** (lines 1592–1637): `/customer/dashboard`, `/customer/orders`, `/customer/wishlist`, `/customer/profile`.
  - **Restaurant Partner** (lines 1640–1680): `/restaurant/dashboard`, `/restaurant/menu`, `/restaurant/orders`, `/restaurant/profile`.
  - **Delivery Partner** (lines 1683–1711): `/delivery/dashboard`, `/delivery/assigned`, `/delivery/history`.
  - **Super Admin** (lines 1714–1805): `/admin/dashboard`, `/admin/website`, `/admin/restaurants`, `/admin/orders`, `/admin/delivery-partners`, `/admin/users`, `/admin/analytics`.

### E. App Startup (Lines 1845–1853)
Listens for `hashchange` events, checks `/api/auth/me` if a saved token exists in `localStorage`, loads the cart and wishlist, and runs `renderRoute()` to display the page.

---

## 6. Common Beginner Questions

- **Where is my data saved if I place an order or create a user?**
  In `%TEMP%\cravekart_data.json` (printed in the terminal when `app.py` starts). Deleting that file resets the app back to the fresh demo seed data.
- **How do I add a new API endpoint?**
  Add a new `if` block inside `_dispatch()` in [app.py](file:///c:/Users/hp/Downloads/CraveKart/app.py#L637) and call it from [templates/index.html](file:///c:/Users/hp/Downloads/CraveKart/templates/index.html) using `api('/your-endpoint')`.
- **How do I add a new page in the UI?**
  Add a new `if (path === '/your-page')` block inside `renderRoute()` in [templates/index.html](file:///c:/Users/hp/Downloads/CraveKart/templates/index.html#L1271) and link to it with `onclick="navigate('/your-page')"`.
