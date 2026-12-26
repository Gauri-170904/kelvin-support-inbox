# Kelvin support inbox review queue

An offline first pass over the client's inbox. It routes each message and prepares a reply draft for routine service status questions when one exact ticket has a usable snapshot. The queue has no email or ticket-system connection.

## Run it

Requires Python 3.10 or later. From the repository root, generate all decisions and start the local reviewer in one command.

```sh
python triage.py --serve
```

Open [the review queue](http://127.0.0.1:8765) in Chrome. Urgent and high-priority messages appear first. Use the action filters or search by message ID, ticket or team, then open a row to see the next action and any draft. Stop the server with Ctrl+C.

Run `python triage.py` to regenerate the JSON without a server. To run against the original download, pass `--input path/to/client-inbox.json`. Pass `--output path/to/queue.json` to save a separate copy.

## What the sample produced

| Action | Messages | Example |
| --- | ---: | --- |
| Draft ready | 8 | `m05` gets the visit window from the exact ticket. |
| Human review | 11 | `m11` reaches Product Safety first. `m01` goes to Dispatch for a same-day check. |
| Follow-up | 3 | `m07` and `m15` point to `m01` for a thread check. |
| Route only | 2 | `m06` is a supplier payment reminder for Accounts Payable. |

[`queue.json`](queue.json) contains one decision for each of the 24 messages. Draft decisions include the snapshot timestamp and fields used. The queue omits inbox subjects, bodies and attachments. The bundled [fictional input](client-inbox.json) masks the inline phone and identity numbers. Both the bundled input and the original download produce the same decisions.

## How decisions are made

1. Route safety reports and other sensitive, transactional or non-support cases before considering a status reply.
2. Normalize ticket references such as `sr 40133` and use exact matches. Send missing, incomplete and ambiguous references to a person.
3. Draft only from supported ticket states using a snapshot at most 24 hours old at message receipt. Dispatch handles same-day or past appointments. A potential follow-up points to the earlier status request and asks the reviewer to confirm the thread.

The routes and reply templates are deterministic and use no model API. The rules cover the sample's phrasing, including its Romanized Hindi examples. They can miss unfamiliar wording or mixed-intent messages. The 24-hour rule is a pilot threshold. A reviewer checks ownership and the live ticket before using any draft.

```sh
python -m unittest -v
```

The tests check coverage and sensitive-case routing on the full sample, then exercise missing and ambiguous ticket references, stale snapshots and conflicting visit dates. The [client note](CLIENT_NOTE.md) describes the Monday pilot and the first production change.
