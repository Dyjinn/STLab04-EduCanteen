"""Bộ test 'chỉ kiểm tra status code' (dùng để so sánh ở phần mutant, KHÔNG thuộc bộ test nộp)."""


def test_list(api):
    assert api.get("/dishes").status_code == 200


def test_detail(api):
    assert api.get("/dishes/1").status_code == 200


def test_create(create_dish):
    assert create_dish().status_code == 201


def test_order(order, sv1_headers):
    assert order(sv1_headers).status_code == 201


def test_cancel(api, order, sv1_headers):
    order_id = order(sv1_headers).json()["id"]
    assert api.post(f"/orders/{order_id}/cancel", headers=sv1_headers).status_code == 200


def test_delete(api, make_dish, staff_headers):
    assert api.delete(f"/dishes/{make_dish()['id']}", headers=staff_headers).status_code == 204
