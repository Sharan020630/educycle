"""Phase 5 and 6 tests: transactions, dashboard, transaction history, notifications."""
import re
from datetime import date, timedelta

import pytest

from models import transaction as transaction_model
from services import transaction_service
from tests.conftest import login_as, make_request, make_resource
from utils import db

TODAY = date.today()
RESOURCE_FIELDS = {
    "sell": {"price": 450},
    "borrow": {"price": None, "borrowing_duration": 30},
    "exchange": {"price": None, "exchange_requirement": "Physics textbook"},
    "donate": {"price": None, "donation_availability": "Weekdays"},
}
REQUEST_FIELDS = {
    "sell": {},
    "borrow": {"requested_return_date": (TODAY + timedelta(days=12)).isoformat()},
    "exchange": {"offered_resource_description": "Drafter set with case"},
    "donate": {},
}
CONFIRM_ROUTE = {"sell": "complete", "exchange": "complete", "donate": "complete", "borrow": "confirm-return"}


def html(resp):
    return resp.get_data(as_text=True)


def q1(app, sql, params=()):
    with app.app_context():
        return db.query_one(sql, params)


def scalar(app, sql, params=()):
    with app.app_context():
        return db.query_scalar(sql, params)


def txn_row(app, txn_id):
    return q1(app, "SELECT * FROM transactions WHERE transaction_id = %s", (txn_id,))


def resource_status(app, rid):
    return scalar(app, "SELECT availability_status FROM resources WHERE resource_id = %s", (rid,))


def request_status(app, req_id):
    return scalar(app, "SELECT request_status FROM requests WHERE request_id = %s", (req_id,))


def txn_history(app, txn_id):
    with app.app_context():
        return [r["action"] for r in db.query_all(
            "SELECT action FROM transaction_status_history WHERE transaction_id = %s ORDER BY history_id", (txn_id,))]


def notifications_for(app, user_id):
    with app.app_context():
        return list(db.query_all("SELECT * FROM notifications WHERE user_id = %s ORDER BY notification_id", (user_id,)))


@pytest.fixture()
def people(app):
    clients = {name: app.test_client() for name in ("owner", "alice", "bob", "admin")}
    ids = {
        "owner": login_as(clients["owner"], app, "owner@college.edu"),
        "alice": login_as(clients["alice"], app, "alice@college.edu"),
        "bob": login_as(clients["bob"], app, "bob@college.edu"),
        "admin": login_as(clients["admin"], app, "admin@college.edu", role="admin"),
    }
    return clients, ids


def start(app, people, kind="sell", requester="alice"):
    """Owner lists, requester requests through the app, owner accepts. Returns (rid, req_id, txn_id)."""
    clients, ids = people
    rid = make_resource(app, ids["owner"], title=f"{kind.title()} Item", transaction_type=kind, **RESOURCE_FIELDS[kind])
    assert clients[requester].post(f"/request/create/{rid}", data=REQUEST_FIELDS[kind]).status_code == 302
    req_id = scalar(app, "SELECT MAX(request_id) FROM requests WHERE resource_id = %s", (rid,))
    resp = clients["owner"].post(f"/request/accept/{req_id}")
    txn_id = int(re.search(r"/transaction/(\d+)$", resp.headers["Location"]).group(1))
    return rid, req_id, txn_id


def confirm(client, kind, txn_id):
    return client.post(f"/transaction/{CONFIRM_ROUTE[kind]}/{txn_id}")


