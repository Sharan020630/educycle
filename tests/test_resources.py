"""Phase 3 tests: listings (add/edit/delete), uploads, explore/search/filters, details, static pages."""
import io
import os
import re
from datetime import date, timedelta
from decimal import Decimal

import pytest
from PIL import Image

from services import upload_service
from tests.conftest import image_bytes, login_as, make_request, make_resource
from utils import db

FUTURE = (date.today() + timedelta(days=30)).isoformat()


def listing_form(**overrides):
    data = {
        "title": "Thermodynamics by P.K. Nag",
        "category_id": "1",
        "description": "Fourth edition. A few pencil notes in chapter 3, otherwise clean.",
        "resource_condition": "good",
        "transaction_type": "sell",
        "price": "350",
        "borrowing_duration": "",
        "expected_return_date": "",
        "exchange_requirement": "",
        "exchange_details": "",
        "donation_availability": "",
        "collection_details": "",
        "pickup_location": "Main library entrance",
        "availability_status": "available",
        "contact_preference": "in_app",
    }
    data.update(overrides)
    return data


TYPE_FIELDS = {
    "sell": {"price": "350"},
    "borrow": {"borrowing_duration": "30", "expected_return_date": FUTURE},
    "exchange": {"exchange_requirement": "Data Structures textbook", "exchange_details": "Any edition is fine."},
    "donate": {"donation_availability": "Weekdays after 3 pm", "collection_details": "Hostel block C"},
}


def post_listing(client, image=None, filename="photo.png", **overrides):
    data = listing_form(**overrides)
    if image is not None:
        data["image"] = (io.BytesIO(image), filename)
    return client.post("/resource/add", data=data, content_type="multipart/form-data")


def resource_row(app, resource_id):
    with app.app_context():
        return db.query_one("SELECT * FROM resources WHERE resource_id = %s", (resource_id,))


def new_id(resp):
    match = re.search(r"/resource/(\d+)$", resp.headers.get("Location", ""))
    assert match, f"expected redirect to the listing, got {resp.status_code} {resp.headers.get('Location')}"
    return int(match.group(1))


def html(resp):
    return resp.get_data(as_text=True)


# =====================================================================
# Access control
# =====================================================================
class TestAccess:
    def test_guest_redirected_from_add(self, client):
        resp = client.get("/resource/add")
        assert resp.status_code == 302 and "/login?next=/resource/add" in resp.headers["Location"]

    def test_guest_cannot_post_listing(self, client, app):
        assert post_listing(client).status_code == 302
        with app.app_context():
            assert db.query_scalar("SELECT COUNT(*) FROM resources") == 0

    def test_admin_cannot_add_listing(self, client, app):
        login_as(client, app, "admin@college.edu", role="admin")
        assert client.get("/resource/add").status_code == 403
        assert post_listing(client).status_code == 403

    def test_student_sees_add_form(self, client, app):
        login_as(client, app, "s1@college.edu")
        resp = client.get("/resource/add")
        assert resp.status_code == 200
        for field in ("title", "category_id", "description", "resource_condition", "transaction_type",
                      "price", "borrowing_duration", "exchange_requirement", "donation_availability",
                      "pickup_location", "availability_status", "contact_preference", "image"):
            assert f'name="{field}"' in html(resp)
        assert 'enctype="multipart/form-data"' in html(resp)

    def test_guest_redirected_from_my_listings(self, client):
        assert client.get("/dashboard/listings").status_code == 302

    def test_admin_forbidden_from_my_listings(self, client, app):
        login_as(client, app, "admin@college.edu", role="admin")
        assert client.get("/dashboard/listings").status_code == 403


