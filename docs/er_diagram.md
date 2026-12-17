# EduCycle – Entity Relationship Diagram

Renders on GitHub and in VS Code with a Mermaid preview extension. The same
model can be drawn in MySQL Workbench: **Database → Reverse Engineer…**,
choose the `educycle` schema.

```mermaid
erDiagram
  USERS ||--o{ RESOURCES : "owns"
  CATEGORIES ||--o{ RESOURCES : "classifies"
  RESOURCES ||--o{ REQUESTS : "receives"
  USERS ||--o{ REQUESTS : "sends (requester_id)"
  USERS ||--o{ REQUESTS : "receives (owner_id)"
  REQUESTS ||--o| TRANSACTIONS : "becomes, on accept"
  RESOURCES ||--o{ TRANSACTIONS : "involved in"
  USERS ||--o{ TRANSACTIONS : "party (requester_id / owner_id)"
  REQUESTS ||--o{ REQUEST_STATUS_HISTORY : "logs"
  TRANSACTIONS ||--o{ TRANSACTION_STATUS_HISTORY : "logs (migration 002)"
  USERS |o--o{ TRANSACTION_STATUS_HISTORY : "changed_by"
  USERS |o--o{ REQUEST_STATUS_HISTORY : "changed_by"
  USERS ||--o{ NOTIFICATIONS : "receives"
  REQUESTS |o--o{ NOTIFICATIONS : "related_request_id"
  TRANSACTIONS |o--o{ NOTIFICATIONS : "related_transaction_id"
  USERS ||--o{ ADMIN_ACTIONS : "performs (admin_id)"

  USERS {
    int user_id PK
    varchar full_name
    varchar email UK
    varchar student_id UK "NULL for admins"
    varchar college_name
    varchar department
    tinyint semester "1-12"
    varchar phone
    varchar password_hash "Werkzeug hash"
    enum role "student | admin"
    enum account_status "active | suspended"
    datetime last_login
    datetime created_at
    datetime updated_at
  }
  CATEGORIES {
    smallint category_id PK
    varchar category_name UK
    varchar slug UK
    varchar icon
    varchar description
    tinyint sort_order
  }
  RESOURCES {
    int resource_id PK
    int owner_id FK
    smallint category_id FK
    varchar title
    text description
    varchar image_path
    enum resource_condition "new | like_new | good | acceptable"
    enum transaction_type "sell | borrow | exchange | donate"
    decimal price "sell"
    smallint borrowing_duration "borrow, days"
    date expected_return_date "borrow"
    varchar exchange_requirement "exchange"
    text exchange_details "exchange"
    varchar donation_availability "donate"
    text collection_details "donate"
    varchar pickup_location
    enum contact_preference "in_app | email | phone"
    enum availability_status "available | reserved | lent | unavailable"
    tinyint is_active
    varchar deactivated_reason
    datetime created_at
    datetime updated_at
  }
  REQUESTS {
    int request_id PK
    int resource_id FK
    int requester_id FK
    int owner_id FK
    enum request_type
    varchar message
    varchar offered_resource_description "exchange"
    date requested_return_date "borrow (migration 001)"
    enum request_status "pending | accepted | rejected | cancelled | completed"
    tinyint active_key "generated; UNIQUE with resource+requester"
    datetime created_at
    datetime updated_at
  }
  REQUEST_STATUS_HISTORY {
    int history_id PK
    int request_id FK
    enum old_status
    enum new_status
    int changed_by FK
    varchar note
    datetime created_at
  }
  TRANSACTIONS {
    int transaction_id PK
    int request_id FK, UK
    int resource_id FK
    int requester_id FK
    int owner_id FK
    enum transaction_type
    enum transaction_status "in_progress | return_pending | completed | cancelled"
    decimal agreed_price
    date expected_return_date
    datetime requester_confirmed_at
    datetime owner_confirmed_at
    datetime return_marked_at
    tinyint return_reminder_sent
    int cancelled_by FK
    datetime cancelled_at
    datetime completed_at
    datetime created_at
    datetime updated_at
  }
  TRANSACTION_STATUS_HISTORY {
    int history_id PK
    int transaction_id FK
    enum old_status
    enum new_status
    varchar action "created | requester_confirmed | owner_confirmed | return_marked | return_received | completed | cancelled"
    int changed_by FK
    varchar note
    datetime created_at
  }
  NOTIFICATIONS {
    int notification_id PK
    int user_id FK
    varchar message
    enum notification_type
    int related_request_id FK
    int related_transaction_id FK
    tinyint is_read
    datetime created_at
  }
  ADMIN_ACTIONS {
    int action_id PK
    int admin_id FK
    varchar action_type
    enum target_type "user | resource | transaction | request"
    int target_id
    varchar details
    datetime created_at
  }
```

## Delete behaviour

| Relationship | ON DELETE | Reason |
|---|---|---|
| users → resources / requests / transactions / admin_actions | RESTRICT | History must survive; accounts are suspended, not deleted |
| categories → resources | RESTRICT | A category in use cannot disappear |
| resources → requests / transactions | RESTRICT | Listings with history are soft-deleted (`is_active = 0`) |
| requests → transactions | RESTRICT | A transaction always points to its originating request |
| requests → request_status_history | CASCADE | History belongs to its request |
| transactions → transaction_status_history | CASCADE | History belongs to its transaction |
| users / requests / transactions → notifications | CASCADE | Notifications are disposable |
| users → history.changed_by, transactions.cancelled_by | SET NULL | Keep the record even without the actor |

## Integrity rules enforced by MySQL itself

* Unique email and unique student ID.
* Students must have student ID, college, department and semester (CHECK); admins need not.
* Sell listings need a non-negative price; borrow listings need a duration; exchange listings need a wanted item (CHECK).
* A student cannot request their own listing (CHECK `requester_id <> owner_id`).
* Borrow requests must carry a proposed return date; exchange requests must describe the offer (CHECK).
* One **active** (pending/accepted) request per student per resource (UNIQUE on a generated column); finished requests do not block new ones.
* One transaction per request (UNIQUE `request_id`).

## Normalisation notes

The schema is in 3NF. `requests.owner_id` and `transactions.resource_id / requester_id / owner_id`
are deliberate, controlled redundancies: they are copied once when the row is created, never
updated, and let ownership checks and dashboard queries run on indexed columns without extra joins.
`transactions.agreed_price` is a snapshot so later price edits do not rewrite history.
