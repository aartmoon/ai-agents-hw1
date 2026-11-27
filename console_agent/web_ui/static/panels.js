import {$, button, card, el, expandable, group, muted, pre, request, table} from "./dom.js";

const json = value => JSON.stringify(value, null, 2);
const checks = [["skills", "Скиллы"], ["tools", "Инструменты"], ["mcp", "MCP"]];

function field(title, initial, kind = "text") {
  const label = el("label", undefined, "field");
  let input;
  if (kind === "json") {
    input = el("textarea");
    input.rows = 6;
    input.value = json(initial);
  } else if (kind === "mode") {
    input = el("select");
    for (const text of ["safe", "auto"]) input.append(el("option", text));
    input.value = initial;
  } else {
    input = el("input");
    input.type = kind;
    if (kind === "checkbox") input.checked = initial;
    else input.value = initial;
  }
  label.append(el("span", title), input);
  return {label, read: () => kind === "json" ? JSON.parse(input.value)
    : kind === "checkbox" ? input.checked : input.value};
}

export async function settingsPanel(run, action) {
  const [config, inventory, servers] = await Promise.all([
    request("settings"), request("inventory"), request("mcp-settings"),
  ]);
  const settings = {
    model: field("Модель (пусто — из окружения)", config.model),
    workspace: field("Рабочая папка", config.workspace),
    policy: field("Файл policy", config.policy),
    mode: field("Режим", config.mode, "mode"),
    plan: field("Утверждать план перед выполнением", config.plan, "checkbox"),
    limits: field("Лимиты запуска", config.limits, "json"),
    skill_roots: field("Папки скиллов", config.skill_roots, "json"),
    markets: field("Маркеты (watch и auto_update)", config.markets, "json"),
  };
  const grid = el("div", undefined, "form-grid");
  for (const entry of Object.values(settings)) grid.append(entry.label);
  const skillList = inventory.skills.map(skill => {
    const row = el("label", undefined, "row card");
    const input = el("input");
    input.type = "checkbox";
    input.checked = skill.enabled;
    row.append(el("span", skill.name + " · " + skill.description), input);
    return {row, input, name: skill.name};
  });
  const save = button("Сохранить настройки", () => run(async () => {
    const disabled = new Set(config.disabled_skills);
    for (const skill of skillList) {
      if (!skill.input.checked) disabled.add(skill.name);
      else disabled.delete(skill.name);
    }
    const next = Object.fromEntries(Object.entries(settings).map(([name, entry]) => [name, entry.read()]));
    await request("settings", {...next, disabled_skills: [...disabled]});
    await action("settings");
  }), "primary");
  $("#settings").replaceChildren(
    card("Конфигурация", grid, group(save)),
    card("Подключённые скиллы", ...skillList.map(row => row.row),
      ...inventory.skill_errors.map(e => muted(e.path + " · " + e.error))),
    mcpSettings(servers, run, action),
    card("Инструменты MCP", ...Object.entries(inventory.mcp_tools).map(
      ([name, value]) => expandable(name, value, "event")),
      ...inventory.mcp_errors.map(e => muted(e.server + " · " + e.error)))
  );
}

function mcpSettings(servers, run, action) {
  const form = el("form");
  const fields = el("div", undefined, "form-grid");
  form.append(fields);
  function edit(alias, saved) {
    const server = saved || {argv: [], timeout: 5, enabled: true, allow: [], deny: [], read_only: []};
    const inputs = {
      alias: field("Псевдоним сервера", alias),
      argv: field("Команда и аргументы (JSON-массив)", server.argv, "json"),
      allow: field("Разрешённые инструменты", server.allow.join(", ")),
      deny: field("Запрещённые инструменты", server.deny.join(", ")),
      read_only: field("Только для чтения", server.read_only.join(", ")),
      timeout: field("Таймаут (секунды)", server.timeout, "number"),
      enabled: field("Сервер включён", server.enabled ?? true, "checkbox"),
    };
    inputs.alias.label.querySelector("input").readOnly = Boolean(saved);
    inputs.argv.label.querySelector("textarea").rows = 3;
    inputs.argv.label.querySelector("textarea").placeholder = '["/absolute/path/to/server"]';
    inputs.timeout.label.querySelector("input").step = "any";
    fields.replaceChildren(...Object.values(inputs).map(input => input.label));
    form.onsubmit = event => {
      event.preventDefault();
      run(async () => {
        const data = Object.fromEntries(Object.entries(inputs).map(([key, input]) => [key, input.read()]));
        for (const key of ["allow", "deny", "read_only"]) {
          data[key] = data[key].split(/[,\s]+/).filter(Boolean);
        }
        data.alias = data.alias.trim();
        data.timeout = Number(data.timeout);
        await request("mcp-settings", data);
        await action("settings");
      });
    };
  }
  const save = el("button", "Сохранить сервер и правила доступа", "primary");
  save.type = "submit";
  form.append(group(save));
  edit("", null);
  return card("MCP-серверы", group(button("Новый сервер", () => edit("", null)),
    ...Object.entries(servers).map(([alias, settings]) => button(alias, () => edit(alias, settings)))),
    muted("Укажите абсолютный путь к доверенному локальному серверу и поимённо разрешите его инструменты. Не вводите ключи в аргументы команды."),
    form);
}

