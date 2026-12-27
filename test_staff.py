"""API test REQ-04 đến REQ-07: đăng nhập, phân quyền STAFF, tạo/sửa/xóa món."""
import uuid

import pytest
from jsonschema import validate

from conftest import account, all_dishes, assert_error, assert_json, dish_payload, get_dish
from schemas import DISH, LOGIN

# gửi thẳng byte JSON vì "\ud800" (surrogate lẻ) là JSON đúng cú pháp nhưng không phải văn bản UTF-8 hợp lệ
SURROGATE_DISH = b'{"name": "\\ud800ab", "category": "SNACK", "price": 10000, "stock": 1}'
SURROGATE_NAME = b'{"name": "\\ud800ab"}'


def write_request(api, method, dish_id, headers):
    """Một request ghi (POST / PATCH / DELETE /dishes); trả về (response, tên món định tạo)."""
    body = dish_payload()
    if method == "POST":
        return api.post("/dishes", json=body, headers=headers), body["name"]
    if method == "PATCH":
        return api.patch(f"/dishes/{dish_id}", json={"price": 99000}, headers=headers), body["name"]
    return api.delete(f"/dishes/{dish_id}", headers=headers), body["name"]


class TestReq04Login:
    @pytest.mark.parametrize("who, role", [("STAFF", "STAFF"), ("SV1", "STUDENT"), ("SV2", "STUDENT")])
    def test_positive_login_returns_token_and_role(self, api, who, role):
        body = assert_json(api.post("/auth/login", json=account(who)), 200)
        validate(body, LOGIN)
        assert body["role"] == role

    def test_negative_wrong_password_returns_401(self, api):
        r = api.post("/auth/login", json={**account("SV1"), "password": uuid.uuid4().hex})
        api.post("/auth/login", json=account("SV1"))          # dọn: đăng nhập đúng để xóa bộ đếm sai
        assert_error(r, 401, "INVALID_CREDENTIALS")
        assert "access_token" not in r.json()

    def test_negative_unknown_email_returns_401(self, api):
        r = api.post("/auth/login", json={"email": f"{uuid.uuid4().hex}@edu.vn", "password": "x"})
        assert_error(r, 401, "INVALID_CREDENTIALS")

    @pytest.mark.parametrize("body, field", [
        ({"password": "x"}, "email"),
        ({"email": "a@edu.vn"}, "password"),
        ({}, "email"),
        ({"email": 123, "password": "x"}, "email"),
        ({"email": "a@edu.vn", "password": 123}, "password"),
    ], ids=["no_email", "no_password", "empty_body", "email_int", "password_int"])
    def test_negative_missing_or_wrong_type_returns_422(self, api, body, field):
        assert_error(api.post("/auth/login", json=body), 422, "VALIDATION_ERROR", field)

    def test_edge_two_wrong_then_correct_resets_counter(self, api):
        wrong = {**account("SV2"), "password": uuid.uuid4().hex}
        for _ in range(2):                     # hai vòng: sai 2 lần rồi đúng, không được bị khóa
            assert [api.post("/auth/login", json=wrong).status_code for _ in range(2)] == [401, 401]
            body = assert_json(api.post("/auth/login", json=account("SV2")), 200)
            validate(body, LOGIN)

    def test_edge_locked_after_three_wrong_attempts(self, api):
        wrong = {**account("SV3"), "password": uuid.uuid4().hex}
        first_three = [api.post("/auth/login", json=wrong).status_code for _ in range(3)]
        r = api.post("/auth/login", json=account("SV3"))      # lần 4: mật khẩu ĐÚNG vẫn bị chặn
        assert first_three == [401, 401, 401]
        assert_error(r, 429, "TOO_MANY_ATTEMPTS")
        assert "access_token" not in r.json()


