"""Phase 4 tests: sending, accepting, rejecting and cancelling requests; pages; history; migration."""
import os
import re
from datetime import date, timedelta

import pytest

from models import request as request_model
from services import request_service
from tests.conftest import login_as, make_request, make_resource
from utils import db

TODAY = date.today()

RESOURCE_FIELDS = {
    "sell": {"price": 300},
    "borrow": {"price": None, "borrowing_duration": 30},
    "exchange": {"price": None, "exchange_requirement": "Physics textbook"},
    "donate": {"price": None, "donation_availability": "Weekdays"},
}
VALID_REQUEST_FIELDS = {
    "sell": {},
    "borrow": {"requested_return_date": (TODAY + timedelta(days=10)).isoformat()},
    "exchange": {"offered_resource_description": "Data Structures by Tanenbaum, good condition"},
    "donate": {},
}
ACTION_LABELS = {"sell": "Request to Buy", "borrow": "Request to Borrow",
                 "exchange": "Request Exchange", "donate": "Request Donation"}


def html(resp):
    return resp.get_data(as_text=True)


def one(app, sql, params=()):
    with app.app_context():
        return db.query_one(sql, params)


def scalar(app, sql, params=()):
    with app.app_context():
        return db.query_scalar(sql, params)


def request_row(app, request_id):
    return one(app, "SELECT * FROM requests WHERE request_id = %s", (request_id,))


def resource_status(app, resource_id):
    return scalar(app, "SELECT availability_status FROM resources WHERE resource_id = %s", (resource_id,))


def history(app, request_id):
    with app.app_context():
        return list(db.query_all("SELECT old_status, new_status, changed_by, note FROM request_status_history "
                                 "WHERE request_id = %s ORDER BY history_id", (request_id,)))


def send(client, resource_id, **fields):
    return client.post(f"/request/create/{resource_id}", data=fields)


@pytest.fixture()
def people(app):
    """Owner, two requesters and an admin, each with a logged-in client."""
    clients = {name: app.test_client() for name in ("owner", "alice", "bob", "admin")}
    ids = {
        "owner": login_as(clients["owner"], app, "owner@college.edu"),
        "alice": login_as(clients["alice"], app, "alice@college.edu"),
        "bob": login_as(clients["bob"], app, "bob@college.edu"),
        "admin": login_as(clients["admin"], app, "admin@college.edu", role="admin"),
    }
    return clients, ids


@pytest.fixture()
def listing(app, people):
    _, ids = people
    return make_resource(app, ids["owner"], title="Engineering Mathematics")


def new_request_id(app, resource_id, requester_id):
    return scalar(app, "SELECT MAX(request_id) FROM requests WHERE resource_id = %s AND requester_id = %s",
                  (resource_id, requester_id))