# =====================================================================
# Add a resource
# =====================================================================
class TestAddResource:
    @pytest.mark.parametrize("kind", ["sell", "borrow", "exchange", "donate"])
    def test_create_each_type(self, client, app, kind):
        owner = login_as(client, app, "s1@college.edu")
        overrides = {"transaction_type": kind, "price": ""}
        overrides.update(TYPE_FIELDS[kind])
        resp = post_listing(client, **overrides)
        row = resource_row(app, new_id(resp))
        assert row["owner_id"] == owner
        assert row["transaction_type"] == kind
        assert row["availability_status"] == "available" and row["is_active"] == 1
        detail = client.get(resp.headers["Location"])
        assert "Your resource has been listed successfully." in html(detail)

    def test_fields_of_other_types_are_discarded(self, client, app):
        login_as(client, app, "s1@college.edu")
        resp = post_listing(client, transaction_type="donate", price="999", borrowing_duration="10",
                            exchange_requirement="Something", **TYPE_FIELDS["donate"])
        row = resource_row(app, new_id(resp))
        assert row["price"] is None and row["borrowing_duration"] is None
        assert row["exchange_requirement"] is None
        assert row["donation_availability"] == "Weekdays after 3 pm"

    def test_sell_values_stored_correctly(self, client, app):
        login_as(client, app, "s1@college.edu")
        row = resource_row(app, new_id(post_listing(client, price="249.50")))
        assert row["price"] == Decimal("249.50")
        assert row["title"] == "Thermodynamics by P.K. Nag"

    def test_borrow_values_stored_correctly(self, client, app):
        login_as(client, app, "s1@college.edu")
        row = resource_row(app, new_id(post_listing(client, transaction_type="borrow", price="",
                                                     **TYPE_FIELDS["borrow"])))
        assert row["borrowing_duration"] == 30
        assert row["expected_return_date"].isoformat() == FUTURE

    def test_description_keeps_line_breaks(self, client, app):
        login_as(client, app, "s1@college.edu")
        row = resource_row(app, new_id(post_listing(client, description="Line one here\r\nLine two here")))
        assert row["description"] == "Line one here\nLine two here"

    @pytest.mark.parametrize("overrides, field_message", [
        ({"price": ""}, "Selling price is required"),
        ({"price": "0"}, "Price must be between"),
        ({"price": "-10"}, "Price must be between"),
        ({"price": "100001"}, "Price must be between"),
        ({"price": "abc"}, "Enter the price as a number"),
        ({"price": "10.555"}, "at most 2 decimal places"),
        ({"transaction_type": "borrow", "borrowing_duration": ""}, "Borrowing duration is required"),
        ({"transaction_type": "borrow", "borrowing_duration": "0"}, "Borrowing duration must be 1-365 days"),
        ({"transaction_type": "borrow", "borrowing_duration": "400"}, "Borrowing duration must be 1-365 days"),
        ({"transaction_type": "borrow", "borrowing_duration": "10",
          "expected_return_date": (date.today() - timedelta(days=1)).isoformat()}, "must be in the future"),
        ({"transaction_type": "borrow", "borrowing_duration": "10",
          "expected_return_date": (date.today() + timedelta(days=400)).isoformat()}, "within one year"),
        ({"transaction_type": "borrow", "borrowing_duration": "10", "expected_return_date": "31-12-2030"},
         "valid date"),
        ({"transaction_type": "exchange"}, "Item wanted in exchange is required."),
        ({"transaction_type": "donate"}, "Donation availability is required."),
        ({"transaction_type": "rent"}, "Please choose how you want to share"),
        ({"title": "ab"}, "Title must be at least 3 characters."),
        ({"title": ""}, "Title is required."),
        ({"description": "short"}, "Description must be at least 10 characters."),
        ({"category_id": "999"}, "Please choose a category."),
        ({"category_id": "abc"}, "Please choose a category."),
        ({"resource_condition": "broken"}, "Please choose the condition."),
        ({"pickup_location": ""}, "Pickup location is required."),
        ({"availability_status": "reserved"}, "Please choose the availability."),
        ({"contact_preference": "carrier-pigeon"}, "Please choose a contact preference."),
    ])
    def test_invalid_listing_rejected(self, client, app, overrides, field_message):
        login_as(client, app, "s1@college.edu")
        resp = post_listing(client, **overrides)
        assert resp.status_code == 400
        assert field_message in html(resp)
        with app.app_context():
            assert db.query_scalar("SELECT COUNT(*) FROM resources") == 0

    def test_form_values_kept_after_error(self, client, app):
        login_as(client, app, "s1@college.edu")
        resp = post_listing(client, title="My Calculator", price="")
        assert 'value="My Calculator"' in html(resp)

    def test_owner_id_cannot_be_spoofed(self, client, app):
        me = login_as(client, app, "s1@college.edu")
        resp = post_listing(client, owner_id="9999")
        assert resource_row(app, new_id(resp))["owner_id"] == me


