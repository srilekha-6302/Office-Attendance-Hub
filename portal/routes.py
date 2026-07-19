from datetime import datetime, date, time
from functools import wraps

import pandas as pd
from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, session, url_for
from flask_login import current_user, login_required
from sqlalchemy import String, func, or_

from .extensions import db
from .models import Attendance, AttendanceHistory, Employee, Team, TeamAttendanceSubmission
from .utils import attendance_dataframe, dataframe_to_excel_bytes, dataframe_to_pdf_bytes, today


main_bp = Blueprint("main", __name__)
ATTENDANCE_CUTOFF = time(10, 0)


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator


def _parse_date(value, fallback=None):
    if not value:
        return fallback
    return datetime.strptime(value, "%Y-%m-%d").date()


def _clean_text(value):
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() == "nan":
        return None
    return text


def _employee_search_query():
    return request.args.get("q", "").strip()


def _employees_for_team(team_name):
    query = Employee.query.filter_by(team=team_name)
    return query.order_by(Employee.employee_id, Employee.name).all()


def _attendance_exists_for_team(team_name, attendance_date):
    return (
        Attendance.query.join(Employee)
        .filter(Employee.team == team_name, Attendance.attendance_date == attendance_date)
        .first()
        is not None
    )


def _attendance_rows_for_team(team_name, attendance_date):
    return (
        Attendance.query.join(Employee)
        .filter(Employee.team == team_name, Attendance.attendance_date == attendance_date)
        .order_by(Employee.employee_id, Employee.name)
        .all()
    )


def _attendance_status_map(team_name, attendance_date):
    rows = _attendance_rows_for_team(team_name, attendance_date) if team_name else []
    return rows, {row.employee_id: row.attendance_status for row in rows}


def _attendance_cutoff_passed(now=None):
    current = now or datetime.now()
    return current.time() >= ATTENDANCE_CUTOFF


def _login_time_for_current_user():
    raw_value = session.get("login_time")
    if raw_value:
        try:
            return datetime.fromisoformat(raw_value)
        except ValueError:
            pass
    return current_user.last_login_at or datetime.utcnow()


def _mark_missing_absent_for_date(attendance_date):
    if not current_user.is_authenticated:
        return False

    employees = Employee.query.order_by(Employee.team, Employee.employee_id, Employee.name).all()
    changed = False
    login_time = datetime.combine(attendance_date, ATTENDANCE_CUTOFF)
    for employee in employees:
        exists = Attendance.query.filter_by(employee_id=employee.id, attendance_date=attendance_date).first()
        if exists:
            continue
        db.session.add(
            Attendance(
                employee_id=employee.id,
                attendance_date=attendance_date,
                attendance_status="Absent",
                submitted_by=current_user.id,
                login_time=login_time,
                submission_time=datetime.utcnow(),
            )
        )
        changed = True
    if changed:
        db.session.commit()
    return changed


def _ensure_cutoff_absences(attendance_date):
    if attendance_date == today() and _attendance_cutoff_passed():
        _mark_missing_absent_for_date(attendance_date)


def _team_attendance_summaries(report_date):
    teams = Team.query.order_by(Team.name).all()
    attendance_rows = (
        Attendance.query.filter_by(attendance_date=report_date)
        .join(Employee)
        .order_by(Employee.team, Employee.employee_id, Employee.name)
        .all()
    )
    submitted_map = {
        row.team_name: row
        for row in TeamAttendanceSubmission.query.filter_by(attendance_date=report_date).all()
    }
    employee_counts = dict(
        db.session.query(Employee.team, func.count(Employee.id)).group_by(Employee.team).all()
    )

    by_team = []
    for team in teams:
        team_attendance = [row for row in attendance_rows if row.employee.team == team.name]
        present_count = sum(1 for row in team_attendance if row.attendance_status == "Present")
        absent_count = sum(1 for row in team_attendance if row.attendance_status == "Absent")
        submission = submitted_map.get(team.name)
        by_team.append(
            {
            "team": team.name,
            "employee_count": employee_counts.get(team.name, 0),
            "present_count": present_count,
            "absent_count": absent_count,
            "submitted": bool(submission),
            "submitted_at": submission.submitted_at if submission else None,
            "submitted_by": submission.submitter.username if submission else None,
            "status": "Submitted" if submission else "Pending",
        }
        )

    return by_team, attendance_rows


