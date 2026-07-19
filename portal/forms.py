from flask import request


def attendance_payload():
    payload = {}
    for key, value in request.form.items():
        if key.startswith("status_"):
            employee_id = key.removeprefix("status_")
            payload[employee_id] = value
    return payload