# =====================================================================
# Image uploads
# =====================================================================
class TestImageUpload:
    @pytest.mark.parametrize("fmt, ext", [("PNG", "png"), ("JPEG", "jpg"), ("WEBP", "webp")])
    def test_valid_image_stored_with_random_name(self, client, app, upload_dir, fmt, ext):
        login_as(client, app, "s1@college.edu")
        resp = post_listing(client, image=image_bytes(fmt), filename=f"My Photo.{ext}")
        name = resource_row(app, new_id(resp))["image_path"]
        assert re.fullmatch(rf"[0-9a-f]{{32}}\.{ext}", name)
        assert os.path.exists(os.path.join(upload_dir, name))
        with Image.open(os.path.join(upload_dir, name)) as stored:
            assert stored.format == fmt

    def test_exif_metadata_is_stripped(self, client, app, upload_dir):
        login_as(client, app, "s1@college.edu")
        exif = Image.Exif()
        exif[0x010F] = "SecretCameraMaker"  # Make
        exif[0x8825] = {2: (12.0, 58.0, 0.0)}  # GPS IFD (latitude)
        data = image_bytes("JPEG", exif=exif.tobytes())
        with Image.open(io.BytesIO(data)) as original:
            assert original.getexif()  # sanity: the upload really carries EXIF
        name = resource_row(app, new_id(post_listing(client, image=data, filename="geo.jpg")))["image_path"]
        with Image.open(os.path.join(upload_dir, name)) as stored:
            assert not stored.getexif()
        with open(os.path.join(upload_dir, name), "rb") as fh:
            assert b"SecretCameraMaker" not in fh.read()

    def test_large_image_is_downscaled(self, client, app, upload_dir):
        login_as(client, app, "s1@college.edu")
        name = resource_row(app, new_id(post_listing(client, image=image_bytes("PNG", size=(3000, 1000)))))["image_path"]
        with Image.open(os.path.join(upload_dir, name)) as stored:
            assert max(stored.size) == upload_service.MAX_STORED_DIMENSION

    def test_listing_without_image_is_allowed(self, client, app):
        login_as(client, app, "s1@college.edu")
        assert resource_row(app, new_id(post_listing(client)))["image_path"] is None

    @pytest.mark.parametrize("payload, filename, message", [
        (b"just some text, not an image", "notes.png", "not a valid image"),
        (b"MZ\x90\x00 fake executable", "virus.exe", "Only JPG, PNG or WebP"),
        (b"<?php echo 'x'; ?>", "shell.php", "Only JPG, PNG or WebP"),
        (b"", "empty.png", "empty"),
    ])
    def test_invalid_files_rejected(self, client, app, upload_dir, payload, filename, message):
        login_as(client, app, "s1@college.edu")
        before = set(os.listdir(upload_dir))
        resp = post_listing(client, image=payload, filename=filename)
        assert resp.status_code == 400
        assert message in html(resp)
        assert set(os.listdir(upload_dir)) == before
        with app.app_context():
            assert db.query_scalar("SELECT COUNT(*) FROM resources") == 0

    def test_gif_rejected_even_with_png_extension(self, client, app):
        login_as(client, app, "s1@college.edu")
        resp = post_listing(client, image=image_bytes("GIF"), filename="animated.png")
        assert resp.status_code == 400 and "Only JPG, PNG or WebP" in html(resp)

    def test_polyglot_payload_removed_by_reencoding(self, client, app, upload_dir):
        login_as(client, app, "s1@college.edu")
        payload = image_bytes("PNG") + b"<script>alert('xss')</script>"
        name = resource_row(app, new_id(post_listing(client, image=payload)))["image_path"]
        with open(os.path.join(upload_dir, name), "rb") as fh:
            assert b"<script>" not in fh.read()

    def test_file_over_5mb_rejected(self, client, app):
        login_as(client, app, "s1@college.edu")
        big = os.urandom(5 * 1024 * 1024 + 100)
        resp = post_listing(client, image=big, filename="big.png")
        assert resp.status_code == 400
        assert "5 MB or smaller" in html(resp)

    def test_request_over_6mb_returns_413(self, client, app):
        login_as(client, app, "s1@college.edu")
        resp = post_listing(client, image=os.urandom(7 * 1024 * 1024), filename="huge.png")
        assert resp.status_code == 413
        assert "File too large" in html(resp)

    def test_decompression_bomb_rejected(self, client, app, monkeypatch):
        login_as(client, app, "s1@college.edu")
        monkeypatch.setattr(upload_service, "MAX_PIXELS", 1000)
        resp = post_listing(client, image=image_bytes("PNG", size=(100, 100)))
        assert resp.status_code == 400 and "dimensions are too large" in html(resp)

    def test_delete_image_ignores_untrusted_names(self, app, upload_dir):
        outside = upload_dir.parent / "keep-me.txt"
        outside.write_text("important")
        with app.app_context():
            assert upload_service.delete_resource_image("../keep-me.txt") is False
            assert upload_service.delete_resource_image("..\\keep-me.txt") is False
        assert outside.exists()