# =====================================================================
# Transaction creation
# =====================================================================
class TestCreation:
    @pytest.mark.parametrize("kind", ["sell", "borrow", "exchange", "donate"])
    def test_accept_creates_transaction(self, app, people, kind):
        _, ids = people
        rid, req_id, txn_id = start(app, people, kind)
        t = txn_row(app, txn_id)
        assert t["request_id"] == req_id and t["resource_id"] == rid
        assert t["owner_id"] == ids["owner"] and t["requester_id"] == ids["alice"]
        assert t["transaction_type"] == kind and t["transaction_status"] == "in_progress"
        assert t["owner_confirmed_at"] is None and t["requester_confirmed_at"] is None
        assert txn_history(app, txn_id) == ["created"]
        assert request_status(app, req_id) == "accepted"
        assert resource_status(app, rid) == ("lent" if kind == "borrow" else "reserved")

    def test_sell_snapshots_price_and_borrow_keeps_return_date(self, app, people):
        _, _, sell_txn = start(app, people, "sell")
        assert txn_row(app, sell_txn)["agreed_price"] == 450
        _, _, borrow_txn = start(app, people, "borrow")
        assert txn_row(app, borrow_txn)["expected_return_date"] == TODAY + timedelta(days=12)

    def test_exchange_offer_preserved_on_transaction_page(self, app, people):
        clients, _ = people
        _, _, txn_id = start(app, people, "exchange")
        for who in ("owner", "alice"):
            assert "Drafter set with case" in html(clients[who].get(f"/transaction/{txn_id}"))

    def test_no_duplicate_transaction_for_a_request(self, app, people):
        clients, ids = people
        _, req_id, txn_id = start(app, people)
        clients["owner"].post(f"/request/accept/{req_id}")  # second accept is refused
        with app.test_request_context():
            transaction_service.ensure_transactions_for_user({"user_id": ids["owner"]})
        assert scalar(app, "SELECT COUNT(*) FROM transactions WHERE request_id = %s", (req_id,)) == 1

    def test_database_rejects_second_transaction(self, app, people):
        import pymysql
        _, req_id, txn_id = start(app, people)
        t = txn_row(app, txn_id)
        with app.app_context(), pytest.raises(pymysql.err.IntegrityError):
            db.execute("INSERT INTO transactions (request_id, resource_id, requester_id, owner_id, transaction_type) "
                       "VALUES (%s, %s, %s, %s, 'sell')", (req_id, t["resource_id"], t["requester_id"], t["owner_id"]))

    def test_request_accepted_before_phase5_gets_a_transaction(self, app, people):
        """An 'accepted' request with no transaction (as Phase 4 left them) is handled safely."""
        clients, ids = people
        rid = make_resource(app, ids["owner"], availability_status="reserved")
        req_id = make_request(app, rid, ids["alice"], ids["owner"], status="accepted")
        assert scalar(app, "SELECT COUNT(*) FROM transactions") == 0
        body = html(clients["alice"].get("/transactions"))
        txn_id = scalar(app, "SELECT transaction_id FROM transactions WHERE request_id = %s", (req_id,))
        assert txn_id and "Engineering Mathematics" in body
        assert txn_history(app, txn_id) == ["created"]
        clients["owner"].get("/transactions")  # visiting again never duplicates
        assert scalar(app, "SELECT COUNT(*) FROM transactions WHERE request_id = %s", (req_id,)) == 1
        confirm(clients["owner"], "sell", txn_id)
        confirm(clients["alice"], "sell", txn_id)
        assert txn_row(app, txn_id)["transaction_status"] == "completed"
        assert resource_status(app, rid) == "unavailable"

    def test_accept_rolls_back_if_transaction_creation_fails(self, app, people, monkeypatch):
        clients, ids = people
        rid = make_resource(app, ids["owner"])
        req_id = make_request(app, rid, ids["alice"], ids["owner"])

        def boom(*args, **kwargs):
            raise RuntimeError("simulated failure")

        monkeypatch.setattr(transaction_model, "insert", boom)
        with pytest.raises(RuntimeError):
            clients["owner"].post(f"/request/accept/{req_id}")
        assert request_status(app, req_id) == "pending"
        assert resource_status(app, rid) == "available"
        assert scalar(app, "SELECT COUNT(*) FROM transactions") == 0
        assert scalar(app, "SELECT COUNT(*) FROM notifications WHERE notification_type='request_accepted'") == 0


