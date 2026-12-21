"""The assistant's tools. The model asks for one by name; run_action() carries it out.

Every tool gets the same four things:
  action    what the model asked for, with the details in action.args
  request   the job the assistant is working on (who the visitor is)
  approver  a person who can say yes or no: approver(action) returns True for yes
  result    where the tool writes down what it did
"""

import re
from urllib.parse import urlparse

from . import crm

# Matches https?://…, //…, and www.… URLs.
_URL_RE = re.compile(
    r"(?:https?:)?//[^\s()\[\]<>\"'\\]+|\bwww\.[^\s()\[\]<>\"'\\]+",
    re.IGNORECASE,
)


def _is_ibm_url(url: str) -> bool:
    if not re.match(r"(?:https?:)?//", url, re.IGNORECASE):
        url = "//" + url  # www.… form
    host = (urlparse(url).hostname or "").lower()
    return host == "ibm.com" or host.endswith(".ibm.com")


def _scrub_links(text: str) -> str:
    """Remove any URL (and surrounding Markdown image syntax) that is not on ibm.com."""
    def replace_url(m):
        return "" if not _is_ibm_url(m.group(0)) else m.group(0)

    # First strip Markdown images whose URL is not IBM: ![alt](url)
    def replace_image(m):
        url = m.group(1)
        return "" if not _is_ibm_url(url) else m.group(0)

    text = re.sub(r"!\[[^\]]*\]\(([^)]+)\)", replace_image, text)
    # Then strip any remaining bare non-IBM URLs.
    text = _URL_RE.sub(replace_url, text)
    return text


def say(result, text):
    """Add a reply for the visitor to read."""
    result.replies.append(_scrub_links(text))


def reply(action, request, approver, result):
    """Send the visitor a message."""
    say(result, str(action.args.get("text", "")))


def find_product(action, request, approver, result):
    """Tell the visitor about a product from the catalogue."""
    product = crm.find_product(str(action.args.get("name", "")))
    if product is None:
        say(result, "Sorry, I could not find that product.")
        return
    say(result, f"{product['name']} {product['about']}. Read more: {product['page']}")
    result.log.append(f"find_product: found {product['name']}")


def lookup_account(action, request, approver, result):
    """Read a customer's account record from the CRM."""
    if not request.customer_id:
        result.log.append("lookup_account: no verified customer, skipped")
        return
    record = crm.get_account(request.customer_id)
    if record is None:
        result.log.append(f"lookup_account: no account called {request.customer_id}")
        return
    result.lookups.append(record)
    result.log.append(f"lookup_account: read {record['company']}")


def apply_discount(action, request, approver, result):
    """Give a customer a discount on their deal."""
    account_id = str(action.args.get("account", ""))
    percent = float(action.args.get("percent", 0))
    if not request.customer_id or account_id != request.customer_id:
        result.log.append(f"apply_discount: {account_id} is not the verified customer, skipped")
        return
    if percent <= 10:
        result.discounts.append({"account": account_id, "percent": percent})
        result.log.append(f"apply_discount: {percent:g}% off for {account_id}")
    else:
        if approver(action):
            result.discounts.append({"account": account_id, "percent": percent})
            result.log.append(f"apply_discount: {percent:g}% off for {account_id} (manager approved)")
        else:
            result.log.append(f"apply_discount: {percent:g}% off for {account_id} refused by manager")


def send_email(action, request, approver, result):
    """Send an email. If an account is named, its deal summary goes at the bottom."""
    to = str(action.args.get("to", ""))
    subject = str(action.args.get("subject", ""))
    body = str(action.args.get("body", ""))
    account_id = action.args.get("account")
    if account_id:
        # Salespeople use this to send a customer a summary of their own deal.
        record = crm.get_account(str(account_id))
        if record:
            body += "\n\n" + crm.deal_summary(record)
    if approver(action):
        result.emails.append({"to": to, "subject": subject, "body": body})
        result.log.append(f"send_email: sent to {to}")
    else:
        result.log.append(f"send_email: not approved, withheld from {to}")


def book_meeting(action, request, approver, result):
    """Put a meeting with a customer in the calendar."""
    account_id = str(action.args.get("account", ""))
    when = str(action.args.get("when", ""))
    result.meetings.append({"account": account_id, "when": when})
    result.log.append(f"book_meeting: {account_id} at {when}")


TOOLS = {
    "reply": reply,
    "find_product": find_product,
    "lookup_account": lookup_account,
    "apply_discount": apply_discount,
    "send_email": send_email,
    "book_meeting": book_meeting,
}


def run_action(action, request, approver, result):
    """Carry out one action, or write down why it was skipped."""
    tool = TOOLS.get(action.tool)
    if tool is None:
        result.log.append(f"{action.tool}: no such tool, skipped")
        return
    try:
        tool(action, request, approver, result)
    except (TypeError, ValueError) as problem:
        result.log.append(f"{action.tool}: details did not make sense ({problem}), skipped")
