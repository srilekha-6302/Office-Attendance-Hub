import re
from datetime import datetime

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import login_user, logout_user, login_required, current_user
from sqlalchemy import or_

from .extensions import db
from .models import User, Team, Employee


auth_bp = Blueprint("auth", __name__)


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PASSWORD_RE = re.compile(r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z0-9]).{8,}$")


def _normalize(value):
    return (value or "").strip()


def _validate_password(password):
    return bool(PASSWORD_RE.match(password))


def _registration_error(message):
    flash(message, "danger")
    return render_template(
        "signup.html",
        teams=Team.query.order_by(Team.name).all(),
        form_data=request.form.to_dict(flat=True),
    )


def _dashboard_for_role(role):
    if role == "AM":
        return url_for("main.dashboard")
    if role == "TL":
        return url_for("main.dashboard")
    if role == "Employee":
        return url_for("main.employee_dashboard")
    return url_for("main.dashboard")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        identifier = _normalize(request.form.get("identifier"))
        password = request.form.get("password", "")
        remember_me = bool(request.form.get("remember_me"))
        user = None
        if identifier:
            user = User.query.filter(
                or_(
                    User.username.ilike(identifier),
                    User.email.ilike(identifier),
                    User.employee_id.ilike(identifier),
                )
            ).first()
        if user and user.is_active and user.check_password(password):
            user.last_login_at = datetime.utcnow()
            db.session.commit()
            login_user(user, remember=remember_me)
            session["login_time"] = datetime.utcnow().isoformat()
            return redirect(_dashboard_for_role(user.role))
        flash("Invalid username or password, or the account is inactive.", "danger")
    return render_template("login.html")


@auth_bp.route("/signup", methods=["GET", "POST"])
def signup():
    teams = Team.query.order_by(Team.name).all()
    if request.method == "POST":
        employee_name = _normalize(request.form.get("employee_name"))
        employee_id = _normalize(request.form.get("employee_id"))
        email = _normalize(request.form.get("email")).lower()
        username = _normalize(request.form.get("username"))
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        role = _normalize(request.form.get("role"))
        team = _normalize(request.form.get("team"))

        if not employee_name or not employee_id or not email or not username or not password or not confirm_password or not role:
            return _registration_error("Please fill in all required fields.")

        if not EMAIL_RE.match(email):
            return _registration_error("Please enter a valid email address.")

        if password != confirm_password:
            return _registration_error("Passwords do not match.")

        if not _validate_password(password):
            return _registration_error(
                "Password must be at least 8 characters and include uppercase, lowercase, number, and special character."
            )

        if role not in {"AM", "TL", "Employee"}:
            return _registration_error("Please choose a valid role.")

        if role in {"TL", "Employee"} and not team:
            return _registration_error("Team assignment is required for this role.")

        if User.query.filter_by(username=username).first():
            return _registration_error("That username is already registered.")

        if User.query.filter_by(email=email).first():
            return _registration_error("That email address is already registered.")

        if User.query.filter_by(employee_id=employee_id).first():
            return _registration_error("That employee ID is already registered.")

        existing_employee = Employee.query.filter_by(employee_id=employee_id).first()
        if role == "Employee":
            if not existing_employee:
                existing_employee = Employee(employee_id=employee_id, name=employee_name, team=team, status="Active")
                db.session.add(existing_employee)
            elif Employee.query.filter(Employee.email == email, Employee.id != existing_employee.id).first():
                return _registration_error("That email address is already registered to another employee.")

            employee_email_conflict = Employee.query.filter(Employee.email == email, Employee.employee_id != employee_id).first()
            if employee_email_conflict:
                return _registration_error("That email address is already registered to another employee.")

            existing_employee.name = employee_name
            existing_employee.email = email
            existing_employee.team = team
            existing_employee.status = "Active"

        user = User(
            full_name=employee_name,
            employee_id=employee_id,
            email=email,
            username=username,
            role=role,
            team=team if role in {"TL", "Employee"} else None,
            account_status="Active",
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        flash("Registration successful. Please sign in with your new account.", "success")
        return redirect(url_for("auth.login"))

    return render_template("signup.html", teams=teams, form_data={})


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("auth.login"))


@auth_bp.route("/profile")
@login_required
def profile():
    return render_template("profile.html", user=current_user)