def _save_attendance_records(employees, attendance_date, action):
    now = datetime.utcnow()
    records = []

    for employee in employees:
        status = "Present" if request.form.get(f"present_{employee.id}") == "on" else "Absent"
        attendance = Attendance.query.filter_by(employee_id=employee.id, attendance_date=attendance_date).first()
        if not attendance:
            attendance = Attendance(
                employee_id=employee.id,
                attendance_date=attendance_date,
                attendance_status=status,
                submitted_by=current_user.id,
                submission_time=now,
            )
            db.session.add(attendance)
        else:
            attendance.attendance_status = status
            attendance.submitted_by = current_user.id
            attendance.submission_time = now
        records.append(attendance)

    db.session.flush()

    for row in records:
        db.session.add(
            AttendanceHistory(
                attendance_id=row.id,
                action=action.title(),
                note=f"Marked by {current_user.username}",
            )
        )

    db.session.commit()


def _employee_conflict(employee_id, email, current_id=None):
    query = Employee.query
    if current_id is not None:
        query = query.filter(Employee.id != current_id)

    if query.filter(Employee.employee_id == employee_id).first():
        return "Employee ID already exists."
    if email and query.filter(Employee.email == email).first():
        return "Email already exists."
    return None


@main_bp.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    return redirect(url_for("auth.signup"))


@main_bp.route("/dashboard")
@login_required
def dashboard():
    if current_user.role == "AM":
        _ensure_cutoff_absences(today())
        return manager_dashboard()
    if current_user.role == "TL":
        attendance_date = today()
        _ensure_cutoff_absences(attendance_date)
        employees = _employees_for_team(current_user.team) if current_user.team else []
        attendance_rows = _attendance_rows_for_team(current_user.team, attendance_date) if current_user.team else []
        status_map = {row.employee_id: row.attendance_status for row in attendance_rows}
        submission = TeamAttendanceSubmission.query.filter_by(team_name=current_user.team, attendance_date=attendance_date).first()
        return render_template(
            "team_leader_dashboard.html",
            team=current_user.team,
            attendance_date=attendance_date,
            employees=employees,
            status_map=status_map,
            submitted=bool(submission),
            submission=submission,
        )
    if current_user.role == "Employee":
        return redirect(url_for("main.employee_dashboard"))
    return redirect(url_for("main.attendance_mark"))


def manager_dashboard():
    date_filter = request.args.get("date", today().isoformat())
    report_date = _parse_date(date_filter, today())
    _ensure_cutoff_absences(report_date)

    team_rows, attendance_rows = _team_attendance_summaries(report_date)

    stats = {
        "present": Attendance.query.filter_by(attendance_date=report_date, attendance_status="Present").count(),
        "absent": Attendance.query.filter_by(attendance_date=report_date, attendance_status="Absent").count(),
        "submitted": TeamAttendanceSubmission.query.filter_by(attendance_date=report_date).count(),
        "employees": Employee.query.count(),
    }
    pending_teams = [row["team"] for row in team_rows if row["status"] != "Submitted"]

    return render_template(
        "manager_dashboard.html",
        report_date=report_date,
        team_rows=team_rows,
        attendance_rows=attendance_rows,
        pending_teams=pending_teams,
        stats=stats,
    )


@main_bp.route("/attendance/details")
@role_required("AM")
def attendance_details():
    date_filter = request.args.get("date", today().isoformat())
    report_date = _parse_date(date_filter, today())
    _ensure_cutoff_absences(report_date)
    team = request.args.get("team", "").strip()
    if not team:
        flash("Please select a team to view details.", "warning")
        return redirect(url_for("main.dashboard", date=report_date.isoformat()))

    employees = _employees_for_team(team)
    attendance_rows = _attendance_rows_for_team(team, report_date)
    attendance_map = {row.employee_id: row for row in attendance_rows}
    submission = TeamAttendanceSubmission.query.filter_by(team_name=team, attendance_date=report_date).first()
    rows = []
    for employee in employees:
        row = attendance_map.get(employee.id)
        rows.append(
            {
                "employee_id": employee.employee_id,
                "employee_name": employee.name,
                "team": employee.team,
                "attendance": row.attendance_status if row else "Pending",
                "login_time": row.login_time if row else None,
                "submission_time": row.submission_time if row else None,
                "submitted_by": row.submitter.username if row else "",
            }
        )

    return render_template(
        "attendance_details.html",
        team=team,
        report_date=report_date,
        submission=submission,
        rows=rows,
    )


