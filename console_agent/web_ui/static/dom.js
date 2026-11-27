export const $ = selector => document.querySelector(selector);

export function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

export function button(text, action, className) {
  const node = el("button", text, className);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}

export function card(title, ...children) {
  const node = el("div", undefined, "card");
  if (title) node.append(el("h3", title));
  node.append(...children);
  return node;
}

export const pre = value => el("pre", JSON.stringify(value, null, 2));
export const muted = value => el("p", value, "muted");
export const group = (...children) => {
  const node = el("div", undefined, "actions");
  node.append(...children);
  return node;
};

export function expandable(title, data, className) {
  const node = el("details", undefined, className);
  node.append(el("summary", title), pre(data));
  return node;
}

export function table(headers, rows) {
  const wrapper = el("div", undefined, "table-wrap");
  const table = el("table");
  const header = table.createTHead().insertRow();
  for (const text of headers) header.append(el("th", text));
  for (const row of rows) {
    const tr = table.insertRow();
    for (const value of row) {
      const cell = tr.insertCell();
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value ?? "—";
    }
  }
  wrapper.append(table);
  return wrapper;
}

export async function request(route, data) {
  const options = data === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)
  };
  const response = await fetch("/api/" + route, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}
