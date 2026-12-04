import asyncio
import os
import sys
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.mcp.tools import regularization as reg_module

async def test_automation_logic():
    print("[TEST 1] Testing auto_detect_and_draft_regularizations...", flush=True)
    
    mock_items = {
        "items": [
            {
                "attendanceId": "ATT_101",
                "attendanceDate": "2026-11-16",
                "attendanceStatus": "Single Punch / Incomplete",
                "workingHours": "0.0"
            }
        ]
    }
    
    mock_intervals_res = {
        "success": True,
        "time_entries": [
            {"time": "4.5", "task": "Backend Development"},
            {"time": "4.0", "task": "Azure OpenAI Integration"}
        ]
    }

    with patch.object(reg_module.api_client, "get_pending_attendances", new_callable=AsyncMock) as mock_pend, \
         patch.object(reg_module.intervals_client, "get_time_entries", new_callable=AsyncMock) as mock_int, \
         patch.object(reg_module.api_client, "get_regularizations", new_callable=AsyncMock) as mock_hist:
        
        mock_pend.return_value = mock_items
        mock_int.return_value = mock_intervals_res
        mock_hist.return_value = {"totalCount": 1, "items": [{}]}

        result_md = await reg_module.auto_detect_and_draft_regularizations(year=2026, month=11)
        print("Result output preview:\n", result_md[:300], flush=True)
        assert "Automated Attendance Regularization Audit" in result_md
        assert "95% (High Confidence - Verified Work)" in result_md
        assert "8.5 hrs logged" in result_md

    print("\n[TEST 2] Testing auto_apply_regularization...", flush=True)
    with patch.object(reg_module.api_client, "apply_regularization", new_callable=AsyncMock) as mock_apply, \
         patch.object(reg_module.intervals_client, "get_time_entries", new_callable=AsyncMock) as mock_int_apply, \
         patch.object(reg_module.api_client, "get_regularizations", new_callable=AsyncMock) as mock_hist_apply:
        
        mock_hist_apply.return_value = {"totalCount": 1, "items": [{}]}
        mock_int_apply.return_value = mock_intervals_res
        mock_apply.return_value = {"success": True, "message": "Regularization applied"}

        apply_res = await reg_module.auto_apply_regularization(
            attendance_date="2026-11-16",
            check_in="09:00:00",
            check_out="18:00:00"
        )
        print("Apply result:\n", apply_res, flush=True)
        assert "Attendance Regularization Submitted Successfully" in apply_res

    print("\n[SUCCESS] Regularization automation verified 100%!")

if __name__ == "__main__":
    asyncio.run(test_automation_logic())