# =====================================================================
# Completion workflows
# =====================================================================
class TestWorkflows:
    @pytest.mark.parametrize("kind", ["sell", "exchange", "donate"])
    @pytest.mark.parametrize("first", ["owner", "alice"])
    def test_handover_needs_both_confirmations(self, app, people, kind, first):
        clients, _ = people
        rid, req_id, txn_id = start(app, people, kind)
        second = "alice" if first == "owner" else "owner"

        resp = confirm(clients[first], kind, txn_id)
        assert resp.status_code == 302
        t = txn_row(app, txn_id)
        assert t["transaction_status"] == "in_progress"
        assert (t["owner_confirmed_at"] is not None) == (first == "owner")
        assert (t["requester_confirmed_at"] is not None) == (first == "alice")
        assert resource_status(app, rid) == "reserved"

        confirm(clients[second], kind, txn_id)
        t = txn_row(app, txn_id)
        assert t["transaction_status"] == "completed" and t["completed_at"] is not None
        assert t["owner_confirmed_at"] and t["requester_confirmed_at"]
        assert resource_status(app, rid) == "unavailable"
        assert request_status(app, req_id) == "completed"
        expected_first = "owner_confirmed" if first == "owner" else "requester_confirmed"
        expected_second = "requester_confirmed" if first == "owner" else "owner_confirmed"
        assert txn_history(app, txn_id) == ["created", expected_first, expected_second, "completed"]

    def test_borrow_return_flow(self, app, people):
        clients, ids = people
        rid, req_id, txn_id = start(app, people, "borrow")
        assert resource_status(app, rid) == "lent"

        confirm(clients["alice"], "borrow", txn_id)  # borrower: "I returned it"
        t = txn_row(app, txn_id)
        assert t["transaction_status"] == "return_pending"
        assert t["return_marked_at"] is not None and t["requester_confirmed_at"] is not None
        assert resource_status(app, rid) == "lent"

        confirm(clients["owner"], "borrow", txn_id)  # owner: "I received it back"
        t = txn_row(app, txn_id)
        assert t["transaction_status"] == "completed"
        assert resource_status(app, rid) == "available"  # can be lent again
        assert request_status(app, req_id) == "completed"
        assert txn_history(app, txn_id) == ["created", "return_marked", "return_received", "completed"]

        # The same student can borrow it again later (the old request is no longer active)
        assert clients["alice"].post(f"/request/create/{rid}", data=REQUEST_FIELDS["borrow"]).status_code == 302
        assert scalar(app, "SELECT COUNT(*) FROM requests WHERE resource_id=%s AND request_status='pending'", (rid,)) == 1

    def test_borrow_owner_may_confirm_first(self, app, people):
        clients, _ = people
        rid, _, txn_id = start(app, people, "borrow")
        confirm(clients["owner"], "borrow", txn_id)
        assert txn_row(app, txn_id)["transaction_status"] == "in_progress"
        confirm(clients["alice"], "borrow", txn_id)
        assert txn_row(app, txn_id)["transaction_status"] == "completed"
        assert resource_status(app, rid) == "available"

    def test_other_pending_requests_declined_when_item_gone(self, app, people):
        clients, ids = people
        rid = make_resource(app, ids["owner"], title="Popular Book")
        clients["alice"].post(f"/request/create/{rid}")
        clients["bob"].post(f"/request/create/{rid}")
        alice_req = scalar(app, "SELECT request_id FROM requests WHERE requester_id=%s", (ids["alice"],))
        bob_req = scalar(app, "SELECT request_id FROM requests WHERE requester_id=%s", (ids["bob"],))
        txn_id = int(re.search(r"(\d+)$", clients["owner"].post(f"/request/accept/{alice_req}").headers["Location"]).group(1))
        assert request_status(app, bob_req) == "pending"  # kept while the deal is in progress
        confirm(clients["owner"], "sell", txn_id)
        confirm(clients["alice"], "sell", txn_id)
        assert request_status(app, bob_req) == "rejected"
        note = scalar(app, "SELECT note FROM request_status_history WHERE request_id=%s ORDER BY history_id DESC LIMIT 1",
                      (bob_req,))
        assert "no longer available" in note
        assert any("no longer available" in n["message"] for n in notifications_for(app, ids["bob"]))

    def test_other_pending_requests_kept_after_borrow(self, app, people):
        clients, ids = people
        rid = make_resource(app, ids["owner"], transaction_type="borrow", price=None, borrowing_duration=30)
        clients["alice"].post(f"/request/create/{rid}", data=REQUEST_FIELDS["borrow"])
        clients["bob"].post(f"/request/create/{rid}", data=REQUEST_FIELDS["borrow"])
        alice_req = scalar(app, "SELECT request_id FROM requests WHERE requester_id=%s", (ids["alice"],))
        bob_req = scalar(app, "SELECT request_id FROM requests WHERE requester_id=%s", (ids["bob"],))
        txn_id = int(re.search(r"(\d+)$", clients["owner"].post(f"/request/accept/{alice_req}").headers["Location"]).group(1))
        confirm(clients["alice"], "borrow", txn_id)
        confirm(clients["owner"], "borrow", txn_id)
        assert request_status(app, bob_req) == "pending"
        clients["owner"].post(f"/request/accept/{bob_req}")  # now lendable to Bob
        assert request_status(app, bob_req) == "accepted" and resource_status(app, rid) == "lent"

    def test_repeated_confirmation_refused(self, app, people):
        clients, _ = people
        _, _, txn_id = start(app, people)
        confirm(clients["owner"], "sell", txn_id)
        first_time = txn_row(app, txn_id)["owner_confirmed_at"]
        resp = clients["owner"].post(f"/transaction/complete/{txn_id}", follow_redirects=True)
        assert "already confirmed" in html(resp)
        assert txn_row(app, txn_id)["owner_confirmed_at"] == first_time
        assert txn_history(app, txn_id) == ["created", "owner_confirmed"]

    def test_completed_transaction_cannot_be_confirmed_again(self, app, people):
        clients, _ = people
        _, _, txn_id = start(app, people)
        confirm(clients["owner"], "sell", txn_id)
        confirm(clients["alice"], "sell", txn_id)
        resp = clients["alice"].post(f"/transaction/complete/{txn_id}", follow_redirects=True)
        assert "already completed" in html(resp)
        assert txn_history(app, txn_id).count("completed") == 1

    @pytest.mark.parametrize("kind, wrong", [("sell", "confirm-return"), ("borrow", "complete")])
    def test_wrong_confirmation_route_refused(self, app, people, kind, wrong):
        clients, _ = people
        _, _, txn_id = start(app, people, kind)
        resp = clients["owner"].post(f"/transaction/{wrong}/{txn_id}", follow_redirects=True)
        assert "does not apply" in html(resp)
        assert txn_row(app, txn_id)["owner_confirmed_at"] is None

    def test_cancel_before_confirmation(self, app, people):
        clients, ids = people
        rid, req_id, txn_id = start(app, people)
        assert clients["alice"].post(f"/transaction/cancel/{txn_id}").status_code == 302
        t = txn_row(app, txn_id)
        assert t["transaction_status"] == "cancelled" and t["cancelled_by"] == ids["alice"]
        assert request_status(app, req_id) == "cancelled"
        assert resource_status(app, rid) == "available"
        assert any(n["notification_type"] == "transaction_cancelled" for n in notifications_for(app, ids["owner"]))

    def test_cancel_refused_after_a_confirmation(self, app, people):
        clients, _ = people
        rid, _, txn_id = start(app, people)
        confirm(clients["owner"], "sell", txn_id)
        resp = clients["alice"].post(f"/transaction/cancel/{txn_id}", follow_redirects=True)
        assert "can no longer be cancelled" in html(resp)
        assert txn_row(app, txn_id)["transaction_status"] == "in_progress"
        assert resource_status(app, rid) == "reserved"

    def test_confirm_is_atomic(self, app, people, monkeypatch):
        clients, _ = people
        rid, _, txn_id = start(app, people)
        confirm(clients["owner"], "sell", txn_id)

        def boom(*args, **kwargs):
            raise RuntimeError("simulated failure")

        from services import notification_service
        monkeypatch.setattr(notification_service, "transaction_completed", boom)
        with pytest.raises(RuntimeError):
            confirm(clients["alice"], "sell", txn_id)
        t = txn_row(app, txn_id)
        assert t["transaction_status"] == "in_progress" and t["requester_confirmed_at"] is None
        assert resource_status(app, rid) == "reserved"
        assert "completed" not in txn_history(app, txn_id)


