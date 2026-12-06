(() => {
  const bossDialog = document.querySelector("#boss-modal");
  if (bossDialog?.hasAttribute("data-auto-open")) bossDialog.showModal();
  document.querySelectorAll("[data-open-boss-modal]").forEach((button) => {
    button.addEventListener("click", () => bossDialog?.showModal());
  });
  document.querySelectorAll("[data-close-boss-modal]").forEach((button) => {
    button.addEventListener("click", () => bossDialog?.close());
  });

  const resetDialog = document.querySelector("#reset-dialog");
  if (resetDialog?.hasAttribute("data-auto-open")) resetDialog.showModal();
  document.querySelectorAll("[data-open-reset-dialog]").forEach((button) => {
    button.addEventListener("click", () => resetDialog?.showModal());
  });
  document.querySelectorAll("[data-close-reset-dialog]").forEach((button) => {
    button.addEventListener("click", () => resetDialog?.close());
  });
})();