# =====================================================================
# Edit a resource
# =====================================================================
class TestEditResource:
    def test_owner_sees_prefilled_form(self, client, app):
        me = login_as(client, app, "s1@college.edu")
        rid = make_resource(app, me, title="Lab Coat Size M")
        resp = client.get(f"/resource/edit/{rid}")
        assert resp.status_code == 200
        assert 'value="Lab Coat Size M"' in html(resp)

    def test_owner_can_update(self, client, app):
        me = login_as(client, app, "s1@college.edu")
        rid = make_resource(app, me)
        resp = client.post(f"/resource/edit/{rid}", data=listing_form(title="Updated title", price="199"),
                           content_type="multipart/form-data")
        assert resp.status_code == 302
        row = resource_row(app, rid)
        assert row["title"] == "Updated title" and row["price"] == Decimal("199.00")

    def test_switching_type_clears_old_fields(self, client, app):
        me = login_as(client, app, "s1@college.edu")
        rid = make_resource(app, me, price=500)
        client.post(f"/resource/edit/{rid}", data=listing_form(transaction_type="exchange", price="500",
                                                                **TYPE_FIELDS["exchange"]),
                    content_type="multipart/form-data")
        row = resource_row(app, rid)
        assert row["transaction_type"] == "exchange" and row["price"] is None
        assert row["exchange_requirement"] == "Data Structures textbook"

    def test_other_student_gets_403(self, client, app):
        owner = login_as(app.test_client(), app, "owner@college.edu")
        rid = make_resource(app, owner, title="Original")
        login_as(client, app, "intruder@college.edu")
        assert client.get(f"/resource/edit/{rid}").status_code == 403
        resp = client.post(f"/resource/edit/{rid}", data=listing_form(title="Hacked"),
                           content_type="multipart/form-data")
        assert resp.status_code == 403
        assert resource_row(app, rid)["title"] == "Original"

    def test_guest_redirected_from_edit(self, client, app):
        owner = login_as(app.test_client(), app, "owner@college.edu")
        rid = make_resource(app, owner)
        assert client.get(f"/resource/edit/{rid}").status_code == 302

    def test_missing_listing_404(self, client, app):
        login_as(client, app, "s1@college.edu")
        assert client.get("/resource/edit/999999").status_code == 404

    def test_invalid_edit_rejected(self, client, app):
        me = login_as(client, app, "s1@college.edu")
        rid = make_resource(app, me, title="Original")
        resp = client.post(f"/resource/edit/{rid}", data=listing_form(title="x"), content_type="multipart/form-data")
        assert resp.status_code == 400
        assert resource_row(app, rid)["title"] == "Original"

    def test_replace_image_deletes_old_file(self, client, app, upload_dir):
        login_as(client, app, "s1@college.edu")
        rid = new_id(post_listing(client, image=image_bytes("PNG")))
        old = resource_row(app, rid)["image_path"]
        data = listing_form()
        data["image"] = (io.BytesIO(image_bytes("JPEG")), "new.jpg")
        client.post(f"/resource/edit/{rid}", data=data, content_type="multipart/form-data")
        new = resource_row(app, rid)["image_path"]
        assert new != old and new.endswith(".jpg")
        assert not os.path.exists(os.path.join(upload_dir, old))
        assert os.path.exists(os.path.join(upload_dir, new))

    def test_remove_image(self, client, app, upload_dir):
        login_as(client, app, "s1@college.edu")
        rid = new_id(post_listing(client, image=image_bytes("PNG")))
        old = resource_row(app, rid)["image_path"]
        client.post(f"/resource/edit/{rid}", data=listing_form(remove_image="1"), content_type="multipart/form-data")
        assert resource_row(app, rid)["image_path"] is None
        assert not os.path.exists(os.path.join(upload_dir, old))

    def test_invalid_new_image_keeps_old_one(self, client, app, upload_dir):
        login_as(client, app, "s1@college.edu")
        rid = new_id(post_listing(client, image=image_bytes("PNG")))
        old = resource_row(app, rid)["image_path"]
        data = listing_form()
        data["image"] = (io.BytesIO(b"not an image"), "bad.png")
        resp = client.post(f"/resource/edit/{rid}", data=data, content_type="multipart/form-data")
        assert resp.status_code == 400
        assert resource_row(app, rid)["image_path"] == old
        assert os.path.exists(os.path.join(upload_dir, old))

    def test_type_change_blocked_with_pending_request(self, client, app):
        me = login_as(client, app, "s1@college.edu")
        other = login_as(app.test_client(), app, "s2@college.edu")
        rid = make_resource(app, me)
        make_request(app, rid, other, me, status="pending")
        resp = client.post(f"/resource/edit/{rid}", data=listing_form(transaction_type="donate", **TYPE_FIELDS["donate"]),
                           content_type="multipart/form-data")
        assert resp.status_code == 400
        assert "cannot change the sharing type" in html(resp)
        assert resource_row(app, rid)["transaction_type"] == "sell"

    def test_system_managed_availability_cannot_be_overridden(self, client, app):
        me = login_as(client, app, "s1@college.edu")
        rid = make_resource(app, me, availability_status="reserved")
        client.post(f"/resource/edit/{rid}", data=listing_form(availability_status="available"),
                    content_type="multipart/form-data")
        assert resource_row(app, rid)["availability_status"] == "reserved"

    def test_owner_can_mark_unavailable(self, client, app):
        me = login_as(client, app, "s1@college.edu")
        rid = make_resource(app, me)
        client.post(f"/resource/edit/{rid}", data=listing_form(availability_status="unavailable"),
                    content_type="multipart/form-data")
        assert resource_row(app, rid)["availability_status"] == "unavailable"


