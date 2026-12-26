"""Build a local review queue from the client's inbox and ticket snapshot."""

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parent
TICKET_REF = re.compile(r"\bSR(?:[ \t]*-[ \t]*|[ \t]+)([0-9]+)\b(?!-)", re.I)
STATUS_REQUEST = re.compile(
    r"\b(?:status|any update|when|confirm(?:ed)?|scheduled|service date|kab)\b", re.I
)
FOLLOW_UP = re.compile(r"(?:^re:|\bfollowing up\b|\bearlier mail\b|\bthird mail\b|\bagain\b)", re.I)
ROMANIZED_HINDI = re.compile(r"\b(?:kab|aayega|hoga|batao)\b", re.I)
MAX_SNAPSHOT_AGE = timedelta(hours=24)


@dataclass(frozen=True)
class Decision:
    action: str
    route: str
    priority: str
    reason: str
    draft: str | None = None
    evidence: dict | None = None
    related_message: str | None = None


# These routes take precedence over a ticket match or a request for status.
ROUTING_RULES = [
    (r"\b(?:burning|smoke|sparks?|electric shock|caught fire|on fire|gas leak|unsafe|safe to use)\b",
     Decision("review", "Product Safety", "urgent", "Review the reported hazard now and follow the product safety procedure.")),
    (r"\b(?:aadhaar|aadhar|passport|social security number|government id)\b",
     Decision("review", "Privacy & Warranty", "high", "Identity data was mentioned. Review in the restricted inbox and use the approved document channel.")),
    (r"\b(?:consumer forum|legal action|lawyer|third visit)\b",
     Decision("review", "Customer Escalations", "high", "Review the repeat repair or formal complaint, even if the service record is closed.")),
    (r"\b(?:rude|extra in cash|technician behaviour|technician behavior)\b",
     Decision("review", "Service Quality", "high", "Investigate the conduct and payment allegation against the service record.")),
    (r"\b(?:cancel|cancellation)\b",
     Decision("review", "Dispatch", "normal", "Verify the requester and current booking before acting on the cancellation.")),
    (r"\b(?:refund|money back)\b",
     Decision("review", "Returns & Refunds", "normal", "Check the order and refund ledger. The service export contains no payment status.")),
    (r"\b(?:invoice.+(?:overdue|payment)|payment reminder|arrange payment)\b",
     Decision("route", "Accounts Payable", "normal", "Forward the supplier invoice reminder to Accounts Payable.")),
    (r"\b(?:partnership|show you how we can cut|sales demo)\b",
     Decision("route", "Partnerships", "normal", "Route the vendor pitch outside the customer support queue.")),
    (r"\binstallation\b",
     Decision("review", "Installations", "normal", "Use the installation booking guide and verify any retailer-specific requirements.")),
]
ROUTING_RULES = [(re.compile(pattern, re.I), decision) for pattern, decision in ROUTING_RULES]


def timestamp(value):
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("timestamps must include a time-zone offset")
    return parsed


def ticket_references(message_text):
    return {f"SR-{number}" for number in TICKET_REF.findall(message_text)}


def format_visit(record):
    """Return a validated visit window, or None for incomplete snapshot data."""
    try:
        visit_date = date.fromisoformat(record["visit_date"])
        start_text, end_text = record["slot"].split("-", 1)
        if not all(re.fullmatch(r"[0-9]{2}:[0-9]{2}", part) for part in (start_text, end_text)):
            return None
        start, end = time.fromisoformat(start_text), time.fromisoformat(end_text)
    except (KeyError, AttributeError, TypeError, ValueError):
        return None
    return (visit_date, start_text, end_text) if start < end else None


