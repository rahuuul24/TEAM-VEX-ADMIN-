import os
import secrets
from datetime import datetime
from functools import wraps
from decimal import Decimal, InvalidOperation

from dotenv import load_dotenv
from flask import Flask, render_template, request, redirect, url_for, flash, session, abort
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy.exc import SQLAlchemyError
from supplier_api import create_supplier_order, is_configured as supplier_is_configured

load_dotenv()
app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-only-change-me")
db_url = os.getenv("DATABASE_URL", "sqlite:///team_vex.db")
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql+psycopg://", 1)
elif db_url.startswith("postgresql://"):
    # requirements.txt installs psycopg v3, so select its SQLAlchemy dialect explicitly.
    db_url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.getenv("RENDER", "") == "true"
db = SQLAlchemy(app)

STORE_NAME = os.getenv("STORE_NAME", "TEAM VEX PANEL STORE")
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "owner")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(40), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default="customer", nullable=False)
    reseller_tier = db.Column(db.String(30), default="normal")
    balance = db.Column(db.Numeric(12, 2), default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    category = db.Column(db.String(40), nullable=False)
    platform = db.Column(db.String(30), default="Android")
    description = db.Column(db.Text, default="")
    price = db.Column(db.Numeric(12, 2), nullable=False)
    pro_price = db.Column(db.Numeric(12, 2), nullable=True)
    duration = db.Column(db.String(40), default="30 days")
    active = db.Column(db.Boolean, default=True)
    delivery_mode = db.Column(db.String(20), default="stock")
    supplier_pid = db.Column(db.String(80), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class StockKey(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    key_value = db.Column(db.String(500), nullable=False)
    is_sold = db.Column(db.Boolean, default=False)
    sold_to_order_id = db.Column(db.Integer, nullable=True)
    product = db.relationship("Product", backref="stock_keys")

class Deposit(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    reference = db.Column(db.String(100), nullable=False)
    status = db.Column(db.String(20), default="pending")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship("User")

class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    status = db.Column(db.String(20), default="pending")
    delivered_key = db.Column(db.Text, nullable=True)
    delivery_source = db.Column(db.String(20), default="stock")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship("User")
    product = db.relationship("Product")

def current_user():
    uid = session.get("user_id")
    return db.session.get(User, uid) if uid else None

@app.context_processor
def inject_globals():
    return {"store_name": STORE_NAME, "current_user": current_user()}

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            flash("Please log in first.", "warning")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user or user.role != "admin":
            abort(403)
        return fn(*args, **kwargs)
    return wrapper

@app.get("/")
def home():
    products = Product.query.filter_by(active=True).order_by(Product.created_at.desc()).all()
    return render_template("home.html", products=products)

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if len(username) < 3 or len(password) < 10 or "@" not in email:
            flash("Use a username (3+ chars), valid email, and password (10+ chars).", "danger")
        elif User.query.filter((User.username == username) | (User.email == email)).first():
            flash("Username or email already exists.", "danger")
        else:
            user = User(username=username, email=email, password_hash=generate_password_hash(password))
            db.session.add(user)
            db.session.commit()
            session["user_id"] = user.id
            flash("Account created.", "success")
            return redirect(url_for("home"))
    return render_template("auth.html", mode="Register")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        identity = request.form.get("identity", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter((User.username == identity) | (User.email == identity.lower())).first()
        if user and check_password_hash(user.password_hash, password):
            session.clear()
            session["user_id"] = user.id
            return redirect(url_for("admin_dashboard" if user.role == "admin" else "home"))
        flash("Invalid login details.", "danger")
    return render_template("auth.html", mode="Login")

@app.get("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

@app.get("/account")
@login_required
def account():
    user = current_user()
    orders = Order.query.filter_by(user_id=user.id).order_by(Order.created_at.desc()).all()
    deposits = Deposit.query.filter_by(user_id=user.id).order_by(Deposit.created_at.desc()).all()
    return render_template("account.html", orders=orders, deposits=deposits)

@app.route("/deposit", methods=["GET", "POST"])
@login_required
def deposit():
    if request.method == "POST":
        try:
            amount = Decimal(request.form.get("amount", "0"))
            reference = request.form.get("reference", "").strip()
            if amount <= 0 or amount > Decimal("100000") or len(reference) < 5:
                raise InvalidOperation()
        except (InvalidOperation, ValueError):
            flash("Enter a valid amount and UPI transaction reference.", "danger")
        else:
            db.session.add(Deposit(user_id=current_user().id, amount=amount, reference=reference))
            db.session.commit()
            flash("Deposit request submitted. Balance changes only after admin verifies it.", "success")
            return redirect(url_for("account"))
    return render_template("deposit.html")

@app.post("/buy/<int:product_id>")
@login_required
def buy(product_id):
    product = db.session.get(Product, product_id)
    user = current_user()
    if not product or not product.active:
        abort(404)
    effective_price = product.pro_price if user.reseller_tier == "pro" and product.pro_price is not None else product.price
    if user.balance < effective_price:
        flash("Insufficient wallet balance. Submit a deposit request first.", "warning")
        return redirect(url_for("deposit"))

    if product.delivery_mode == "api":
        if not product.supplier_pid:
            flash("This product's supplier Product ID is missing. Contact support.", "danger")
            return redirect(url_for("home"))
        # Call supplier before charging the customer. A failed API response never deducts balance.
        try:
            delivered_key = create_supplier_order(product_code=product.supplier_pid,
                                                  duration=product.duration, quantity=1)
        except Exception as exc:
            app.logger.warning("Supplier order failed for product %s: %s", product.id, exc)
            flash("Automatic delivery is temporarily unavailable. Your balance was not charged.", "danger")
            return redirect(url_for("home"))
        if user.balance < effective_price:  # Re-check after the network request.
            flash("Balance changed while the order was processing. Please try again.", "warning")
            return redirect(url_for("account"))
        user.balance -= effective_price
        order = Order(user_id=user.id, product_id=product.id, amount=effective_price,
                      status="delivered", delivered_key=delivered_key, delivery_source="api")
        db.session.add(order)
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            app.logger.exception("Could not save API-delivered order %s", product.id)
            flash("Supplier returned a key but order recording failed. Contact support immediately.", "danger")
            return redirect(url_for("account"))
        flash("Order complete. Your API-delivered key is in My Account / Orders.", "success")
        return redirect(url_for("account"))

    key = StockKey.query.filter_by(product_id=product.id, is_sold=False).first()
    if not key:
        flash("Currently out of stock. Please check again later.", "warning")
        return redirect(url_for("home"))
    user.balance -= effective_price
    order = Order(user_id=user.id, product_id=product.id, amount=effective_price,
                  status="delivered", delivered_key=key.key_value, delivery_source="stock")
    db.session.add(order)
    db.session.flush()
    key.is_sold = True
    key.sold_to_order_id = order.id
    db.session.commit()
    flash("Order complete. Your key is available in My Account / Orders.", "success")
    return redirect(url_for("account"))

@app.get("/admin")
@admin_required
def admin_dashboard():
    return render_template("admin.html",
        products=Product.query.order_by(Product.created_at.desc()).all(),
        deposits=Deposit.query.filter_by(status="pending").order_by(Deposit.created_at.asc()).all(),
        orders=Order.query.order_by(Order.created_at.desc()).limit(30).all(),
        users=User.query.order_by(User.created_at.desc()).limit(30).all(),
        api_ready=supplier_is_configured())

@app.route("/admin/products/new", methods=["GET", "POST"])
@admin_required
def product_new():
    if request.method == "POST":
        try:
            price = Decimal(request.form.get("price", "0"))
            if price <= 0:
                raise InvalidOperation()
        except InvalidOperation:
            flash("Price must be greater than zero.", "danger")
            return render_template("product_form.html", product=None, api_ready=supplier_is_configured())
        p = Product(name=request.form.get("name", "").strip(),
                    category=request.form.get("category", "Other"),
                    platform=request.form.get("platform", "Android"),
                    description=request.form.get("description", "").strip(),
                    price=price,
                    pro_price=(Decimal(request.form.get("pro_price")) if request.form.get("pro_price", "").strip() else None),
                    duration=request.form.get("duration", "30 days"),
                    delivery_mode=request.form.get("delivery_mode", "stock"),
                    supplier_pid=request.form.get("supplier_pid", "").strip() or None)
        if p.delivery_mode not in ("stock", "api"):
            p.delivery_mode = "stock"
        if p.delivery_mode == "api" and not p.supplier_pid:
            flash("Supplier Product ID is required for API delivery.", "danger")
            return render_template("product_form.html", product=None, api_ready=supplier_is_configured())
        if not p.name:
            flash("Product name is required.", "danger")
        else:
            db.session.add(p)
            db.session.commit()
            flash("Product added successfully.", "success")
            return redirect(url_for("stock_manage", product_id=p.id) if p.delivery_mode == "stock" else url_for("admin_dashboard"))
    return render_template("product_form.html", product=None, api_ready=supplier_is_configured())

@app.post("/admin/products/<int:product_id>/toggle")
@admin_required
def product_toggle(product_id):
    p = db.session.get(Product, product_id)
    if not p: abort(404)
    p.active = not p.active
    db.session.commit()
    return redirect(url_for("admin_dashboard"))

@app.route("/admin/products/<int:product_id>/stock", methods=["GET", "POST"])
@admin_required
def stock_manage(product_id):
    p = db.session.get(Product, product_id)
    if not p: abort(404)
    if request.method == "POST":
        keys = [x.strip() for x in request.form.get("keys", "").splitlines() if x.strip()]
        for value in keys[:500]:
            db.session.add(StockKey(product_id=p.id, key_value=value))
        db.session.commit()
        flash(f"Added {min(len(keys), 500)} stock item(s).", "success")
        return redirect(url_for("stock_manage", product_id=p.id))
    return render_template("stock.html", product=p,
                           stock=StockKey.query.filter_by(product_id=p.id).order_by(StockKey.id.desc()).all())

@app.post("/admin/deposits/<int:deposit_id>/approve")
@admin_required
def deposit_approve(deposit_id):
    d = db.session.get(Deposit, deposit_id)
    if not d: abort(404)
    if d.status == "pending":
        d.status = "approved"
        d.user.balance = (d.user.balance or Decimal("0")) + d.amount
        db.session.commit()
    return redirect(url_for("admin_dashboard"))

@app.post("/admin/deposits/<int:deposit_id>/reject")
@admin_required
def deposit_reject(deposit_id):
    d = db.session.get(Deposit, deposit_id)
    if not d: abort(404)
    if d.status == "pending":
        d.status = "rejected"
        db.session.commit()
    return redirect(url_for("admin_dashboard"))

@app.post("/admin/users/<int:user_id>/reseller")
@admin_required
def reseller_set(user_id):
    u = db.session.get(User, user_id)
    if not u: abort(404)
    tier = request.form.get("tier", "normal")
    if tier in ("normal", "pro"):
        u.reseller_tier = tier
        db.session.commit()
    return redirect(url_for("admin_dashboard"))

@app.cli.command("init-db")
def init_db():
    """Create tables and the first admin account from environment settings."""
    db.create_all()
    admin = User.query.filter_by(username=ADMIN_USERNAME).first()
    if not admin:
        if len(ADMIN_PASSWORD) < 12:
            raise RuntimeError("Set ADMIN_PASSWORD (12+ characters) in the hosting environment before init-db.")
        db.session.add(User(username=ADMIN_USERNAME, email="admin@change-me.local",
                            password_hash=generate_password_hash(ADMIN_PASSWORD), role="admin"))
        db.session.commit()
    print("Database ready.")

@app.get("/health")
def health():
    return {"status": "ok", "store": STORE_NAME}

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False)