@main_bp.route("/employee-dashboard", methods=["GET"])
@main_bp.route("/employee-attendance", methods=["GET", "POST"])
@login_required
def employee_dashboard():
    if current_user.role != "Employee":
        return redirect(url_for("main.dashboard"))

    attendance_date = today()
    _ensure_cutoff_absences(attendance_date)
    employee = Employee.query.filter_by(employee_id=current_user.employee_id).first()
    today_attendance = None
    cutoff_passed = _attendance_cutoff_passed()
    attendance_rows = []
    stats = {"present": 0, "absent": 0, "total": 0}
    if employee:
        today_attendance = Attendance.query.filter_by(employee_id=employee.id, attendance_date=attendance_date).first()
        attendance_rows = (
            Attendance.query.filter_by(employee_id=employee.id)
            .order_by(Attendance.attendance_date.desc())
            .all()
        )
        stats = {
            "present": Attendance.query.filter_by(employee_id=employee.id, attendance_status="Present").count(),
            "absent": Attendance.query.filter_by(employee_id=employee.id, attendance_status="Absent").count(),
            "total": len(attendance_rows),
        }

    if request.method == "POST":
        if cutoff_passed:
            flash("Attendance cutoff has passed. Your attendance is already finalized.", "warning")
            return redirect(url_for("main.employee_dashboard"))

        if not employee:
            flash("No employee profile was found for this account.", "danger")
            return redirect(url_for("main.employee_dashboard"))

        existing = Attendance.query.filter_by(employee_id=employee.id, attendance_date=attendance_date).first()
        if existing:
            flash("Attendance is already recorded for today.", "info")
            return redirect(url_for("main.employee_dashboard"))

        if not request.form.get("present"):
            flash("Tick Present before submitting attendance.", "warning")
            return redirect(url_for("main.employee_dashboard"))

        db.session.add(
            Attendance(
                employee_id=employee.id,
                attendance_date=attendance_date,
                attendance_status="Present",
                submitted_by=current_user.id,
                login_time=_login_time_for_current_user(),
                submission_time=datetime.utcnow(),
            )
        )
        db.session.commit()
        flash("Attendance submitted successfully.", "success")
        return redirect(url_for("main.employee_dashboard"))

    return render_template(
        "employee_dashboard.html",
        employee=employee,
        attendance_rows=attendance_rows,
        stats=stats,
        attendance_date=attendance_date,
        today_attendance=today_attendance,
        cutoff_passed=cutoff_passed,
    )


@main_bp.route("/employee-attendance/submit", methods=["POST"])
@login_required
def submit_employee_attendance():
    return employee_dashboard()


@main_bp.route("/attendance", methods=["GET", "POST"])
@role_required("AM", "TL")
def attendance_mark():
    if current_user.role == "TL" and request.method == "GET":
        return redirect(url_for("main.dashboard"))

    available_teams = Team.query.order_by(Team.name).all()
    selected_team = current_user.team
    if current_user.role == "AM":
        selected_team = request.values.get("team", selected_team or (available_teams[0].name if available_teams else ""))

    attendance_date = _parse_date(request.values.get("attendance_date"), today())
    _ensure_cutoff_absences(attendance_date)
    employees = _employees_for_team(selected_team) if selected_team else []
    _existing_rows, status_map = _attendance_status_map(selected_team, attendance_date)

    if request.method == "POST":
        if not selected_team:
            flash("Please choose a team before saving attendance.", "warning")
            return redirect(url_for("main.attendance_mark"))

        action = request.form.get("action", "save")
        _save_attendance_records(employees, attendance_date, action)

        if action == "submit":
            flash("Attendance submitted successfully.", "success")
        else:
            flash("Attendance saved successfully.", "success")
        return redirect(url_for("main.dashboard") if current_user.role == "TL" else url_for("main.attendance_mark", team=selected_team, attendance_date=attendance_date.isoformat()))

    return render_template(
        "attendance_mark.html",
        teams=available_teams,
        selected_team=selected_team,
        employees=employees,
        attendance_date=attendance_date,
        status_map=status_map,
    )


@main_bp.route("/attendance/submit", methods=["POST"])
@role_required("AM", "TL")
def submit_attendance():
    return attendance_mark()


