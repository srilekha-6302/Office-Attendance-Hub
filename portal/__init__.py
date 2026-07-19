import os
from datetime import datetime
from sqlalchemy import inspect, text

from flask import Flask
from flask_login import LoginManager

from .extensions import db
from .config import BASE_DIR, build_database_uri, build_sqlalchemy_options
from .models import User, Employee


login_manager = LoginManager()
login_manager.login_view = "auth.login"


def create_app():
    app = Flask(
        __name__,
        template_folder=str(BASE_DIR / "templates"),
        static_folder=str(BASE_DIR / "static"),
    )
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-key")
    app.config["SQLALCHEMY_DATABASE_URI"] = build_database_uri()
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = build_sqlalchemy_options()
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["UPLOAD_FOLDER"] = os.environ.get("UPLOAD_FOLDER", str(BASE_DIR / "uploads"))

    BASE_DIR.joinpath("uploads").mkdir(exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)

    from .routes import main_bp
    from .auth import auth_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    @app.cli.command("init-db")
    def init_db_command():
        """Create all tables and seed demo data."""
        with app.app_context():
            db.create_all()
            from .seed import seed_demo_data

            seed_demo_data()
        print("Database initialized.")

    @app.cli.command("check-db")
    def check_db_command():
        """Verify that the configured database is reachable."""
        with app.app_context():
            db.session.execute(text("SELECT 1"))
        print("Database connection OK.")

    def ensure_user_schema():
        inspector = inspect(db.engine)
        if "users" not in inspector.get_table_names():
            return

        existing = {column["name"] for column in inspector.get_columns("users")}
        column_ddl = {
            "full_name": "ALTER TABLE users ADD COLUMN full_name VARCHAR(120)",
            "employee_id": "ALTER TABLE users ADD COLUMN employee_id VARCHAR(50)",
            "email": "ALTER TABLE users ADD COLUMN email VARCHAR(120)",
            "account_status": "ALTER TABLE users ADD COLUMN account_status VARCHAR(20)",
            "registered_at": "ALTER TABLE users ADD COLUMN registered_at DATETIME",
            "last_login_at": "ALTER TABLE users ADD COLUMN last_login_at DATETIME",
        }

        for column_name, ddl in column_ddl.items():
            if column_name not in existing:
                db.session.execute(text(ddl))

        db.session.commit()

    def ensure_employee_schema():
        inspector = inspect(db.engine)
        if "employees" not in inspector.get_table_names():
            return

        existing = {column["name"] for column in inspector.get_columns("employees")}
        column_ddl = {
            "email": "ALTER TABLE employees ADD COLUMN email VARCHAR(120)",
            "mobile": "ALTER TABLE employees ADD COLUMN mobile VARCHAR(20)",
            "department": "ALTER TABLE employees ADD COLUMN department VARCHAR(80)",
            "joining_date": "ALTER TABLE employees ADD COLUMN joining_date DATE",
            "status": "ALTER TABLE employees ADD COLUMN status VARCHAR(20)",
        }

        for column_name, ddl in column_ddl.items():
            if column_name not in existing:
                db.session.execute(text(ddl))

        db.session.commit()

        employees = Employee.query.all()
        for employee in employees:
            if not employee.status:
                employee.status = "Active"
        db.session.commit()

        users = User.query.all()
        for user in users:
            if not user.full_name:
                user.full_name = user.username
            if not user.employee_id:
                user.employee_id = f"LEGACY-{user.id:04d}"
            if not user.email:
                user.email = f"{user.username}@local.invalid"
            if not user.account_status:
                user.account_status = "Active"
            if not user.registered_at:
                user.registered_at = datetime.utcnow()
        db.session.commit()

    def ensure_attendance_schema():
        inspector = inspect(db.engine)
        if "attendance" not in inspector.get_table_names():
            return

        existing = {column["name"] for column in inspector.get_columns("attendance")}
        if "login_time" not in existing:
            db.session.execute(text("ALTER TABLE attendance ADD COLUMN login_time DATETIME"))
            db.session.commit()

    with app.app_context():
        try:
            db.create_all()
            ensure_user_schema()
            ensure_employee_schema()
            ensure_attendance_schema()
            from .seed import seed_demo_data

            seed_demo_data()
        except Exception:
            db.session.rollback()
            raise

    return app
