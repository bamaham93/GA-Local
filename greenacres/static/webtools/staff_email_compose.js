(() => {
  const container = document.querySelector("[data-staff-email-compose]");
  if (!container) return;

  const editor = container.querySelector("#email-editor");
  const field = container.querySelector("input[name='body_html']");
  const form = editor.closest("form");

  const sync = () => { field.value = editor.innerHTML; };
  container.querySelectorAll("[data-editor-command]").forEach((button) => {
    button.addEventListener("mousedown", (event) => event.preventDefault());
    button.addEventListener("click", () => {
      const command = button.dataset.editorCommand;
      let value = null;
      if (command === "createLink") {
        value = window.prompt("Enter a link beginning with https://, http://, or mailto:");
        if (!value) return;
      }
      editor.focus();
      document.execCommand(command, false, value);
      sync();
    });
  });
  editor.addEventListener("input", sync);
  form.addEventListener("submit", sync);
  sync();
})();