class TestReq05StaffOnly:
    @pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE"])
    def test_negative_no_token_returns_401_and_keeps_data(self, api, make_dish, method):
        dish = make_dish()
        r, name = write_request(api, method, dish["id"], headers={})
        assert_error(r, 401, "UNAUTHORIZED")
        assert get_dish(api, dish["id"]) == dish                        # dữ liệu không đổi
        assert name not in [d["name"] for d in all_dishes(api)]

    @pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE"])
    def test_negative_fake_token_returns_401_and_keeps_data(self, api, make_dish, method):
        dish = make_dish()
        fake = {"Authorization": f"Bearer {uuid.uuid4().hex}"}
        r, name = write_request(api, method, dish["id"], headers=fake)
        assert_error(r, 401, "UNAUTHORIZED")
        assert get_dish(api, dish["id"]) == dish
        assert name not in [d["name"] for d in all_dishes(api)]

    def test_edge_token_without_bearer_prefix_returns_401(self, api, make_dish, staff_headers):
        dish = make_dish()
        raw = {"Authorization": staff_headers["Authorization"].removeprefix("Bearer ")}
        r = api.delete(f"/dishes/{dish['id']}", headers=raw)
        assert_error(r, 401, "UNAUTHORIZED")
        assert get_dish(api, dish["id"]) == dish

    @pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE"])
    def test_negative_student_returns_403_and_keeps_data(self, api, make_dish, sv1_headers, method):
        dish = make_dish()                                              # Arrange
        r, name = write_request(api, method, dish["id"], sv1_headers)   # Act
        assert_error(r, 403, "FORBIDDEN")                               # Assert
        assert get_dish(api, dish["id"]) == dish
        assert name not in [d["name"] for d in all_dishes(api)]

    def test_positive_staff_can_patch(self, api, make_dish, staff_headers):
        dish = make_dish()
        r = api.patch(f"/dishes/{dish['id']}", json={"stock": 7}, headers=staff_headers)
        assert assert_json(r, 200)["stock"] == 7
        assert get_dish(api, dish["id"])["stock"] == 7


class TestReq06CreateDish:
    def test_positive_create_returns_201_with_location(self, api, create_dish):
        r = create_dish(category="DRINK", price=25000, stock=9)         # Act
        body = assert_json(r, 201)                                      # 1 status, 2 header, 5 thời gian
        validate(body, DISH)                                            # 4 schema
        assert r.headers["Location"] == f"/dishes/{body['id']}"         # 2 header Location
        assert (body["category"], body["price"], body["stock"]) == ("DRINK", 25000, 9)   # 3 giá trị
        assert get_dish(api, body["id"]) == body                        # đã lưu thật trên server

    @pytest.mark.parametrize("changes", [
        {"price": 1000}, {"price": 200000}, {"stock": 0}, {"stock": 500},
        {"name": "Zq"}, {"name": "Q" * 60},
    ], ids=["price_min", "price_max", "stock_min", "stock_max", "name_2", "name_60"])
    def test_edge_valid_boundary_is_accepted(self, create_dish, changes):
        body = assert_json(create_dish(**changes), 201)
        validate(body, DISH)
        assert {k: body[k] for k in changes} == changes

    @pytest.mark.parametrize("changes, field", [
        ({"price": 999}, "price"), ({"price": 201000}, "price"), ({"price": 1500}, "price"),
        ({"price": "20000"}, "price"), ({"stock": -1}, "stock"), ({"stock": 501}, "stock"),
        ({"stock": 1.5}, "stock"), ({"name": "A"}, "name"), ({"name": "  A  "}, "name"),
        ({"name": "Q" * 61}, "name"), ({"category": "PIZZA"}, "category"),
    ], ids=["price_999", "price_201000", "price_1500", "price_str", "stock_neg", "stock_501",
            "stock_float", "name_1", "name_blank", "name_61", "category"])
    def test_negative_invalid_value_returns_422(self, create_dish, changes, field):
        assert_error(create_dish(**changes), 422, "VALIDATION_ERROR", field)

    @pytest.mark.parametrize("field", ["name", "category", "price", "stock"])
    def test_negative_missing_field_returns_422(self, api, staff_headers, field):
        body = dish_payload()
        del body[field]
        r = api.post("/dishes", json=body, headers=staff_headers)
        assert_error(r, 422, "VALIDATION_ERROR", field)

    @pytest.mark.parametrize("name", ["cơm gà xối mỡ", "CƠM GÀ XỐI MỠ", "  Cơm gà xối mỡ  "],
                             ids=["lower", "upper", "spaces"])
    def test_negative_duplicate_name_returns_409(self, api, create_dish, name):
        before = len(all_dishes(api))
        assert_error(create_dish(name=name), 409, "DUPLICATE_NAME")
        assert len(all_dishes(api)) == before

    @pytest.mark.parametrize("data, content_type, status, code", [
        ('{"name": ', "application/json", 400, "INVALID_JSON"),
        ('[1, 2]', "application/json", 400, "INVALID_JSON"),
        ('name=abc', "text/plain", 415, "UNSUPPORTED_MEDIA_TYPE"),
    ], ids=["broken", "array", "not_json"])
    def test_negative_bad_body_is_rejected(self, api, staff_headers, data, content_type, status, code):
        r = api.post("/dishes", data=data, headers={**staff_headers, "Content-Type": content_type})
        assert_error(r, status, code)

    def test_negative_name_with_lone_surrogate_returns_422(self, api, make_dish, staff_headers):
        previous = make_dish()["id"]
        try:
            r = api.post("/dishes", data=SURROGATE_DISH,
                         headers={**staff_headers, "Content-Type": "application/json"})
            assert_error(r, 422, "VALIDATION_ERROR", "name")
            assert api.get("/dishes", params={"limit": 20}).status_code == 200   # danh sách vẫn đọc được
        finally:                                       # dọn món "độc" nếu API lỡ lưu (id kế tiếp)
            api.delete(f"/dishes/{previous + 1}", headers=staff_headers)


