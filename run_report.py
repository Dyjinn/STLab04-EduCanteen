"""Chạy lại toàn bộ: Test Report v1 (bản gốc), v2 (bản đã sửa) và mutant. Dùng: python run_report.py"""
import os
import runpy
import sys

from requirements_map import REQUIREMENTS
from test_report import build_report

missing = [f"{r}_{k}" for r in ("STAFF", "SV1", "SV2", "SV3") for k in ("EMAIL", "PASSWORD")
           if not os.environ.get(f"{r}_{k}")]
if missing:
    sys.exit("Thiếu biến môi trường: " + ", ".join(missing))

TESTS = ["test_dishes.py", "test_staff.py", "test_orders.py"]
build_report("EduCanteen API v1", "canteen_api_v1", TESTS, REQUIREMENTS, "reports/v1")
build_report("EduCanteen API v2", "canteen_api", TESTS, REQUIREMENTS, "reports/v2")
runpy.run_path("mutants.py", run_name="__main__")