# =====================================================================
# Sending requests
# =====================================================================
class TestCreateRequest:
    @pytest.mark.parametrize("kind", ["sell", "borrow", "exchange", "donate"])
    def test_create_for_each_type(self, app, people, kind):
        clients, ids = people
        rid = make_resource(app, ids["owner"], transaction_type=kind, **RESOURCE_FIELDS[kind])
        resp = send(clients["alice"], rid, message="Hi, is it still available?", **VALID_REQUEST_FIELDS[kind])
        assert resp.status_code == 302 and resp.headers["Location"].endswith("/requests/my")

        req = request_row(app, new_request_id(app, rid, ids["alice"]))
        assert req["request_status"] == "pending"
        assert req["request_type"] == kind
        assert req["owner_id"] == ids["owner"] and req["requester_id"] == ids["alice"]
        assert req["message"] == "Hi, is it still available?"
        if kind == "borrow":
            assert req["requested_return_date"] == TODAY + timedelta(days=10)
        else:
            assert req["requested_return_date"] is None
        if kind == "exchange":
            assert req["offered_resource_description"].startswith("Data Structures")
        else:
            assert req["offered_resource_description"] is None
        assert resource_status(app, rid) == "available"  # sending does not reserve
        assert "sent to the owner" in html(clients["alice"].get("/requests/my"))

    @pytest.mark.parametrize("kind", ["sell", "borrow", "exchange", "donate"])
    def test_details_page_shows_matching_form(self, app, people, kind):
        clients, ids = people
        rid = make_resource(app, ids["owner"], transaction_type=kind, **RESOURCE_FIELDS[kind])
        body = html(clients["alice"].get(f"/resource/{rid}"))
        assert f'action="/request/create/{rid}"' in body
        assert ACTION_LABELS[kind] in body
        assert 'name="message"' in body
        assert ('name="requested_return_date"' in body) == (kind == "borrow")
        assert ('name="offered_resource_description"' in body) == (kind == "exchange")

    def test_message_is_optional(self, app, people, listing):
        clients, ids = people
        send(clients["alice"], listing)
        assert request_row(app, new_request_id(app, listing, ids["alice"]))["message"] is None

    def test_history_written_on_create(self, app, people, listing):
        clients, ids = people
        send(clients["alice"], listing)
        rows = history(app, new_request_id(app, listing, ids["alice"]))
        assert rows == [{"old_status": None, "new_status": "pending", "changed_by": ids["alice"], "note": "Request sent"}]

    def test_ids_in_form_are_ignored(self, app, people, listing):
        clients, ids = people
        send(clients["alice"], listing, requester_id=ids["bob"], owner_id=ids["alice"], request_status="accepted")
        req = request_row(app, new_request_id(app, listing, ids["alice"]))
        assert req["requester_id"] == ids["alice"] and req["owner_id"] == ids["owner"]
        assert req["request_status"] == "pending"

    def test_guest_cannot_request(self, app, client, listing):
        resp = send(client, listing)
        assert resp.status_code == 302 and "/login" in resp.headers["Location"]
        assert scalar(app, "SELECT COUNT(*) FROM requests") == 0

    def test_admin_cannot_request(self, app, people, listing):
        clients, _ = people
        assert send(clients["admin"], listing).status_code == 403
        assert scalar(app, "SELECT COUNT(*) FROM requests") == 0

    def test_cannot_request_own_listing(self, app, people, listing):
        clients, _ = people
        assert send(clients["owner"], listing).status_code == 403
        assert scalar(app, "SELECT COUNT(*) FROM requests") == 0
        body = html(clients["owner"].get(f"/resource/{listing}"))
        assert "/request/create/" not in body and "This is your listing" in body

    def test_duplicate_active_request_blocked(self, app, people, listing):
        clients, ids = people
        send(clients["alice"], listing)
        resp = send(clients["alice"], listing)
        assert resp.status_code == 302
        assert "already have an active request" in html(clients["alice"].get(resp.headers["Location"]))
        assert scalar(app, "SELECT COUNT(*) FROM requests WHERE requester_id = %s", (ids["alice"],)) == 1

    def test_details_page_shows_existing_request_instead_of_form(self, app, people, listing):
        clients, _ = people
        send(clients["alice"], listing)
        body = html(clients["alice"].get(f"/resource/{listing}"))
        assert "You sent a request on" in body and "/request/create/" not in body

    def test_duplicate_race_stopped_by_database(self, app, people, listing, monkeypatch):
        clients, ids = people
        send(clients["alice"], listing)
        monkeypatch.setattr(request_model, "has_active", lambda cur, rid, uid: False)  # skip the pre-check
        resp = send(clients["alice"], listing)
        assert "already have an active request" in html(clients["alice"].get(resp.headers["Location"]))
        assert scalar(app, "SELECT COUNT(*) FROM requests WHERE requester_id = %s", (ids["alice"],)) == 1

    def test_can_request_again_after_cancel_or_reject(self, app, people, listing):
        clients, ids = people
        first = make_request(app, listing, ids["alice"], ids["owner"], status="cancelled")
        second = make_request(app, listing, ids["alice"], ids["owner"], status="rejected")
        send(clients["alice"], listing)
        latest = new_request_id(app, listing, ids["alice"])
        assert latest not in (first, second) and request_row(app, latest)["request_status"] == "pending"

    def test_two_students_can_request_same_resource(self, app, people, listing):
        clients, _ = people
        send(clients["alice"], listing)
        send(clients["bob"], listing)
        assert scalar(app, "SELECT COUNT(*) FROM requests WHERE resource_id = %s AND request_status='pending'",
                      (listing,)) == 2

    @pytest.mark.parametrize("availability", ["reserved", "lent", "unavailable"])
    def test_unavailable_resource_rejected(self, app, people, availability):
        clients, ids = people
        rid = make_resource(app, ids["owner"], availability_status=availability)
        resp = send(clients["alice"], rid)
        assert resp.status_code == 302
        assert "not available for requests" in html(clients["alice"].get(resp.headers["Location"]))
        assert scalar(app, "SELECT COUNT(*) FROM requests") == 0

    def test_inactive_or_missing_resource_404(self, app, people):
        clients, ids = people
        rid = make_resource(app, ids["owner"], is_active=0, deactivated_reason="Spam")
        assert send(clients["alice"], rid).status_code == 404
        assert send(clients["alice"], 987654).status_code == 404

    def test_suspended_owner_resource_404(self, app, people, listing):
        clients, ids = people
        with app.app_context():
            db.execute("UPDATE users SET account_status='suspended' WHERE user_id=%s", (ids["owner"],))
        assert send(clients["alice"], listing).status_code == 404

    def test_get_not_allowed(self, people, listing):
        clients, _ = people
        assert clients["alice"].get(f"/request/create/{listing}").status_code == 405


