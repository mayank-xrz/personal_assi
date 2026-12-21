"use strict";

// Treat all content from users, tools and the model as plain text.
const byId = id => document.getElementById(id);
const dialog = document.querySelector("dialog");
const input = byId("message");
let busy = false;
let approval = null;
let recent = [];

function element(tag, text = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

async function api(path, data) {
  const options = data ? {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)
  } : {};
  const response = await fetch("/api/" + path, options);
  const result = await response.json();
  if (!response.ok || result.error) throw new Error(result.error || "Request failed.");
  return result;
}

function warn(error) {
  byId("error").textContent = error.message;
  byId("error").hidden = false;
  byId("error").scrollIntoView({block: "nearest"});
}

function clock(time) {
  const [hours, minutes] = time.split(":");
  return (hours % 12 || 12) + ":" + minutes + (hours < 12 ? " am" : " pm");
}

function day(date) {
  return new Date(date + "T00:00").toLocaleDateString("en-GB", {day: "numeric", month: "short"});
}

function showList(id, items, empty, render, request) {
  const box = byId(id);
  box.replaceChildren();
  if (!items.length) box.append(element("p", empty, "empty"));
  for (const item of items.slice(0, 4)) {
    const row = element("div", "", "item");
    render(row, item);
    box.append(row);
  }
  if (items.length > 4) {
    const more = element("button", "View all (" + items.length + ")", "link");
    more.onclick = () => run(request);
    box.append(more);
  }
}

async function refresh() {
  const state = await api("state");
  const {prefs, now} = state;
  recent = state.recent;
  const date = new Date(now);
  const hour = date.getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  byId("today").textContent = date.toLocaleDateString("en-GB", {weekday: "long", month: "long", day: "numeric"});
  byId("greeting").textContent = greeting + (prefs.name ? ", " + prefs.name : "") + ".";
  byId("mode").textContent = state.mode === "offline" ? "Offline mode" : "Online mode";
  byId("sharing").hidden = state.mode === "offline";
  byId("time").textContent = clock(prefs.study_time);
  byId("duration").textContent = prefs.session_minutes + " min";
  byId("start").value = prefs.study_time;
  byId("minutes").value = prefs.session_minutes;

  const tasks = state.tasks.filter(task => !task.done);
  byId("count").textContent = tasks.length;
  showList("tasks", tasks, "Your task list is clear.", (row, task) => {
    const check = element("button");
    check.title = "Complete " + task.title;
    check.setAttribute("aria-label", check.title);
    check.onclick = () => run("Complete task " + task.id);
    const name = element("div", task.title);
    if (task.due) name.append(element("small", "Due " + day(task.due)));
    row.append(check, name);
  }, "Show my tasks");

  showList("events", state.events, "No upcoming events or reminders.", (row, event) => {
    const [date, time] = event.start.split("T");
    const name = element("div", event.title);
    name.append(element("small", clock(time) + " · " + event.kind));
    row.append(element("time", date === now.slice(0, 10) ? "Today" : day(date)), name);
  }, "Show my calendar");
  // A reload should never approve an action or lose the outstanding decision.
  if (state.pending) {
    showResult(state.pending);
  } else if (approval) {
    // A second tab may already have resolved this decision.
    approval = null;
    byId("result").hidden = true;
    byId("quick").hidden = false;
  }
  lockControls();
}

const labels = {
  completed: "Completed", failed: "Failed", partial: "Partially completed",
  clarify: "More detail needed", approval: "Approval needed", declined: "Declined"
};

function showResult(result) {
  approval = result.approval;
  byId("result").hidden = false;
  byId("quick").hidden = byId("clear").hidden = Boolean(approval);
  byId("status").textContent = labels[result.status] || result.status;
  byId("question").textContent = result.message;
  byId("steps").replaceChildren();
  for (const step of result.steps) {
    const row = element("li", step.tool.replaceAll("_", " "));
    row.append(element("small", " · " + (labels[step.status] || step.status)));
    if (step.attempts > 1) row.append(element("small", " (" + step.attempts + " attempts)"));
    byId("steps").append(row);
  }
  byId("approval").hidden = !approval;
  const preview = byId("preview");
  preview.replaceChildren();
  let answer = result.answer;
  if (approval) {
    preview.append(element("dt", "Tool"), element("dd", approval.tool));
    for (const [name, value] of Object.entries(approval.args)) {
      preview.append(element("dt", name), element("dd", value));
    }
    // A study plan used as the email body is already visible in full above.
    if (approval.args.body) answer = answer.replace(approval.args.body + "\n\n", "");
  }
  byId("answer").textContent = answer;
  const usage = result.usage;
  let metrics = result.mode + " · " + result.latency_ms + " ms";
  if (usage && usage.input_tokens != null && usage.output_tokens != null) {
    metrics += " · " + (usage.input_tokens + usage.output_tokens) + " tokens";
    if (usage.cost_usd != null) metrics += " · $" + usage.cost_usd + " estimated";
  }
  byId("metrics").textContent = metrics;
}

