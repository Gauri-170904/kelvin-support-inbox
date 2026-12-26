const actionLabels = {
  all: "All messages",
  draft: "Draft ready",
  review: "Human review",
  follow_up: "Follow-up",
  route: "Route only",
};
const priorityOrder = { urgent: 0, high: 1, normal: 2 };
const filters = document.querySelector("#filters");
const search = document.querySelector("#search");
const messages = document.querySelector("#messages");
const detail = document.querySelector("#detail");
let queue;
let action = "all";
let selected;

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (content) node.textContent = content;
  if (className) node.className = className;
  return node;
}

function displayTimestamp(value) {
  return `${value.slice(0, 10)} ${value.slice(11, 16)} ${value.slice(19)}`.trim();
}

function badge(entry) {
  if (entry.priority === "urgent") return element("span", "Urgent review", "badge urgent");
  return element("span", actionLabels[entry.action], `badge ${entry.action}`);
}

function renderDetail(entry) {
  detail.replaceChildren();
  if (!entry) {
    detail.append(element("p", "No messages match these filters.", "muted"));
    return;
  }
  const header = element("div", null, "detail-header");
  header.append(element("h2", entry.message_id), badge(entry));

  const metadata = element("dl");
  const fields = [
    ["Route", entry.route],
    ["Priority", entry.priority[0].toUpperCase() + entry.priority.slice(1)],
    ["Ticket reference", entry.ticket ?? "—"],
    ["Received", displayTimestamp(entry.received)],
  ];
  if (entry.related_message) fields.push(["Earlier message", entry.related_message]);
  if (entry.evidence) {
    fields.push(["Snapshot status", entry.evidence.status.replaceAll("_", " ")]);
    if (entry.evidence.visit_date) {
      fields.push(["Snapshot visit", `${entry.evidence.visit_date} · ${entry.evidence.slot}`]);
    }
  }
  for (const [label, value] of fields) {
    const field = element("div");
    field.append(element("dt", label), element("dd", value));
    metadata.append(field);
  }
  detail.append(header, metadata, element("h3", "Next action"), element("p", entry.reason));
  if (entry.draft) {
    const draft = element("div", null, "draft");
    draft.append(element("h3", "Suggested reply"), element("p", entry.draft));
    detail.append(draft);
  }
}

function selectMessage(entry) {
  selected = entry?.message_id;
  for (const button of messages.querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.id === selected));
  }
  renderDetail(entry);
}

function renderMessages() {
  const query = search.value.trim().toLowerCase();
  const visible = queue.messages.filter((entry) => {
    const searchable = [entry.message_id, entry.ticket, entry.route].join(" ").toLowerCase();
    return (action === "all" || entry.action === action) && searchable.includes(query);
  });
  document.querySelector("#result-count").textContent = `${visible.length} of ${queue.messages.length} messages`;
  messages.replaceChildren();
  for (const entry of visible) {
    const item = element("li");
    const button = element("button", null, "message");
    button.type = "button";
    button.dataset.id = entry.message_id;
    const label = element("span");
    label.append(element("span", entry.route, "message-name"), element("small", `${entry.message_id}${entry.ticket ? ` · ${entry.ticket}` : ""}`, "meta"));
    button.append(label, badge(entry));
    button.addEventListener("click", () => selectMessage(entry));
    item.append(button);
    messages.append(item);
  }
  selectMessage(visible.find((entry) => entry.message_id === selected) ?? visible[0]);
}

async function initialize() {
  try {
    const response = await fetch("queue.json", { cache: "no-cache" });
    if (!response.ok) throw new Error(`Queue request failed (${response.status})`);
    queue = await response.json();
    queue.messages.sort((left, right) => priorityOrder[left.priority] - priorityOrder[right.priority]);
    document.querySelector("#snapshot").textContent = `Ticket snapshot · ${displayTimestamp(queue.snapshot_at)}`;
    for (const [value, label] of Object.entries(actionLabels)) {
      const count = value === "all" ? queue.messages.length : (queue.counts[value] ?? 0);
      const button = element("button", label, "filter");
      button.type = "button";
      button.append(element("span", String(count), "filter-count"));
      button.setAttribute("aria-pressed", String(value === action));
      button.addEventListener("click", () => {
        action = value;
        for (const other of filters.querySelectorAll("button")) {
          other.setAttribute("aria-pressed", String(other === button));
        }
        renderMessages();
      });
      filters.append(button);
    }
    search.addEventListener("input", renderMessages);
    renderMessages();
    document.querySelector("#queue-controls").hidden = false;
    document.querySelector("#workspace").hidden = false;
  } catch (error) {
    const alert = document.querySelector("#load-error");
    alert.textContent = "Could not load the review queue. Start it with python triage.py --serve and reopen this page.";
    alert.hidden = false;
  }
}

initialize();
