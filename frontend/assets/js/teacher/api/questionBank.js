import { callStaffFunction } from "../../core/api.js";

/** Question bank calls. Every call is one POST { action, ... } to the question-bank function. */
const call = (body) =>
  callStaffFunction("question-bank", { method: "POST", body });

export const questionBank = {
  list: (filters) => call({ action: "list", ...filters }),
  get: (id) => call({ action: "get", id }).then((r) => r.question),
  topics: () => call({ action: "topics" }).then((r) => r.topics),
  createTopic: (name) =>
    call({ action: "topic_create", name }).then((r) => r.topic),
  renameTopic: (id, name) =>
    call({ action: "topic_rename", id, name }).then((r) => r.topic),
  deleteTopic: (id) =>
    call({ action: "topic_delete", id }).then((r) => r.result),
  classLabels: (prefix) =>
    call({ action: "class_labels", prefix }).then((r) => r.labels),
  remove: (id) => call({ action: "remove", id }).then((r) => r.result),
  archive: (id) => call({ action: "archive", id }),
  restore: (id) => call({ action: "restore", id }),
  /**
   * Change many questions in one request. `changes` holds only what should change (a missing key means
   * "leave it alone"). Returns { matched, updated, unchanged, missing }: how many of the ids were found,
   * how many really changed, how many already looked the way they were asked to, and how many ids no
   * longer exist.
   */
  bulkUpdate: (ids, changes) => call({ action: "bulk_update", ids, changes }),
  save: (question) => call({ action: "save", ...question }).then((r) => r.id),
  checkDuplicates: ({ body, options, excludeId }) =>
    call({ action: "check_duplicates", body, options, exclude_id: excludeId })
      .then((r) => r.matches),
  /** The whole-bank duplicate scan for the list banner: { question_count, exact_groups, similar_pairs }. */
  duplicateGroups: () => call({ action: "duplicate_groups" }),
  passages: (q) => call({ action: "passages", q }).then((r) => r.passages),
  passage: (id) => call({ action: "passage_get", id }).then((r) => r.passage),
  savePassage: ({ id, title, body, media }) =>
    call({ action: "passage_save", id, title, body, media }).then((r) => r.id),
  importCheck: (items) =>
    call({ action: "import_check", items }).then((r) => r.results),
  import: (items) => call({ action: "import", items }),
};