# =====================================================================
# Delete a resource
# =====================================================================
class TestDeleteResource:
    def test_owner_hard_deletes_listing_and_image(self, client, app, upload_dir):
        login_as(client, app, "s1@college.edu")
        rid = new_id(post_listing(client, image=image_bytes("PNG")))
        image = resource_row(app, rid)["image_path"]
        resp = client.post(f"/resource/delete/{rid}")
        assert resp.status_code == 302 and resp.headers["Location"].endswith("/dashboard/listings")
        assert resource_row(app, rid) is None
        assert not os.path.exists(os.path.join(upload_dir, image))
        assert "Your listing has been deleted." in html(client.get("/dashboard/listings"))

    def test_delete_requires_post(self, client, app):
        me = login_as(client, app, "s1@college.edu")
        rid = make_resource(app, me)
        assert client.get(f"/resource/delete/{rid}").status_code == 405

    def test_other_student_cannot_delete(self, client, app):
        owner = login_as(app.test_client(), app, "owner@college.edu")
        rid = make_resource(app, owner)
        login_as(client, app, "intruder@college.edu")
        assert client.post(f"/resource/delete/{rid}").status_code == 403
        assert resource_row(app, rid) is not None

    def test_guest_cannot_delete(self, client, app):
        owner = login_as(app.test_client(), app, "owner@college.edu")
        rid = make_resource(app, owner)
        assert client.post(f"/resource/delete/{rid}").status_code == 302
        assert resource_row(app, rid) is not None

    def test_listing_with_history_is_soft_deleted(self, client, app):
        me = login_as(client, app, "s1@college.edu")
        other = login_as(app.test_client(), app, "s2@college.edu")
        rid = make_resource(app, me)
        make_request(app, rid, other, me, status="rejected")
        client.post(f"/resource/delete/{rid}")
        row = resource_row(app, rid)
        assert row is not None and row["is_active"] == 0
        assert row["deactivated_reason"] == "Removed by owner"
        # hidden everywhere, including from the owner's own list and details
        assert client.get(f"/resource/{rid}").status_code == 404
        assert "Engineering Mathematics" not in html(client.get("/dashboard/listings"))
        assert client.post(f"/resource/delete/{rid}").status_code == 404

    def test_delete_blocked_with_pending_request(self, client, app):
        me = login_as(client, app, "s1@college.edu")
        other = login_as(app.test_client(), app, "s2@college.edu")
        rid = make_resource(app, me)
        make_request(app, rid, other, me, status="pending")
        resp = client.post(f"/resource/delete/{rid}", follow_redirects=True)
        assert "has pending or accepted requests" in html(resp)
        assert resource_row(app, rid)["is_active"] == 1

    def test_delete_blocked_while_lent(self, client, app):
        me = login_as(client, app, "s1@college.edu")
        rid = make_resource(app, me, transaction_type="borrow", price=None, borrowing_duration=14,
                            availability_status="lent")
        resp = client.post(f"/resource/delete/{rid}", follow_redirects=True)
        assert "ongoing transaction" in html(resp)
        assert resource_row(app, rid) is not None