class TestRequestValidation:
    @pytest.fixture()
    def borrow_listing(self, app, people):
        _, ids = people
        return make_resource(app, ids["owner"], transaction_type="borrow", price=None, borrowing_duration=14)

    @pytest.mark.parametrize("value, message", [
        ("", "Please choose the date you will return it by."),
        ((TODAY - timedelta(days=1)).isoformat(), "must be in the future"),
        (TODAY.isoformat(), "must be in the future"),
        ((TODAY + timedelta(days=15)).isoformat(), "must be on or before"),
        ("15/01/2030", "valid date"),
    ])
    def test_borrow_return_date(self, app, people, borrow_listing, value, message):
        clients, _ = people
        resp = send(clients["alice"], borrow_listing, requested_return_date=value)
        assert resp.status_code == 400 and message in html(resp)
        assert scalar(app, "SELECT COUNT(*) FROM requests") == 0

    def test_borrow_last_allowed_day_accepted(self, app, people, borrow_listing):
        clients, _ = people
        resp = send(clients["alice"], borrow_listing, requested_return_date=(TODAY + timedelta(days=14)).isoformat())
        assert resp.status_code == 302

    def test_owner_latest_return_date_caps_request(self, app, people):
        clients, ids = people
        cap = TODAY + timedelta(days=5)
        rid = make_resource(app, ids["owner"], transaction_type="borrow", price=None, borrowing_duration=30,
                            expected_return_date=cap)
        resp = send(clients["alice"], rid, requested_return_date=(TODAY + timedelta(days=6)).isoformat())
        assert resp.status_code == 400 and "must be on or before" in html(resp)
        assert send(clients["alice"], rid, requested_return_date=cap.isoformat()).status_code == 302

    def test_exchange_requires_offer(self, app, people):
        clients, ids = people
        rid = make_resource(app, ids["owner"], transaction_type="exchange", price=None, exchange_requirement="Any book")
        resp = send(clients["alice"], rid, offered_resource_description="  ")
        assert resp.status_code == 400 and "Describe the resource you are offering" in html(resp)
        resp = send(clients["alice"], rid, offered_resource_description="x" * 501)
        assert resp.status_code == 400 and "at most 500" in html(resp)

    def test_message_too_long(self, app, people, listing):
        clients, _ = people
        resp = send(clients["alice"], listing, message="m" * 501)
        assert resp.status_code == 400 and "Message must be at most 500 characters." in html(resp)

    def test_values_kept_after_error(self, app, people):
        clients, ids = people
        rid = make_resource(app, ids["owner"], transaction_type="exchange", price=None, exchange_requirement="Any")
        resp = send(clients["alice"], rid, message="Keep this text", offered_resource_description="")
        assert "Keep this text" in html(resp)

    def test_message_html_is_escaped(self, app, people, listing):
        clients, _ = people
        send(clients["alice"], listing, message="<script>alert('x')</script>")
        body = html(clients["owner"].get("/requests/incoming"))
        assert "<script>alert('x')</script>" not in body and "&lt;script&gt;" in body


