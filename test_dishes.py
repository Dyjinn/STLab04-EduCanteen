"""API test REQ-01 đến REQ-03. Quy ước: lớp TestReqNN..., hàm test_positive_/negative_/edge_..."""
import pytest
from jsonschema import validate

from conftest import assert_error, assert_json, get_dish
from schemas import DISH, DISH_PAGE


class TestReq01Pagination:
    def test_positive_default_page_has_5_items(self, api):
        r = api.get("/dishes")                                          # Act
        body = assert_json(r, 200)                                      # status, header, thời gian
        validate(body, DISH_PAGE)                                       # schema
        assert (body["page"], body["limit"], len(body["items"])) == (1, 5, 5)
        assert (body["total"], body["total_pages"]) == (10, 2)          # giá trị: 10 món gốc

    def test_positive_second_page_continues_first(self, api):
        first = assert_json(api.get("/dishes", params={"page": 1}), 200)["items"]
        second = assert_json(api.get("/dishes", params={"page": 2}), 200)["items"]
        assert [d["id"] for d in first] == [1, 2, 3, 4, 5]
        assert [d["id"] for d in second] == [6, 7, 8, 9, 10]

    @pytest.mark.parametrize("page, limit, count, total_pages",
                             [(1, 1, 1, 10), (1, 20, 10, 1), (4, 3, 1, 4), (99, 5, 0, 2)],
                             ids=["limit_min", "limit_max", "last_page", "beyond_last"])
    def test_edge_page_and_limit_bounds(self, api, page, limit, count, total_pages):
        body = assert_json(api.get("/dishes", params={"page": page, "limit": limit}), 200)
        validate(body, DISH_PAGE)
        assert (len(body["items"]), body["total_pages"]) == (count, total_pages)

    @pytest.mark.parametrize("limit", ["0", "21", "-1", "abc", "", "1.5"],
                             ids=["zero", "over_max", "negative", "text", "empty", "decimal"])
    def test_negative_invalid_limit_returns_422(self, api, limit):
        r = api.get("/dishes", params={"limit": limit})
        assert_error(r, 422, "INVALID_PARAM", "limit")

    @pytest.mark.parametrize("page", ["0", "-1", "abc", ""], ids=["zero", "negative", "text", "empty"])
    def test_negative_invalid_page_returns_422(self, api, page):
        r = api.get("/dishes", params={"page": page})
        assert_error(r, 422, "INVALID_PARAM", "page")


class TestReq02Filter:
    @pytest.mark.parametrize("category, expected_total",
                             [("RICE", 2), ("NOODLE", 3), ("DRINK", 3), ("SNACK", 2)])
    def test_positive_filter_by_category(self, api, category, expected_total):
        body = assert_json(api.get("/dishes", params={"category": category, "limit": 20}), 200)
        validate(body, DISH_PAGE)
        assert body["total"] == expected_total
        assert {d["category"] for d in body["items"]} == {category}

    @pytest.mark.parametrize("category", ["rice", "Rice", "rIcE"])
    def test_edge_category_is_case_insensitive(self, api, category):
        body = assert_json(api.get("/dishes", params={"category": category}), 200)
        assert [d["id"] for d in body["items"]] == [1, 2]

    def test_positive_available_true_hides_out_of_stock(self, api):
        body = assert_json(api.get("/dishes", params={"available": "true", "limit": 20}), 200)
        assert body["total"] == 9                                       # trừ "Nước cam" (stock 0)
        assert all(d["stock"] > 0 for d in body["items"])
        assert 8 not in [d["id"] for d in body["items"]]

    def test_edge_listing_available_flag_matches_stock(self, api):
        body = assert_json(api.get("/dishes", params={"category": "DRINK"}), 200)
        assert [(d["id"], d["available"]) for d in body["items"]] == [(6, True), (7, True), (8, False)]

    @pytest.mark.parametrize("category", ["PIZZA", "RICE,DRINK"])
    def test_negative_unknown_category_returns_422(self, api, category):
        assert_error(api.get("/dishes", params={"category": category}), 422, "INVALID_PARAM", "category")


class TestReq03DishDetail:
    def test_positive_detail_matches_seed_data(self, api):
        r = api.get("/dishes/1")
        body = assert_json(r, 200)
        validate(body, DISH)
        assert (body["name"], body["category"], body["price"]) == ("Cơm gà xối mỡ", "RICE", 35000)

    @pytest.mark.parametrize("stock, available", [(0, False), (1, True)], ids=["stock_0", "stock_1"])
    def test_edge_available_follows_stock(self, api, make_dish, stock, available):
        dish = make_dish(stock=stock)                                   # Arrange
        body = get_dish(api, dish["id"])                                # Act
        validate(body, DISH)
        assert body["available"] is available                           # available = (stock > 0)

    @pytest.mark.parametrize("dish_id", ["999", "0"])
    def test_negative_unknown_dish_returns_404(self, api, dish_id):
        assert_error(api.get(f"/dishes/{dish_id}"), 404, "DISH_NOT_FOUND")

    @pytest.mark.parametrize("dish_id", ["abc", "1.5", "-1"], ids=["text", "decimal", "negative"])
    def test_negative_non_numeric_id_returns_422(self, api, dish_id):
        assert_error(api.get(f"/dishes/{dish_id}"), 422, "INVALID_PARAM", "id")