# =====================================================================
# Explore, search, filters, sorting, pagination
# =====================================================================
class TestExplore:
    @pytest.fixture()
    def catalogue(self, app):
        a = login_as(app.test_client(), app, "a@college.edu")
        b = login_as(app.test_client(), app, "b@college.edu")
        ids = {
            "maths": make_resource(app, a, title="Engineering Mathematics II", category_id=1, price=300,
                                   description="Grewal textbook with solved examples."),
            "coat": make_resource(app, a, title="Lab Coat", category_id=3, transaction_type="donate", price=None,
                                  donation_availability="Weekdays", resource_condition="like_new",
                                  description="White cotton lab coat, size M."),
            "calc": make_resource(app, b, title="Scientific Calculator fx-991", category_id=4, price=900,
                                  resource_condition="new", description="Casio calculator, barely used."),
            "notes": make_resource(app, b, title="DBMS Notes", category_id=2, transaction_type="borrow", price=None,
                                   borrowing_duration=20, description="Handwritten notes for thermodynamics too."),
            "reserved": make_resource(app, b, title="Reserved Physics Book", availability_status="reserved"),
            "inactive": make_resource(app, b, title="Deactivated Item", is_active=0, deactivated_reason="Spam"),
            "percent": make_resource(app, a, title="100% Cotton Apron", category_id=3, price=120,
                                     description="Apron for workshop."),
        }
        return ids

    def titles(self, resp):
        return re.findall(r'<h3 class="ec-resource-title">([^<]+)</h3>', html(resp))

    def test_public_and_shows_only_active_available(self, client, catalogue):
        resp = client.get("/resources")
        assert resp.status_code == 200
        shown = self.titles(resp)
        assert "Engineering Mathematics II" in shown and "Lab Coat" in shown
        assert "Reserved Physics Book" not in shown and "Deactivated Item" not in shown
        assert "5 resources found" in " ".join(html(resp).split()).replace("<strong>", "").replace("</strong>", "")

    def test_suspended_owner_listings_hidden(self, client, app, catalogue):
        with app.app_context():
            db.execute("UPDATE users SET account_status='suspended' WHERE email='b@college.edu'")
        shown = self.titles(client.get("/resources"))
        assert "Scientific Calculator fx-991" not in shown and "Engineering Mathematics II" in shown

    def test_search_by_title(self, client, catalogue):
        assert self.titles(client.get("/resources?q=calculator")) == ["Scientific Calculator fx-991"]

    def test_search_by_keyword_in_description(self, client, catalogue):
        assert self.titles(client.get("/resources?q=grewal")) == ["Engineering Mathematics II"]

    def test_multiple_keywords_all_must_match(self, client, catalogue):
        # "cotton" alone matches the coat and the apron; adding "white" narrows it to the coat
        assert set(self.titles(client.get("/resources?q=cotton"))) == {"Lab Coat", "100% Cotton Apron"}
        assert self.titles(client.get("/resources?q=cotton+white")) == ["Lab Coat"]

    def test_search_includes_category_name(self, client, catalogue):
        assert set(self.titles(client.get("/resources?q=laboratory"))) == {"Lab Coat", "100% Cotton Apron"}

    def test_title_only_scope(self, client, catalogue):
        assert self.titles(client.get("/resources?q=thermodynamics")) == ["DBMS Notes"]
        assert self.titles(client.get("/resources?q=thermodynamics&search_in=title")) == []

    def test_like_wildcards_matched_literally(self, client, catalogue):
        assert self.titles(client.get("/resources?q=%25")) == ["100% Cotton Apron"]
        assert self.titles(client.get("/resources?q=_")) == []

    def test_search_is_case_insensitive(self, client, catalogue):
        assert self.titles(client.get("/resources?q=DBMS")) == self.titles(client.get("/resources?q=dbms"))

    def test_filter_by_category(self, client, catalogue):
        assert set(self.titles(client.get("/resources?category=3"))) == {"Lab Coat", "100% Cotton Apron"}

    def test_filter_by_type(self, client, catalogue):
        assert self.titles(client.get("/resources?type=donate")) == ["Lab Coat"]
        assert self.titles(client.get("/resources?type=borrow")) == ["DBMS Notes"]

    def test_filter_by_condition(self, client, catalogue):
        assert self.titles(client.get("/resources?condition=new")) == ["Scientific Calculator fx-991"]

    def test_filter_by_availability(self, client, catalogue):
        assert self.titles(client.get("/resources?availability=reserved")) == ["Reserved Physics Book"]
        shown = self.titles(client.get("/resources?availability=any"))
        assert "Reserved Physics Book" in shown and "Deactivated Item" not in shown

    def test_combined_filters(self, client, catalogue):
        assert self.titles(client.get("/resources?category=3&type=sell&q=apron")) == ["100% Cotton Apron"]

    def test_sort_by_price(self, client, catalogue):
        low = self.titles(client.get("/resources?type=sell&sort=price_low"))
        assert low == ["100% Cotton Apron", "Engineering Mathematics II", "Scientific Calculator fx-991"]
        assert self.titles(client.get("/resources?type=sell&sort=price_high")) == list(reversed(low))

    def test_default_sort_newest_first(self, client, app):
        owner = login_as(app.test_client(), app, "a@college.edu")
        make_resource(app, owner, title="Older Item", created_at="2026-01-01 10:00:00")
        make_resource(app, owner, title="Newer Item", created_at="2026-06-01 10:00:00")
        assert self.titles(client.get("/resources")) == ["Newer Item", "Older Item"]

    @pytest.mark.parametrize("query", [
        "?category=abc", "?category=999", "?type=rent", "?condition=x", "?availability=x", "?sort=DROP",
        "?page=-1", "?page=abc", "?page=99999", "?q=" + "x" * 500,
        "?q=%27%20OR%201%3D1%20--%20", "?sort=price_low;DROP%20TABLE%20resources",
    ])
    def test_bad_parameters_never_error(self, client, catalogue, query):
        assert client.get("/resources" + query).status_code == 200

    def test_sql_injection_in_search_finds_nothing(self, client, catalogue, app):
        assert self.titles(client.get("/resources?q=%27%20OR%20%271%27%3D%271")) == []
        with app.app_context():
            assert db.query_scalar("SELECT COUNT(*) FROM resources") == 7

    def test_pagination(self, client, app):
        owner = login_as(app.test_client(), app, "a@college.edu")
        for i in range(14):
            make_resource(app, owner, title=f"Book {i:02d}", created_at=f"2026-01-{i + 1:02d} 10:00:00")
        page1 = self.titles(client.get("/resources"))
        page2 = self.titles(client.get("/resources?page=2"))
        assert len(page1) == 12 and len(page2) == 2
        assert not set(page1) & set(page2)
        assert self.titles(client.get("/resources?page=50")) == page2  # out of range -> last page
        assert 'href="/resources?page=2"' in html(client.get("/resources"))

    def test_pagination_keeps_filters(self, client, app):
        owner = login_as(app.test_client(), app, "a@college.edu")
        for i in range(13):
            make_resource(app, owner, title=f"Donated {i}", transaction_type="donate", price=None,
                          donation_availability="Any time")
        body = html(client.get("/resources?type=donate"))
        assert re.search(r'href="/resources\?page=2&amp;type=donate"|href="/resources\?type=donate&amp;page=2"', body)

    def test_empty_state(self, client):
        resp = client.get("/resources?q=nothing-matches-this")
        assert "No resources match your search" in html(resp)

    def test_own_listing_marked_on_explore(self, client, app):
        me = login_as(client, app, "s1@college.edu")
        make_resource(app, me, title="My Own Book")
        assert "Your listing" in html(client.get("/resources"))

    def test_category_link_from_home(self, client, catalogue):
        assert 'href="/resources?category=1"' in html(client.get("/"))

    def test_html_in_title_is_escaped(self, client, app):
        owner = login_as(app.test_client(), app, "a@college.edu")
        make_resource(app, owner, title="<script>alert(1)</script>")
        body = html(client.get("/resources"))
        assert "<script>alert(1)</script>" not in body and "&lt;script&gt;" in body