# =====================================================================
# Accept / reject (owner)
# =====================================================================
class TestAcceptReject:
    def test_owner_accepts(self, app, people, listing):
        clients, ids = people
        req = make_request(app, listing, ids["alice"], ids["owner"])
        resp = clients["owner"].post(f"/request/accept/{req}")
        # Phase 5: accepting starts a transaction and opens its page
        assert resp.status_code == 302 and re.search(r"/transaction/\d+$", resp.headers["Location"])
        assert request_row(app, req)["request_status"] == "accepted"
        assert resource_status(app, listing) == "reserved"
        assert history(app, req)[-1] == {"old_status": "pending", "new_status": "accepted",
                                         "changed_by": ids["owner"], "note": "Accepted by owner"}

    def test_other_pending_requests_preserved_but_not_acceptable(self, app, people, listing):
        clients, ids = people
        a = make_request(app, listing, ids["alice"], ids["owner"])
        b = make_request(app, listing, ids["bob"], ids["owner"])
        clients["owner"].post(f"/request/accept/{a}")
        assert request_row(app, b)["request_status"] == "pending"  # kept, not deleted or auto-rejected

        resp = clients["owner"].post(f"/request/accept/{b}", follow_redirects=True)
        assert "already reserved or unavailable" in html(resp)
        assert request_row(app, b)["request_status"] == "pending"
        assert request_row(app, a)["request_status"] == "accepted"

        incoming = html(clients["owner"].get("/requests/incoming"))
        assert "cannot be accepted" in incoming

        clients["owner"].post(f"/request/reject/{b}")  # still rejectable
        assert request_row(app, b)["request_status"] == "rejected"

    def test_new_requests_blocked_after_accept(self, app, people, listing):
        clients, ids = people
        req = make_request(app, listing, ids["alice"], ids["owner"])
        clients["owner"].post(f"/request/accept/{req}")
        send(clients["bob"], listing)
        assert scalar(app, "SELECT COUNT(*) FROM requests WHERE requester_id = %s", (ids["bob"],)) == 0

    def test_owner_rejects(self, app, people, listing):
        clients, ids = people
        req = make_request(app, listing, ids["alice"], ids["owner"])
        resp = clients["owner"].post(f"/request/reject/{req}")
        assert resp.status_code == 302
        assert request_row(app, req)["request_status"] == "rejected"
        assert resource_status(app, listing) == "available"
        assert history(app, req)[-1]["new_status"] == "rejected"

    @pytest.mark.parametrize("who", ["alice", "bob"])
    @pytest.mark.parametrize("action", ["accept", "reject"])
    def test_non_owner_forbidden(self, app, people, listing, who, action):
        clients, ids = people
        req = make_request(app, listing, ids["alice"], ids["owner"])
        assert clients[who].post(f"/request/{action}/{req}").status_code == 403
        assert request_row(app, req)["request_status"] == "pending"
        assert resource_status(app, listing) == "available"
        assert history(app, req) == []

    @pytest.mark.parametrize("action", ["accept", "reject", "cancel"])
    def test_guest_redirected(self, app, client, people, listing, action):
        _, ids = people
        req = make_request(app, listing, ids["alice"], ids["owner"])
        resp = client.post(f"/request/{action}/{req}")
        assert resp.status_code == 302 and "/login" in resp.headers["Location"]
        assert request_row(app, req)["request_status"] == "pending"

    @pytest.mark.parametrize("action", ["accept", "reject", "cancel"])
    def test_admin_forbidden(self, app, people, listing, action):
        clients, ids = people
        req = make_request(app, listing, ids["alice"], ids["owner"])
        assert clients["admin"].post(f"/request/{action}/{req}").status_code == 403

    @pytest.mark.parametrize("status", ["accepted", "rejected", "cancelled"])
    @pytest.mark.parametrize("action", ["accept", "reject"])
    def test_only_pending_can_be_decided(self, app, people, listing, status, action):
        clients, ids = people
        req = make_request(app, listing, ids["alice"], ids["owner"], status=status)
        resp = clients["owner"].post(f"/request/{action}/{req}", follow_redirects=True)
        assert f"already {status}" in html(resp)
        assert request_row(app, req)["request_status"] == status

    def test_accept_blocked_when_owner_marked_unavailable(self, app, people, listing):
        clients, ids = people
        req = make_request(app, listing, ids["alice"], ids["owner"])
        with app.app_context():
            db.execute("UPDATE resources SET availability_status='unavailable' WHERE resource_id=%s", (listing,))
        clients["owner"].post(f"/request/accept/{req}")
        assert request_row(app, req)["request_status"] == "pending"

    def test_missing_request_404(self, people):
        clients, _ = people
        for action in ("accept", "reject", "cancel"):
            assert clients["owner"].post(f"/request/{action}/999999").status_code == 404

    @pytest.mark.parametrize("action", ["accept", "reject", "cancel"])
    def test_get_not_allowed(self, app, people, listing, action):
        clients, ids = people
        req = make_request(app, listing, ids["alice"], ids["owner"])
        assert clients["owner"].get(f"/request/{action}/{req}").status_code == 405

    def test_accept_is_atomic(self, app, people, listing, monkeypatch):
        """If writing history fails, neither the request nor the resource may change."""
        clients, ids = people
        req = make_request(app, listing, ids["alice"], ids["owner"])

        def broken_history(*args, **kwargs):
            raise RuntimeError("simulated failure")

        monkeypatch.setattr(request_model, "add_history", broken_history)
        with app.test_request_context():
            from flask import g
            g.user = {"user_id": ids["owner"], "role": "student"}
            with pytest.raises(RuntimeError):
                request_service.accept_request(g.user, req)
        assert request_row(app, req)["request_status"] == "pending"
        assert resource_status(app, listing) == "available"