export async function marketPanel(run, job) {
  const data = await request("market");
  const refresh = button("Проверить каталоги", () => run(() => job("refresh", {}, "Проверка маркета", "market")), "primary");
  const search = el("input");
  search.placeholder = "Найти скилл";
  search.setAttribute("aria-label", "Поиск по каталогу");
  const matches = el("div");
  function renderMatches() {
    const query = search.value.trim().toLowerCase();
    const entries = data.catalog.filter(s => (s.name + " " + s.description).toLowerCase().includes(query));
    matches.replaceChildren(...entries.map(s => card(s.name + " · " + s.version,
      muted(s.description),
      button("Установить", () => run(async () => {
        await request("install", {source: s.source, name: s.name});
        await marketPanel(run, job);
      }))
    )), ...(!entries.length ? [muted("Подходящих неустановленных скиллов нет.")] : []));
  }
  search.addEventListener("input", renderMatches);
  renderMatches();
  $("#market").replaceChildren(
    card("Каталог", group(refresh, search), matches),
    card("Установленные версии", ...data.installed.map(s => card(s.name + " · " + s.version,
      muted(s.source + " · " + s.revision.slice(0, 12)),
      ...(s.rollback ? [button("Откатить", () => run(async () => {
        await request("rollback", {name: s.name});
        await marketPanel(run, job);
      }))] : [])
    ))),
    card("Кандидаты и решения", ...data.updates.map(r =>
      expandable(r.name + " · " + r.version + " · " + r.status, r, "event"))),
    card("Проверки и новинки", ...data.events.slice().reverse().map(eventCard))
  );
}

export async function evaluationPanel(run, job) {
  const name = el("input");
  name.value = "skills";
  name.setAttribute("aria-label", "Имя набора eval");
  const start = button("Запустить A/B", () => run(() => job(
    "eval", {name: name.value}, "Сравнение A/B", "evaluation"
  )), "primary");
  const reports = await request("reports");
  const trialView = card("Журнал попытки", muted("Выберите run_id в таблице."));
  const nodes = reports.map(report => {
    const rows = report.trials.map(trial => {
      const open = button(trial.run_id.slice(0, 10), () => run(async () => {
        const events = await request("trial?" + new URLSearchParams({suite: report.name, run: trial.run_id}));
        trialView.replaceChildren(el("h3", trial.run_id), ...events.map(eventCard));
        trialView.scrollIntoView({block: "start"});
      }));
      open.title = trial.run_id;
      return [trial.case_id, trial.variant, trial.trial, open, trial.outcome_pass ? "✓" : "×",
        String(trial.routing_pass_or_na), trial.input_tokens, trial.output_tokens, trial.usage,
        trial.tool_calls ? expandable("Вызовы", trial.tool_calls) : "—", trial.error];
    });
    const comparisons = Object.entries(report.summary || {}).map(([id, {A, B}]) =>
      [id, A.passed + "/" + A.total, B.passed + "/" + B.total, A.routing_errors, B.routing_errors]);
    return card(report.name,
      muted(report.manifest.model + " · " + report.trials.length + "/30 попыток"),
      ...(report.decision ? [el("p", report.decision.reason)] : []),
      table(["Сценарий", "Успехи A", "Успехи B", "Ошибки выбора A", "Ошибки выбора B"], comparisons),
      table(["Сценарий", "Группа", "№", "Run", "Результат", "Скиллы", "Input", "Output", "Usage", "Инструменты", "Ошибка"], rows),
      expandable("Конфигурация A/B", report.manifest),
      ...(report.summary ? [expandable("Полная сводка", report.summary)] : [])
    );
  });
  $("#evaluation").replaceChildren(card("Оценка качества", group(name, start)), ...nodes, trialView);
}

export function eventCard(event) {
  const data = event.data;
  const label = [
    new Date(event.time).toLocaleTimeString(), event.type,
    data.name || data.qualified || data.status || data.source || "",
  ].filter(Boolean).join(" · ");
  return expandable(label, data, "event");
}

export function usageCard(stats) {
  return card("Токены и вызовы", table(["Категория", "Значение", "Покрытие"], [
    ["Запросы к модели", stats.model_requests, ""],
    ["Input tokens", stats.input_tokens ?? "unknown", stats.input_tokens_coverage],
    ["Output tokens", stats.output_tokens ?? "unknown", stats.output_tokens_coverage],
    ...checks.map(([key, label]) => [
      label, Object.values(stats[key]).reduce((a, b) => a + b, 0), "Уникальных " + stats["unique_" + key]
    ])
  ]), ...checks.map(([key, label]) => expandable(label, stats[key])));
}

export function doctorPanel(result) {
  return [
    usageCard(result.session),
    ...result.limitations.map(muted),
    ...result.findings.map(f => card(f.kind, el("p", f.interpretation), el("p", f.suggestion),
      expandable("События и счётчики", f))),
    ...(!result.findings.length ? [muted("По заданным правилам повторов не обнаружено.")] : []),
    ...Object.entries(result.runs).map(([id, value]) => expandable(id, value, "event"))
  ];
}
