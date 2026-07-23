const root = document.querySelector("#projects-app");

if (root) {
  document.querySelectorAll(".delete-project").forEach((button) => {
    button.addEventListener("click", async () => {
      if (!window.confirm(root.dataset.deleteConfirmation)) return;
      button.disabled = true;
      try {
        const response = await fetch(
          `${root.dataset.projectsUrl}/${encodeURIComponent(button.dataset.projectId)}`,
          {
            method: "DELETE",
            headers: { "X-CSRF-Token": root.dataset.csrfToken },
          },
        );
        if (!response.ok) throw new Error("Delete failed");
        button.closest("[data-project-card]")?.remove();
        if (!document.querySelector("[data-project-card]")) {
          window.location.reload();
        }
      } catch (error) {
        button.disabled = false;
        window.alert(root.dataset.deleteError);
      }
    });
  });
}
