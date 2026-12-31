"use strict";

// Each entry has a checkbox in the table and another in the grid; keep them in sync.
const boxes = [...document.querySelectorAll("input.select")];
const selectAll = document.getElementById("select-all");
// A checked entry appears twice (table and grid), so keep one box per path.
const selected = () => [
  ...new Map(boxes.filter((box) => box.checked).map((box) => [box.value, box])).values(),
];

function updateButtons() {
  const count = selected().length;
  for (const button of document.querySelectorAll("button[data-needs]")) {
    button.disabled = button.dataset.needs === "one" ? count !== 1 : count === 0;
  }
}

function setChecked(value, checked) {
  for (const box of boxes) {
    if (box.value === value) box.checked = checked;
  }
}

selectAll.addEventListener("change", () => {
  for (const box of boxes) box.checked = selectAll.checked;
  updateButtons();
});
for (const box of boxes) {
  box.addEventListener("change", () => {
    setChecked(box.value, box.checked);
    updateButtons();
  });
}
updateButtons();

const viewButton = document.getElementById("view-toggle");
function applyView(view) {
  document.body.dataset.view = view;
  viewButton.textContent = view === "grid" ? "☰ 一覧" : "▦ グリッド";
}
applyView(localStorage.getItem("panixfiler.view") === "grid" ? "grid" : "list");
viewButton.addEventListener("click", () => {
  const view = document.body.dataset.view === "grid" ? "list" : "grid";
  localStorage.setItem("panixfiler.view", view);
  applyView(view);
});

async function showResults(results) {
  const failed = results.filter((r) => !r.ok);
  if (failed.length) {
    await ask("失敗したものがあります。", [["閉じる", true]], failed.map((r) => `${r.path}: ${r.error}`));
  }
  location.reload();
}

// Folder tree of the destination dialog. Children are fetched when first opened.
function folderNode(label, path, onSelect) {
  const item = document.createElement("li");
  const toggle = item.appendChild(document.createElement("button"));
  toggle.textContent = `📁 ${label}`;
  toggle.className = "outline";
  let list = null;
  toggle.addEventListener("click", async () => {
    onSelect(path);
    if (list) {
      list.hidden = !list.hidden;
      return;
    }
    list = item.appendChild(document.createElement("ul"));
    const response = await fetch(`/api/dirs?path=${encodeURIComponent(path)}`);
    const { dirs = [] } = await response.json();
    for (const name of dirs) {
      list.appendChild(folderNode(name, path ? `${path}/${name}` : name, onSelect));
    }
  });
  return item;
}

function chooseFolder(title) {
  const dialog = document.getElementById("dest-dialog");
  const ok = document.getElementById("dest-ok");
  let chosen = null;
  let result = null;
  document.getElementById("dest-title").textContent = title;
  document.getElementById("dest-path").textContent = "(未選択)";
  ok.disabled = true;
  const root = folderNode("ルート", "", (path) => {
    chosen = path;
    ok.disabled = false;
    document.getElementById("dest-path").textContent = `/${path}`;
  });
  document.getElementById("dest-tree").replaceChildren(root);
  ok.onclick = () => {
    result = chosen;
    dialog.close();
  };
  document.getElementById("dest-cancel").onclick = () => dialog.close();
  dialog.showModal();
  root.querySelector("button").click();
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => resolve(result), { once: true });
  });
}

for (const [id, label] of [["move", "移動"], ["copy", "コピー"]]) {
  document.getElementById(id).addEventListener("click", async () => {
    const items = selected().map((box) => box.value);
    const dest = await chooseFolder(`${items.length} 件を${label}`);
    if (dest === null) return;
    try {
      const { results } = await postJson(`/api/${id}`, { items, dest });
      await showResults(results);
    } catch (error) {
      await ask(error.message, [["閉じる", true]]);
    }
  });
}

document.getElementById("rename").addEventListener("click", async () => {
  const [box] = selected();
  const name = prompt("新しい名前", box.dataset.name);
  if (!name || name === box.dataset.name) return;
  try {
    await postJson("/api/rename", { path: box.value, name });
    location.reload();
  } catch (error) {
    await ask(error.message, [["閉じる", true]]);
  }
});

document.getElementById("delete").addEventListener("click", async () => {
  const targets = selected();
  const confirmed = await ask(
    `${targets.length} 件をゴミ箱に移動しますか？`,
    [["キャンセル", false], ["削除", true]],
    targets.map((box) => box.dataset.name),
  );
  if (!confirmed) return;
  try {
    const { results } = await postJson("/api/delete", { items: targets.map((box) => box.value) });
    await showResults(results);
  } catch (error) {
    await ask(error.message, [["閉じる", true]]);
  }
});

// Remember the scroll position of the file list (the <main> element scrolls, not the window),
// and restore it when coming back, e.g. after opening a file and pressing Back.
const scrollKey = `panixfiler.scroll:${location.pathname}${location.search}`;
const scroller = document.querySelector("main");
const savedScroll = sessionStorage.getItem(scrollKey);
if (savedScroll !== null) {
  scroller.scrollTop = Number(savedScroll);
  sessionStorage.removeItem(scrollKey);
}
addEventListener("pagehide", () => {
  sessionStorage.setItem(scrollKey, String(scroller.scrollTop));
});
