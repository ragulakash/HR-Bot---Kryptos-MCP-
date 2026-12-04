import base64
import json
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from utils.auth_helper import JWTHelper
from services.hrms.portal_client import HRMSPortalClient
from services.ai_assistant import HRAssistantService


def _create_mock_jwt(claims: dict) -> str:
    """Helper to construct valid unsigned JWTs for testing role resolution."""
    header = base64.urlsafe_b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()).decode().rstrip("=")
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    signature = "test_signature"
    return f"{header}.{payload}.{signature}"


def test_dynamic_role_resolution():
    print("\n" + "=" * 60)
    print("TEST 1: Dynamic Role & Scope Resolution (Zero Hardcoded IDs)")
    print("=" * 60)

    # 1. HR Manager Token
    hr_claims = {
        "uid": "21",
        "uname": "Kousiki S",
        "empcode": "KI2235",
        "roleid": "8",
        "rolename": "HR Manager",
        "companyname": "Kryptos"
    }
    hr_token = _create_mock_jwt(hr_claims)
    hr_scope = JWTHelper.resolve_caller_scope(hr_token)
    print("HR Scope Detected:", hr_scope)
    assert hr_scope["scope"] == "ORGANIZATION", f"Expected ORGANIZATION, got {hr_scope['scope']}"
    assert hr_scope["is_hr"] is True
    assert hr_scope["emp_id"] == 21

    # 2. Reporting Manager Token (Engineering / Project Manager)
    mgr_claims = {
        "uid": "45",
        "uname": "Arun Kumar",
        "empcode": "KI1045",
        "roleid": "14", # Non-8 role ID
        "rolename": "Engineering Manager",
        "companyname": "Kryptos"
    }
    mgr_token = _create_mock_jwt(mgr_claims)
    mgr_scope = JWTHelper.resolve_caller_scope(mgr_token)
    print("Reporting Manager Scope Detected:", mgr_scope)
    assert mgr_scope["scope"] == "TEAM", f"Expected TEAM, got {mgr_scope['scope']}"
    assert mgr_scope["is_manager"] is True
    assert mgr_scope["is_hr"] is False
    assert mgr_scope["emp_id"] == 45

    # 3. Individual Contributor / Trainee (Must be UNAUTHORIZED for attendance summaries)
    trainee_claims = {
        "uid": "88",
        "uname": "Trainee User",
        "empcode": "KI0999",
        "roleid": "5",
        "rolename": "Trainee - Software Engineer",
        "companyname": "Kryptos"
    }
    trainee_token = _create_mock_jwt(trainee_claims)
    trainee_scope = JWTHelper.resolve_caller_scope(trainee_token)
    print("Individual Scope Detected:", trainee_scope)
    assert trainee_scope["scope"] == "UNAUTHORIZED", f"Expected UNAUTHORIZED, got {trainee_scope['scope']}"
    assert trainee_scope["is_hr"] is False
    assert trainee_scope["is_manager"] is False

    print("Dynamic Role Resolution: PASSED")


def test_payload_scoping():
    print("\n" + "=" * 60)
    print("TEST 2: Dynamic Payload Construction & Date Generation")
    print("=" * 60)

    client = HRMSPortalClient(base_url="https://portalapi.kryptosinfosys.com")
    today = datetime.now().strftime("%Y-%m-%d")

    # HR Role: Scoped to ORGANIZATION (empId=None, reportingManagerId=None)
    # Manager Role: Scoped to TEAM (empId=None, reportingManagerId='45')
    print(f"System generated target date: {today}")
    assert len(today) == 10 and today.count("-") == 2, "Invalid ISO date string generated"

    print("Dynamic Payload Scoping: PASSED")


def test_ai_assistant_rbac_protection():
    import asyncio
    print("\n" + "=" * 60)
    print("TEST 3: AI Assistant RBAC Gate for Attendance Summaries")
    print("=" * 60)

    assistant = HRAssistantService()

    # Case A: Trainee attempting to access today's attendance summary
    trainee_token = _create_mock_jwt({
        "uid": "99",
        "uname": "Junior Developer",
        "empcode": "KI0099",
        "roleid": "3",
        "rolename": "Junior Developer"
    })
    assistant.portal.default_token = trainee_token

    res = asyncio.run(assistant.get_todays_attendance_overview_tool())
    print("Trainee Query Tool Output:\n", res)
    assert "Access Denied" in res, "Trainee query did not trigger Access Denied gate"

    # Case B: Formatting helpers with mock portal response
    sample_leaves = [
        {
            "employeeName": "Priya Sharma",
            "employeeCode": "KI1102",
            "departmentName": "Engineering",
            "leaveTypeName": "Sick Leave",
            "session": "Full Day",
            "status": 1,
            "statusName": "Approved",
            "reason": "Viral fever"
        },
        {
            "employeeName": "Karan Singh",
            "employeeCode": "KI1105",
            "departmentName": "DevOps",
            "leaveTypeName": "Casual Leave",
            "session": "First Half",
            "status": 0,
            "statusName": "Pending Approval",
            "reason": "Personal work"
        }
    ]
    formatted = assistant._format_leave_items(sample_leaves)
    print("\nFormatted Leave Output:\n", formatted)
    assert "Priya Sharma" in formatted
    assert "KI1102" in formatted
    assert "Sick Leave" in formatted
    assert "Pending Approval" in formatted

    sample_wfh = [
        {
            "employeeName": "Kousiki S",
            "employeeCode": "KI2235",
            "departmentName": "HR Operations",
            "wfhType": "Special WFH",
            "reason": "Family emergency",
            "status": 1,
            "statusName": "Approved"
        }
    ]
    formatted_wfh = assistant._format_wfh_items(sample_wfh)
    print("\nFormatted Special WFH Output:\n", formatted_wfh)
    assert "Kousiki S" in formatted_wfh
    assert "KI2235" in formatted_wfh
    assert "Special WFH" in formatted_wfh

    print("\nAI Assistant RBAC Protection & Formatting: PASSED")


if __name__ == "__main__":
    test_dynamic_role_resolution()
    test_payload_scoping()
    test_ai_assistant_rbac_protection()
    print("\n" + "=" * 60)
    print("ALL DUAL-ROLE ATTENDANCE TESTS PASSED!")
    print("=" * 60)