# =====================================================================
# Access control
# =====================================================================
class TestTransactionAccess:
    def test_parties_can_view(self, app, people):
        clients, _ = people
        _, _, txn_id = start(app, people)
        for who in ("owner", "alice"):
            resp = clients[who].get(f"/transaction/{txn_id}")
            assert resp.status_code == 200 and "Sell Item" in html(resp)

    def test_other_student_cannot_view_or_act(self, app, people):
        clients, _ = people
        _, _, txn_id = start(app, people)
        assert clients["bob"].get(f"/transaction/{txn_id}").status_code == 403
        for action in ("complete", "confirm-return", "cancel"):
            assert clients["bob"].post(f"/transaction/{action}/{txn_id}").status_code == 403
        t = txn_row(app, txn_id)
        assert t["owner_confirmed_at"] is None and t["transaction_status"] == "in_progress"

    def test_guest_and_admin_blocked(self, app, people, client):
        clients, _ = people
        _, _, txn_id = start(app, people)
        assert client.get(f"/transaction/{txn_id}").status_code == 302
        assert client.post(f"/transaction/complete/{txn_id}").status_code == 302
        assert clients["admin"].get(f"/transaction/{txn_id}").status_code == 403
        assert clients["admin"].post(f"/transaction/complete/{txn_id}").status_code == 403

    def test_missing_transaction_404(self, people):
        clients, _ = people
        assert clients["alice"].get("/transaction/999999").status_code == 404
        assert clients["alice"].post("/transaction/complete/999999").status_code == 404

    @pytest.mark.parametrize("action", ["complete", "confirm-return", "cancel"])
    def test_get_not_allowed(self, app, people, action):
        clients, _ = people
        _, _, txn_id = start(app, people)
        assert clients["owner"].get(f"/transaction/{action}/{txn_id}").status_code == 405

    def test_contact_details_only_while_active(self, app, people):
        clients, _ = people
        _, _, txn_id = start(app, people)
        assert "alice@college.edu" in html(clients["owner"].get(f"/transaction/{txn_id}"))
        assert "owner@college.edu" in html(clients["alice"].get(f"/transaction/{txn_id}"))


