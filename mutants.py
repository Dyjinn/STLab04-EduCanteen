import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd

from api_server import start_server, stop_server

MUTANTS = [   # (tên, đoạn đúng trong v2, đoạn làm hỏng)
    ("M1: line_total không nhân quantity", '"line_total": line["quantity"] * dish["price"]', '"line_total": dish["price"]'),
    ("M2: hủy đơn không trả kho", '["stock"] += line["quantity"]', '["stock"] += 0'),
    ("M3: xem được đơn của người khác", 'if user["role"] != "STAFF" and order["student_id"] != user["id"]:\n        return error(403, "FORBIDDEN", "Không phải đơn của bạn")\n    return order',
     'if False:\n        return error(403, "FORBIDDEN", "Không phải đơn của bạn")\n    return order'),
    ("M4: limit tối đa 50 thay vì 20", "size > 20", "size > 50"),
    ("M5: khóa sau 4 lần thay vì 3", "MAX_FAILED = 3", "MAX_FAILED = 4"),
    ("M6: bỏ luật giá chia hết 1.000", " and v % 1_000 == 0", ""),
    ("M7: cho nhảy PENDING -> DONE", '"PENDING": "PREPARING",', '"PENDING": "DONE",'),
    ("M8: xóa được món đang trong đơn PENDING", "    if in_use:\n", "    if False:\n"),
]
TESTS = ["test_dishes.py", "test_staff.py", "test_orders.py"]


def run_on_mutant(files, port=8200):
    """Chạy bộ test trên bản hỏng; trả về danh sách test FAIL (REQ, tên)."""
    proc = start_server("canteen_api_mut", port, log_file="mutant.log", quiet=True)
    try:
        env = {**os.environ, "API_BASE": f"http://127.0.0.1:{port}"}
        subprocess.run([sys.executable, "-m", "pytest", "-q", "--color=no", "-p", "no:cacheprovider",
                        "--junitxml=mutant.xml", *files], capture_output=True, text=True, env=env)
    finally:
        stop_server(proc)
    failed = []
    for case in ET.parse("mutant.xml").iter("testcase"):
        if case.find("failure") is not None or case.find("error") is not None:
            cls = case.get("classname", "").split(".")[-1]
            failed.append((cls.replace("TestReq", "REQ-")[:6], case.get("name")))
    return failed


source = Path("canteen_api.py").read_text(encoding="utf-8")
rows = []
for name, old, new in MUTANTS:
    assert source.count(old) == 1, name
    Path("canteen_api_mut.py").write_text(source.replace(old, new), encoding="utf-8")
    full, weak = run_on_mutant(TESTS), run_on_mutant(["demo_status_only.py"])
    rows.append({"mutant": name,
                 "bộ test đầy đủ": "KILLED" if full else "SURVIVED",
                 "số test đỏ": len(full),
                 "REQ phát hiện": ", ".join(sorted({r for r, _ in full})),
                 "test tiêu biểu": full[0][1] if full else "",
                 "chỉ kiểm tra status": "KILLED" if weak else "SURVIVED"})
for f in ("canteen_api_mut.py", "mutant.xml", "mutant.log"):
    Path(f).unlink(missing_ok=True)
mutant_table = pd.DataFrame(rows)
mutant_table.to_csv("reports/mutants.csv", index=False, encoding="utf-8-sig")
print(mutant_table[["mutant", "bộ test đầy đủ", "số test đỏ", "REQ phát hiện", "chỉ kiểm tra status"]].to_string(index=False))
