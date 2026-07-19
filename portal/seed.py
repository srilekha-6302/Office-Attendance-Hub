from .extensions import db
from .models import User, Employee, Team


def seed_demo_data():
    if not Team.query.first():
        db.session.add_all(
            [
                Team(name="Team A", description="Demo team A"),
                Team(name="Team B", description="Demo team B"),
            ]
        )

    if not User.query.first():
        manager = User(
            full_name="Attendance Manager",
            employee_id="AM-0001",
            email="am@example.com",
            username="am",
            role="AM",
            team=None,
            account_status="Active",
        )
        manager.set_password("password")
        team_lead = User(
            full_name="Team Leader One",
            employee_id="TL-0001",
            email="tl1@example.com",
            username="tl1",
            role="TL",
            team="Team A",
            account_status="Active",
        )
        team_lead.set_password("password")
        db.session.add_all([manager, team_lead])

    if not Employee.query.first():
        employees = [
            Employee(
                employee_id="EMP001",
                name="Aarav Sharma",
                email="aarav@example.com",
                mobile="9000000001",
                department="Engineering",
                team="Team A",
                designation="Developer",
                joining_date=None,
                status="Active",
            ),
            Employee(
                employee_id="EMP002",
                name="Isha Verma",
                email="isha@example.com",
                mobile="9000000002",
                department="Quality",
                team="Team A",
                designation="QA Analyst",
                joining_date=None,
                status="Active",
            ),
            Employee(
                employee_id="EMP003",
                name="Rohan Mehta",
                email="rohan@example.com",
                mobile="9000000003",
                department="Design",
                team="Team B",
                designation="Designer",
                joining_date=None,
                status="Active",
            ),
        ]
        db.session.add_all(employees)

    db.session.commit()