# =====================================================================
# Cancel (requester)
# =====================================================================
class TestCancel:
    def test_requester_cancels_pending(self, app, people, listing):
        clients, ids = people
        send(clients["alice"], listing)
        req = new_request_id(app, listing, ids["alice"])
        resp = clients["alice"].post(f"/request/cancel/{req}")
        assert resp.status_code == 302 and resp.headers["Location"].endswith("/requests/my")
        assert request_row(app, req)["request_status"] == "cancelled"
        assert [h["new_status"] for h in history(app, req)] == ["pending", "cancelled"]
        assert history(app, req)[-1]["changed_by"] == ids["alice"]

    @pytest.mark.parametrize("who", ["bob", "owner"])
    def test_others_cannot_cancel(self, app, people, listing, who):
        clients, ids = people
        req = make_request(app, listing, ids["alice"], ids["owner"])
        assert clients[who].post(f"/request/cancel/{req}").status_code == 403
        assert request_row(app, req)["request_status"] == "pending"

    @pytest.mark.parametrize("status", ["accepted", "rejected", "cancelled"])
    def test_only_pending_can_be_cancelled(self, app, people, listing, status):
        clients, ids = people
        req = make_request(app, listing, ids["alice"], ids["owner"], status=status)
        resp = clients["alice"].post(f"/request/cancel/{req}", follow_redirects=True)
        assert "Only pending requests can be cancelled." in html(resp)
        assert request_row(app, req)["request_status"] == status


