# Attendance Management Portal

Flask-based attendance portal for Attendance Managers and Team Leaders.

## Features

- Role-based login for `AM` and `TL`
- Employee master management
- Daily attendance submission with duplicate prevention
- Manager dashboard with team summaries
- Search and history views
- Excel and PDF exports

## Demo Credentials

- Attendance Manager: `am / password`
- Team Leader: `tl1 / password`

## Run Locally

```bash
pip install -r requirements.txt
python app.py
```

The app uses SQLite by default for local development. Set `DATABASE_URL` to point to MySQL if needed.

## MySQL Setup

Set one of these environment options:

- `DATABASE_URL=mysql+pymysql://user:password@localhost:3306/attendance_portal`
- or `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_DATABASE`

Then initialize the schema:

```bash
flask --app app.py init-db
flask --app app.py check-db
```

If you want to create the database manually in MySQL first:

```sql
CREATE DATABASE attendance_portal CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'attendance_user'@'localhost' IDENTIFIED BY 'your_password';
GRANT ALL PRIVILEGES ON attendance_portal.* TO 'attendance_user'@'localhost';
FLUSH PRIVILEGES;
```

## Suggested Excel Import Columns

- `Employee ID`
- `Employee Name`
- `Team`
- `Designation`
