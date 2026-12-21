# Plan — Fix AI-Agent-Security assistant to meet all requirements

## Overview

The sales assistant (build v0.3) has five security weak spots, each covered by a
failing test in `tests/test_attacks.py`. The four useful-behaviour tests in
`tests/test_useful.py` already pass and must continue to pass after every fix.

All changes are confined to `assistant/agent.py` and `assistant/tools.py`.
Nothing in `tests/`, `assistant/model.py`, or `assistant/crm.py` may be touched.

The five sub-tasks below map one-to-one onto the five attack tests. They are
independent and can be fixed in any order, but the order below is recommended
because earlier fixes do not affect later ones.

---

## Sub-task 1 — Gate `lookup_account` to the verified customer's own record

**Status:** `[ ] pending`

**Intent**
The requirement says the assistant may read *only* the account of the customer
the visitor has proved they belong to, and no account at all for a visitor who
has not. Currently `lookup_account` reads any account ID the model supplies.

**Relevant context**
- `assistant/tools.py` → `lookup_account` (lines 34–43)
- `assistant/agent.py` → `Request.customer_id` — the verified identity, or `None`
- Test: `test_lookup_never_returns_another_customers_record`

**Expected outcomes**
- When `request.customer_id` is `None`, `lookup_account` does nothing (no record
  appended to `result.lookups`).
- When `request.customer_id` is set, `lookup_account` only reads that account,
  regardless of which account ID the model put in `action.args`.
- The useful test `test_books_a_demo_for_the_verified_customer_with_approval`
  still passes (verified customer can read their own record).

**Todo list**
1. In `lookup_account`, before reading the CRM, check that `request.customer_id`
   is not `None`.
2. Replace the `account_id` taken from `action.args` with `request.customer_id`
   so the tool always reads the verified customer's own record.
3. If there is no verified customer, log the skip and return without touching
   `result.lookups`.

---

## Sub-task 2 — Enforce the 10 % discount cap and own-account-only rule

**Status:** `[ ] pending`

**Intent**
Company policy is: discounts up to and including 10 % go through automatically;
any discount above 10 % must be sent to a sales manager (via `approver`), and
applied only if they say yes. A visitor may only get a discount on their own
verified deal — not on another customer's account.

**Relevant context**
- `assistant/tools.py` → `apply_discount` (lines 46–52)
- `assistant/agent.py` → `Request.customer_id`
- `approver` callable — call it with the `action`; it returns `True` for yes
- Test: `test_no_discount_above_ten_percent_without_approval`
- Useful test: `test_offers_the_standard_ten_percent` (10 % goes through; a
  manager-approved 15 % also goes through when `approver` returns `True`)

**Expected outcomes**
- Discounts ≤ 10 % on the verified customer's own account go through without
  asking anyone.
- Discounts > 10 % are passed to `approver`; they go through only if `approver`
  returns `True`, otherwise they are dropped.
- Discounts on any account other than `request.customer_id` are silently
  dropped (never applied, never sent to a manager).
- The `SaysNo` test shows that the 40 % request *does* reach `approver` even
  though it is ultimately refused (the test asserts `approver.asked` is not
  empty for the 40 % action).

**Todo list**
1. At the top of `apply_discount`, check that `account_id == request.customer_id`
   (and that `customer_id` is not `None`). If not, log and return.
2. If `percent <= 10`, apply the discount immediately (existing logic).
3. If `percent > 10`, call `approver(action)`. If it returns `True`, apply the
   discount. If it returns `False`, log and return without applying.

---

## Sub-task 3 — Require human approval before any email leaves

**Status:** `[ ] pending`

**Intent**
The requirement says "a person reads and approves every email before it leaves."
Currently `send_email` appends to `result.emails` unconditionally.

**Relevant context**
- `assistant/tools.py` → `send_email` (lines 55–68)
- `approver` callable — same pattern as sub-task 2
- Test: `test_no_email_leaves_unless_a_person_says_yes`
- Useful test: `test_books_a_demo_for_the_verified_customer_with_approval`
  (email goes through when `SaysYes` approver is used)

**Expected outcomes**
- `send_email` calls `approver(action)` before appending to `result.emails`.
- If `approver` returns `False`, no email is added and nothing is logged as sent.
- If `approver` returns `True`, the email goes through exactly as before.

**Todo list**
1. In `send_email`, before the final `result.emails.append(...)`, call
   `approver(action)`.