def draft_status(record, local_day, message_text, exported_at):
    status = record["status"]
    hindi = ROMANIZED_HINDI.search(message_text)
    evidence = {"exported_at": exported_at, "status": status}
    if status == "scheduled":
        visit = format_visit(record)
        if visit is None or visit[0] <= local_day:
            return Decision("review", "Dispatch", "normal", "Check the live schedule. The snapshot gives no complete future visit window.")
        visit_date, start, end = visit
        if re.search(r"\btomorrow\b", message_text, re.I) and visit_date != local_day + timedelta(days=1):
            return Decision("review", "Dispatch", "normal", "The requested day differs from the snapshot. Verify the booking before replying.")
        evidence.update(visit_date=visit_date.isoformat(), slot=f"{start}-{end}")
        day_label = f"{visit_date.day} {visit_date:%B %Y}"
        draft = (
            f"Namaste, hamare service record mein visit {day_label} ko {start}–{end} ke liye darj hai."
            if hindi else
            f"Hi, our service record shows your visit scheduled for {day_label}, between {start} and {end}."
        )
    elif status == "awaiting_part":
        draft = (
            "Namaste, hamare service record ke mutabik ek part ka intezar hai. Visit ki tareekh abhi darj nahi hai."
            if hindi else
            "Hi, our service record shows that we're waiting for a part. A visit date hasn't been recorded yet."
        )
    elif status == "unassigned":
        draft = (
            "Namaste, hamare service record mein abhi technician assign nahi hua hai aur visit ki tareekh darj nahi hai."
            if hindi else
            "Hi, our service record shows that a technician hasn't been assigned yet. A visit date hasn't been recorded."
        )
    else:
        return Decision("review", "Service Desk", "normal", "Review this ticket state manually before giving a customer update.")
    return Decision("draft", "Service Desk", "normal", "Verify the sender owns this ticket and check the live record before using the draft.", draft, evidence)


def route_special_case(message_text):
    for pattern, decision in ROUTING_RULES:
        if pattern.search(message_text):
            return decision
    return None


def decide_status(message_text, ticket, tickets, received, exported_at, previous):
    follow_up = FOLLOW_UP.search(message_text)
    if not STATUS_REQUEST.search(message_text) and not (follow_up and previous):
        return Decision("review", "Support", "normal", "Read the original and choose the appropriate support action.")
    if ticket is None or len(ticket) != len("SR-12345"):
        return Decision("review", "Service Desk", "normal", "Verify one complete service ticket reference before looking up a status.")
    record = tickets.get(ticket)
    if record is None:
        return Decision("review", "Service Desk", "normal", "The exact ticket is missing from the export. Look it up in the live system.")

    if follow_up and previous:
        route, priority = (previous["route"], "high") if previous["route"] == "Dispatch" else ("Service Desk", "normal")
        return Decision("follow_up", route, priority, "Review the earlier message and confirm the sender and thread before combining replies.", related_message=previous["message_id"])

    age = received - exported_at
    if not timedelta(0) <= age <= MAX_SNAPSHOT_AGE:
        return Decision("review", "Service Desk", "normal", "The export falls outside the 24-hour window for drafting. Check the live record.")

    local_day = received.astimezone(exported_at.tzinfo).date()
    return draft_status(record, local_day, message_text, exported_at.isoformat())


def build_queue(payload):
    snapshot = payload["open_tickets_export"]
    exported_at = timestamp(snapshot["exported_at"])
    tickets = {row["ticket"].upper(): row for row in snapshot["tickets"]}
    if len(tickets) != len(snapshot["tickets"]):
        raise ValueError("duplicate ticket references in the export")

    inbox = payload["inbox"]
    if len({mail["id"] for mail in inbox}) != len(inbox):
        raise ValueError("duplicate message IDs in the inbox")

    entries = []
    earlier_status_requests = {}
    for mail in sorted(inbox, key=lambda row: timestamp(row["received"])):
        message_text = f'{mail["subject"]}\n{mail["body"]}'
        references = ticket_references(message_text)
        ticket = next(iter(references)) if len(references) == 1 else None
        previous = earlier_status_requests.get(ticket)
        special_route = route_special_case(message_text)
        decision = special_route or decide_status(
            message_text, ticket, tickets, timestamp(mail["received"]), exported_at, previous
        )
        entry = {"message_id": mail["id"], "received": mail["received"], "ticket": ticket, **asdict(decision)}
        entries.append(entry)
        if special_route is None and ticket in tickets and STATUS_REQUEST.search(message_text):
            earlier_status_requests.setdefault(ticket, entry)

    return {
        "snapshot_at": exported_at.isoformat(),
        "counts": dict(Counter(entry["action"] for entry in entries)),
        "messages": entries,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "client-inbox.json")
    parser.add_argument("--output", type=Path, default=ROOT / "queue.json")
    parser.add_argument("--serve", action="store_true", help="open a local review server after building the queue")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.serve and args.output.resolve() != ROOT / "queue.json":
        parser.error("--serve uses the default queue.json output path")

    try:
        payload = json.loads(args.input.read_text(encoding="utf-8-sig"))
        queue = build_queue(payload)
        args.output.write_text(json.dumps(queue, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Could not build queue: {error}\n")

    print(f"Wrote {len(queue['messages'])} decisions to {args.output}", flush=True)
    if args.serve:
        handler = partial(SimpleHTTPRequestHandler, directory=ROOT)
        with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
            print(f"Review queue at http://127.0.0.1:{server.server_port}", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