# =====================================================================
# Resource details
# =====================================================================
class TestDetails:
    @pytest.mark.parametrize("kind, extra, label", [
        ("sell", {"price": 300}, "Request to Buy"),
        ("borrow", {"price": None, "borrowing_duration": 14}, "Request to Borrow"),
        ("exchange", {"price": None, "exchange_requirement": "Physics book"}, "Request Exchange"),
        ("donate", {"price": None, "donation_availability": "Weekdays"}, "Request Donation"),
    ])
    def test_action_matches_type(self, client, app, kind, extra, label):
        owner = login_as(app.test_client(), app, "owner@college.edu")
        rid = make_resource(app, owner, transaction_type=kind, **extra)
        login_as(client, app, "viewer@college.edu")
        body = html(client.get(f"/resource/{rid}"))
        assert label in body
        for other in {"Request to Buy", "Request to Borrow", "Request Exchange", "Request Donation"} - {label}:
            assert other not in body

    def test_details_show_all_fields(self, client, app):
        owner = login_as(app.test_client(), app, "owner@college.edu")
        rid = make_resource(app, owner, title="Fluid Mechanics", description="Clean copy, 3rd edition.",
                            pickup_location="Block B canteen", price=420)
        body = html(client.get(f"/resource/{rid}"))
        for text in ("Fluid Mechanics", "Clean copy, 3rd edition.", "Block B canteen", "₹420",
                     "Textbooks", "Good", "Available", "Test Student", "Listed on"):
            assert text in body

    def test_contact_details_not_exposed(self, client, app):
        owner = login_as(app.test_client(), app, "owner@college.edu")
        rid = make_resource(app, owner)
        body = html(client.get(f"/resource/{rid}"))
        assert "owner@college.edu" not in body and "9876500000" not in body

    def test_owner_sees_manage_not_request(self, client, app):
        me = login_as(client, app, "s1@college.edu")
        rid = make_resource(app, me)
        body = html(client.get(f"/resource/{rid}"))
        assert "This is your listing" in body and "Edit listing" in body
        assert "Request to Buy" not in body

    def test_guest_prompted_to_log_in(self, client, app):
        owner = login_as(app.test_client(), app, "owner@college.edu")
        rid = make_resource(app, owner)
        body = html(client.get(f"/resource/{rid}"))
        assert "Log in to send a request" in body and f"next=/resource/{rid}" in body

    def test_unavailable_listing_has_disabled_button(self, client, app):
        owner = login_as(app.test_client(), app, "owner@college.edu")
        rid = make_resource(app, owner, availability_status="reserved")
        login_as(client, app, "viewer@college.edu")
        body = html(client.get(f"/resource/{rid}"))
        assert "Currently reserved" in body and "Request to Buy" not in body

    def test_inactive_listing_hidden_from_others(self, client, app):
        owner = login_as(app.test_client(), app, "owner@college.edu")
        rid = make_resource(app, owner, is_active=0, deactivated_reason="Spam")
        assert client.get(f"/resource/{rid}").status_code == 404
        login_as(client, app, "viewer@college.edu")
        assert client.get(f"/resource/{rid}").status_code == 404

    def test_owner_sees_admin_deactivation_notice(self, client, app):
        me = login_as(client, app, "s1@college.edu")
        rid = make_resource(app, me, is_active=0, deactivated_reason="Prohibited item")
        body = html(client.get(f"/resource/{rid}"))
        assert "deactivated by an administrator" in body and "Prohibited item" in body

    def test_missing_resource_404(self, client):
        assert client.get("/resource/987654").status_code == 404


