import {$, button, card, el, group, muted, pre, request} from "./dom.js";
import {doctorPanel, evaluationPanel, eventCard, marketPanel, settingsPanel, usageCard} from "./panels.js";

const labels = {dialog: "Диалог", settings: "Настройки", market: "Маркет скиллов", evaluation: "Eval"};
const state = {session: null, view: "dialog", tab: "events", data: null, busy: false, eventCount: 0};
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

async function run(operation) {
  $("#notice").hidden = true;
  try {
    return await operation();
  } catch (error) {
    $("#notice").textContent = error.message;
    $("#notice").hidden = false;
    return false;
  }
}

async function nav() {
  const sessions = await request("sessions");
  $("#sessions").replaceChildren(...sessions.map(s => {
    const item = button(s.title, () => run(() => select(s.run_id)));
    item.classList.toggle("selected", state.session === s.run_id);
    item.title = s.title;
    return item;
  }));
  return sessions;
}

async function select(id) {
  state.session = id;
  state.data = null;
  state.eventCount = 0;
  sessionStorage.setItem("session", id);
  await Promise.all([show("dialog"), nav()]);
}

async function show(view) {
  state.view = view;
  document.querySelectorAll(".view").forEach(section => section.hidden = section.id !== view);
  document.querySelectorAll("[data-view]").forEach(
    item => item.classList.toggle("selected", item.dataset.view === view)
  );
  $("#title").textContent = labels[view];
  if (view === "settings") await settingsPanel(run, show);
  else if (view === "market") await marketPanel(run, job);
  else if (view === "evaluation") await evaluationPanel(run, job);
  else {
    const config = await request("settings");
    $("#mode").textContent = config.mode + (config.plan ? " · план" : "");
    await refresh(true);
  }
}

function message(who, value, classes) {
  const node = el("div", undefined, "message " + classes);
  node.append(el("small", who), document.createTextNode(value));
  return node;
}

function history(data) {
  const node = $("#history");
  const rows = [];
  for (const turn of data?.history || []) {
    rows.push(message("Вы", turn.query, "user"));
    if (turn.answer) rows.push(message("Агент", turn.answer, "agent"));
    else if (turn.error) rows.push(message(turn.status, turn.error, "error"));
    else rows.push(muted(turn.status === "running" ? "Агент выполняет запрос…" : turn.status));
  }
  node.replaceChildren(...(rows.length ? rows : [
    el("div", "Начните диалог с задачи по учебному трекеру.", "empty")
  ]));
  node.scrollTop = node.scrollHeight;
}

function pending(data) {
  const node = $("#pending");
  const latest = data?.history.at(-1);
  if (data?.pending) {
    const selected = state.session;
    const reason = el("input");
    reason.placeholder = "Причина отказа";
    reason.setAttribute("aria-label", "Причина отказа");
    const decide = approve => run(() => job("decide", {
      session: selected, approve, reason: approve ? "" : reason.value
    }, "Продолжение запуска", "dialog"));
    node.replaceChildren(card("Ожидается подтверждение", pre(data.pending),
      group(button("Подтвердить", () => decide(true), "primary"),
        button("Отклонить", () => decide(false)), reason)));
  } else if (latest?.status === "uncertain") {
    node.replaceChildren(card("Нужен выбор восстановления", group(
      ...[["retry", "Повторить"], ["fail", "Пропустить"], ["abort", "Завершить"]].map(([choice, title]) =>
        button(title, () => run(() => job("recover", {session: state.session, choice}, "Восстановление", "dialog")))
      ))));
  } else if (["running", "model_error"].includes(latest?.status) && !state.busy) {
    node.replaceChildren(button("Продолжить", () => run(() => job(
      "resume", {session: state.session}, "Продолжение запуска", "dialog"
    ))));
  } else node.replaceChildren();
  $("#composer button").disabled = state.busy || ["running", "uncertain", "waiting_action", "waiting_plan"].includes(latest?.status);
}

async function inspection(data, events, reset) {
  const node = $("#inspection");
  if (!data) {
    node.replaceChildren(muted("События появятся после первого запроса."));
  } else if (state.tab === "statistics") {
    node.replaceChildren(usageCard(data.statistics));
  } else if (state.tab === "doctor") {
    if (reset) {
      const session = state.session;
      const result = await request("doctor?session=" + session);
      if (session === state.session && state.tab === "doctor") node.replaceChildren(...doctorPanel(result));
    }
  } else {
    if (reset) node.replaceChildren();
    for (const event of events) node.append(eventCard(event));
    if (!data.event_count && !node.childElementCount) node.append(muted("Пока нет событий."));
    else if (events.length && node.firstElementChild?.className === "muted") node.firstElementChild.remove();
  }
}

async function refresh(reset = false) {
  if (state.view !== "dialog") return;
  const session = state.session;
  const offset = reset || state.tab !== "events" ? 0 : state.eventCount;
  const data = session ? await request("session?" + new URLSearchParams({session, offset})) : null;
  if (session !== state.session || state.view !== "dialog") return;
  const changed = reset || JSON.stringify(data?.history) !== JSON.stringify(state.data?.history);
  if (changed) {
    history(data);
    pending(data);
  }
  state.data = data;
  state.eventCount = data?.event_count || 0;
  await inspection(data, data?.events || [], reset);
}

async function job(route, data, label, view) {
  if (state.busy) throw new Error("Дождитесь завершения текущей операции.");
  const {job: id} = await request(route, data);
  state.busy = true;
  pending(state.data);
  $("#job-status").textContent = label + "…";
  try {
    while (true) {
      const item = await request("job?id=" + id);
      await refresh();
      if (item.status === "error") throw new Error(item.error);
      if (item.status === "done") break;
      await delay(650);
    }
  } finally {
    state.busy = false;
    $("#job-status").textContent = "";
    await nav();
    if (view === state.view) await show(view);
  }
}

document.querySelectorAll("[data-view]").forEach(b =>
  b.addEventListener("click", () => run(() => show(b.dataset.view))));
document.querySelectorAll("[data-inspector]").forEach(b => b.addEventListener("click", () => run(async () => {
  state.tab = b.dataset.inspector;
  document.querySelectorAll("[data-inspector]").forEach(item => item.classList.toggle("selected", item === b));
  await refresh(true);
})));
$("#new-session").addEventListener("click", () => run(async () => select((await request("new", {})).session)));
$("#composer").addEventListener("submit", event => {
  event.preventDefault();
  run(async () => {
    const input = $("#message");
    const value = input.value.trim();
    if (!value) return;
    if (!state.session) await select((await request("new", {})).session);
    input.value = "";
    try {
      await job("message", {session: state.session, message: value}, "Агент работает", "dialog");
    } catch (error) {
      input.value ||= value;
      throw error;
    }
  });
});
run(async () => {
  const sessions = await nav();
  const previous = sessionStorage.getItem("session");
  const session = sessions.find(s => s.run_id === previous) || sessions[0];
  if (session) await select(session.run_id);
  else await show("dialog");
});

setInterval(() => {
  if (!state.busy && state.data?.history.at(-1)?.status === "running") run(() => refresh());
}, 1500);
