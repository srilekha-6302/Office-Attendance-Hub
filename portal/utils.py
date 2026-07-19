from datetime import date
from io import BytesIO

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle


def today():
    return date.today()


def attendance_dataframe(rows):
    return pd.DataFrame([
        {
            "Employee ID": row.employee.employee_id,
            "Employee Name": row.employee.name,
            "Team": row.employee.team,
            "Designation": row.employee.designation,
            "Date": row.attendance_date.isoformat(),
            "Status": row.attendance_status,
            "Login Time": row.login_time.strftime("%Y-%m-%d %H:%M:%S") if row.login_time else "",
            "Submitted By": row.submitter.username,
            "Submission Time": row.submission_time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        for row in rows
    ])


def dataframe_to_excel_bytes(df):
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Attendance")
    buffer.seek(0)
    return buffer


def dataframe_to_pdf_bytes(df, title):
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(letter))
    data = [df.columns.tolist()] + df.astype(str).values.tolist()
    table = Table(data, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f4e78")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("BACKGROUND", (0, 1), (-1, -1), colors.whitesmoke),
            ]
        )
    )
    doc.build([table])
    buffer.seek(0)
    return buffer
