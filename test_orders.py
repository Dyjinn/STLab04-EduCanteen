"""API test REQ-08 đến REQ-12: đặt món, tồn kho, quyền sở hữu đơn, trạng thái và hợp đồng chung."""
import uuid

import pytest
from jsonschema import validate

from conftest import account, assert_error, assert_json, stock_of
from schemas import ORDER


def lines(*pairs):
    return [{"dish_id": dish_id, "quantity": quantity} for dish_id, quantity in pairs]


def move_to(api, staff_headers, order_id, target):
    """Đưa đơn PENDING tới trạng thái cần cho bước Arrange."""
    if target == "CANCELLED":
        assert api.post(f"/orders/{order_id}/cancel", headers=staff_headers).status_code == 200
        return
    for status in ["PREPARING", "DONE"][: ["PENDING", "PREPARING", "DONE"].index(target)]:
        r = api.patch(f"/orders/{order_id}/status", json={"status": status}, headers=staff_headers)
        assert r.status_code == 200, r.text


def read_order(api, order_id, headers):
    r = api.get(f"/orders/{order_id}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


class TestReq08CreateOrder:
    def test_positive_create_order_returns_201_and_totals(self, api, make_dish, order, sv1_headers):
        rice, tea = make_dish(price=35000), make_dish(price=15000)              # Arrange
        r = order(sv1_headers, lines((rice["id"], 2), (tea["id"], 1)))          # Act
        body = assert_json(r, 201)                                              # Assert
        validate(body, ORDER)
        assert r.headers["Location"] == f"/orders/{body['id']}"
        assert (body["status"], body["student_id"]) == ("PENDING", 1)
        assert [(x["unit_price"], x["line_total"]) for x in body["items"]] == [(35000, 70000), (15000, 15000)]
        assert body["total"] == 85000                   # tính tay từ requirement, không lấy từ response
        assert read_order(api, body["id"], sv1_headers) == body

    def test_positive_order_seed_dishes_total(self, order, sv1_headers):
        r = order(sv1_headers, lines((1, 2), (6, 1)))   # món gốc: 2 × 35.000 + 1 × 15.000
        body = assert_json(r, 201)
        assert body["total"] == 85000

    @pytest.mark.parametrize("quantity", [1, 10], ids=["qty_min", "qty_max"])
    def test_edge_quantity_bounds_are_accepted(self, make_dish, order, sv1_headers, quantity):
        dish = make_dish(price=7000)
        body = assert_json(order(sv1_headers, lines((dish["id"], quantity))), 201)
        assert body["total"] == 7000 * quantity

    def test_edge_five_lines_is_accepted(self, make_dish, order, sv1_headers):
        dishes = [make_dish(price=2000) for _ in range(5)]
        body = assert_json(order(sv1_headers, lines(*[(d["id"], 1) for d in dishes])), 201)
        validate(body, ORDER)
        assert (len(body["items"]), body["total"]) == (5, 10000)

    @pytest.mark.parametrize("items", [
        [], [{"dish_id": i, "quantity": 1} for i in (1, 2, 3, 4, 5, 6)],
        [{"dish_id": 1, "quantity": 0}], [{"dish_id": 1, "quantity": 11}],
        [{"dish_id": 1, "quantity": "2"}], [{"dish_id": 1, "quantity": 1.5}],
        [{"dish_id": 1, "quantity": 1}, {"dish_id": 1, "quantity": 2}],
        [{"quantity": 1}], "abc", None,
    ], ids=["empty", "six_lines", "qty_0", "qty_11", "qty_str", "qty_float", "duplicate",
            "no_dish_id", "not_list", "null"])
    def test_negative_invalid_items_returns_422(self, api, sv1_headers, staff_headers, items):
        r = api.post("/orders", json={"items": items}, headers=sv1_headers)
        if r.status_code == 201:                                        # dọn nếu API nhận nhầm
            api.post(f"/orders/{r.json()['id']}/cancel", headers=staff_headers)
        assert_error(r, 422, "VALIDATION_ERROR", "items")

    def test_negative_unknown_dish_returns_404(self, order, sv1_headers):
        assert_error(order(sv1_headers, lines((999999, 1))), 404, "DISH_NOT_FOUND")

    def test_negative_missing_dish_is_checked_before_stock(self, make_dish, order, sv1_headers):
        dish = make_dish(stock=1)                       # dòng 1 thiếu kho, dòng 2 không tồn tại
        r = order(sv1_headers, lines((dish["id"], 2), (999999, 1)))
        assert_error(r, 404, "DISH_NOT_FOUND")          # thứ tự kiểm tra: 404 trước 409

    def test_negative_no_token_returns_401(self, order):
        assert_error(order({}, lines((1, 1))), 401, "UNAUTHORIZED")

    def test_negative_staff_cannot_order_returns_403(self, api, order, staff_headers):
        before = stock_of(api, 1)
        assert_error(order(staff_headers, lines((1, 1))), 403, "FORBIDDEN")
        assert stock_of(api, 1) == before


class TestReq09Stock:
    def test_positive_order_reduces_stock_exactly(self, api, make_dish, order, sv1_headers):
        a, b = make_dish(stock=10), make_dish(stock=8)
        assert order(sv1_headers, lines((a["id"], 3), (b["id"], 2))).status_code == 201
        assert stock_of(api, a["id"], b["id"]) == [7, 6]

    def test_edge_order_exactly_remaining_stock(self, api, make_dish, order, sv1_headers):
        dish = make_dish(stock=3)
        assert_json(order(sv1_headers, lines((dish["id"], 3))), 201)
        assert stock_of(api, dish["id"]) == [0]
        assert_error(order(sv1_headers, lines((dish["id"], 1))), 409, "OUT_OF_STOCK")

    def test_negative_over_stock_returns_409_with_dish_id(self, api, make_dish, order, sv1_headers):
        dish = make_dish(stock=2)
        error = assert_error(order(sv1_headers, lines((dish["id"], 3))), 409, "OUT_OF_STOCK")
        assert error["dish_id"] == dish["id"]
        assert stock_of(api, dish["id"]) == [2]

    @pytest.mark.parametrize("short_line", [1, 2], ids=["second_line_short", "third_line_short"])
    def test_negative_partial_shortage_keeps_all_stock(self, api, make_dish, order, sv1_headers, short_line):
        dishes = [make_dish(stock=10), make_dish(stock=10), make_dish(stock=10)]
        quantities = [2, 2, 2]
        dishes[short_line] = make_dish(stock=1)
        items = lines(*[(d["id"], q) for d, q in zip(dishes, quantities)])
        error = assert_error(order(sv1_headers, items), 409, "OUT_OF_STOCK")
        assert error["dish_id"] == dishes[short_line]["id"]
        assert stock_of(api, *[d["id"] for d in dishes]) == [d["stock"] for d in dishes]   # KHÔNG trừ món nào

    def test_negative_unknown_line_keeps_all_stock(self, api, make_dish, order, sv1_headers):
        dish = make_dish(stock=10)
        assert_error(order(sv1_headers, lines((dish["id"], 4), (999999, 1))), 404, "DISH_NOT_FOUND")
        assert stock_of(api, dish["id"]) == [10]

    def test_edge_sold_out_seed_dish_returns_409(self, api, order, sv1_headers):
        error = assert_error(order(sv1_headers, lines((8, 1))), 409, "OUT_OF_STOCK")
        assert error["dish_id"] == 8 and stock_of(api, 8) == [0]


class TestReq10OrderOwnership:
    @pytest.mark.parametrize("viewer", ["sv1_headers", "staff_headers"], ids=["owner", "staff"])
    def test_positive_owner_or_staff_can_read(self, request, api, order, sv1_headers, viewer):
        created = order(sv1_headers).json()
        r = api.get(f"/orders/{created['id']}", headers=request.getfixturevalue(viewer))
        body = assert_json(r, 200)
        validate(body, ORDER)
        assert body == created

    def test_negative_other_student_returns_403(self, api, order, sv1_headers, sv2_headers):
        order_id = order(sv1_headers).json()["id"]
        r = api.get(f"/orders/{order_id}", headers=sv2_headers)
        assert_error(r, 403, "FORBIDDEN")
        assert "items" not in r.json()                  # không lộ nội dung đơn

    @pytest.mark.parametrize("headers", [{}, {"Authorization": f"Bearer {uuid.uuid4().hex}"}],
                             ids=["no_token", "fake_token"])
    def test_negative_missing_or_fake_token_returns_401(self, api, order, sv1_headers, headers):
        order_id = order(sv1_headers).json()["id"]
        assert_error(api.get(f"/orders/{order_id}", headers=headers), 401, "UNAUTHORIZED")

    @pytest.mark.parametrize("order_id", ["999999", "0", "abc"])
    def test_negative_unknown_order_returns_404(self, api, sv1_headers, order_id):
        assert_error(api.get(f"/orders/{order_id}", headers=sv1_headers), 404, "ORDER_NOT_FOUND")


class TestReq11Cancel:
    @pytest.mark.parametrize("canceller", ["sv1_headers", "staff_headers"], ids=["owner", "staff"])
    def test_positive_cancel_pending_restores_stock(self, request, api, make_dish, order, sv1_headers, canceller):
        a, b = make_dish(stock=10), make_dish(stock=6)
        order_id = order(sv1_headers, lines((a["id"], 4), (b["id"], 1))).json()["id"]
        r = api.post(f"/orders/{order_id}/cancel", headers=request.getfixturevalue(canceller))
        body = assert_json(r, 200)
        validate(body, ORDER)
        assert body["status"] == "CANCELLED"
        assert stock_of(api, a["id"], b["id"]) == [10, 6]               # trả lại kho

    def test_edge_cancel_twice_returns_409_and_restores_once(self, api, make_dish, order, sv1_headers):
        dish = make_dish(stock=5)
        order_id = order(sv1_headers, lines((dish["id"], 5))).json()["id"]
        api.post(f"/orders/{order_id}/cancel", headers=sv1_headers)
        r = api.post(f"/orders/{order_id}/cancel", headers=sv1_headers)
        assert_error(r, 409, "INVALID_STATUS")
        assert stock_of(api, dish["id"]) == [5]

    @pytest.mark.parametrize("status", ["PREPARING", "DONE"])
    def test_negative_cancel_not_pending_returns_409(self, api, make_dish, order, sv1_headers,
                                                     staff_headers, status):
        dish = make_dish(stock=5)
        order_id = order(sv1_headers, lines((dish["id"], 2))).json()["id"]
        move_to(api, staff_headers, order_id, status)
        r = api.post(f"/orders/{order_id}/cancel", headers=sv1_headers)
        assert_error(r, 409, "INVALID_STATUS")
        assert read_order(api, order_id, sv1_headers)["status"] == status
        assert stock_of(api, dish["id"]) == [3]

    def test_negative_other_student_cannot_cancel_returns_403(self, api, make_dish, order,
                                                             sv1_headers, sv2_headers):
        dish = make_dish(stock=5)
        order_id = order(sv1_headers, lines((dish["id"], 2))).json()["id"]
        r = api.post(f"/orders/{order_id}/cancel", headers=sv2_headers)     # SV2 đổi id trên URL
        assert_error(r, 403, "FORBIDDEN")
        assert read_order(api, order_id, sv1_headers)["status"] == "PENDING"
        assert stock_of(api, dish["id"]) == [3]

    def test_negative_cancel_without_token_returns_401(self, api, order, sv1_headers):
        order_id = order(sv1_headers).json()["id"]
        assert_error(api.post(f"/orders/{order_id}/cancel"), 401, "UNAUTHORIZED")
        assert read_order(api, order_id, sv1_headers)["status"] == "PENDING"

    def test_negative_cancel_unknown_order_returns_404(self, api, sv1_headers):
        assert_error(api.post("/orders/999999/cancel", headers=sv1_headers), 404, "ORDER_NOT_FOUND")


DEEP_JSON = "[" * 100_000           # JSON lồng quá sâu
BAD_REQUESTS = {
    "limit_text":   ("GET", "/dishes?limit=abc", None),
    "limit_empty":  ("GET", "/dishes?limit=", None),
    "page_super2":  ("GET", "/dishes?page=%C2%B2", None),          # ký tự "²"
    "id_super2":    ("GET", "/dishes/%C2%B2", None),
    "id_5000_digits": ("GET", "/dishes/" + "9" * 5000, None),
    "login_broken": ("POST", "/auth/login", '{"email":'),
    "login_deep":   ("POST", "/auth/login", DEEP_JSON),
    "login_array":  ("POST", "/auth/login", "[]"),
}


class TestReq12StatusAndContract:
    def test_positive_pending_preparing_done(self, api, order, sv1_headers, staff_headers):
        order_id = order(sv1_headers).json()["id"]
        for status in ["PREPARING", "DONE"]:
            r = api.patch(f"/orders/{order_id}/status", json={"status": status}, headers=staff_headers)
            body = assert_json(r, 200)
            validate(body, ORDER)
            assert body["status"] == status
        assert read_order(api, order_id, sv1_headers)["status"] == "DONE"

    @pytest.mark.parametrize("start, target", [
        ("PENDING", "DONE"), ("PENDING", "PENDING"), ("PREPARING", "PENDING"),
        ("DONE", "PREPARING"), ("CANCELLED", "PREPARING"), ("PENDING", "CANCELLED"),
    ])
    def test_negative_wrong_step_returns_409(self, api, order, sv1_headers, staff_headers, start, target):
        order_id = order(sv1_headers).json()["id"]
        move_to(api, staff_headers, order_id, start)
        r = api.patch(f"/orders/{order_id}/status", json={"status": target}, headers=staff_headers)
        assert_error(r, 409, "INVALID_TRANSITION")
        assert read_order(api, order_id, sv1_headers)["status"] == start

    @pytest.mark.parametrize("start, body", [
        ("DONE", {}), ("DONE", {"status": None}), ("CANCELLED", {}), ("CANCELLED", {"status": None}),
    ], ids=["done_empty", "done_null", "cancelled_empty", "cancelled_null"])
    def test_negative_missing_status_on_final_order(self, api, order, sv1_headers, staff_headers, start, body):
        order_id = order(sv1_headers).json()["id"]
        move_to(api, staff_headers, order_id, start)
        r = api.patch(f"/orders/{order_id}/status", json=body, headers=staff_headers)
        assert_error(r, 409, "INVALID_TRANSITION")
        assert read_order(api, order_id, sv1_headers)["status"] == start

    @pytest.mark.parametrize("who, status, code", [("anonymous", 401, "UNAUTHORIZED"), ("owner", 403, "FORBIDDEN")])
    def test_negative_only_staff_changes_status_401_403(self, api, order, sv1_headers, who, status, code):
        order_id = order(sv1_headers).json()["id"]
        headers = sv1_headers if who == "owner" else {}
        r = api.patch(f"/orders/{order_id}/status", json={"status": "PREPARING"}, headers=headers)
        assert_error(r, status, code)
        assert read_order(api, order_id, sv1_headers)["status"] == "PENDING"

    @pytest.mark.parametrize("name", list(BAD_REQUESTS))
    def test_negative_bad_request_never_5xx(self, api, name):
        method, path, data = BAD_REQUESTS[name]
        headers = {"Content-Type": "application/json"} if data is not None else {}
        r = api.request(method, path, data=data, headers=headers)
        assert 400 <= r.status_code < 500, f"{r.status_code} {r.text[:150]}"     # không bao giờ 5xx
        assert r.headers["Content-Type"].startswith("application/json")
        assert "error" in r.json() and "Traceback" not in r.text

    @pytest.mark.parametrize("path", ["/health", "/dishes", "/dishes/1", "/dishes?category=drink&available=true"],
                             ids=["health", "list", "detail", "filter"])
    def test_positive_public_get_is_json_and_fast(self, api, path):
        body = assert_json(api.get(path), 200)                          # status + header + < 500 ms
        assert body and "Traceback" not in str(body)
