"""Cấu hình chung cho test EduCanteen API: base URL, client có timeout, token, dữ liệu tự tạo và tự dọn."""
import os
import uuid

import pytest
import requests
from jsonschema import validate

from schemas import ERROR

BASE_URL = os.environ.get("API_BASE")          # bắt buộc lấy từ biến môi trường, không viết cứng
TIMEOUT = 5                                    # giây: request không bao giờ treo mãi
MAX_SECONDS = 0.5                              # REQ-12: phản hồi < 500 ms


class ApiClient(requests.Session):
    """requests.Session gắn sẵn base URL và timeout."""

    def request(self, method, path, **kwargs):
        kwargs.setdefault("timeout", TIMEOUT)
        return super().request(method, BASE_URL + path, **kwargs)


@pytest.fixture(scope="session")
def api():
    if not BASE_URL:
        pytest.exit("Chưa đặt biến môi trường API_BASE")
    with ApiClient() as client:
        yield client


def account(role):
    email, password = os.environ.get(f"{role}_EMAIL"), os.environ.get(f"{role}_PASSWORD")
    if not email or not password:
        pytest.exit(f"Chưa đặt biến môi trường {role}_EMAIL / {role}_PASSWORD")
    return {"email": email, "password": password}


def bearer(api, role):
    r = api.post("/auth/login", json=account(role))
    assert r.status_code == 200, f"Không đăng nhập được {role}: {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def staff_headers(api):
    return bearer(api, "STAFF")


@pytest.fixture(scope="session")
def sv1_headers(api):
    return bearer(api, "SV1")


@pytest.fixture(scope="session")
def sv2_headers(api):
    return bearer(api, "SV2")


# ---------- hàm hỗ trợ assertion ----------
def assert_json(r, status):
    """3 lớp dùng chung: status, header Content-Type, thời gian."""
    assert r.status_code == status, r.text[:200]
    assert r.headers["Content-Type"].startswith("application/json")
    assert r.elapsed.total_seconds() < MAX_SECONDS
    return r.json()


def assert_error(r, status, code, field=None):
    """Response lỗi: status, header, thời gian, schema ERROR, mã lỗi và field."""
    body = assert_json(r, status)
    validate(body, ERROR)
    assert body["error"]["code"] == code
    if field:
        assert body["error"].get("field") == field
    return body["error"]


def get_dish(api, dish_id):
    r = api.get(f"/dishes/{dish_id}")
    assert r.status_code == 200, f"Không đọc được món {dish_id}: {r.text[:200]}"
    return r.json()


def stock_of(api, *dish_ids):
    """Đọc lại tồn kho trên server (kiểm tra state)."""
    return [get_dish(api, i)["stock"] for i in dish_ids]


def all_dishes(api):
    """Gom mọi trang của GET /dishes."""
    items, page = [], 1
    while True:
        r = api.get("/dishes", params={"page": page, "limit": 20})
        assert r.status_code == 200, r.text[:200]
        items += r.json()["items"]
        if page >= r.json()["total_pages"]:
            return items
        page += 1


# ---------- dữ liệu tự tạo, tự dọn ----------
def dish_payload(**changes):
    """Body hợp lệ cho POST /dishes; mỗi lần gọi một tên món mới nên chạy lại không bị trùng."""
    return {"name": f"Món QA {uuid.uuid4().hex[:8]}", "category": "SNACK", "price": 20000, "stock": 20, **changes}


@pytest.fixture
def create_dish(api, staff_headers):
    """Factory: POST /dishes, ghi lại id; sau test xóa hết món đã tạo (kể cả khi test FAIL)."""
    created = []

    def _create(**changes):
        r = api.post("/dishes", json=dish_payload(**changes), headers=staff_headers)
        if r.status_code == 201:
            created.append(r.json()["id"])
        return r

    yield _create
    for dish_id in created:
        api.delete(f"/dishes/{dish_id}", headers=staff_headers)


@pytest.fixture
def make_dish(create_dish):
    """Factory trả về dict của món vừa tạo (tạo không được thì test dừng ngay ở bước Arrange)."""
    def _make(**changes):
        r = create_dish(**changes)
        assert r.status_code == 201, r.text
        return r.json()

    return _make


@pytest.fixture
def order(api, staff_headers, make_dish):
    """Factory order(headers, items=None): đặt món, sau test hủy các đơn còn PENDING.

    Phụ thuộc make_dish nên pytest dọn đơn TRƯỚC, rồi mới xóa món (tránh 409 DISH_IN_USE).
    """
    created = []

    def _order(headers, items=None):
        if items is None:
            items = [{"dish_id": make_dish()["id"], "quantity": 1}]
        r = api.post("/orders", json={"items": items}, headers=headers)
        if r.status_code == 201:
            created.append(r.json()["id"])
        return r

    yield _order
    for order_id in created:
        api.post(f"/orders/{order_id}/cancel", headers=staff_headers)   # đơn đã nấu/hủy -> 409, bỏ qua