class TestReq07UpdateDeleteDish:
    def test_positive_patch_changes_only_sent_field(self, api, make_dish, staff_headers):
        dish = make_dish()
        r = api.patch(f"/dishes/{dish['id']}", json={"price": 45000}, headers=staff_headers)
        body = assert_json(r, 200)
        validate(body, DISH)
        assert body == {**dish, "price": 45000}
        assert get_dish(api, dish["id"]) == body

    def test_edge_patch_empty_body_changes_nothing(self, api, make_dish, staff_headers):
        dish = make_dish()
        r = api.patch(f"/dishes/{dish['id']}", json={}, headers=staff_headers)
        assert assert_json(r, 200) == dish

    @pytest.mark.parametrize("changes, field", [({"price": 1500}, "price"), ({"stock": 501}, "stock"),
                                                ({"name": None}, "name")],
                             ids=["price", "stock", "name_null"])
    def test_negative_patch_invalid_value_keeps_data(self, api, make_dish, staff_headers, changes, field):
        dish = make_dish()
        r = api.patch(f"/dishes/{dish['id']}", json=changes, headers=staff_headers)
        assert_error(r, 422, "VALIDATION_ERROR", field)
        assert get_dish(api, dish["id"]) == dish

    def test_negative_patch_name_with_lone_surrogate_keeps_dish_readable(self, api, make_dish, staff_headers):
        dish = make_dish()
        r = api.patch(f"/dishes/{dish['id']}", data=SURROGATE_NAME,
                      headers={**staff_headers, "Content-Type": "application/json"})
        assert_error(r, 422, "VALIDATION_ERROR", "name")
        assert get_dish(api, dish["id"]) == dish

    def test_positive_delete_returns_204_then_get_404(self, api, make_dish, staff_headers):
        dish = make_dish()
        r = api.delete(f"/dishes/{dish['id']}", headers=staff_headers)
        assert r.status_code == 204
        assert r.content == b"" and r.elapsed.total_seconds() < 0.5
        assert_error(api.get(f"/dishes/{dish['id']}"), 404, "DISH_NOT_FOUND")

    @pytest.mark.parametrize("method", ["PATCH", "DELETE"])
    def test_negative_write_on_unknown_dish_returns_404(self, api, staff_headers, method):
        r = api.request(method, "/dishes/999999", json={"stock": 1}, headers=staff_headers)
        assert_error(r, 404, "DISH_NOT_FOUND")

    def test_negative_delete_dish_in_pending_order_returns_409(self, api, make_dish, order,
                                                              sv1_headers, staff_headers):
        dish = make_dish()
        assert order(sv1_headers, [{"dish_id": dish["id"], "quantity": 1}]).status_code == 201
        r = api.delete(f"/dishes/{dish['id']}", headers=staff_headers)
        assert_error(r, 409, "DISH_IN_USE")
        assert get_dish(api, dish["id"])["id"] == dish["id"]             # món vẫn còn

    def test_edge_delete_allowed_after_order_cancelled(self, api, make_dish, order, sv1_headers, staff_headers):
        dish = make_dish()
        order_id = order(sv1_headers, [{"dish_id": dish["id"], "quantity": 1}]).json()["id"]
        api.post(f"/orders/{order_id}/cancel", headers=sv1_headers)
        assert api.delete(f"/dishes/{dish['id']}", headers=staff_headers).status_code == 204
        assert_error(api.get(f"/dishes/{dish['id']}"), 404, "DISH_NOT_FOUND")
