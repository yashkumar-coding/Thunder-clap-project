(() => {
  const dialog = document.querySelector("#creator-dialog");
  if (!dialog) return;

  document.querySelectorAll("[data-open-creator-info]").forEach((button) => {
    button.addEventListener("click", () => dialog.showModal());
  });
})();
