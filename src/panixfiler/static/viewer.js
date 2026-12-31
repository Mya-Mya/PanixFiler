"use strict";

// Toggle the previous/next overlay buttons when the image is tapped or clicked.
const stage = document.querySelector(".viewer-stage");
const image = stage && stage.querySelector("img");
if (image) {
  image.addEventListener("click", () => stage.classList.toggle("controls-visible"));
}

document.addEventListener("keydown", (event) => {
  if (event.altKey || event.ctrlKey || event.metaKey) return;
  const id = { ArrowLeft: "prev", ArrowRight: "next" }[event.key];
  const link = id && document.getElementById(id);
  if (link) link.click();
});
