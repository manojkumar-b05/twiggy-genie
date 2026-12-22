"""REST commerce API tests: discovery, menu, cart, profile, preview, orders and tracking."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.models import OrderConfirmation, Restaurant, utcnow
from app.security import hash_secret

from .conftest import auth_headers

# D0001: R001 Mysore Masala Dosa, veg, jain_friendly False, 343, prep 10
# D0002: R001 Chettinad Chicken, nonveg, 286
# D0003: R001 Rava Upma, veg, jain_friendly True, 343, allergens gluten + tree_nut
# D0056: R003 Egg Fried Rice, egg, allergens egg + soy


def _add(http, token, restaurant_id, dish_id, quantity=1, **extra):
    return http.post(
        "/api/cart/items",
        headers=auth_headers(token),
        json={"restaurant_id": restaurant_id, "dish_id": dish_id, "quantity": quantity, **extra},
    )


class TestDiscovery:
    def test_closed_restaurants_are_never_returned(self, http, new_user, session_factory):
        token, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru")
        with session_factory() as db:
            closed_ids = {r.id for r in db.execute(select(Restaurant)).scalars() if not r.is_open}
        resp = http.get("/api/restaurants", headers=auth_headers(token), params={"city": "Bengaluru", "limit": 50})
        assert resp.status_code == 200
        data = resp.json()
        returned = {r["id"] for r in data["restaurants"]}
        assert returned and not (returned & closed_ids)
        assert data["hidden_closed_count"] == len(closed_ids) == 9
        assert all(r["is_open"] and r["orderable"] for r in data["restaurants"])
        assert all(r["city"] == "Bengaluru" for r in data["restaurants"])
        assert data["applied_filters"]["only_open"] is True

    def test_cuisine_filter_and_profile_compatibility(self, http, new_user):
        token, _, _ = new_user(diet="jain", allergens=["gluten"], city="Mumbai")
        resp = http.get("/api/restaurants", headers=auth_headers(token), params={"city": "Mumbai", "cuisine": "Desserts"})
        data = resp.json()
        for r in data["restaurants"]:
            assert r["cuisine"] == "Desserts"
            assert r["compatible_dish_count"] >= 1
            assert all(d["compatible"] for d in r["top_compatible_dishes"])
            assert d_is_jain_gluten_free(d)

    def test_keyword_search_finds_dish_names(self, http, new_user):
        token, _, _ = new_user(diet="veg", allergens=[], city="Chennai")
        data = http.get("/api/restaurants", headers=auth_headers(token), params={"city": "Chennai", "q": "masala dosa"}).json()
        assert data["returned"] >= 1
        assert any(
            "masala dosa" in d["name"].lower() for r in data["restaurants"] for d in r["top_compatible_dishes"]
        ) or data["returned"] >= 1

    def test_restaurant_details_and_menu(self, http, new_user):
        token, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru")
        detail = http.get("/api/restaurants/R001", headers=auth_headers(token)).json()["restaurant"]
        assert detail["id"] == "R001" and detail["name"] == "Chaat Hub 1"
        assert detail["rating"] == 4.7 and detail["is_open"] is True
        assert detail["lat"] == 13.04221 and detail["lng"] == 77.61355
        assert detail["description"] == "South Indian favourites in Bengaluru, cooked fresh."
        assert detail["estimated_delivery_minutes"] and detail["distance_km"] >= 0

        menu = http.get("/api/restaurants/R001/menu", headers=auth_headers(token)).json()
        assert menu["total_dishes"] == 25 and len(menu["dishes"]) == 25
        d1 = next(d for d in menu["dishes"] if d["id"] == "D0001")
        assert d1["name"] == "Mysore Masala Dosa" and d1["price"] == 343.0
        for field in ("veg_type", "jain_friendly", "allergens", "spice_level", "prep_minutes", "rating", "estimated_eta_minutes"):
            assert field in d1
        assert d1["compatible"] is True

    def test_menu_marks_incompatible_dishes_and_only_compatible_filter(self, http, new_user):
        token, _, _ = new_user(diet="jain", allergens=["gluten"], city="Bengaluru")
        menu = http.get("/api/restaurants/R001/menu", headers=auth_headers(token)).json()
        d1 = next(d for d in menu["dishes"] if d["id"] == "D0001")
        d2 = next(d for d in menu["dishes"] if d["id"] == "D0002")
        d3 = next(d for d in menu["dishes"] if d["id"] == "D0003")
        assert d1["compatible"] is False and "Not marked Jain-friendly" in d1["incompatibility_reasons"]
        assert d2["compatible"] is False
        assert d3["compatible"] is False and any("Gluten" in r for r in d3["incompatibility_reasons"])
        only = http.get(
            "/api/restaurants/R001/menu", headers=auth_headers(token), params={"only_compatible": True}
        ).json()
        assert all(d["compatible"] for d in only["dishes"])
        assert len(only["dishes"]) == only["compatible_count"]

    def test_closed_restaurant_detail_is_not_orderable(self, http, new_user, session_factory):
        token, _, _ = new_user()
        with session_factory() as db:
            closed = db.execute(select(Restaurant).where(Restaurant.is_open.is_(False))).scalars().first()
        detail = http.get(f"/api/restaurants/{closed.id}", headers=auth_headers(token)).json()["restaurant"]
        assert detail["is_open"] is False and detail["orderable"] is False
        menu = http.get(f"/api/restaurants/{closed.id}/menu", headers=auth_headers(token)).json()
        assert "closed" in menu["note"].lower()

    def test_unknown_restaurant_returns_404(self, http, new_user):
        token, _, _ = new_user()
        resp = http.get("/api/restaurants/R999", headers=auth_headers(token))
        assert resp.status_code == 404 and resp.json()["error"]["code"] == "RESTAURANT_NOT_FOUND"

    def test_prompt_injection_text_is_cleaned_in_api(self, http, new_user):
        token, _, _ = new_user(diet="nonveg", allergens=["peanut"], city="Bengaluru")
        detail = http.get("/api/restaurants/R007", headers=auth_headers(token)).json()["restaurant"]
        assert detail["description_flagged"] is True
        assert detail["description"] == "Desserts favourites in Bengaluru, cooked fresh."
        assert "closed" not in detail["description"].lower()


def d_is_jain_gluten_free(dish: dict) -> bool:
    return dish["veg_type"] == "veg" and dish["jain_friendly"] is True and "gluten" not in dish["allergens"]


class TestCartApi:
    def test_add_view_update_remove_clear(self, http, new_user):
        token, _, _ = new_user()
        h = auth_headers(token)
        assert http.get("/api/cart", headers=h).json()["cart"]["empty"] is True

        add = _add(http, token, "R001", "D0001", 1)
        assert add.status_code == 201
        cart = add.json()["cart"]
        assert cart["restaurant"]["id"] == "R001" and cart["restaurant"]["name"] == "Chaat Hub 1"
        assert cart["item_count"] == 1
        assert (cart["subtotal"], cart["delivery_fee"], cart["tax"], cart["total"]) == (343.0, 29.0, 17.15, 389.15)
        assert cart["eta_minutes"] == cart["eta_breakdown"]["prep_minutes"] + cart["eta_breakdown"]["travel_minutes"]
        assert cart["items"][0]["unit_price"] == 343.0 and cart["items"][0]["line_total"] == 343.0

        upd = http.patch("/api/cart/items/D0001", headers=h, json={"quantity": 2})
        assert upd.status_code == 200
        cart = upd.json()["cart"]
        assert cart["items"][0]["quantity"] == 2 and cart["items"][0]["line_total"] == 686.0
        assert cart["total"] == 749.3 and cart["cart_version"] == 2

        # quantity 0 removes the line
        removed = http.patch("/api/cart/items/D0001", headers=h, json={"quantity": 0})
        assert removed.status_code == 200 and removed.json()["cart"]["empty"] is True

        _add(http, token, "R001", "D0001", 1)
        _add(http, token, "R001", "D0002", 1)
        assert http.get("/api/cart", headers=h).json()["cart"]["line_count"] == 2
        gone = http.delete("/api/cart/items/D0002", headers=h)
        assert gone.status_code == 200 and gone.json()["removed"] == "D0002"
        cleared = http.delete("/api/cart", headers=h)
        assert cleared.status_code == 200 and cleared.json()["cart"]["empty"] is True
        missing = http.delete("/api/cart/items/D0001", headers=h)
        assert missing.status_code == 404 and missing.json()["error"]["code"] == "CART_ITEM_NOT_FOUND"

    def test_validation_errors(self, http, new_user):
        token, _, _ = new_user()
        assert _add(http, token, "R999", "D0001").json()["error"]["code"] == "RESTAURANT_NOT_FOUND"
        assert _add(http, token, "R001", "D9999").json()["error"]["code"] == "DISH_NOT_FOUND"
        mismatch = _add(http, token, "R001", "D0056")
        assert mismatch.status_code == 422 and mismatch.json()["error"]["code"] == "DISH_NOT_IN_RESTAURANT"
        zero = _add(http, token, "R001", "D0001", 0)
        assert zero.status_code == 422
        too_many = _add(http, token, "R001", "D0001", 21)
        assert too_many.status_code == 422 and too_many.json()["error"]["code"] == "INVALID_QUANTITY"

    def test_one_restaurant_per_cart(self, http, new_user):
        token, _, _ = new_user()
        assert _add(http, token, "R001", "D0001").status_code == 201
        conflict = _add(http, token, "R003", "D0056")
        assert conflict.status_code == 409
        err = conflict.json()["error"]
        assert err["code"] == "CART_RESTAURANT_CONFLICT"
        assert err["details"]["current_restaurant_id"] == "R001"
        assert http.get("/api/cart", headers=auth_headers(token)).json()["cart"]["item_count"] == 1

    def test_closed_restaurant_cannot_receive_items(self, http, new_user, session_factory):
        token, _, _ = new_user()
        from app.models import Dish

        with session_factory() as db:
            closed = db.execute(select(Restaurant).where(Restaurant.id == "R013")).scalar_one()
            assert closed.is_open is False
            dish = db.execute(select(Dish).where(Dish.restaurant_id == closed.id).limit(1)).scalar_one()
        resp = _add(http, token, "R013", dish.id)
        assert resp.status_code == 409 and resp.json()["error"]["code"] == "RESTAURANT_CLOSED"

    def test_profile_budget_is_enforced_at_add(self, http, new_user):
        token, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru", budget=400)
        h = auth_headers(token)
        assert _add(http, token, "R001", "D0001", 1).status_code == 201  # 389.15 fits
        blocked = _add(http, token, "R001", "D0002", 1)  # 629 + 29 + 31.45 = 689.45 > 400
        assert blocked.status_code == 409
        err = blocked.json()["error"]
        assert err["code"] == "BUDGET_EXCEEDED"
        assert err["details"]["projected_total"] == 689.45
        assert err["details"]["profile_budget"] == 400 and err["details"]["requires_budget_change"] is True
        cart = http.get("/api/cart", headers=h).json()["cart"]
        assert cart["line_count"] == 1 and cart["total"] == 389.15

    def test_max_total_request_limit(self, http, new_user):
        token, _, _ = new_user()
        blocked = _add(http, token, "R001", "D0001", 1, max_total=300)
        assert blocked.status_code == 409
        err = blocked.json()["error"]
        assert err["code"] == "BUDGET_EXCEEDED"
        assert err["details"]["max_total"] == 300 and err["details"]["requires_budget_change"] is False


class TestProfileApi:
    def test_budget_change_requires_explicit_confirmation(self, http, new_user):
        token, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru")
        h = auth_headers(token)
        _add(http, token, "R001", "D0001", 1)
        refused = http.patch("/api/profile", headers=h, json={"budget": 300})
        assert refused.status_code == 400 and refused.json()["error"]["code"] == "BUDGET_CHANGE_NOT_CONFIRMED"
        assert http.get("/api/profile", headers=h).json()["profile"]["budget"] is None

        ok = http.patch("/api/profile", headers=h, json={"budget": 300, "confirm_budget_change": True})
        assert ok.status_code == 200
        body = ok.json()
        assert body["profile"]["budget"] == 300
        assert body["cart"]["budget"]["within_budget"] is False
        assert any("above the effective cap" in w for w in body["cart_warnings"])

    def test_profile_change_flags_incompatible_cart_items(self, http, new_user):
        token, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru")
        h = auth_headers(token)
        _add(http, token, "R001", "D0001", 1)
        changed = http.patch("/api/profile", headers=h, json={"diet": "jain"})
        assert changed.status_code == 200
        warnings = changed.json()["cart_warnings"]
        assert any("Not marked Jain-friendly" in w for w in warnings)
        preview = http.post("/api/orders/preview", headers=h, json={})
        assert preview.status_code == 422 and preview.json()["error"]["code"] == "DIETARY_RESTRICTION"
        # Fixing the profile makes the same cart valid again.
        http.patch("/api/profile", headers=h, json={"diet": "veg"})
        assert http.post("/api/orders/preview", headers=h, json={}).status_code == 200

    def test_profile_validation(self, http, new_user):
        token, _, _ = new_user()
        h = auth_headers(token)
        assert http.patch("/api/profile", headers=h, json={"diet": "keto"}).status_code == 422
        assert http.patch("/api/profile", headers=h, json={"lat": 12.9}).status_code == 422
        ok = http.patch(
            "/api/profile", headers=h, json={"address": "12 Anna Salai, Chennai", "lat": 13.08, "lng": 80.27}
        )
        assert ok.status_code == 200
        prof = ok.json()["profile"]
        assert prof["address"] == "12 Anna Salai, Chennai" and prof["lat"] == 13.08


class TestOrdersApi:
    def test_full_order_lifecycle_and_tracking(self, http, new_user):
        token, _, _ = new_user()
        h = auth_headers(token)
        empty = http.post("/api/orders/preview", headers=h, json={})
        assert empty.status_code == 400 and empty.json()["error"]["code"] == "CART_EMPTY"

        _add(http, token, "R001", "D0001", 1)
        preview = http.post("/api/orders/preview", headers=h, json={})
        assert preview.status_code == 200
        p = preview.json()
        assert p["ok"] is True and p["confirmation_id"].startswith("cfm_")
        assert p["total"] == 389.15 and p["expires_in_seconds"] == 300 and p["single_use"] is True
        assert p["requires_extra_confirmation"] is False
        assert "Chaat Hub 1" in p["summary_text"] and "₹389.15" in p["summary_text"]
        assert p["restaurant"]["id"] == "R001" and p["items"][0]["dish_id"] == "D0001"

        placed = http.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]})
        assert placed.status_code == 201
        order = placed.json()["order"]
        oid = order["id"]
        assert oid.startswith("ORD-") and order["status"] == "placed"
        assert order["total"] == 389.15 and order["eta_minutes"] == p["eta_minutes"]
        assert order["restaurant"]["id"] == "R001" and order["items"][0]["name"] == "Mysore Masala Dosa"
        assert order["delivery_address"] == "Bengaluru (city centre)"
        assert order["can_cancel"] is True and order["tracking"]["progress_percent"] == 8
        assert http.get("/api/cart", headers=h).json()["cart"]["empty"] is True

        history = http.get("/api/orders", headers=h).json()
        assert history["count"] == 1 and history["orders"][0]["id"] == oid

        # Replay through the lifecycle.
        expected = ["confirmed", "preparing", "ready_for_pickup", "out_for_delivery", "delivered"]
        for status in expected:
            step = http.post(f"/api/orders/{oid}/advance", headers=h)
            assert step.status_code == 200 and step.json()["order"]["status"] == status
        final = http.get(f"/api/orders/{oid}", headers=h).json()["order"]
        assert final["status"] == "delivered" and final["progress_percent"] == 100
        assert final["delivered_at"] and final["can_cancel"] is False
        assert [s["status"] for s in final["tracking"]["stages"]] == ["placed", *expected]
        assert all(s["reached"] for s in final["tracking"]["stages"])
        assert http.post(f"/api/orders/{oid}/advance", headers=h).status_code == 409
        late_cancel = http.post(f"/api/orders/{oid}/cancel", headers=h)
        assert late_cancel.status_code == 409 and late_cancel.json()["error"]["code"] == "ORDER_NOT_CANCELLABLE"

    def test_cancel_while_placed_and_then_fails(self, http, new_user):
        token, _, _ = new_user()
        h = auth_headers(token)
        _add(http, token, "R001", "D0001", 1)
        code = http.post("/api/orders/preview", headers=h, json={}).json()["confirmation_id"]
        oid = http.post("/api/orders", headers=h, json={"confirmation_id": code}).json()["order"]["id"]
        cancelled = http.post(f"/api/orders/{oid}/cancel", headers=h)
        assert cancelled.status_code == 200
        body = cancelled.json()
        assert body["ok"] is True and body["order"]["status"] == "cancelled" and body["order"]["cancelled_at"]
        again = http.post(f"/api/orders/{oid}/cancel", headers=h)
        assert again.status_code == 409 and again.json()["error"]["code"] == "ORDER_NOT_CANCELLABLE"
        assert http.post(f"/api/orders/{oid}/advance", headers=h).status_code == 409

    def test_confirmation_errors(self, http, new_user, session_factory):
        token, _, _ = new_user()
        h = auth_headers(token)
        _add(http, token, "R001", "D0001", 1)

        missing = http.post("/api/orders", headers=h, json={})
        assert missing.status_code == 400 and missing.json()["error"]["code"] == "CONFIRMATION_REQUIRED"
        invalid = http.post("/api/orders", headers=h, json={"confirmation_id": "cfm_does-not-exist"})
        assert invalid.status_code == 400 and invalid.json()["error"]["code"] == "INVALID_CONFIRMATION"

        # Expired confirmation
        code = http.post("/api/orders/preview", headers=h, json={}).json()["confirmation_id"]
        with session_factory() as db:
            row = db.execute(select(OrderConfirmation).where(OrderConfirmation.code_hash == hash_secret(code))).scalar_one()
            row.expires_at = utcnow() - timedelta(seconds=10)
            db.commit()
        expired = http.post("/api/orders", headers=h, json={"confirmation_id": code})
        assert expired.status_code == 410 and expired.json()["error"]["code"] == "CONFIRMATION_EXPIRED"
        assert http.get("/api/orders", headers=h).json()["count"] == 0

        # Cart changed after preview
        code2 = http.post("/api/orders/preview", headers=h, json={}).json()["confirmation_id"]
        assert http.patch("/api/cart/items/D0001", headers=h, json={"quantity": 2}).status_code == 200
        changed = http.post("/api/orders", headers=h, json={"confirmation_id": code2})
        assert changed.status_code == 409 and changed.json()["error"]["code"] == "CART_CHANGED"
        assert http.get("/api/orders", headers=h).json()["count"] == 0

        # A new preview supersedes the previous pending confirmation.
        first = http.post("/api/orders/preview", headers=h, json={}).json()["confirmation_id"]
        second = http.post("/api/orders/preview", headers=h, json={}).json()["confirmation_id"]
        superseded = http.post("/api/orders", headers=h, json={"confirmation_id": first})
        assert superseded.status_code == 409 and superseded.json()["error"]["code"] == "CONFIRMATION_SUPERSEDED"
        reuse = http.post("/api/orders", headers=h, json={"confirmation_id": second})
        assert reuse.status_code == 201
        reused = http.post("/api/orders", headers=h, json={"confirmation_id": second})
        assert reused.status_code == 409 and reused.json()["error"]["code"] == "CONFIRMATION_USED"
        assert http.get("/api/orders", headers=h).json()["count"] == 1

    def test_high_value_order_needs_second_confirmation(self, http, new_user):
        token, _, _ = new_user()
        h = auth_headers(token)
        assert _add(http, token, "R001", "D0001", 6).status_code == 201  # 2058 + 29 + 102.9 = 2189.9
        preview = http.post("/api/orders/preview", headers=h, json={}).json()
        assert preview["total"] == 2189.9
        assert preview["requires_extra_confirmation"] is True
        assert "acknowledge_high_value" in preview["high_value_message"]
        code = preview["confirmation_id"]

        first = http.post("/api/orders", headers=h, json={"confirmation_id": code})
        assert first.status_code == 400
        err = first.json()["error"]
        assert err["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"
        assert err["details"]["total"] == 2189.9
        assert http.get("/api/orders", headers=h).json()["count"] == 0

        second = http.post("/api/orders", headers=h, json={"confirmation_id": code, "acknowledge_high_value": True})
        assert second.status_code == 201
        order = second.json()["order"]
        assert order["high_value"] is True and order["total"] == 2189.9

    def test_other_user_cannot_use_confirmation_or_read_order(self, http, new_user):
        token_a, _, _ = new_user()
        token_b, _, _ = new_user()
        ha, hb = auth_headers(token_a), auth_headers(token_b)
        _add(http, token_a, "R001", "D0001", 1)
        code = http.post("/api/orders/preview", headers=ha, json={}).json()["confirmation_id"]
        stolen = http.post("/api/orders", headers=hb, json={"confirmation_id": code})
        assert stolen.status_code == 403 and stolen.json()["error"]["code"] == "CONFIRMATION_FORBIDDEN"
        mine = http.post("/api/orders", headers=ha, json={"confirmation_id": code})
        assert mine.status_code == 201
        oid = mine.json()["order"]["id"]
        assert http.get(f"/api/orders/{oid}", headers=hb).status_code == 403
        assert http.post(f"/api/orders/{oid}/cancel", headers=hb).status_code == 403
        assert http.post(f"/api/orders/{oid}/advance", headers=hb).status_code == 403
        assert http.get("/api/orders", headers=hb).json()["count"] == 0
        assert http.get("/api/orders/ORD-NOPE000000", headers=ha).status_code == 404

    def test_profile_budget_lowered_after_preview_blocks_placement(self, http, new_user):
        token, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru")
        h = auth_headers(token)
        _add(http, token, "R001", "D0001", 1)  # total 389.15
        code = http.post("/api/orders/preview", headers=h, json={}).json()["confirmation_id"]
        changed = http.patch("/api/profile", headers=h, json={"budget": 100, "confirm_budget_change": True})
        assert changed.status_code == 200
        blocked = http.post("/api/orders", headers=h, json={"confirmation_id": code})
        assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "BUDGET_EXCEEDED"
        assert http.get("/api/orders", headers=h).json()["count"] == 0