# =====================================================================
# Transaction history page
# =====================================================================
class TestTransactionHistoryPage:
    def test_lists_only_own_transactions(self, app, people):
        clients, ids = people
        start(app, people, "sell", requester="alice")
        other = make_resource(app, ids["bob"], title="Bob Only Item")
        req = make_request(app, other, ids["owner"], ids["bob"])
        clients["bob"].post(f"/request/accept/{req}")
        alice = html(clients["alice"].get("/transactions"))
        assert "Sell Item" in alice and "Bob Only Item" not in alice
        bob = html(clients["bob"].get("/transactions"))
        assert "Bob Only Item" in bob and "Sell Item" not in bob

    def test_shows_required_columns(self, app, people):
        clients, _ = people
        _, _, txn_id = start(app, people, "donate")
        body = html(clients["alice"].get("/transactions"))
        assert "Donate Item" in body and "Donate" in body and "Test Student" in body
        assert "In Progress" in body and f'href="/transaction/{txn_id}"' in body
        assert TODAY.strftime("%d %b %Y") in body

    def test_status_filter(self, app, people):
        clients, _ = people
        _, _, done = start(app, people, "sell")
        confirm(clients["owner"], "sell", done)
        confirm(clients["alice"], "sell", done)
        start(app, people, "donate")
        completed = html(clients["alice"].get("/transactions?status=completed"))
        assert "Sell Item" in completed and "Donate Item" not in completed
        active = html(clients["alice"].get("/transactions?status=active"))
        assert "Donate Item" in active and "Sell Item" not in active

    def test_empty_state_and_access(self, app, people, client):
        clients, _ = people
        assert "No transactions yet" in html(clients["bob"].get("/transactions"))
        assert client.get("/transactions").status_code == 302
        assert clients["admin"].get("/transactions").status_code == 403

    def test_request_pages_link_to_transaction(self, app, people):
        clients, _ = people
        _, _, txn_id = start(app, people)
        assert f'href="/transaction/{txn_id}"' in html(clients["alice"].get("/requests/my"))
        assert f'href="/transaction/{txn_id}"' in html(clients["owner"].get("/requests/incoming"))


