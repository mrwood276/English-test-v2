import { h, mount } from "../../shared/dom.js";
import { plainText } from "../../shared/rich.js";
import { icon } from "../../shared/icons.js";
import { confirmDialog, debounce, toast } from "../../shared/ui.js";
import { questionBank } from "../api/questionBank.js";
import { exams } from "../api/exams.js";
import { attachMediaUrls } from "../api/media.js";
import {
  DIFFICULTY_LABEL,
  questionView,
  TYPE_LABEL,
  usedText,
} from "../components/questionView.js";
import { duplicateGroupsDialog } from "../components/duplicateGroupsDialog.js";
import { bulkEditDialog } from "../components/bulkEditDialog.js";
import { folderDialog, folderNameDialog } from "../components/folderDialog.js";
import {
  examQuestionsDialog,
  examQuestionsResult,
} from "../components/examQuestionsDialog.js";
import { SessionExpiredError } from "../../core/auth.js";

const PAGE_SIZE = 25;
export const DRAFT_EXAM_QUESTIONS_KEY = "ENGLISH_TEST_V2_DRAFT_EXAM_QUESTIONS";
export const ACTIVE_FOLDER_KEY = "ENGLISH_TEST_V2_ACTIVE_FOLDER";
const errorText = (err) =>
  err.message || "Something went wrong. Please try again.";
// When the session ended, core/api.js already sent the person back to sign in; nothing more to show here.
const ignorable = (err) => err instanceof SessionExpiredError;

