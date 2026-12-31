"use strict";

document.addEventListener("keydown", (event) => {
  if (event.altKey || event.ctrlKey || event.metaKey) return;
  const id = { ArrowLeft: "prev", ArrowRight: "next" }[event.key];
  const link = id && document.getElementById(id);
  if (link) link.click();
});