@main_bp.route("/team-attendance/submit", methods=["POST"])
@role_required("TL")
def submit_team_attendance():
    attendance_date = today()
    _ensure_cutoff_absences(attendance_date)
    team = current_user.team
    if not team:
        flash("No team is assigned to this account.", "warning")
        return redirect(url_for("main.dashboard"))

    if TeamAttendanceSubmission.query.filter_by(team_name=team, attendance_date=attendance_date).first():
        flash("This team attendance has already been submitted.", "info")
        return redirect(url_for("main.dashboard"))

    employees = _employees_for_team(team)
    attendance_rows = _attendance_rows_for_team(team, attendance_date)
    attendance_map = {row.employee_id: row for row in attendance_rows}
    missing = [employee for employee in employees if employee.id not in attendance_map]
    if missing:
        flash("Some employees are still missing attendance. Wait for cutoff or refresh the dashboard.", "warning")
        return redirect(url_for("main.dashboard"))

    db.session.add(
        TeamAttendanceSubmission(
            team_name=team,
            attendance_date=attendance_date,
            submitted_by=current_user.id,
            submitted_at=datetime.utcnow(),
        )
    )
    db.session.commit()
    flash("Team attendance submitted to the Admin.", "success")
    return redirect(url_for("main.dashboard"))


@main_bp.route("/employees", methods=["GET", "POST"])
@role_required("AM")
def employees():
    if request.method == "POST":
        conflict = _employee_conflict(
            request.form["employee_id"].strip(),
            _clean_text(request.form.get("email")),
        )
        if conflict:
            flash(conflict, "danger")
            return redirect(url_for("main.employees"))

        employee = Employee(
            employee_id=request.form["employee_id"].strip(),
            name=request.form["name"].strip(),
            email=_clean_text(request.form.get("email")),
            mobile=_clean_text(request.form.get("mobile")),
            department=_clean_text(request.form.get("department")),
            team=request.form["team"].strip(),
            designation=_clean_text(request.form.get("designation")),
            joining_date=_parse_date(request.form.get("joining_date")),
            status=_clean_text(request.form.get("status")) or "Active",
        )
        db.session.add(employee)
        db.session.commit()
        flash("Employee added.", "success")
        return redirect(url_for("main.employees"))

    q = _employee_search_query()
    query = Employee.query
    if q:
        query = query.filter(
            or_(
                Employee.employee_id.ilike(f"%{q}%"),
                Employee.name.ilike(f"%{q}%"),
                Employee.email.ilike(f"%{q}%"),
                Employee.mobile.ilike(f"%{q}%"),
                Employee.department.ilike(f"%{q}%"),
                Employee.team.ilike(f"%{q}%"),
                Employee.designation.ilike(f"%{q}%"),
                Employee.status.ilike(f"%{q}%"),
                func.cast(Employee.joining_date, String).ilike(f"%{q}%"),
            )
        )

    items = query.order_by(Employee.team, Employee.name).all()
    teams = Team.query.order_by(Team.name).all()
    return render_template("employees.html", employees=items, teams=teams, q=q)


@main_bp.route("/employees/<int:employee_id>/edit", methods=["GET", "POST"])
@role_required("AM")
def edit_employee(employee_id):
    employee = Employee.query.get_or_404(employee_id)
    teams = Team.query.order_by(Team.name).all()

    if request.method == "POST":
        conflict = _employee_conflict(
            request.form["employee_id"].strip(),
            _clean_text(request.form.get("email")),
            current_id=employee.id,
        )
        if conflict:
            flash(conflict, "danger")
            return redirect(url_for("main.edit_employee", employee_id=employee.id))

        employee.employee_id = request.form["employee_id"].strip()
        employee.name = request.form["name"].strip()
        employee.email = _clean_text(request.form.get("email"))
        employee.mobile = _clean_text(request.form.get("mobile"))
        employee.department = _clean_text(request.form.get("department"))
        employee.team = request.form["team"].strip()
        employee.designation = _clean_text(request.form.get("designation"))
        employee.joining_date = _parse_date(request.form.get("joining_date"))
        employee.status = _clean_text(request.form.get("status")) or "Active"
        db.session.commit()
        flash("Employee updated.", "success")
        return redirect(url_for("main.employees"))

    return render_template("employee_edit.html", employee=employee, teams=teams)


@main_bp.route("/employees/upload", methods=["POST"])
@role_required("AM")
def upload_employees():
    file = request.files.get("file")
    if not file:
        flash("Please choose an Excel file.", "warning")
        return redirect(url_for("main.employees"))

    df = pd.read_excel(file)
    for _, row in df.iterrows():
        employee_id = str(row.get("Employee ID", "")).strip()
        if not employee_id:
            continue
        employee = Employee.query.filter_by(employee_id=employee_id).first()
        if not employee:
            employee = Employee(employee_id=employee_id, name="", team="")
            db.session.add(employee)
        employee.name = str(row.get("Employee Name", "")).strip()
        employee.email = _clean_text(row.get("Email"))
        employee.mobile = _clean_text(row.get("Mobile Number"))
        employee.department = _clean_text(row.get("Department"))
        employee.team = str(row.get("Team", "")).strip()
        employee.designation = _clean_text(row.get("Designation"))
        joining_date = row.get("Date of Joining", None)
        employee.joining_date = pd.to_datetime(joining_date).date() if pd.notna(joining_date) else None
        employee.status = _clean_text(row.get("Status")) or "Active"

    db.session.commit()
    flash("Employee data imported.", "success")
    return redirect(url_for("main.employees"))