# =====================================================================
# My listings
# =====================================================================
class TestMyListings:
    def test_shows_only_own_listings(self, client, app):
        me = login_as(client, app, "s1@college.edu")
        other = login_as(app.test_client(), app, "s2@college.edu")
        make_resource(app, me, title="Mine One")
        make_resource(app, me, title="Mine Two", availability_status="unavailable")
        make_resource(app, other, title="Someone Else's")
        body = html(client.get("/dashboard/listings"))
        assert "Mine One" in body and "Mine Two" in body and "Someone Else" not in body

    def test_empty_state(self, client, app):
        login_as(client, app, "s1@college.edu")
        assert "You have not listed anything yet" in html(client.get("/dashboard/listings"))

    def test_shows_pending_request_count_and_admin_deactivation(self, client, app):
        me = login_as(client, app, "s1@college.edu")
        other = login_as(app.test_client(), app, "s2@college.edu")
        rid = make_resource(app, me, title="Popular Book")
        make_request(app, rid, other, me, status="pending")
        make_resource(app, me, title="Flagged Item", is_active=0, deactivated_reason="Spam")
        body = html(client.get("/dashboard/listings"))
        assert "1 pending request" in body and "Deactivated by admin" in body

    def test_navbar_links_for_student(self, client, app):
        login_as(client, app, "s1@college.edu")
        body = html(client.get("/"))
        assert 'href="/dashboard/listings"' in body and 'href="/resource/add"' in body


# =====================================================================
# Public information pages
# =====================================================================
class TestStaticPages:
    @pytest.mark.parametrize("path, heading", [
        ("/how-it-works", "How EduCycle Works"), ("/about", "About EduCycle"),
        ("/privacy", "Privacy Policy"), ("/terms", "Terms and Conditions"),
    ])
    def test_page_renders(self, client, path, heading):
        resp = client.get(path)
        assert resp.status_code == 200 and heading in html(resp)

    def test_footer_and_nav_link_to_pages(self, client):
        body = html(client.get("/"))
        for path in ("/how-it-works", "/about", "/privacy", "/terms", "/resources"):
            assert f'href="{path}"' in body

    def test_no_payment_claims(self, client):
        assert "does not process" in html(client.get("/terms"))


# =====================================================================
# CSRF
# =====================================================================
class TestCsrf:
    @staticmethod
    def _csrf_login(client, email):
        token = re.search(r'name="csrf_token" value="([^"]+)"', html(client.get("/login"))).group(1)
        resp = client.post("/login", data={"identifier": email, "password": "Passw0rd123", "csrf_token": token})
        assert resp.status_code == 302

    def test_add_without_token_rejected(self, csrf_app, app):
        login_as(app.test_client(), app, "s1@college.edu")  # creates the account
        client = csrf_app.test_client()
        self._csrf_login(client, "s1@college.edu")
        resp = client.post("/resource/add", data=listing_form())
        assert resp.status_code == 400 and "Form expired" in html(resp)
        with app.app_context():
            assert db.query_scalar("SELECT COUNT(*) FROM resources") == 0

    def test_add_with_token_from_form_works(self, csrf_app, app):
        login_as(app.test_client(), app, "s1@college.edu")
        client = csrf_app.test_client()
        self._csrf_login(client, "s1@college.edu")
        token = re.search(r'name="csrf_token" value="([^"]+)"', html(client.get("/resource/add"))).group(1)
        resp = client.post("/resource/add", data=listing_form(csrf_token=token))
        assert resp.status_code == 302

    def test_delete_without_token_rejected(self, csrf_app, app):
        owner = login_as(app.test_client(), app, "owner@college.edu")
        rid = make_resource(app, owner)
        client = csrf_app.test_client()
        self._csrf_login(client, "owner@college.edu")
        assert client.post(f"/resource/delete/{rid}").status_code == 400
        assert resource_row(app, rid) is not None