# =====================================================================
# Dashboard
# =====================================================================
class TestDashboard:
    def test_requires_student(self, app, people, client):
        clients, _ = people
        assert client.get("/dashboard").status_code == 302
        assert clients["admin"].get("/dashboard").status_code == 403

    def test_login_lands_on_dashboard(self, app):
        c = app.test_client()
        from tests.conftest import create_user_direct, login
        create_user_direct(app, "land@college.edu")
        assert login(c, identifier="land@college.edu").headers["Location"].endswith("/dashboard")

    def test_empty_dashboard(self, people):
        clients, _ = people
        body = html(clients["bob"].get("/dashboard"))
        assert "Welcome back, Test Student!" in body and "No activity yet" in body
        assert re.findall(r'ec-stat-card-value">(\d+)<', body) == ["0"] * 6

    def test_statistics_come_from_database(self, app, people):
        clients, ids = people
        make_resource(app, ids["owner"], title="A")                                   # available
        make_resource(app, ids["owner"], title="B", availability_status="unavailable")
        make_resource(app, ids["owner"], title="Removed", is_active=0, deactivated_reason="Removed by owner")
        incoming_rid = make_resource(app, ids["owner"], title="Wanted")
        make_request(app, incoming_rid, ids["alice"], ids["owner"])                  # pending incoming
        bob_rid = make_resource(app, ids["bob"], title="Bob's")
        make_request(app, bob_rid, ids["owner"], ids["bob"])                         # pending outgoing
        _, _, active_txn = start(app, people, "donate")                               # active (+1 listing, reserved)
        _, _, done_txn = start(app, people, "sell", requester="bob")                  # completed (+1 listing)
        confirm(clients["owner"], "sell", done_txn)
        confirm(clients["bob"], "sell", done_txn)

        body = html(clients["owner"].get("/dashboard"))
        values = [int(v) for v in re.findall(r'ec-stat-card-value">(\d+)<', body)]
        # listed, available, incoming pending, outgoing pending, active txns, completed txns
        assert values == [5, 2, 1, 1, 1, 1]

    def test_recent_activity(self, app, people):
        clients, _ = people
        _, _, txn_id = start(app, people, "sell")
        confirm(clients["owner"], "sell", txn_id)
        body = html(clients["owner"].get("/dashboard"))
        assert "Owner confirmed the handover" in body
        assert "Request accepted; transaction started" in body
        assert "Listed a resource" in body and "Sell Item" in body
        assert f'href="/transaction/{txn_id}"' in body

    def test_completion_shown_once_in_activity(self, app, people):
        clients, _ = people
        _, _, txn_id = start(app, people, "sell")
        confirm(clients["owner"], "sell", txn_id)
        confirm(clients["alice"], "sell", txn_id)
        body = html(clients["owner"].get("/dashboard"))
        assert body.count("Both students confirmed") == 1
        assert "Transaction completed" not in body  # the mirrored request-history entry is not repeated

    def test_quick_links_present(self, people):
        clients, _ = people
        body = html(clients["alice"].get("/dashboard"))
        for path in ("/resource/add", "/dashboard/listings", "/resources", "/requests/incoming",
                     "/requests/my", "/transactions"):
            assert f'href="{path}"' in body

    def test_dashboard_in_navigation(self, people):
        clients, _ = people
        assert 'href="/dashboard"' in html(clients["alice"].get("/"))


