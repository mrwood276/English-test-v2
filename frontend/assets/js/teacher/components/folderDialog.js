import { h } from "../../shared/dom.js";

/**
 * Dialog to move selected questions into an existing or new folder.
 * Resolves with the folder name (string), "" to remove from folder, or null if cancelled.
 */
export function folderDialog({ count, folders = [] }) {
  return new Promise((resolve) => {
    let resolved = false;
    const dialog = h("dialog", { class: "dialog" });
    const selectEl = h("select", { class: "inp", id: "fd-folder-select" }, [
      h("option", { value: "" }, "Select a folder…"),
      ...folders.map((f) => h("option", { value: f }, `📁 ${f}`)),
      h("option", { value: "__new__" }, "➕ New folder…"),
      h(
        "option",
        { value: "__clear__" },
        "🚫 Remove from folder (uncategorized)",
      ),
    ]);

    const newFolderInput = h("input", {
      class: "inp",
      id: "fd-folder-new",
      type: "text",
      maxlength: "120",
      placeholder: "New folder name (e.g. Chapter 1, Tenses)",
      hidden: true,
    });

    const errorMsg = h("p", { class: "field-error", hidden: true });

    selectEl.addEventListener("change", () => {
      newFolderInput.hidden = selectEl.value !== "__new__";
      if (!newFolderInput.hidden) newFolderInput.focus();
      errorMsg.hidden = true;
    });

    const finish = (result) => {
      if (resolved) return;
      resolved = true;
      try {
        dialog.close();
      } catch (_) {
        // already closed
      }
      dialog.remove();
      resolve(result);
    };

    const cancelBtn = h(
      "button",
      { class: "btn ghost", type: "button" },
      "Cancel",
    );
    cancelBtn.addEventListener("click", () => finish(null));

    const applyBtn = h(
      "button",
      { class: "btn", type: "button", id: "fd-apply" },
      "Move",
    );
    applyBtn.addEventListener("click", () => {
      const val = selectEl.value;
      if (!val) {
        errorMsg.textContent = "Please select a folder or create a new one.";
        errorMsg.hidden = false;
        return;
      }
      if (val === "__clear__") {
        finish("");
        return;
      }
      if (val === "__new__") {
        const name = newFolderInput.value.trim();
        if (!name) {
          errorMsg.textContent = "Please type a name for the new folder.";
          errorMsg.hidden = false;
          newFolderInput.focus();
          return;
        }
        finish(name);
        return;
      }
      finish(val);
    });

    dialog.addEventListener("cancel", (e) => {
      e.preventDefault();
      finish(null);
    });

    dialog.append(
      h("h2", {}, "Move to folder"),
      h(
        "p",
        {},
        `Move ${count} question${
          count === 1 ? "" : "s"
        } into a folder to keep your question bank organized.`,
      ),
      h(
        "div",
        {
          class: "stack",
          style: "display: grid; gap: 10px; margin-bottom: 18px;",
        },
        selectEl,
        newFolderInput,
        errorMsg,
      ),
      h("div", { class: "dialog-actions" }, cancelBtn, applyBtn),
    );

    document.body.append(dialog);
    dialog.showModal();
    selectEl.focus();
  });
}

/**
 * Dialog to create a new folder or rename an existing folder.
 * Resolves with the trimmed folder name, or null if cancelled.
 */
export function folderNameDialog({
  title = "New folder",
  message =
    "Give this folder a short, clear name (for example Narrative Text or Chapter 1).",
  initialValue = "",
  confirmLabel = "Create folder",
  onSubmit = null,
}) {
  return new Promise((resolve) => {
    let resolved = false;
    const dialog = h("dialog", { class: "dialog folder-name-dialog" });
    const input = h("input", {
      class: "inp",
      id: "fn-folder-input",
      type: "text",
      maxlength: "120",
      value: initialValue,
      placeholder: "e.g. Narrative Text, Mid-Term Prep",
      autocomplete: "off",
    });
    const errorMsg = h("p", { class: "field-error", hidden: true });
    const cancelBtn = h(
      "button",
      { class: "btn ghost", type: "button" },
      "Cancel",
    );
    const submitBtn = h(
      "button",
      { class: "btn", type: "submit", id: "fn-submit" },
      confirmLabel,
    );

    const finish = (result) => {
      if (resolved) return;
      resolved = true;
      try {
        dialog.close();
      } catch (_) {
        // already closed
      }
      dialog.remove();
      resolve(result);
    };

    const form = h(
      "form",
      {},
      h("h2", {}, title),
      h("p", {}, message),
      h(
        "div",
        {
          class: "stack",
          style: "display: grid; gap: 8px; margin-bottom: 18px;",
        },
        h("label", { class: "lbl", for: "fn-folder-input" }, "Folder name"),
        input,
        errorMsg,
      ),
      h("div", { class: "dialog-actions" }, cancelBtn, submitBtn),
    );

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const name = input.value.replace(/\s+/g, " ").trim();
      if (!name) {
        errorMsg.textContent = "Please enter a folder name.";
        errorMsg.hidden = false;
        input.focus();
        return;
      }
      if (/[<>]/.test(name)) {
        errorMsg.textContent = "Folder name cannot contain < or >.";
        errorMsg.hidden = false;
        input.focus();
        return;
      }
      if (name.toLowerCase() === "__none__") {
        errorMsg.textContent = "That folder name is reserved.";
        errorMsg.hidden = false;
        input.focus();
        return;
      }
      if (!onSubmit) {
        finish(name);
        return;
      }
      submitBtn.disabled = true;
      cancelBtn.disabled = true;
      errorMsg.hidden = true;
      try {
        const res = await onSubmit(name);
        finish(res ?? name);
      } catch (err) {
        errorMsg.textContent = err?.message ||
          "Could not save folder. Please try again.";
        errorMsg.hidden = false;
        submitBtn.disabled = false;
        cancelBtn.disabled = false;
        input.focus();
      }
    });

    cancelBtn.addEventListener("click", () => finish(null));
    dialog.addEventListener("cancel", (e) => {
      e.preventDefault();
      finish(null);
    });

    dialog.append(form);
    document.body.append(dialog);
    dialog.showModal();
    input.focus();
    if (initialValue) input.select();
  });
}