@main_bp.route("/employees/<int:employee_id>/delete", methods=["POST"])
@role_required("AM")
def delete_employee(employee_id):
    employee = Employee.query.get_or_404(employee_id)
    db.session.delete(employee)
    db.session.commit()
    flash("Employee deleted.", "success")
    return redirect(url_for("main.employees"))


@main_bp.route("/employees/export.xlsx")
@role_required("AM")
def export_employees_excel():
    rows = Employee.query.order_by(Employee.team, Employee.name).all()
    df = pd.DataFrame(
        [
            {
                "Employee ID": row.employee_id,
                "Employee Name": row.name,
                "Email": row.email,
                "Mobile Number": row.mobile,
                "Department": row.department,
                "Team": row.team,
                "Designation": row.designation,
                "Date of Joining": row.joining_date.isoformat() if row.joining_date else "",
                "Status": row.status,
            }
            for row in rows
        ]
    )
    buffer = dataframe_to_excel_bytes(df)
    return send_file(buffer, as_attachment=True, download_name="employees.xlsx", mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@main_bp.route("/employees/export.pdf")
@role_required("AM")
def export_employees_pdf():
    rows = Employee.query.order_by(Employee.team, Employee.name).all()
    df = pd.DataFrame(
        [
            {
                "Employee ID": row.employee_id,
                "Employee Name": row.name,
                "Email": row.email or "",
                "Mobile": row.mobile or "",
                "Department": row.department or "",
                "Team": row.team,
                "Designation": row.designation or "",
                "Status": row.status,
            }
            for row in rows
        ]
    )
    buffer = dataframe_to_pdf_bytes(df, "Employees")
    return send_file(buffer, as_attachment=True, download_name="employees.pdf", mimetype="application/pdf")


@main_bp.route("/search")
@login_required
def search():
    q = request.args.get("q", "").strip()
    results = []
    if q:
        results = (
            Attendance.query.join(Employee)
            .filter(
                or_(
                    Employee.employee_id.ilike(f"%{q}%"),
                    Employee.name.ilike(f"%{q}%"),
                    Employee.team.ilike(f"%{q}%"),
                    Employee.department.ilike(f"%{q}%"),
                    func.cast(Attendance.attendance_date, String).ilike(f"%{q}%"),
                )
            )
            .order_by(Attendance.attendance_date.desc())
            .all()
        )
    return render_template("search.html", results=results, q=q)


@main_bp.route("/history")
@login_required
def history():
    team = request.args.get("team", "")
    date_filter = request.args.get("date", "")
    query = Attendance.query.join(Employee)
    if team:
        query = query.filter(Employee.team == team)
    if date_filter:
        query = query.filter(Attendance.attendance_date == datetime.strptime(date_filter, "%Y-%m-%d").date())
    rows = query.order_by(Attendance.attendance_date.desc(), Employee.team, Employee.name).all()
    teams = [row[0] for row in db.session.query(Employee.team).distinct().order_by(Employee.team).all()]
    return render_template("history.html", rows=rows, teams=teams)


@main_bp.route("/reports/<string:report_type>.xlsx")
@login_required
def report_excel(report_type):
    rows = Attendance.query.join(Employee).order_by(Attendance.attendance_date.desc(), Employee.team, Employee.name).all()
    df = attendance_dataframe(rows)
    buffer = dataframe_to_excel_bytes(df)
    return send_file(
        buffer,
        as_attachment=True,
        download_name=f"{report_type}_attendance.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@main_bp.route("/reports/<string:report_type>.pdf")
@login_required
def report_pdf(report_type):
    rows = Attendance.query.join(Employee).order_by(Attendance.attendance_date.desc(), Employee.team, Employee.name).all()
    df = attendance_dataframe(rows)
    buffer = dataframe_to_pdf_bytes(df, report_type.title())
    return send_file(
        buffer,
        as_attachment=True,
        download_name=f"{report_type}_attendance.pdf",
        mimetype="application/pdf",
    )
