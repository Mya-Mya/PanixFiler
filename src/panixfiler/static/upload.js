"use strict";

const uploadDir = document.getElementById("entries").dataset.dir;
let uploading = false;

window.addEventListener("beforeunload", (event) => {
  if (uploading) event.preventDefault();
});

for (const [buttonId, inputId] of [["upload-files", "file-input"], ["upload-folder", "folder-input"]]) {
  const input = document.getElementById(inputId);
  document.getElementById(buttonId).addEventListener("click", () => input.click());
  input.addEventListener("change", async () => {
    const files = [...input.files].map((file) => ({ file, path: file.webkitRelativePath || file.name }));
    input.value = "";
    if (!files.length) return;
    try {
      await startUpload(files);
    } catch (error) {
      uploading = false;
      await ask(error.message, [["閉じる", true]]);
    }
  });
}

async function startUpload(files) {
  const check = await postJson("/api/upload/check", {
    dir: uploadDir,
    files: files.map(({ file, path }) => ({ path, size: file.size })),
  });
  if (check.confirm.length) {
    const names = [...new Set(check.confirm.map((c) => c.name))];
    const proceed = await ask(
      "確認リストに含まれる名前があります。アップロードしますか？",
      [["アップロードを続行", true], ["やめる", false]],
      names,
    );
    if (!proceed) return;
  }
  let mode = "";
  if (check.conflicts.length) {
    mode = await ask(
      `同じ名前のファイルが ${check.conflicts.length} 件あります。`,
      [["全て上書き", "overwrite"], ["サイズが異なるものだけ上書き", "size"], ["スキップ", "skip"]],
      check.conflicts.map((c) => `${c.path}${c.same_size ? " (同じサイズ)" : ""}`),
    );
    if (mode === null) return;
  }
  await sendAll(files, mode);
}

function sendOne(file, path, mode, onProgress, signal) {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    form.append("dir", uploadDir);
    form.append("path", path);
    form.append("mode", mode);
    form.append("file", file);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/upload");
    xhr.setRequestHeader("X-CSRF-Token", csrfToken);
    xhr.responseType = "json";
    xhr.upload.addEventListener("progress", (event) => onProgress(event.loaded, event.total));
    xhr.addEventListener("load", () => {
      if (xhr.status === 200) resolve(xhr.response.status);
      else reject(new Error(xhr.response?.error || `HTTP ${xhr.status}`));
    });
    xhr.addEventListener("error", () => reject(new Error("Network error")));
    xhr.addEventListener("abort", () => reject(new Error("[Request interrupted by user]")));
    signal.addEventListener("abort", () => xhr.abort());
    xhr.send(form);
  });
}

async function sendAll(files, mode) {
  const dialog = document.getElementById("upload-dialog");
  const progress = document.getElementById("upload-progress");
  const status = document.getElementById("upload-status");
  const log = document.getElementById("upload-log");
  const cancel = document.getElementById("upload-cancel");
  const close = document.getElementById("upload-close");
  const controller = new AbortController();
  const total = files.reduce((sum, { file }) => sum + file.size, 0) || 1;
  const count = { saved: 0, skipped: 0, failed: 0 };
  const started = performance.now();
  let done = 0;

  const addLog = (text) => {
    log.appendChild(document.createElement("li")).textContent = text;
    log.scrollTop = log.scrollHeight;
  };
  const show = (bytes) => {
    const speed = bytes / Math.max((performance.now() - started) / 1000, 0.001);
    progress.value = bytes / total;
    status.textContent =
      `${Math.round((bytes / total) * 100)}% / ${(speed / 1024 / 1024).toFixed(1)} MB/s`;
  };

  log.replaceChildren();
  cancel.hidden = false;
  close.hidden = true;
  cancel.onclick = () => controller.abort();
  close.onclick = () => location.reload();
  // Keep the dialog open while files are being sent.
  dialog.oncancel = (event) => event.preventDefault();
  dialog.showModal();
  show(0);
  uploading = true;

  for (const { file, path } of files) {
    if (controller.signal.aborted) break;
    try {
      const onProgress = (loaded, size) => show(done + file.size * (loaded / size));
      const result = await sendOne(file, path, mode, onProgress, controller.signal);
      count[result] += 1;
      addLog(`${result === "saved" ? "✅ 成功" : "⏭ スキップ"} ${path}`);
    } catch (error) {
      count.failed += 1;
      addLog(`❌ 失敗 ${path}: ${error.message}`);
    }
    done += file.size;
    show(done);
  }

  uploading = false;
  const summary = `成功 ${count.saved} / スキップ ${count.skipped} / 失敗 ${count.failed}`;
  status.textContent = `${controller.signal.aborted ? "Interrupted" : "Done"}: ${summary}`;
  cancel.hidden = true;
  close.hidden = false;
  dialog.oncancel = () => location.reload();
}