/** Question bank: list with filters, and a preview of the selected question as students will see it. */
export function renderQuestionBank(container) {
  const state = {
    filters: {
      q: "",
      topic: "",
      difficulty: "",
      type: "",
      class_label: "",
      used: "",
      sort: "newest",
      archived: false,
    },
    page: 1,
    total: 0,
    allCount: null,
    uncategorizedCount: null,
    items: [],
    selectedId: null,
    // The questions ticked for a bulk change. Deliberately kept across pages and filter changes: the ids
    // are explicit, so the teacher can see the count and nothing invisible changes by surprise. The one
    // exception is the archived switch, which flips what the bar's Archive/Restore button would mean.
    selected: new Set(),
    // Cache of seen question rows so "Create exam" can carry body/type/weight cleanly to #/exams/new.
    byId: new Map(),
    requestId: 0,
  };
  let topicNames = [];
  let topicCounts = [];

  // ---------- filter controls ----------
  const search = h("input", {
    class: "input",
    type: "search",
    id: "qb-search",
    placeholder: "Search questions",
    autocomplete: "off",
    "aria-label": "Search questions",
  });
  const select = (id, label, options) =>
    h(
      "select",
      { class: "chip-select", id, "aria-label": label },
      options.map(([value, text]) => h("option", { value }, text)),
    );
  const classSelect = select("qb-class", "Class label", [["", "All classes"]]);
  const topicSelect = select("qb-topic", "Folder", [
    ["", "All folders"],
    ["__none__", "Uncategorized"],
  ]);
  const difficultySelect = select("qb-difficulty", "Difficulty", [
    ["", "Any difficulty"],
    ["easy", "Easy"],
    ["medium", "Medium"],
    ["hots", "HOTS"],
  ]);
  const typeSelect = select("qb-type", "Question type", [
    ["", "All types"],
    ...Object.entries(TYPE_LABEL),
  ]);
  const usedSelect = select("qb-used", "Use in exams", [["", "Used or not"], [
    "used",
    "Used in exams",
  ], ["unused", "Not used yet"]]);
  const sortSelect = select("qb-sort", "Sort", [
    ["newest", "Newest first"],
    ["oldest", "Oldest first"],
    ["difficulty", "Easy to HOTS"],
    ["body", "A to Z"],
  ]);
  const archivedBox = h("input", { type: "checkbox", id: "qb-archived" });
  const resetFiltersBtn = h(
    "button",
    {
      class: "btn small ghost reset-filters-btn",
      id: "qb-reset-filters",
      type: "button",
      hidden: true,
    },
    "Reset filters",
  );
  resetFiltersBtn.addEventListener("click", clearFilters);

  const newFolderBtn = h(
    "button",
    {
      class: "btn small ghost folder-new-btn",
      id: "qb-new-folder",
      type: "button",
      title: "Create a new folder",
    },
    icon("plus"),
    "New",
  );
  const folderRailList = h("div", { class: "folder-rail-list" });
  const folderBar = h(
    "aside",
    {
      class: "card folder-rail",
      id: "qb-folder-bar",
      "aria-label": "Folders",
    },
    h(
      "div",
      { class: "folder-rail-head" },
      h("span", { class: "folder-rail-title" }, "Folders"),
      newFolderBtn,
    ),
    folderRailList,
  );
  const folderBanner = h("div", {
    class: "folder-banner",
    id: "qb-folder-banner",
    hidden: true,
  });

  // ---------- list ----------
  const countText = h("p", { class: "sub" }, "Loading…");
  const tbody = h("tbody");

  // ---------- selection and the bulk action bar ----------
  const headPick = h("input", {
    type: "checkbox",
    class: "pick",
    id: "qb-pick-all",
    "aria-label": "Select every question on this page",
  });
  const bulkCount = h("span", { class: "bulk-count", role: "status" });
  const bulkOff = h("span", { class: "hint" });
  const bulkNote = h("span", { class: "hint bulk-note", role: "status" });
  const bulkActions = h("div", { class: "bulk-actions" });
  const bulkAll = h("div", { class: "bulk-all" });
  const bulkbar = h(
    "div",
    {
      class: "bulkbar",
      role: "region",
      "aria-label": "Bulk actions",
      hidden: true,
    },
    h("div", { class: "bulk-summary" }, bulkCount, bulkOff, bulkNote),
    bulkActions,
    bulkAll,
  );
  headPick.addEventListener("change", () => setPageSelected(headPick.checked));

  const table = h(
    "table",
    { class: "qtable" },
    h(
      "thead",
      {},
      h(
        "tr",
        {},
        h("th", { class: "col-pick" }, headPick),
        h("th", {}, "Question"),
        h("th", { class: "col-class" }, "Class"),
        h("th", { class: "col-diff" }, "Diff"),
        h("th", { class: "col-media" }, "Media"),
        h("th", { class: "col-used" }, "Used"),
        h("th", { class: "col-action" }, "Action"),
      ),
    ),
  );
  table.append(tbody);
  const status = h("div", { class: "list-status", role: "status" });
  const pager = h("div", { class: "pager" });
  const preview = h("aside", {
    class: "card preview",
    "aria-label": "Question preview",
    hidden: true,
  });

  // ---------- the duplicate notice (mockup 6) ----------
  const banner = h("div", { class: "banner", role: "status", hidden: true });

  function carryActiveFolder() {
    const active = state.filters.topic;
    try {
      if (active && active !== "__none__") {
        sessionStorage.setItem(ACTIVE_FOLDER_KEY, active);
      } else {
        sessionStorage.removeItem(ACTIVE_FOLDER_KEY);
      }
    } catch {
      /* ignore storage errors */
    }
  }
  const addButton = h(
    "a",
    { class: "btn", href: "#/questions/new" },
    icon("plus"),
    "Add question",
  );
  addButton.addEventListener("click", carryActiveFolder);
  const importButton = h("a", {
    class: "btn ghost",
    href: "#/questions/import",
  }, "Import");
  importButton.addEventListener("click", carryActiveFolder);

  mount(
    container,
    h(
      "div",
      { class: "head" },
      h("div", {}, h("h1", {}, "Question bank"), countText),
      h("div", { class: "head-actions" }, importButton, addButton),
    ),
    h(
      "div",
      { class: "qb-explorer" },
      folderBar,
      h(
        "div",
        { class: "qb-main" },
        folderBanner,
        h(
          "div",
          { class: "toolbar" },
          h(
            "label",
            { class: "search", for: "qb-search" },
            icon("search"),
            search,
          ),
          classSelect,
          topicSelect,
          difficultySelect,
          typeSelect,
          usedSelect,
          sortSelect,
          h(
            "label",
            { class: "check", for: "qb-archived" },
            archivedBox,
            "Show archived",
          ),
          resetFiltersBtn,
        ),
        banner,
        bulkbar,
        h(
          "div",
          { class: "qb-layout" },
          h("div", { class: "card list-card" }, table, status, pager),
          preview,
        ),
      ),
    ),
  );

  // ---------- loading the list ----------
  /**
   * Placeholders while the first page loads, so an empty table is never
   * mistaken for "no questions". Replaced by the real rows (or the error
   * state) the moment the answer arrives. Later pages keep the old rows.
   */
  function paintSkeleton() {
    const bar = (width) =>
      h("span", { class: "skel", style: `width:${width}` });
    tbody.replaceChildren(
      ...Array.from({ length: 6 }, () =>
        h(
          "tr",
          { class: "skel-row", "aria-hidden": "true" },
          h("td", { class: "col-pick" }, bar("16px")),
          h("td", {}, bar("72%"), bar("42%")),
          h("td", { class: "col-class" }, bar("55%")),
          h("td", { class: "col-diff" }, bar("45%")),
          h("td", { class: "col-media" }),
          h("td", { class: "col-used" }, bar("55%")),
          h("td", { class: "col-action" }, bar("40px")),
        )),
    );
  }

  async function load() {
    const id = ++state.requestId; // an older answer must never replace a newer one
    status.className = "list-status";
    status.replaceChildren(h("span", {}, "Loading…"));
    if (state.items.length === 0) paintSkeleton();
    try {
      const res = await questionBank.list(filtersFor(state.page, PAGE_SIZE));
      if (id !== state.requestId) return;
      state.items = res.items;
      state.total = res.total;
      if (typeof res.all_count === "number") state.allCount = res.all_count;
      if (typeof res.uncategorized_count === "number") {
        state.uncategorizedCount = res.uncategorized_count;
      }
      for (const q of res.items) state.byId.set(q.id, q);
      // The page shrank (for example after deleting the last question on it): go back one page.
      if (state.items.length === 0 && state.total > 0 && state.page > 1) {
        state.page = Math.max(1, Math.ceil(state.total / PAGE_SIZE));
        return load();
      }
      renderFolderBar();
      renderList();
    } catch (err) {
      if (id !== state.requestId || ignorable(err)) return;
      renderLoadError(err);
    }
  }

  function renderLoadError(err) {
    tbody.replaceChildren();
    pager.replaceChildren();
    const retry = h(
      "button",
      { class: "btn small", type: "button" },
      "Try again",
    );
    retry.addEventListener("click", load);
    status.className = "list-status error";
    status.replaceChildren(
      h("span", {}, `Could not load questions. ${errorText(err)}`),
      retry,
    );
  }

  function syncFilterVisuals() {
    const active = [
      [classSelect, state.filters.class_label],
      [topicSelect, state.filters.topic],
      [difficultySelect, state.filters.difficulty],
      [typeSelect, state.filters.type],
      [usedSelect, state.filters.used],
    ];
    for (const [el, val] of active) {
      el.classList.toggle("active", Boolean(val));
    }
    const anyFilter = Boolean(
      state.filters.q ||
        state.filters.class_label ||
        state.filters.topic ||
        state.filters.difficulty ||
        state.filters.type ||
        state.filters.used,
    );
    resetFiltersBtn.hidden = !anyFilter;
    for (const btn of folderBar.querySelectorAll(".folder-chip")) {
      const isCurrent = (btn.dataset.folder || "") ===
        (state.filters.topic || "");
      btn.classList.toggle("on", isCurrent);
      btn.setAttribute("aria-pressed", String(isCurrent));
    }
  }

  function activeFolderObj() {
    const t = state.filters.topic || "";
    if (!t || t === "__none__") return null;
    return topicCounts.find(
      (x) => x.name.toLowerCase() === t.toLowerCase(),
    ) || null;
  }

  function renderFolderBanner() {
    const active = state.filters.topic || "";
    if (!active) {
      folderBanner.hidden = true;
      folderBanner.replaceChildren();
      return;
    }
    if (active === "__none__") {
      const n = state.uncategorizedCount ?? state.total;
      folderBanner.replaceChildren(
        h(
          "div",
          { class: "folder-banner-info" },
          icon("inbox"),
          h(
            "div",
            {},
            h("strong", { class: "folder-banner-name" }, "Uncategorized"),
            h(
              "span",
              { class: "hint" },
              ` · ${n} question${n === 1 ? "" : "s"} not in any folder yet`,
            ),
          ),
        ),
        h(
          "div",
          { class: "folder-banner-actions" },
          h(
            "button",
            {
              class: "btn small ghost",
              type: "button",
              onclick: () => {
                topicSelect.value = "";
                setFilter("topic", "");
              },
            },
            "Show all questions",
          ),
        ),
      );
      folderBanner.hidden = false;
      return;
    }
    const obj = activeFolderObj();
    const count = obj ? (obj.question_count ?? 0) : state.total;
    const createExamBtn = h(
      "button",
      {
        class: "btn small",
        id: "qb-folder-create-exam",
        type: "button",
      },
      "Create exam",
    );
    createExamBtn.addEventListener("click", () => createExamFromFolder(active));
    const renameBtn = h(
      "button",
      {
        class: "btn small ghost",
        id: "qb-folder-rename",
        type: "button",
      },
      "Rename",
    );
    renameBtn.addEventListener("click", () => {
      if (obj) openRenameFolder(obj);
    });
    const deleteBtn = h(
      "button",
      {
        class: "btn small ghost folder-delete-btn",
        id: "qb-folder-delete",
        type: "button",
      },
      icon("trash"),
      "Delete",
    );
    deleteBtn.addEventListener("click", () => {
      if (obj) openDeleteFolder(obj);
    });

    folderBanner.replaceChildren(
      h(
        "div",
        { class: "folder-banner-info" },
        icon("folder"),
        h(
          "div",
          {},
          h("strong", { class: "folder-banner-name" }, obj?.name || active),
          h(
            "span",
            { class: "hint" },
            ` · ${count} question${count === 1 ? "" : "s"}`,
          ),
        ),
      ),
      h(
        "div",
        { class: "folder-banner-actions" },
        createExamBtn,
        obj ? renameBtn : null,
        obj ? deleteBtn : null,
      ),
    );
    folderBanner.hidden = false;
  }

  function renderFolderBar() {
    const makeItem = (folderValue, label, count, iconName, topicId = null) => {
      const attrs = {
        class: "folder-item folder-chip",
        type: "button",
        "data-folder": folderValue,
        "aria-pressed": String((state.filters.topic || "") === folderValue),
      };
      if (topicId) attrs["data-topic-id"] = topicId;
      const btn = h(
        "button",
        attrs,
        h(
          "span",
          { class: "folder-item-label" },
          icon(iconName),
          h("span", { class: "folder-item-name" }, label),
        ),
        count !== null && count !== undefined
          ? h("span", { class: "folder-chip-count" }, String(count))
          : null,
      );
      btn.addEventListener("click", () => {
        topicSelect.value = folderValue;
        setFilter("topic", folderValue);
      });
      return btn;
    };

    const items = [
      makeItem("", "All questions", state.allCount, "grid"),
      makeItem("__none__", "Uncategorized", state.uncategorizedCount, "inbox"),
    ];
    if (topicCounts.length > 0) {
      items.push(h("hr", { class: "folder-rail-sep" }));
      for (const t of topicCounts) {
        items.push(
          makeItem(t.name, t.name, t.question_count ?? 0, "folder", t.id),
        );
      }
    } else {
      items.push(
        h(
          "p",
          { class: "hint folder-rail-empty" },
          "No folders yet. Press + New to organize your questions.",
        ),
      );
    }
    folderRailList.replaceChildren(...items);
    syncFilterVisuals();
    renderFolderBanner();
  }

  async function refreshTopics() {
    try {
      const topics = await questionBank.topics();
      topicCounts = topics;
      topicNames = topics.map((t) => t.name);
      topicSelect.replaceChildren(
        h("option", { value: "" }, "All folders"),
        h("option", { value: "__none__" }, "Uncategorized"),
        ...topics.map((t) =>
          h(
            "option",
            { value: t.name },
            `${t.name} (${t.question_count || 0})`,
          )
        ),
      );
      topicSelect.value = state.filters.topic || "";
      renderFolderBar();
    } catch {
      /* filters still work without suggestions */
    }
  }

  newFolderBtn.addEventListener("click", async () => {
    const created = await folderNameDialog({
      title: "New folder",
      message: "Create a folder to group questions by topic, chapter, or term.",
      confirmLabel: "Create folder",
      onSubmit: (name) => questionBank.createTopic(name),
    });
    if (!created) return;
    await refreshTopics();
    const name = created.name || created;
    toast(
      created.created === false
        ? `Folder "${name}" already exists.`
        : `Folder "${name}" created.`,
    );
    topicSelect.value = name;
    setFilter("topic", name);
  });

  async function openRenameFolder(folder) {
    const renamed = await folderNameDialog({
      title: `Rename "${folder.name}"`,
      message:
        "All of your questions in this folder will stay inside it. Typing an existing folder name merges them together.",
      initialValue: folder.name,
      confirmLabel: "Save name",
      onSubmit: (name) => questionBank.renameTopic(folder.id, name),
    });
    if (!renamed) return;
    const nextName = renamed.name || folder.name;
    state.filters.topic = nextName;
    await refreshTopics();
    topicSelect.value = nextName;
    await load();
    toast(
      renamed.merged
        ? `Folder merged into "${nextName}".`
        : `Folder renamed to "${nextName}".`,
    );
  }

  async function openDeleteFolder(folder) {
    const ok = await confirmDialog({
      title: `Delete folder "${folder.name}"?`,
      message:
        "Questions inside will NOT be deleted — they will stay safe in your question bank under Uncategorized.",
      confirmLabel: "Delete folder",
      danger: true,
    });
    if (!ok) return;
    try {
      const res = await questionBank.deleteTopic(folder.id);
      const moved = res?.uncategorized ?? 0;
      toast(
        moved > 0
          ? `Folder "${folder.name}" deleted. ${moved} question${
            moved === 1 ? "" : "s"
          } moved to Uncategorized.`
          : `Folder "${folder.name}" deleted.`,
      );
      state.filters.topic = "";
      topicSelect.value = "";
      state.page = 1;
      await refreshTopics();
      await load();
    } catch (err) {
      if (!ignorable(err)) toast(errorText(err), "error");
    }
  }

  async function createExamFromFolder(folderName) {
    const btn = folderBanner.querySelector("#qb-folder-create-exam");
    if (btn) btn.disabled = true;
    try {
      const allQs = [];
      const first = await questionBank.list({
        topic: folderName,
        archived: false,
        page: 1,
        page_size: 100,
      });
      allQs.push(...first.items);
      const totalPages = Math.min(2, Math.ceil(first.total / 100));
      for (let p = 2; p <= totalPages; p++) {
        const next = await questionBank.list({
          topic: folderName,
          archived: false,
          page: p,
          page_size: 100,
        });
        allQs.push(...next.items);
        if (next.items.length < 100) break;
      }
      if (allQs.length === 0) {
        toast(
          `Folder "${folderName}" has no active questions yet. Add or move questions into it first.`,
          "warn",
        );
        return;
      }
      const capped = allQs.slice(0, 200);
      if (first.total > 200) {
        toast(
          `Loaded the first 200 questions from "${folderName}" (exam limit is 200).`,
          "warn",
        );
      }
      const payload = {
        folder: folderName,
        questions: capped.map((q) => ({
          id: q.id,
          body: q.body ?? "Question",
          type: q.type ?? "multiple_choice",
          weight: q.default_weight ?? q.weight ?? 1,
        })),
      };
      try {
        sessionStorage.setItem(
          DRAFT_EXAM_QUESTIONS_KEY,
          JSON.stringify(payload),
        );
      } catch {
        /* ignore storage errors */
      }
      location.hash = "#/exams/new";
    } catch (err) {
      if (!ignorable(err)) toast(errorText(err), "error");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function renderList() {
    syncFilterVisuals();
    const filtered = Object.entries(state.filters).some(([k, v]) =>
      k !== "sort" && v !== "" && v !== false
    );
    const n = state.total;
    const noun = filtered
      ? (n === 1 ? "question matches" : "questions match")
      : n === 1
      ? "question"
      : "questions";
    countText.textContent = `${n} ${noun}${
      state.filters.archived ? " (archived)" : ""
    }`;

    tbody.replaceChildren(...state.items.map(row));
    status.className = "list-status";
    if (state.items.length === 0) {
      const onlyFolderFilter = Boolean(
        state.filters.topic &&
          state.filters.topic !== "__none__" &&
          !state.filters.q &&
          !state.filters.class_label &&
          !state.filters.difficulty &&
          !state.filters.type &&
          !state.filters.used &&
          !state.filters.archived,
      );
      if (onlyFolderFilter) {
        const addHere = h(
          "a",
          { class: "btn small", href: "#/questions/new" },
          icon("plus"),
          "Add question here",
        );
        addHere.addEventListener("click", carryActiveFolder);
        const importHere = h(
          "a",
          { class: "btn small ghost", href: "#/questions/import" },
          "Import here",
        );
        importHere.addEventListener("click", carryActiveFolder);
        status.replaceChildren(
          h("span", {}, `Folder "${state.filters.topic}" is empty.`),
          addHere,
          importHere,
        );
      } else {
        const clear = filtered
          ? h(
            "button",
            { class: "btn small ghost", type: "button" },
            "Clear filters",
          )
          : null;
        if (clear) clear.addEventListener("click", clearFilters);
        status.replaceChildren(
          h(
            "span",
            {},
            filtered
              ? "No questions match these filters."
              : state.filters.archived
              ? "No archived questions."
              : "No questions yet.",
          ),
          clear,
        );
      }
    } else {
      status.replaceChildren();
    }
    renderPager();
    updateSelection();
  }

  function row(q) {
    const link = h("button", {
      class: "qlink",
      type: "button",
      "aria-pressed": String(q.id === state.selectedId),
    }, plainText(q.body, 150));
    link.addEventListener("click", () => select_(q.id));
    const pick = h("input", {
      type: "checkbox",
      class: "pick",
      checked: state.selected.has(q.id),
      "aria-label": `Select: ${plainText(q.body, 60)}`,
    });
    pick.addEventListener("change", () => {
      if (pick.checked) state.selected.add(q.id);
      else state.selected.delete(q.id);
      pick.closest("tr").classList.toggle("picked", pick.checked);
      updateSelection();
    });
    const media = h(
      "td",
      { class: "col-media" },
      q.has_audio ? icon("audio", "Has audio") : null,
      q.has_image ? icon("image", "Has image") : null,
    );
    return h(
      "tr",
      {
        class: [
          q.id === state.selectedId ? "sel" : "",
          state.selected.has(q.id) ? "picked" : "",
        ].filter(Boolean).join(" "),
        "data-id": q.id,
      },
      h("td", { class: "col-pick" }, pick),
      h(
        "td",
        { class: "qcell" },
        link,
        h(
          "small",
          {},
          [
            TYPE_LABEL[q.type] || q.type,
            q.topic,
            q.has_passage ? "reading text" : null,
          ].filter(Boolean).join(", "),
        ),
      ),
      h(
        "td",
        { class: "col-class" },
        q.class_labels.map((l) => h("span", { class: "tag" }, l)),
      ),
      h(
        "td",
        { class: "col-diff" },
        DIFFICULTY_LABEL[q.difficulty] || q.difficulty,
      ),
      media,
      h("td", { class: "col-used" }, usedText(q.used_in_exams)),
      h(
        "td",
        { class: "col-action" },
        h(
          "a",
          {
            class: "btn small ghost edit-btn",
            href: `#/questions/edit/${q.id}`,
            "aria-label": `Edit question: ${plainText(q.body, 40)}`,
          },
          icon("pencil"),
          "Edit",
        ),
      ),
    );
  }

  function renderPager() {
    const pages = Math.max(1, Math.ceil(state.total / PAGE_SIZE));
    if (state.total === 0) return pager.replaceChildren();
    const from = (state.page - 1) * PAGE_SIZE + 1;
    const to = Math.min(state.page * PAGE_SIZE, state.total);
    const prev = h(
      "button",
      {
        class: "btn small ghost",
        type: "button",
        disabled: state.page <= 1,
        "aria-label": "Previous page",
      },
      icon("left"),
      "Previous",
    );
    const next = h(
      "button",
      {
        class: "btn small ghost",
        type: "button",
        disabled: state.page >= pages,
        "aria-label": "Next page",
      },
      "Next",
      icon("right"),
    );
    prev.addEventListener("click", () => {
      state.page--;
      load();
    });
    next.addEventListener("click", () => {
      state.page++;
      load();
    });
    pager.replaceChildren(
      h(
        "span",
        { class: "hint" },
        `Showing ${from} to ${to} of ${state.total}`,
      ),
      h("span", { class: "pager-buttons" }, prev, next),
    );
  }

  // ---------- the duplicate scan (one whole-bank lookup, not one per filter change) ----------
  async function loadDuplicates() {
    try {
      const groups = await questionBank.duplicateGroups();
      const count = groups.question_count || 0;
      if (count === 0) return hideBanner();
      const review = h(
        "button",
        { class: "banner-action", type: "button" },
        "Review",
      );
      review.addEventListener("click", () => duplicateGroupsDialog(groups));
      banner.replaceChildren(
        h(
          "span",
          { class: "row" },
          icon("alert"),
          count === 1
            ? "1 question looks like a duplicate of another."
            : `${count} questions look like duplicates of each other.`,
        ),
        review,
      );
      banner.hidden = false;
    } catch (err) {
      // The list matters more than the notice, so a scan that fails only hides the banner. The editor
      // still warns while a question is written, and check_duplicates still works.
      if (!ignorable(err)) console.warn("the duplicate scan failed", err);
      hideBanner();
    }
  }
  function hideBanner() {
    banner.hidden = true;
    banner.replaceChildren();
  }

  // ---------- filters ----------
  function setFilter(key, value) {
    state.filters[key] = value;
    state.page = 1;
    syncFilterVisuals();
    renderFolderBanner();
    load();
  }
  const searchLater = debounce(() => setFilter("q", search.value.trim()), 300);
  search.addEventListener("input", searchLater);
  classSelect.addEventListener(
    "change",
    () => setFilter("class_label", classSelect.value),
  );
  topicSelect.addEventListener(
    "change",
    () => setFilter("topic", topicSelect.value),
  );
  difficultySelect.addEventListener(
    "change",
    () => setFilter("difficulty", difficultySelect.value),
  );
  typeSelect.addEventListener(
    "change",
    () => setFilter("type", typeSelect.value),
  );
  usedSelect.addEventListener(
    "change",
    () => setFilter("used", usedSelect.value),
  );
  sortSelect.addEventListener(
    "change",
    () => setFilter("sort", sortSelect.value),
  );
  // The archived switch is the one filter that changes what the bar's Archive/Restore button would do, so
  // it clears the selection instead of leaving a tick that could mean the opposite action a moment later.
  archivedBox.addEventListener("change", () => {
    closePreview();
    clearSelection();
    setFilter("archived", archivedBox.checked);
  });

  function clearFilters() {
    Object.assign(state.filters, {
      q: "",
      topic: "",
      difficulty: "",
      type: "",
      class_label: "",
      used: "",
    });
    search.value = "";
    classSelect.value = "";
    topicSelect.value = "";
    difficultySelect.value = "";
    typeSelect.value = "";
    usedSelect.value = "";
    state.page = 1;
    syncFilterVisuals();
    renderFolderBanner();
    load();
  }

  // ---------- preview ----------
  function select_(id) {
    state.selectedId = id;
    for (const tr of tbody.children) {
      const on = tr.dataset.id === id;
      tr.classList.toggle("sel", on);
      tr.querySelector(".qlink").setAttribute("aria-pressed", String(on));
    }
    loadPreview(id);
  }

  function closePreview() {
    state.selectedId = null;
    for (const tr of tbody.children) {
      tr.classList.remove("sel");
      const btn = tr.querySelector(".qlink");
      if (btn) btn.setAttribute("aria-pressed", "false");
    }
    preview.hidden = true;
    preview.replaceChildren();
  }

  async function loadPreview(id) {
    preview.hidden = false;
    preview.replaceChildren(h("p", { class: "hint" }, "Loading…"));
    if (matchMedia("(max-width: 900px)").matches) {
      preview.scrollIntoView({ block: "nearest" });
    }
    try {
      const q = await questionBank.get(id).then(attachMediaUrls);
      if (state.selectedId !== id) return;
      renderPreview(q);
    } catch (err) {
      if (state.selectedId !== id || ignorable(err)) return;
      const retry = h(
        "button",
        { class: "btn small", type: "button" },
        "Try again",
      );
      retry.addEventListener("click", () => loadPreview(id));
      preview.replaceChildren(
        h("div", { class: "notice error", role: "alert" }, errorText(err)),
        retry,
      );
    }
  }

  function renderPreview(q) {
    const closeBtn = h(
      "button",
      {
        class: "btn small ghost preview-close",
        id: "qb-preview-close",
        type: "button",
        "aria-label": "Close preview",
        title: "Close preview",
      },
      "✕",
    );
    closeBtn.addEventListener("click", closePreview);
    const previewBar = h(
      "div",
      { class: "preview-bar" },
      h("span", { class: "preview-bar-title" }, "Question preview"),
      closeBtn,
    );
    const edit = h("a", {
      class: "btn small",
      href: `#/questions/edit/${q.id}`,
    }, "Edit");
    const toggle = h(
      "button",
      { class: "btn small ghost", type: "button" },
      q.is_archived ? "Restore" : "Archive",
    );
    const del = h(
      "button",
      { class: "btn small danger", type: "button" },
      "Delete",
    );
    toggle.addEventListener(
      "click",
      () => (q.is_archived ? restoreQuestion(q) : archiveQuestion(q)),
    );
    del.addEventListener("click", () => deleteQuestion(q));
    preview.replaceChildren(
      previewBar,
      ...questionView(q),
      h("div", { class: "preview-actions" }, edit, toggle, del),
    );
  }

  // ---------- actions ----------
  async function archiveQuestion(q) {
    try {
      await questionBank.archive(q.id);
      toast("Question archived. Show archived questions to restore it.");
      closePreview();
      load();
      refreshTopics();
      loadDuplicates();
    } catch (err) {
      if (!ignorable(err)) toast(errorText(err), "error");
    }
  }
  async function restoreQuestion(q) {
    try {
      await questionBank.restore(q.id);
      toast("Question restored.");
      closePreview();
      load();
      refreshTopics();
      loadDuplicates();
    } catch (err) {
      if (!ignorable(err)) toast(errorText(err), "error");
    }
  }
  async function deleteQuestion(q) {
    const used = q.used_in_exams > 0;
    const ok = await confirmDialog({
      title: used ? "Archive this question?" : "Delete this question?",
      message: used
        ? `This question is used in ${
          usedText(q.used_in_exams)
        }, so it will be archived instead of deleted. Old results stay correct, and you can restore it later.`
        : "This permanently deletes the question. This cannot be undone.",
      confirmLabel: used ? "Archive" : "Delete",
      danger: !used,
    });
    if (!ok) return;
    try {
      const result = await questionBank.remove(q.id);
      toast(
        result === "deleted"
          ? "Question deleted."
          : "Question archived because exams use it.",
      );
      closePreview();
      load();
      refreshTopics();
      loadDuplicates();
    } catch (err) {
      if (!ignorable(err)) toast(errorText(err), "error");
    }
  }

  // ---------- bulk actions ----------
  const SELECT_PAGE = 100; // the list API's own page-size cap
  const BULK_MAX = 500; // the most questions one change may touch; the Edge layer and the database enforce it too

  /** The filters exactly as the list API wants them, so the list, the pager and "select all" cannot drift. */
  function filtersFor(page, pageSize) {
    const out = { page, page_size: pageSize };
    for (const [key, value] of Object.entries(state.filters)) {
      if (value !== "" && value !== false) out[key] = value;
    }
    return out;
  }

  function setPageSelected(on) {
    for (const q of state.items) {
      if (on) state.selected.add(q.id);
      else state.selected.delete(q.id);
    }
    syncRows();
  }

  /** Matches the rows to the selection without rebuilding the table, so focus and scroll are not lost. */
  function syncRows() {
    for (const tr of tbody.children) {
      const picked = state.selected.has(tr.dataset.id);
      const box = tr.querySelector(".pick");
      if (box) box.checked = picked;
      tr.classList.toggle("picked", picked);
    }
    updateSelection();
  }

  function clearSelection() {
    if (state.selected.size === 0) return;
    state.selected.clear();
    bulkNote.textContent = "";
    syncRows();
  }

  /** Keeps the header checkbox, the counter, the bar, its buttons and the "select all" offer in step. */
  function updateSelection() {
    const pageIds = state.items.map((q) => q.id);
    const onPage = pageIds.filter((id) => state.selected.has(id)).length;
    const n = state.selected.size;

    headPick.checked = pageIds.length > 0 && onPage === pageIds.length;
    headPick.indeterminate = onPage > 0 && onPage < pageIds.length; // half the page ticked
    headPick.disabled = pageIds.length === 0;

    bulkbar.hidden = n === 0;
    bulkActions.replaceChildren();
    bulkAll.replaceChildren();
    bulkAll.hidden = true;
    if (n === 0) {
      bulkCount.textContent = "";
      bulkOff.textContent = "";
      return;
    }

    bulkCount.textContent = `${n} question${n === 1 ? "" : "s"} selected`;
    const offPage = n - onPage;
    bulkOff.textContent = offPage > 0 ? `· ${offPage} not on this page` : "";

    const createExam = h(
      "button",
      {
        class: "btn small",
        type: "button",
        id: "qb-bulk-create-exam",
      },
      "Create exam",
    );
    createExam.addEventListener("click", createExamFromSelected);
    const edit = h(
      "button",
      { class: "btn small ghost", type: "button" },
      "Edit…",
    );
    edit.addEventListener("click", openBulkEdit);
    const folder = h(
      "button",
      { class: "btn small ghost", type: "button", id: "qb-bulk-folder" },
      "Move to folder…",
    );
    folder.addEventListener("click", openBulkFolder);
    const toggle = h(
      "button",
      { class: "btn small ghost", type: "button" },
      state.filters.archived ? "Restore" : "Archive",
    );
    toggle.addEventListener(
      "click",
      () => bulkSetArchived(!state.filters.archived),
    );
    const toExam = h(
      "button",
      { class: "btn small ghost", type: "button" },
      "Add to exam…",
    );
    toExam.addEventListener("click", () => openExamQuestions("add"));
    const offExam = h(
      "button",
      { class: "btn small ghost", type: "button" },
      "Remove from exam…",
    );
    offExam.addEventListener("click", () => openExamQuestions("remove"));
    const clear = h(
      "button",
      { class: "btn small ghost", type: "button" },
      "Clear",
    );
    clear.addEventListener("click", clearSelection);
    if (state.filters.archived) {
      bulkActions.append(edit, folder, toExam, offExam, toggle, clear);
    } else {
      bulkActions.append(
        createExam,
        edit,
        folder,
        toExam,
        offExam,
        toggle,
        clear,
      );
    }

    if (pageIds.length > 0 && onPage === pageIds.length && n < state.total) {
      const all = h(
        "button",
        { class: "link-btn", type: "button" },
        `Select all ${state.total} matching questions`,
      );
      all.addEventListener("click", selectAllMatching);
      bulkAll.append(
        h(
          "span",
          {},
          `All ${pageIds.length} question${
            pageIds.length === 1 ? "" : "s"
          } on this page are selected. `,
        ),
        all,
      );
      bulkAll.hidden = false;
    }
  }

  /**
   * "All N matching questions": the ids of the whole filter result, not just the page on screen. The list API
   * caps a page at 100, so this walks the pages the way the pager does. When the filter matches more than one
   * change may touch it says so instead of quietly selecting the first 500 — a partial bulk change nobody
   * asked for is worse than being told to narrow the filter.
   */
  async function selectAllMatching() {
    const total = state.total;
    if (total > BULK_MAX) {
      bulkNote.textContent =
        `These filters match ${total} questions; a bulk change works on up to ${BULK_MAX} at a time. Narrow the filters, or tick the ones you want.`;
      return;
    }
    bulkNote.textContent = "Selecting…";
    try {
      const ids = [];
      const pages = Math.max(1, Math.ceil(total / SELECT_PAGE));
      for (let page = 1; page <= pages; page++) {
        const res = await questionBank.list(filtersFor(page, SELECT_PAGE));
        for (const item of res.items) {
          ids.push(item.id);
          state.byId.set(item.id, item);
        }
        if (res.items.length < SELECT_PAGE) break;
      }
      for (const id of ids) state.selected.add(id);
      bulkNote.textContent = "";
      syncRows();
    } catch (err) {
      bulkNote.textContent = ignorable(err) ? "" : errorText(err);
    }
  }

  /** What the server reported, said plainly — never "success" when part of it did not happen. */
  function resultText(res) {
    const updated = res.updated || 0;
    const unchanged = res.unchanged || 0;
    const missing = res.missing || 0;
    if (updated === 0 && missing === 0) {
      return "Nothing changed — those questions already looked like that.";
    }
    const parts = [`${updated} question${updated === 1 ? "" : "s"} updated`];
    if (unchanged > 0) parts.push(`${unchanged} already looked like that`);
    if (missing > 0) {
      parts.push(`${missing} ${missing === 1 ? "is" : "are"} no longer there`);
    }
    return `${parts.join(" · ")}.`;
  }

  /** The one place a bulk change is sent and reported; a failure travels on, to be shown where the form is. */
  async function runBulk(ids, changes) {
    const res = await questionBank.bulkUpdate(ids, changes);
    toast(resultText(res));
    return res;
  }

  async function bulkSetArchived(archived) {
    const ids = [...state.selected];
    if (ids.length === 0) return;
    const noun = ids.length === 1 ? "question" : "questions";
    const ok = await confirmDialog({
      title: archived
        ? `Archive ${ids.length} ${noun}?`
        : `Restore ${ids.length} ${noun}?`,
      message: archived
        ? "They stay in the question bank and old results keep working, but they are hidden from the list and cannot be used in a new exam. You can restore them later."
        : "They come back into the question bank and can be used in exams again.",
      confirmLabel: archived ? "Archive" : "Restore",
    });
    if (!ok) return;
    bulkNote.textContent = "Saving…";
    try {
      await runBulk(ids, { archived });
      clearSelection();
      await load();
      refreshTopics();
      loadDuplicates();
    } catch (err) {
      if (ignorable(err)) return;
      bulkNote.textContent = errorText(err);
      toast(errorText(err), "error");
    }
  }

  function createExamFromSelected() {
    const ids = [...state.selected];
    if (ids.length === 0) return;
    if (ids.length > 200) {
      toast("An exam can hold at most 200 questions.", "warn");
      return;
    }
    const payload = ids.map((id) => {
      const q = state.byId.get(id);
      return {
        id,
        body: q?.body ?? "Question",
        type: q?.type ?? "multiple_choice",
        weight: q?.default_weight ?? q?.weight ?? 1,
      };
    });
    try {
      sessionStorage.setItem(DRAFT_EXAM_QUESTIONS_KEY, JSON.stringify(payload));
    } catch {
      /* ignore storage errors */
    }
    location.hash = "#/exams/new";
  }

  /**
   * "Add to exam…" / "Remove from exam…": the ticked questions and one exam, in one act. The exam list is
   * only fetched when one of these buttons is used (the bulk bar is not the place to load every exam), and
   * the dialog refuses an exam that cannot take the change before the request is even sent.
   */
  async function openExamQuestions(mode) {
    const ids = [...state.selected];
    if (ids.length === 0) return;
    bulkNote.textContent = "Loading exams…";
    let examList;
    try {
      examList = await exams.list({});
    } catch (err) {
      bulkNote.textContent = "";
      if (ignorable(err)) return;
      bulkNote.textContent = errorText(err);
      toast(errorText(err), "error");
      return;
    }
    bulkNote.textContent = "";
    const applied = await examQuestionsDialog({
      mode,
      count: ids.length,
      exams: examList,
      // A failure travels on, so the dialog shows it where the choice is instead of the toast
      // disappearing before it can be read.
      onApply: async (examId) => {
        const result = await exams.bulkQuestions(examId, mode, ids);
        toast(examQuestionsResult(mode, result));
        clearSelection();
        await load();
      },
    });
    if (!applied) return; // closed without applying: the ticks are still there
  }

  function openBulkEdit() {
    const ids = [...state.selected];
    if (ids.length === 0) return;
    bulkNote.textContent = "";
    bulkEditDialog({
      count: ids.length,
      topics: topicNames,
      suggestLabels: (prefix) => questionBank.classLabels(prefix),
      onApply: (changes) => runBulk(ids, changes),
    }).then((applied) => {
      if (!applied) return; // closed without applying: the form is gone, the ticks are still there
      clearSelection();
      load();
      refreshTopics();
    });
  }

  async function openBulkFolder() {
    const ids = [...state.selected];
    if (ids.length === 0) return;
    bulkNote.textContent = "";
    const folderName = await folderDialog({
      count: ids.length,
      folders: topicNames,
    });
    if (folderName === null) return;
    try {
      await runBulk(ids, { topic: folderName });
      toast(
        folderName
          ? `${ids.length} question${
            ids.length === 1 ? "" : "s"
          } moved to folder "${folderName}".`
          : `${ids.length} question${
            ids.length === 1 ? "" : "s"
          } removed from folder.`,
      );
      clearSelection();
      await load();
      await refreshTopics();
    } catch (err) {
      if (!ignorable(err)) toast(errorText(err), "bad");
    }
  }

  // ---------- start ----------
  load();
  loadDuplicates();
  refreshTopics();
  questionBank.classLabels().then((labels) => {
    for (const l of labels) {
      classSelect.append(h("option", { value: l.label }, l.label));
    }
  }).catch(() => {});
}