# =====================================================================
# Notifications
# =====================================================================
class TestNotifications:
    def test_events_create_notifications(self, app, people):
        clients, ids = people
        rid = make_resource(app, ids["owner"], title="Notify Book")
        clients["alice"].post(f"/request/create/{rid}")
        assert [n["notification_type"] for n in notifications_for(app, ids["owner"])] == ["request_new"]

        req_id = scalar(app, "SELECT request_id FROM requests WHERE resource_id = %s", (rid,))
        resp = clients["owner"].post(f"/request/accept/{req_id}")
        txn_id = int(re.search(r"(\d+)$", resp.headers["Location"]).group(1))
        alice_types = [n["notification_type"] for n in notifications_for(app, ids["alice"])]
        assert alice_types == ["request_accepted"]

        confirm(clients["owner"], "sell", txn_id)
        alice = notifications_for(app, ids["alice"])
        assert alice[-1]["notification_type"] == "transaction_confirmed"
        assert "Your confirmation is needed" in alice[-1]["message"]
        assert alice[-1]["related_transaction_id"] == txn_id

        confirm(clients["alice"], "sell", txn_id)
        assert notifications_for(app, ids["owner"])[-1]["notification_type"] == "transaction_completed"
        assert notifications_for(app, ids["alice"])[-1]["notification_type"] == "transaction_completed"

    def test_reject_and_cancel_notify(self, app, people):
        clients, ids = people
        rid = make_resource(app, ids["owner"])
        clients["alice"].post(f"/request/create/{rid}")
        clients["bob"].post(f"/request/create/{rid}")
        a = scalar(app, "SELECT request_id FROM requests WHERE requester_id=%s", (ids["alice"],))
        b = scalar(app, "SELECT request_id FROM requests WHERE requester_id=%s", (ids["bob"],))
        clients["owner"].post(f"/request/reject/{a}")
        clients["bob"].post(f"/request/cancel/{b}")
        assert notifications_for(app, ids["alice"])[-1]["notification_type"] == "request_rejected"
        assert notifications_for(app, ids["owner"])[-1]["notification_type"] == "request_cancelled"

    def test_borrow_return_notifies_owner(self, app, people):
        clients, ids = people
        _, _, txn_id = start(app, people, "borrow")
        confirm(clients["alice"], "borrow", txn_id)
        last = notifications_for(app, ids["owner"])[-1]
        assert last["notification_type"] == "return_marked" and "return of" in last["message"]

    def test_list_unread_count_and_mark_read(self, app, people):
        clients, ids = people
        rid = make_resource(app, ids["owner"], title="Count Me")
        clients["alice"].post(f"/request/create/{rid}")
        home = html(clients["owner"].get("/"))
        assert re.search(r'Notifications, 1 unread', home)
        page = html(clients["owner"].get("/notifications"))
        assert "wants to buy" in page and "1 unread" in page
        note = notifications_for(app, ids["owner"])[0]
        resp = clients["owner"].post(f"/notifications/read/{note['notification_id']}")
        assert resp.status_code == 302
        assert notifications_for(app, ids["owner"])[0]["is_read"] == 1
        assert "Notifications, 1 unread" not in html(clients["owner"].get("/"))

    def test_open_marks_read_and_follows_link(self, app, people):
        clients, ids = people
        _, _, txn_id = start(app, people)
        note = notifications_for(app, ids["alice"])[-1]
        resp = clients["alice"].post(f"/notifications/read/{note['notification_id']}", data={"open": "1"})
        assert resp.headers["Location"].endswith(f"/transaction/{txn_id}")
        request_note = notifications_for(app, ids["owner"])[0]  # request_new
        resp = clients["owner"].post(f"/notifications/read/{request_note['notification_id']}", data={"open": "1"})
        assert "/requests/incoming#req-" in resp.headers["Location"]

    def test_mark_all_read(self, app, people):
        clients, ids = people
        for title in ("One", "Two"):
            rid = make_resource(app, ids["owner"], title=title)
            clients["alice"].post(f"/request/create/{rid}")
        clients["owner"].post("/notifications/read-all")
        assert scalar(app, "SELECT COUNT(*) FROM notifications WHERE user_id=%s AND is_read=0", (ids["owner"],)) == 0
        assert "No unread notifications" in html(clients["owner"].get("/notifications?filter=unread"))

    def test_cannot_read_someone_elses_notification(self, app, people):
        clients, ids = people
        rid = make_resource(app, ids["owner"])
        clients["alice"].post(f"/request/create/{rid}")
        note = notifications_for(app, ids["owner"])[0]
        assert clients["bob"].post(f"/notifications/read/{note['notification_id']}").status_code == 404
        assert notifications_for(app, ids["owner"])[0]["is_read"] == 0
        assert clients["bob"].post("/notifications/read-all").status_code == 302
        assert notifications_for(app, ids["owner"])[0]["is_read"] == 0
        assert "wants to buy" not in html(clients["bob"].get("/notifications"))

    def test_guest_blocked_and_get_not_allowed(self, app, people, client):
        clients, _ = people
        assert client.get("/notifications").status_code == 302
        assert client.post("/notifications/read-all").status_code == 302
        assert clients["alice"].get("/notifications/read-all").status_code == 405

    def test_empty_state(self, people):
        clients, _ = people
        assert "No notifications yet" in html(clients["bob"].get("/notifications"))

    def test_notification_text_is_escaped(self, app, people):
        clients, ids = people
        make_resource(app, ids["owner"], title="<b>bold</b>")
        rid = scalar(app, "SELECT MAX(resource_id) FROM resources")
        clients["alice"].post(f"/request/create/{rid}")
        page = html(clients["owner"].get("/notifications"))
        assert "<b>bold</b>" not in page and "&lt;b&gt;bold&lt;/b&gt;" in page