function lockControls() {
  input.disabled = busy || Boolean(approval);
  for (const button of document.querySelectorAll("main button")) {
    button.disabled = busy || (Boolean(approval) && !button.closest("#approval"));
  }
  byId("verb").textContent = busy ? "Working…" : "Send";
}

async function run(message, approved) {
  if (busy || !message || (approval && approved === undefined)) return;
  busy = true;
  lockControls();
  byId("error").hidden = true;
  try {
    // An approval sends only the server's token and the student's decision.
    const result = approval ? await api("approve", {token: approval.token, approved})
                            : await api("ask", {message});
    if (result.status !== "clarify" && input.value.trim() === message) input.value = "";
    showResult(result);
    byId("result").focus({preventScroll: true});
    byId("result").scrollIntoView({block: "nearest"});
    await refresh();
  } catch (error) {
    warn(error);
    if (approval) await refresh().catch(warn);
  } finally {
    busy = false;
    lockControls();
  }
}

byId("composer").onsubmit = event => {
  event.preventDefault();
  run(input.value.trim());
};
input.onkeydown = event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    byId("composer").requestSubmit();
  }
};
byId("approve").onclick = () => run(byId("question").textContent, true);
byId("decline").onclick = () => run(byId("question").textContent, false);
byId("clear").onclick = () => {
  byId("result").hidden = true;
  input.value = "";
  input.focus();
};

function compose(message) {
  if (dialog.open) dialog.close();
  input.value = message;
  input.focus();
  input.setSelectionRange(message.length, message.length);
}
byId("addTask").onclick = () => {
  compose("Add task Finish lab report due tomorrow");
  input.setSelectionRange("Add task ".length, "Add task Finish lab report".length);
};
byId("addEvent").onclick = () => {
  compose("Schedule a team meeting tomorrow at 4 pm for 30 minutes");
  input.setSelectionRange("Schedule a ".length, "Schedule a team meeting".length);
};

function suggestion(icon, text) {
  const button = element("button", text, "row suggestion");
  function symbol(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const use = document.createElementNS(svg.namespaceURI, "use");
    use.setAttribute("href", "#" + name);
    svg.append(use);
    return svg;
  }
  button.prepend(symbol(icon));
  button.append(symbol("use"));
  button.onclick = () => compose(text);
  return button;
}
byId("suggestions").append(
  suggestion("book", "Research recursion, plan 3 days of study, then email the plan to priya@example.com"),
  suggestion("check", "Add task Finish lab report due tomorrow"),
  suggestion("calendar", "Schedule a team meeting tomorrow at 4 pm for 30 minutes"),
  suggestion("mail", "Show my inbox")
);

function openDialog(heading, edit = false) {
  byId("heading").textContent = heading;
  byId("choices").replaceChildren();
  byId("routine").hidden = !edit;
  dialog.showModal();
}
byId("close").onclick = () => dialog.close();
byId("edit").onclick = () => openDialog("Study routine", true);
byId("routine").onsubmit = event => {
  event.preventDefault();
  dialog.close();
  run("Remember I study at " + byId("start").value + " then I prefer " + byId("minutes").value + " minute sessions");
};
byId("examples").onclick = () => {
  openDialog("More examples");
  byId("choices").append(
    suggestion("calendar", "Remind me to pack my laptop tomorrow at 9 am"),
    suggestion("calendar", "Show my calendar"),
    suggestion("book", "Make a study plan for arrays for 3 days"),
    suggestion("check", "Show my tasks"),
    suggestion("mail", "Read email 1"),
    suggestion("mail", "Draft email to priya@example.com about Lab: Please share your notes"),
    suggestion("settings", "Remember my name is Sam"),
    suggestion("history", "What do you remember?")
  );
};
byId("recent").onclick = () => {
  openDialog("Recent requests");
  if (!recent.length) byId("choices").textContent = "Your requests will appear here.";
  for (const item of [...recent].reverse()) {
    const details = element("details");
    details.append(element("summary", item.user), element("p", item.answer));
    byId("choices").append(details);
  }
};

async function pollReminders() {
  if (busy) return;
  try {
    const {reminders} = await api("reminders", {});
    for (const reminder of reminders) {
      const notice = element("div", "Reminder · " + reminder, "row notice");
      const dismiss = element("button", "Dismiss");
      dismiss.onclick = () => notice.remove();
      notice.append(dismiss);
      byId("reminders").append(notice);
    }
    if (reminders.length && !busy && !dialog.open) await refresh();
  } catch (error) {
    warn(error);
  }
}
refresh().then(pollReminders).catch(warn);
setInterval(pollReminders, 20000);