# =====================================================================
# Pages
# =====================================================================
class TestPages:
    @pytest.mark.parametrize("path", ["/requests/my", "/requests/incoming"])
    def test_guest_redirected(self, client, path):
        resp = client.get(path)
        assert resp.status_code == 302 and "/login" in resp.headers["Location"]

    @pytest.mark.parametrize("path", ["/requests/my", "/requests/incoming"])
    def test_admin_forbidden(self, people, path):
        clients, _ = people
        assert clients["admin"].get(path).status_code == 403

    def test_empty_states(self, people):
        clients, _ = people
        assert "You have not requested anything yet" in html(clients["alice"].get("/requests/my"))
        assert "No requests yet" in html(clients["alice"].get("/requests/incoming"))

    def test_my_requests_lists_only_own(self, app, people, listing):
        clients, ids = people
        make_request(app, listing, ids["alice"], ids["owner"], message="alice-msg")
        make_request(app, listing, ids["bob"], ids["owner"], message="bob-msg")
        body = html(clients["alice"].get("/requests/my"))
        assert "alice-msg" in body and "bob-msg" not in body
        assert "Engineering Mathematics" in body and "Test Student" in body  # resource + owner
        assert "Cancel request" in body

    def test_incoming_lists_only_own_listings(self, app, people, listing):
        clients, ids = people
        other_listing = make_resource(app, ids["bob"], title="Bob's Calculator")
        make_request(app, listing, ids["alice"], ids["owner"], message="for-owner")
        make_request(app, other_listing, ids["alice"], ids["bob"], message="for-bob")
        body = html(clients["owner"].get("/requests/incoming"))
        assert "for-owner" in body and "for-bob" not in body
        assert "Accept" in body and "Reject" in body
        assert "Semester 3" in body and "CSE" in body  # requester details

    def test_contact_details_only_after_acceptance(self, app, people, listing):
        clients, ids = people
        req = make_request(app, listing, ids["alice"], ids["owner"])
        assert "alice@college.edu" not in html(clients["owner"].get("/requests/incoming"))
        assert "owner@college.edu" not in html(clients["alice"].get("/requests/my"))
        clients["owner"].post(f"/request/accept/{req}")
        assert "alice@college.edu" in html(clients["owner"].get("/requests/incoming"))
        mine = html(clients["alice"].get("/requests/my"))
        assert "owner@college.edu" in mine and "Accepted!" in mine and "Cancel request" not in mine

    def test_exchange_offer_and_return_date_shown_to_owner(self, app, people):
        clients, ids = people
        ex = make_resource(app, ids["owner"], transaction_type="exchange", price=None, exchange_requirement="Any")
        bo = make_resource(app, ids["owner"], transaction_type="borrow", price=None, borrowing_duration=30)
        send(clients["alice"], ex, offered_resource_description="My spare drafter")
        send(clients["alice"], bo, requested_return_date=(TODAY + timedelta(days=9)).strftime("%Y-%m-%d"))
        body = html(clients["owner"].get("/requests/incoming"))
        assert "My spare drafter" in body
        assert (TODAY + timedelta(days=9)).strftime("%d %b %Y") in body

    def test_status_filter(self, app, people, listing):
        clients, ids = people
        make_request(app, listing, ids["alice"], ids["owner"], message="still-pending")
        other = make_resource(app, ids["owner"], title="Second")
        make_request(app, other, ids["bob"], ids["owner"], status="rejected", message="was-rejected")
        pending = html(clients["owner"].get("/requests/incoming?status=pending"))
        assert "still-pending" in pending and "was-rejected" not in pending
        rejected = html(clients["owner"].get("/requests/incoming?status=rejected"))
        assert "was-rejected" in rejected and "still-pending" not in rejected
        everything = html(clients["owner"].get("/requests/incoming?status=bogus"))
        assert "still-pending" in everything and "was-rejected" in everything

    def test_history_displayed(self, app, people, listing):
        clients, ids = people
        send(clients["alice"], listing)
        req = new_request_id(app, listing, ids["alice"])
        clients["owner"].post(f"/request/accept/{req}")
        body = html(clients["alice"].get("/requests/my"))
        assert "Status history (2)" in body and "Accepted by owner" in body

    def test_navigation_links_and_pending_badge(self, app, people, listing):
        clients, ids = people
        make_request(app, listing, ids["alice"], ids["owner"])
        body = html(clients["owner"].get("/"))
        assert 'href="/requests/incoming"' in body and 'href="/requests/my"' in body
        assert 'aria-label="1 pending"' in body

    def test_my_listings_links_to_pending_requests(self, app, people, listing):
        clients, ids = people
        make_request(app, listing, ids["alice"], ids["owner"])
        assert 'href="/requests/incoming?status=pending"' in html(clients["owner"].get("/dashboard/listings"))

    def test_full_lifecycle_history(self, app, people, listing):
        clients, ids = people
        send(clients["alice"], listing)
        send(clients["bob"], listing)
        a, b = new_request_id(app, listing, ids["alice"]), new_request_id(app, listing, ids["bob"])
        clients["owner"].post(f"/request/reject/{a}")
        clients["bob"].post(f"/request/cancel/{b}")
        send(clients["alice"], listing)
        c = new_request_id(app, listing, ids["alice"])
        clients["owner"].post(f"/request/accept/{c}")
        assert [h["new_status"] for h in history(app, a)] == ["pending", "rejected"]
        assert [h["new_status"] for h in history(app, b)] == ["pending", "cancelled"]
        assert [h["new_status"] for h in history(app, c)] == ["pending", "accepted"]
        assert scalar(app, "SELECT COUNT(*) FROM request_status_history") == 6
        assert resource_status(app, listing) == "reserved"