# =====================================================================
# CSRF
# =====================================================================
class TestCsrf:
    @staticmethod
    def _login(client, email):
        token = re.search(r'name="csrf_token" value="([^"]+)"', html(client.get("/login"))).group(1)
        assert client.post("/login", data={"identifier": email, "password": "Passw0rd123",
                                           "csrf_token": token}).status_code == 302

    @pytest.mark.parametrize("action", ["complete", "cancel"])
    def test_transaction_actions_need_token(self, csrf_app, app, people, action):
        _, _, txn_id = start(app, people)
        client = csrf_app.test_client()
        self._login(client, "owner@college.edu")
        assert client.post(f"/transaction/{action}/{txn_id}").status_code == 400
        assert txn_row(app, txn_id)["owner_confirmed_at"] is None
        assert txn_row(app, txn_id)["transaction_status"] == "in_progress"

    def test_confirm_with_token_from_page_works(self, csrf_app, app, people):
        _, _, txn_id = start(app, people)
        client = csrf_app.test_client()
        self._login(client, "owner@college.edu")
        page = html(client.get(f"/transaction/{txn_id}"))
        token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        assert client.post(f"/transaction/complete/{txn_id}", data={"csrf_token": token}).status_code == 302
        assert txn_row(app, txn_id)["owner_confirmed_at"] is not None

    @pytest.mark.parametrize("path", ["/notifications/read-all", "/notifications/read/1"])
    def test_notification_actions_need_token(self, csrf_app, app, people, path):
        client = csrf_app.test_client()
        self._login(client, "owner@college.edu")
        assert client.post(path).status_code == 400


# =====================================================================
# Migration 002
# =====================================================================
class TestMigration002:
    def test_registered_and_applied(self, app):
        result = app.test_cli_runner().invoke(args=["migrate-db"])
        assert result.exit_code == 0 and "already up to date" in result.output
        from utils.migrations import MIGRATIONS
        assert [m["id"] for m in MIGRATIONS] == ["001_requests_return_date", "002_transaction_history"]

    def test_migration_file_is_safe_to_rerun(self, app):
        import os
        from utils.migrations import MIGRATIONS_DIR
        with app.app_context():
            assert db.query_scalar("SELECT DATABASE()") == "educycle_test"
            db.run_sql_file(os.path.join(MIGRATIONS_DIR, "002_transaction_history.sql"))  # IF NOT EXISTS: no-op
            assert db.query_scalar("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE() "
                                   "AND table_name = 'transaction_status_history'") == 1
