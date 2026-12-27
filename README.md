# STLab04 – API & REST API Testing: EduCanteen API

Sinh viên: Nguyễn Thái Duy – MSSV 21110277

| | v1 (chưa sửa) | v2 (đã sửa) |
|---|---|---|
| Test thực thi | 165 | 165 |
| PASS / FAIL / BLOCKED | 142 / 23 / 0 | 165 / 0 / 0 |
| Requirement được phủ | 12/12 | 12/12 |

10 defect (DEF-01 → DEF-10, chi tiết trong notebook). Mutant trên v2: bộ test đầy đủ 8/8, bộ chỉ kiểm tra status 0/8.

## Cấu trúc

| File | Nội dung |
|---|---|
| `21110277_NguyenThaiDuy_STLab04.ipynb` | Notebook đã chạy (chạy được trên Colab) |
| `canteen_api_v1.py`, `canteen_api.py` | API bản gốc và bản đã sửa |
| `conftest.py`, `schemas.py`, `test_*.py` | Bộ API test |
| `test_report.py`, `api_server.py` | Xuất report, bật/tắt API |
| `mutants.py`, `demo_status_only.py` | Đánh giá bộ test |
| `reports/v1`, `reports/v2`, `reports/mutants.csv` | Kết quả |

## Chạy từ môi trường sạch

```bash
pip install -r requirements.txt
cp .env.example .env          # điền tài khoản TEST theo đề bài; .env không được commit
set -a; . ./.env; set +a      # PowerShell: đặt $env:TEN_BIEN cho từng biến
python run_report.py          # report v1, v2 và mutant
```

Chạy riêng bộ test trên một API đang bật:

```bash
uvicorn canteen_api:app --port 8000 &
pytest test_dishes.py test_staff.py test_orders.py
```

Bật lại API trước mỗi lượt: test khóa tài khoản làm SV3 bị khóa đến khi server khởi động lại.

Tài khoản trong notebook và `canteen_api*.py` là dữ liệu học tập do đề bài cung cấp, không phải mật khẩu thật.
