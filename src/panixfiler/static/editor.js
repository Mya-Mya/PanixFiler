"use strict";

const editor = document.getElementById("editor");
const saveButton = document.getElementById("save");
const statusText = document.getElementById("status");
let savedText = editor.value;
let mtime = editor.dataset.mtime;

window.addEventListener("beforeunload", (event) => {
  if (editor.value !== savedText) event.preventDefault();
});

async function save(force = false) {
  const text = editor.value;
  saveButton.disabled = true;
  statusText.textContent = "保存中...";
  try {
    const { path, encoding, newline } = editor.dataset;
    const result = await postJson("/api/save", { path, encoding, newline, text, mtime, force });
    mtime = result.mtime;
    savedText = text;
    statusText.textContent = "保存しました";
  } catch (error) {
    statusText.textContent = "保存できませんでした";
    if (error.status === 409) {
      const overwrite = await ask(`${error.message} 上書きしますか？`, [["キャンセル", false], ["上書き", true]]);
      if (overwrite) await save(true);
    } else {
      await ask(error.message, [["閉じる", true]]);
    }
  } finally {
    saveButton.disabled = false;
  }
}

saveButton.addEventListener("click", () => save());
document.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key === "s") {
    event.preventDefault();
    if (!saveButton.disabled) save();
  }
});