# =====================================================================
# CSRF
# =====================================================================
class TestCsrf:
    @staticmethod
    def _login(client, email):
        token = re.search(r'name="csrf_token" value="([^"]+)"', html(client.get("/login"))).group(1)
        assert client.post("/login", data={"identifier": email, "password": "Passw0rd123",
                                           "csrf_token": token}).status_code == 302

    def test_create_without_token_rejected(self, csrf_app, app, people, listing):
        client = csrf_app.test_client()
        self._login(client, "alice@college.edu")
        assert client.post(f"/request/create/{listing}", data={}).status_code == 400
        assert scalar(app, "SELECT COUNT(*) FROM requests") == 0

    def test_create_with_token_from_page_works(self, csrf_app, app, people, listing):
        client = csrf_app.test_client()
        self._login(client, "alice@college.edu")
        page = html(client.get(f"/resource/{listing}"))
        token = re.search(r'action="/request/create/\d+"[^>]*>\s*<input type="hidden" name="csrf_token" value="([^"]+)"',
                          page).group(1)
        assert client.post(f"/request/create/{listing}", data={"csrf_token": token}).status_code == 302

    @pytest.mark.parametrize("action, who", [("accept", "owner"), ("reject", "owner"), ("cancel", "alice")])
    def test_actions_without_token_rejected(self, csrf_app, app, people, listing, action, who):
        _, ids = people
        req = make_request(app, listing, ids["alice"], ids["owner"])
        client = csrf_app.test_client()
        self._login(client, f"{who}@college.edu")
        assert client.post(f"/request/{action}/{req}").status_code == 400
        assert request_row(app, req)["request_status"] == "pending"


# =====================================================================
# Migration 001 (requested_return_date)
# =====================================================================
class TestMigration:
    def test_migrate_db_is_idempotent_and_restores_column(self, app):
        runner = app.test_cli_runner()
        result = runner.invoke(args=["migrate-db"])
        assert result.exit_code == 0 and "already up to date" in result.output
        try:
            with app.app_context():  # simulate a database created before Phase 4 (test DB only)
                assert db.query_scalar("SELECT DATABASE()") == "educycle_test"
                db.execute("ALTER TABLE requests DROP CHECK chk_requests_borrow_return_date, "
                           "DROP COLUMN requested_return_date")
            check = runner.invoke(args=["check-db"])
            assert check.exit_code != 0 and "001_requests_return_date" in check.output
            result = runner.invoke(args=["migrate-db"])
            assert result.exit_code == 0 and "Applied 001_requests_return_date" in result.output
        finally:
            with app.app_context():
                exists = db.query_scalar(
                    "SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = DATABASE() "
                    "AND table_name = 'requests' AND column_name = 'requested_return_date'")
                if not exists:  # never leave the test DB broken
                    from utils.migrations import MIGRATIONS_DIR
                    db.run_sql_file(os.path.join(MIGRATIONS_DIR, "001_requests_return_date.sql"))
        check = runner.invoke(args=["check-db"])
        assert check.exit_code == 0 and "Database looks good." in check.output

    def test_borrow_request_without_date_rejected_by_database(self, app, people, listing):
        _, ids = people
        import pymysql
        rid = make_resource(app, ids["owner"], transaction_type="borrow", price=None, borrowing_duration=7)
        with app.app_context(), pytest.raises(pymysql.MySQLError, match="chk_requests_borrow_return_date"):
            db.execute("INSERT INTO requests (resource_id, requester_id, owner_id, request_type) "
                       "VALUES (%s, %s, %s, 'borrow')", (rid, ids["alice"], ids["owner"]))
