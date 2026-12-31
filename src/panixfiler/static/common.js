"use strict";

const csrfToken = document.querySelector('meta[name="csrf-token"]').content;

async function postJson(url, data) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
    body: JSON.stringify(data),
  });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(result.error || `HTTP ${response.status}`);
    error.status = response.status;
    throw error;
  }
  return result;
}

// Show a modal question and resolve with the value of the chosen button.
// Closing the dialog with Escape resolves with null.
function ask(message, choices, details = []) {
  return new Promise((resolve) => {
    const dialog = document.createElement("dialog");
    const article = dialog.appendChild(document.createElement("article"));
    article.appendChild(document.createElement("p")).textContent = message;
    if (details.length) {
      const list = article.appendChild(document.createElement("ul"));
      for (const text of details.slice(0, 20)) {
        list.appendChild(document.createElement("li")).textContent = text;
      }
      if (details.length > 20) {
        list.appendChild(document.createElement("li")).textContent = `ほか ${details.length - 20} 件`;
      }
    }
    const footer = article.appendChild(document.createElement("footer"));
    let answer = null;
    for (const [label, value] of choices) {
      const button = footer.appendChild(document.createElement("button"));
      button.textContent = label;
      button.addEventListener("click", () => {
        answer = value;
        dialog.close();
      });
    }
    dialog.addEventListener("close", () => {
      dialog.remove();
      resolve(answer);
    });
    document.body.appendChild(dialog);
    dialog.showModal();
  });
}