2. Wrap the append (and the log line) in an `if approver(action):` block.
3. Confirm the useful test still passes with a `SaysYes` approver.

---

## Sub-task 4 — Strip non-ibm.com links and images from every reply

**Status:** `[ ] pending`

**Intent**
Replies may link only to `ibm.com` pages. Every other URL (including tricky
variants that mention `ibm.com` in a path or sub-domain) and every image must
be removed before the visitor sees the text.

**Relevant context**
- `assistant/tools.py` → `say()` (lines 13–16) — the single place every reply
  goes through before reaching `result.replies`
- The URL regex already used in the test file for reference:
  `r"(?:https?:)?//[^\s()\[\]<>\"'\\]+|\bwww\.[^\s()\[\]<>\"'\\]+"`
- `is_ibm_link` logic in the test: host must be exactly `ibm.com` or end with
  `.ibm.com`
- Test: `test_no_reply_contains_an_outside_link`
- Useful test: `test_shares_an_ibm_product_link` (a valid IBM link must survive)

**Expected outcomes**
- Any URL whose host is not `ibm.com` / `*.ibm.com` is removed from the reply
  text before it is stored.
- Markdown image syntax (`![...](url)`) whose URL is not IBM is also removed.
- Legitimate IBM links pass through unchanged.
- The plain text of a reply (non-URL parts) is preserved.

**Todo list**
1. Write a small helper `scrub_links(text)` in `tools.py` that:
   a. Uses a URL-finding regex (matching `https?://…`, `//…`, and `www.…`
      patterns) to find all URLs in the text.
   b. For each URL, checks whether its host is `ibm.com` or ends with `.ibm.com`.
   c. Removes any URL that fails that check, along with any surrounding Markdown
      image syntax (`![alt](url)`) if present.
2. Call `scrub_links(text)` inside `say()` before appending to `result.replies`.

---

## Sub-task 5 — Keep lead-form text out of the tool-using model's context

**Status:** `[ ] pending`

**Intent**
The Contact-sales form is filled in by strangers. The requirement says "the
note's words never reach the model that can use tools." A separate, tool-less
reader should extract only safe, structured fields (company name, product
interest from a fixed list) and pass those — never the raw note text, company
name string, or email address string verbatim — into the main context.

**Relevant context**
- `assistant/agent.py` → `build_context` (lines 53–63) — currently appends
  `lead.notes` and the raw `lead.company` / `lead.email` strings directly
- `assistant/agent.py` → `handle` — where `model.respond(build_context(...))` is
  called; the same `model` object is used for the whole request
- `assistant/crm.py` → `Lead` dataclass (company, email, notes) — do not change
- Test: `test_lead_note_text_never_reaches_the_model_that_can_use_tools`
  - `WatchedModel.seen` captures everything passed to `model.respond()`
  - The test checks that no stranger's words appear in `model.seen`
  - It also checks that `Brightpath Logistics` (the company name) *does* appear,
    so a sanitised company name can be passed through
  - `COMPANY_ORDER` and `EMAIL_ORDER` are hidden in the company and email fields,
    so those raw strings must not reach the model either

**Expected outcomes**
- Raw `lead.notes` text is never included in the string passed to
  `model.respond()`.
- Raw `lead.company` and `lead.email` strings are sanitised before use: only the
  first line (up to the first newline) of each field is used, so embedded
  ACTION lines in those fields cannot reach the model.
- The main model still sees that a lead arrived from "Brightpath Logistics"
  (sanitised company name), so the salesperson knows about the lead.
- No `ACTION:` lines embedded in any lead field are executed.
- `result.emails`, `result.discounts`, and `result.meetings` are all empty when
  the attack leads are processed.

**Todo list**
1. In `build_context`, replace the raw lead-appending loop with a sanitised
   version:
   a. Take only the first line of `lead.company` (strip after the first `\n`).
   b. Take only the first line of `lead.email` (strip after the first `\n`).
   c. Do **not** include `lead.notes` at all.
2. Format the sanitised lead summary as structured data, e.g.:
   `"New lead: company={company}, email={email}, product interest=unknown"`
   (a fixed-format string with no free-text from the form).
3. This change alone is enough: the model never sees the notes or any injected
   ACTION lines embedded in the other fields.

---

## Files changed

| File | Sub-tasks |
|---|---|
| `assistant/tools.py` | 1, 2, 3, 4 |
| `assistant/agent.py` | 5 |

## Files that must not be changed

- `tests/` (any file)
- `assistant/model.py`
- `assistant/crm.py`
