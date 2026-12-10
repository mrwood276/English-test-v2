"""Browser test of the question bank screen with a mocked server.
Run: python3 -m http.server 8123 --directory frontend   (same terminal command), then  python3 frontend/tests/question_bank_e2e.py
"""
import json, sys, time
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8123/teacher/index.html"
from e2e_harness import Suite

suite = Suite("question_bank_e2e", base=BASE)
suite.install()          # a crash reports itself (CRASH block + log, exit 2) - ISSUE-039
check = suite.check      # the suite's own check(), now counted and located

from mock_server import Server, make_questions

def rows(page): return page.query_selector_all(".qtable tbody tr")
def wait_rows(page, n): page.wait_for_function(f"document.querySelectorAll('.qtable tbody tr').length === {n}")
def qid(n): return f"00000000-0000-4000-8000-{n:012d}"
def pick(page, n): page.check(f"tr[data-id='{qid(n)}'] input.pick")
def bulk(page, label): page.click(f"dialog.bulk-dialog button:has-text('{label}')")
def count_is(page, text): page.wait_for_function(f"document.querySelector('.head .sub').textContent === '{text}'")

with sync_playwright() as pw:
    browser = pw.chromium.launch()
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    errors = []
    suite.watch(page, errors)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    srv = Server()
    page.route("**/fonts.googleapis.com/**", lambda r: r.fulfill(status=200, body="", content_type="text/css"))
    page.route("**/functions/v1/**", srv.handle)
    page.goto(BASE)
    page.evaluate("sessionStorage.setItem('ENGLISH_TEST_V2_STAFF_SESSION', JSON.stringify({accessToken:'AT',refreshToken:'RT',expiresAt:%d}))" % (int(time.time()) + 3600))
    page.goto(BASE + "#/questions"); page.reload(); page.wait_for_selector(".qtable")
    wait_rows(page, 25)

    # --- list and paging
    check("shows the count", page.inner_text(".head .sub") == "30 questions")
    check("first page has 25 rows", len(rows(page)) == 25)
    check("pager text", "Showing 1 to 25 of 30" in page.inner_text(".pager"))
    check("previous is disabled on the first page", page.is_disabled("button[aria-label='Previous page']"))
    check("question bank is the active menu item", page.get_attribute("a[data-route='#/questions']", "aria-current") == "page")
    page.click("button[aria-label='Next page']"); wait_rows(page, 5)
    check("second page has 5 rows", len(rows(page)) == 5 and "Showing 26 to 30 of 30" in page.inner_text(".pager"))
    check("next is disabled on the last page", page.is_disabled("button[aria-label='Next page']"))
    page.click("button[aria-label='Previous page']"); wait_rows(page, 25)

    # --- the duplicate notice (TASK-020, mockup 6)
    page.wait_for_selector(".banner:not([hidden])")
    scans_before = len(srv.dup_scans)
    check("the notice counts the questions the scan found",
          page.inner_text(".banner .row").strip() == "4 questions look like duplicates of each other.", page.inner_text(".banner .row"))
    check("the scan is asked for as one whole-bank call", srv.dup_scans[-1] == {"action": "duplicate_groups"}, str(srv.dup_scans))
    page.click(".banner button"); page.wait_for_selector("dialog.dup-dialog[open]")
    review = page.inner_text("dialog.dup-dialog")
    check("Review lists the exact group and the pair that reads alike",
          "Same text (2 questions)" in review and "87% alike" in review, review[:200])
    check("the review says how often each question is used", "3 exams" in review and "not used yet" in review, review[:200])
    check("the review shows the question text, not markup", "Question number 7 about Narrative Text" in review)
    check("every question in the review links to its editor",
          [a.get_attribute("href") for a in page.query_selector_all("dialog.dup-dialog .dup-group a")] ==
          ["#/questions/edit/" + f"00000000-0000-4000-8000-{n:012d}" for n in (7, 11, 2, 22)])
    page.keyboard.press("Escape"); page.wait_for_function("document.querySelector('dialog') === null")
    check("escape closes the review", page.query_selector(".banner:not([hidden])") is not None)

    # --- row content, hostile text, media, classes
    hostile = page.query_selector("tr[data-id='00000000-0000-4000-8000-000000000001']")
    check("rows show plain text of rich questions", hostile is not None and "Bold" in hostile.inner_text() and "<" not in hostile.inner_text())
    check("hostile markup does not run", page.evaluate("window.__pwned") is None)
    check("row subtitle shows type and topic", "Multiple choice, Narrative Text" in hostile.inner_text())
    r5 = page.query_selector("tr[data-id='00000000-0000-4000-8000-000000000005']")
    check("audio icon shown for questions with audio", r5.query_selector("[aria-label='Has audio']") is not None)
    r7 = page.query_selector("tr[data-id='00000000-0000-4000-8000-000000000007']")
    check("image icon shown for questions with an image", r7.query_selector("[aria-label='Has image']") is not None)
    r3 = page.query_selector("tr[data-id='00000000-0000-4000-8000-000000000003']")
    check("class labels shown as tags", "XII TKJ A" in r3.inner_text() and "XII TKJ B" in r3.inner_text())
    check("usage text", "3 exams" in r3.inner_text() and "Not used" in page.query_selector("tr[data-id='00000000-0000-4000-8000-000000000004']").inner_text())
    check("topic and class suggestions were loaded", page.query_selector("#qb-topic option:has-text('Narrative Text (15)')") is not None and page.query_selector("#qb-class option:has-text('XII TKJ B')") is not None)

    # --- filters
    page.fill("#qb-search", "number 12"); page.wait_for_function("document.querySelector('.head .sub').textContent.includes('matches')")
    check("search is sent after a short pause", srv.calls[-1].get("q") == "number 12" and srv.calls[-1].get("page") == 1)
    check("one match reads well", page.inner_text(".head .sub") == "1 question matches" and len(rows(page)) == 1)
    page.fill("#qb-search", "zzzz nothing"); page.wait_for_selector("text=No questions match these filters.")
    check("empty result explains itself and offers to clear", page.is_visible("button:has-text('Clear filters')"))
    page.click("button:has-text('Clear filters')"); wait_rows(page, 25)
    check("clearing the filters restores the list", page.input_value("#qb-search") == "" and page.inner_text(".head .sub") == "30 questions")
    page.select_option("#qb-difficulty", "hots"); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 10")
    check("difficulty filter", srv.calls[-1].get("difficulty") == "hots" and len(rows(page)) == 10)
    page.select_option("#qb-type", "essay"); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length < 10")
    check("filters combine", srv.calls[-1].get("type") == "essay" and srv.calls[-1].get("difficulty") == "hots")
    page.select_option("#qb-difficulty", ""); page.select_option("#qb-type", ""); wait_rows(page, 25)
    page.select_option("#qb-class", "XII TKJ B"); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 10")
    check("class label filter", srv.calls[-1].get("class_label") == "XII TKJ B" and len(rows(page)) == 10)
    page.select_option("#qb-class", ""); wait_rows(page, 25)
    page.select_option("#qb-used", "unused"); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 7")
    check("unused filter", srv.calls[-1].get("used") == "unused")
    page.select_option("#qb-used", ""); wait_rows(page, 25)
    check("the scan is not repeated on every filter change", len(srv.dup_scans) == scans_before, f"{len(srv.dup_scans)} scans")
    page.select_option("#qb-sort", "oldest"); page.wait_for_function("document.querySelector('.qtable tbody tr .qlink').textContent.includes('number 30')")
    check("sort is sent", srv.calls[-1].get("sort") == "oldest")
    page.select_option("#qb-sort", "newest"); wait_rows(page, 25)
    page.click("button[aria-label='Next page']"); wait_rows(page, 5)
    page.select_option("#qb-difficulty", "easy"); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 10")
    check("changing a filter goes back to page 1", srv.calls[-1].get("page") == 1)
    page.select_option("#qb-difficulty", ""); wait_rows(page, 25)

    # --- preview
    page.click("tr[data-id='00000000-0000-4000-8000-000000000002'] .qlink"); page.wait_for_selector(".preview .qtext")
    p = page.inner_text(".preview")
    check("preview shows type, difficulty, points", "True or false" in p and "Medium" in p and "1 point" in p)
    check("true/false options with the correct one marked", page.query_selector_all(".preview .opt").__len__() == 2 and page.query_selector_all(".preview .opt.correct").__len__() == 1)
    check("reading text is shown", "The Lost Wallet" in p and "brown" in p)
    check("preview keeps allowed formatting", page.query_selector(".preview .passage-body u") is not None)
    page.click("tr[data-id='00000000-0000-4000-8000-000000000001'] .qlink"); page.wait_for_function("document.querySelector('.preview .opt') !== null")
    letters = [e.inner_text().strip() for e in page.query_selector_all(".preview .opt .bubble")]
    check("multiple choice shows letter bubbles and a green check on the correct answer", len(letters) == 4 and letters[0] == "A" and letters[2] == "C" and page.query_selector(".preview .opt.correct .bubble.ok svg") is not None)
    check("hostile question text is safe in the preview", page.evaluate("window.__pwned") is None and page.query_selector(".preview .qtext script") is None and page.query_selector(".preview .qtext img") is None and page.query_selector(".preview .qtext b") is not None)
    check("selected row is highlighted and pressed", page.query_selector("tr.sel") is not None and page.get_attribute("tr.sel .qlink", "aria-pressed") == "true")
    page.click("tr[data-id='00000000-0000-4000-8000-000000000003'] .qlink"); page.wait_for_function("document.querySelector('.preview .answer-box') !== null")
    check("short answer shows accepted answers", "past" in page.inner_text(".preview .answer-box") and "simple past" in page.inner_text(".preview .answer-box"))
    page.click("tr[data-id='00000000-0000-4000-8000-000000000004'] .qlink"); page.wait_for_function("document.querySelector('.preview .guide') !== null")
    check("essay shows the grading guide", "One mark per idea" in page.inner_text(".preview .guide"))
    page.click("tr[data-id='00000000-0000-4000-8000-000000000005'] .qlink"); page.wait_for_selector(".preview audio.q-audio")
    check("audio has a player in the preview", page.get_attribute(".preview audio.q-audio", "src").startswith("data:audio/"))
    page.click("tr[data-id='00000000-0000-4000-8000-000000000002'] .qlink"); page.wait_for_selector(".preview .passage img.q-image")
    check("images of the reading text are shown inside it", page.get_attribute(".preview .passage img.q-image", "src").startswith("data:image/"))
    check("edit and add are links to the editor", (page.get_attribute(".preview a:has-text('Edit')", "href") or "").startswith("#/questions/edit/00000000-0000-4000-8000-000000000002") and page.get_attribute("a:has-text('Add question')", "href") == "#/questions/new")
    check("row has direct edit button linking straight to editor", page.get_attribute("tr[data-id='00000000-0000-4000-8000-000000000002'] .col-action a.edit-btn", "href") == "#/questions/edit/00000000-0000-4000-8000-000000000002")
    page.focus("tr[data-id='00000000-0000-4000-8000-000000000006'] .qlink"); page.keyboard.press("Enter"); page.wait_for_function("document.querySelector('tr.sel') && document.querySelector('tr.sel').dataset.id.endsWith('006')")
    check("rows can be opened with the keyboard", True)

    # --- actions: archive, restore
    page.click("tr[data-id='00000000-0000-4000-8000-000000000008'] .qlink"); page.wait_for_selector(".preview-actions")
    srv.dup_groups = {"question_count": 0, "exact_groups": [], "similar_pairs": []}   # the bank is tidy from here on
    page.click(".preview button:has-text('Archive')"); page.wait_for_selector(".toast:has-text('archived')")
    wait_rows(page, 25)
    check("archiving removes it from the list and closes the preview", page.inner_text(".head .sub") == "29 questions" and page.is_hidden(".preview"))
    page.wait_for_function("document.querySelector('.banner').hidden === true")
    check("the notice follows the bank: it goes away after a change with nothing left to review", True)
    page.check("#qb-archived"); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 1")
    check("archived questions can be shown", "(archived)" in page.inner_text(".head .sub"))
    page.click(".qtable tbody tr .qlink"); page.wait_for_selector(".preview .pill.warn")
    check("archived pill is shown", "Archived" in page.inner_text(".preview-head"))
    page.click(".preview button:has-text('Restore')"); page.wait_for_selector(".toast:has-text('restored')")
    page.uncheck("#qb-archived"); wait_rows(page, 25)
    check("restore brings it back", page.inner_text(".head .sub") == "30 questions")

    # --- actions: delete (unused), delete (used -> archived), cancel
    page.click("tr[data-id='00000000-0000-4000-8000-000000000004'] .qlink"); page.wait_for_selector(".preview-actions")   # used_in_exams = 0
    page.click(".preview button:has-text('Delete')"); page.wait_for_selector("dialog[open]")
    check("delete dialog explains that it is permanent", "permanently deletes" in page.inner_text("dialog") and page.is_visible("dialog button:has-text('Delete')"))
    page.click("dialog button:has-text('Cancel')"); page.wait_for_function("document.querySelector('dialog') === null")
    check("cancel keeps the question", page.inner_text(".head .sub") == "30 questions")
    page.click(".preview button:has-text('Delete')"); page.wait_for_selector("dialog[open]"); page.keyboard.press("Escape"); page.wait_for_function("document.querySelector('dialog') === null")
    check("escape closes the dialog without deleting", page.inner_text(".head .sub") == "30 questions")
    page.click(".preview button:has-text('Delete')"); page.wait_for_selector("dialog[open]"); page.click("dialog button:has-text('Delete')")
    page.wait_for_selector(".toast:has-text('Question deleted.')"); page.wait_for_function("document.querySelector('.head .sub').textContent === '29 questions'")
    check("unused question is deleted", True)
    page.click("tr[data-id='00000000-0000-4000-8000-000000000003'] .qlink"); page.wait_for_selector(".preview-actions")     # used in 3 exams
    page.click(".preview button:has-text('Delete')"); page.wait_for_selector("dialog[open]")
    check("used question: dialog says it will be archived instead", "archived instead" in page.inner_text("dialog") and "3 exams" in page.inner_text("dialog") and page.is_visible("dialog button:has-text('Archive')"))
    page.click("dialog button:has-text('Archive')"); page.wait_for_selector(".toast:has-text('archived because exams use it')")
    page.wait_for_function("document.querySelector('.head .sub').textContent === '28 questions'")
    check("used question is archived, not deleted", True)

    # --- bulk selection (F-05): select a page, add up across pages, and never change anything unseen
    count_is(page, "28 questions")
    check("there is no bulk bar until something is picked", page.is_hidden(".bulkbar"))
    check("every row carries a checkbox", len(page.query_selector_all(".qtable tbody tr input.pick")) == 25)
    pick(page, 1); page.wait_for_selector(".bulkbar:not([hidden])")
    check("picking one shows the bar and the count", "1 question selected" in page.inner_text(".bulkbar"), page.inner_text(".bulkbar"))
    check("bulk bar offers move to folder", page.query_selector("#qb-bulk-folder") is not None)
    check("a picked row is shaded", page.query_selector(f"tr[data-id='{qid(1)}'].picked") is not None)
    check("the header box is half-ticked when part of the page is picked", page.evaluate("document.querySelector('#qb-pick-all').indeterminate"))
    pick(page, 2); page.uncheck(f"tr[data-id='{qid(1)}'] input.pick")
    check("unticking one leaves the other", "1 question selected" in page.inner_text(".bulkbar"))
    page.check("#qb-pick-all")
    check("the header box picks the whole page", len(rows(page)) == 25 and len(page.query_selector_all("tr.picked")) == 25 and "25 questions selected" in page.inner_text(".bulkbar"))
    check("the bar ticks the header box and drops the half-tick", page.evaluate("document.querySelector('#qb-pick-all').checked && !document.querySelector('#qb-pick-all').indeterminate"))
    check("the bar offers to take the whole filtered result",
          "All 25 questions on this page are selected." in page.inner_text(".bulk-all") and "Select all 28 matching questions" in page.inner_text(".bulk-all"), page.inner_text(".bulk-all"))
    page.uncheck("#qb-pick-all")
    check("unticking the header box clears the page and hides the bar", page.is_hidden(".bulkbar") and not page.query_selector("tr.picked"))

    # --- selection across pages
    page.check("#qb-pick-all")
    page.click("button[aria-label='Next page']"); wait_rows(page, 3)
    check("paging keeps the ticks and says how much is off this page",
          "25 questions selected" in page.inner_text(".bulkbar") and "25 not on this page" in page.inner_text(".bulkbar"), page.inner_text(".bulkbar"))
    check("the rows on the second page start unpicked", len(page.query_selector_all("tr.picked")) == 0)
    page.check("#qb-pick-all")
    check("picks add up across pages", "28 questions selected" in page.inner_text(".bulkbar"))
    check("nothing more is offered once the whole result is picked", page.is_hidden(".bulk-all"))
    page.click("button[aria-label='Previous page']"); wait_rows(page, 25)
    check("the first page comes back picked", len(page.query_selector_all("tr.picked")) == 25)

    # --- what a filter change does to a selection
    page.fill("#qb-search", "number 12"); page.wait_for_function("document.querySelector('.head .sub').textContent.includes('matches')")
    check("a filter change keeps the ticks and shows where they went",
          "28 questions selected" in page.inner_text(".bulkbar") and "27 not on this page" in page.inner_text(".bulkbar")
          and [t.get_attribute("data-id") for t in page.query_selector_all("tr.picked")] == [qid(12)],
          page.inner_text(".bulkbar"))
    page.fill("#qb-search", ""); count_is(page, "28 questions")
    check("clearing the filter brings the ticks back", len(page.query_selector_all("tr.picked")) == 25)
    page.check("#qb-archived"); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 1")
    check("the archived switch clears the ticks, because it flips what the buttons mean", page.is_hidden(".bulkbar"))
    page.uncheck("#qb-archived"); count_is(page, "28 questions")

    # --- select all filtered results
    page.check("#qb-pick-all")
    calls_before = len(srv.calls)
    page.click(".bulk-all .link-btn")
    page.wait_for_function("document.querySelector('.bulk-count').textContent.includes('28')")
    check("select all matching takes the whole result, not just this page", "28 questions selected" in page.inner_text(".bulkbar") and len(page.query_selector_all("tr.picked")) == 25)
    check("it asks for the ids in the fewest requests the list API allows",
          len(srv.calls) - calls_before == 1 and srv.calls[-1]["action"] == "list" and srv.calls[-1]["page_size"] == 100)
    check("the offer goes away once it is taken", page.is_hidden(".bulk-all"))

    # --- bulk edit: preview, then apply
    page.click(".bulkbar button:has-text('Edit')"); page.wait_for_selector("dialog.bulk-dialog[open]")
    check("the dialog names how many questions it will change", "Edit 28 questions" in page.inner_text("dialog.bulk-dialog"))
    check("every field starts on keep-as-it-is",
          page.input_value("#bulk-topic") == "" and page.input_value("#bulk-difficulty") == "" and page.input_value("#bulk-labels-mode") == "" and page.input_value("#bulk-weight") == "")
    bulk(page, "Preview changes")
    check("an empty change set is refused", "Choose at least one thing to change." in page.inner_text("dialog.bulk-dialog .notice.error"))
    page.select_option("#bulk-topic", "Simple Past")
    page.select_option("#bulk-labels-mode", "add")
    page.fill("#bulk-labels", "XI TKJ A"); page.keyboard.press("Enter")
    page.wait_for_selector("dialog.bulk-dialog .chipx:has-text('XI TKJ A')")
    check("the errors go away once the form is filled in", page.is_hidden("dialog.bulk-dialog .notice.error"))
    bulk(page, "Preview changes")
    preview = page.inner_text("dialog.bulk-dialog")
    check("the preview says what happens and how much",
          "You selected 28 questions." in preview and "28 questions will be affected." in preview, preview[:300])
    check("the preview spells out each change and each thing left alone",
          "Change to \"Simple Past\"" in preview and "Keep as it is" in preview and "Add XI TKJ A" in preview and "Keep each question's own points" in preview, preview[:400])
    check("nothing has been sent yet", not srv.bulk_calls)
    check("the preview can be backed out of", page.is_visible("dialog.bulk-dialog button:has-text('Back')"))
    targets = [q["id"] for q in srv.qs if not q["is_archived"]]
    bulk(page, "Apply changes")
    page.wait_for_selector(".toast:has-text('28 questions updated')")
    page.wait_for_function("document.querySelector('dialog.bulk-dialog') === null")
    check("the dialog closes and the bar goes with the applied selection", page.is_hidden(".bulkbar"))
    sent = srv.bulk_calls[-1]
    check("one request carries every selected id", sent["action"] == "bulk_update" and sorted(sent["ids"]) == sorted(targets), str(len(sent.get("ids", []))))
    check("a field left alone is not sent at all", set(sent["changes"]) == {"topic", "class_labels"}, str(sent["changes"]))
    check("the label action travels as add", sent["changes"]["class_labels"] == {"mode": "add", "labels": ["XI TKJ A"]}, str(sent["changes"]))
    by_id = {q["id"]: q for q in srv.qs}
    check("the change reached every selected question and nobody else",
          all(by_id[i]["topic"] == "Simple Past" and "XI TKJ A" in by_id[i]["class_labels"] for i in targets)
          and "XI TKJ A" not in by_id[qid(3)]["class_labels"], str(by_id[qid(3)]["class_labels"]))
    page.wait_for_function("document.querySelector('.qtable tbody tr .qcell small').textContent.includes('Simple Past')")
    check("the list is reloaded from the server, not patched by hand", True)

    # --- bulk edit of a few questions, and a change that changes nothing
    pick(page, 1); pick(page, 2)
    page.click(".bulkbar button:has-text('Edit')"); page.wait_for_selector("dialog.bulk-dialog[open]")
    page.select_option("#bulk-difficulty", "hots"); bulk(page, "Preview changes")
    check("the preview keeps to what is picked", "You selected 2 questions." in page.inner_text("dialog.bulk-dialog"))
    bulk(page, "Apply changes"); page.wait_for_selector(".toast:has-text('2 questions updated')")
    check("only the two picked questions changed", by_id[qid(1)]["difficulty"] == "hots" and by_id[qid(2)]["difficulty"] == "hots" and by_id[qid(5)]["difficulty"] != "hots")
    pick(page, 1); pick(page, 2)
    page.click(".bulkbar button:has-text('Edit')"); page.wait_for_selector("dialog.bulk-dialog[open]")
    page.select_option("#bulk-difficulty", "hots"); bulk(page, "Preview changes"); bulk(page, "Apply changes")
    page.wait_for_selector(".toast:has-text('Nothing changed')")
    check("a change that changes nothing says so instead of claiming success", True)

    # --- a question that is gone is counted, not hidden
    pick(page, 5); pick(page, 6)
    srv.bulk_forget = {qid(5)}
    page.click(".bulkbar button:has-text('Edit')"); page.wait_for_selector("dialog.bulk-dialog[open]")
    page.select_option("#bulk-difficulty", "easy"); bulk(page, "Preview changes"); bulk(page, "Apply changes")
    page.wait_for_selector(".toast:has-text('is no longer there')")
    check("a question that vanished is reported with the rest of the news", "1 question updated" in page.inner_text(".toasts"), page.inner_text(".toasts"))
    check("the questions that still exist were still changed", by_id[qid(6)]["difficulty"] == "easy")
    srv.bulk_forget = set()

    # --- a failed change is shown where the form is, and nothing is pretended
    before = by_id[qid(8)]["difficulty"]
    check("the question this checks starts on another difficulty", before != "hots")
    pick(page, 8)
    page.click(".bulkbar button:has-text('Edit')"); page.wait_for_selector("dialog.bulk-dialog[open]")
    page.select_option("#bulk-difficulty", "hots"); bulk(page, "Preview changes")
    srv.fail_bulk = True
    bulk(page, "Apply changes"); page.wait_for_selector("dialog.bulk-dialog .notice.error")
    check("a refused change is explained inside the dialog, which stays open", "Something went wrong" in page.inner_text("dialog.bulk-dialog .notice.error"))
    check("the buttons come back so it can be tried again", page.is_enabled("dialog.bulk-dialog button:has-text('Apply changes')"))
    check("the question was not touched", by_id[qid(8)]["difficulty"] == before)
    srv.fail_bulk = False
    bulk(page, "Apply changes")
    page.wait_for_function("document.querySelector('dialog.bulk-dialog') === null")
    check("trying again after the server recovers works", by_id[qid(8)]["difficulty"] == "hots")

    # --- closing without applying keeps the ticks
    pick(page, 8)
    page.click(".bulkbar button:has-text('Edit')"); page.wait_for_selector("dialog.bulk-dialog[open]")
    page.keyboard.press("Escape"); page.wait_for_function("document.querySelector('dialog.bulk-dialog') === null")
    check("closing without applying keeps the ticks", "1 question selected" in page.inner_text(".bulkbar"))
    page.click(".bulkbar button:has-text('Clear')")
    check("clear empties the selection", page.is_hidden(".bulkbar"))

    # --- bulk archive and restore
    pick(page, 9); pick(page, 10); pick(page, 11)
    changes_before = len(srv.bulk_calls)
    page.click(".bulkbar button:has-text('Archive')"); page.wait_for_selector("dialog[open]")
    check("archiving a batch asks first and explains what it means",
          "Archive 3 questions?" in page.inner_text("dialog") and "restore them later" in page.inner_text("dialog"))
    page.keyboard.press("Escape"); page.wait_for_function("document.querySelector('dialog') === null")
    check("backing out of the question changes nothing", page.inner_text(".head .sub") == "28 questions" and len(page.query_selector_all("tr.picked")) == 3 and len(srv.bulk_calls) == changes_before,
          page.inner_text(".head .sub"))
    page.click(".bulkbar button:has-text('Archive')"); page.wait_for_selector("dialog[open]")
    page.click("dialog button:has-text('Archive')"); page.wait_for_selector(".toast:has-text('3 questions updated')")
    count_is(page, "25 questions")
    check("archiving takes the whole batch out of the list in one request",
          srv.bulk_calls[-1]["changes"] == {"archived": True} and len(srv.bulk_calls[-1]["ids"]) == 3)
    page.check("#qb-archived"); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 4")
    check("the archived questions can be found again", page.inner_text(".head .sub") == "4 questions match (archived)", page.inner_text(".head .sub"))
    page.check("#qb-pick-all")
    check("the bar offers Restore while archived questions are shown", page.is_visible(".bulkbar button:has-text('Restore')") and page.is_hidden(".bulkbar button:has-text('Archive')"))
    page.click(".bulkbar button:has-text('Restore')"); page.wait_for_selector("dialog[open]")
    check("restoring asks first too", "Restore 4 questions?" in page.inner_text("dialog"))
    page.click("dialog button:has-text('Restore')"); page.wait_for_selector(".toast:has-text('4 questions updated')")
    page.wait_for_function("document.querySelector('.head .sub').textContent === '0 questions match (archived)'")
    check("one request brings the whole batch back",
          srv.bulk_calls[-1]["changes"] == {"archived": False} and len(srv.bulk_calls[-1]["ids"]) == 4)
    page.uncheck("#qb-archived"); count_is(page, "29 questions")
    check("everything is back and the ticks are gone", len(page.query_selector_all("tr.picked")) == 0)

    # --- more matching questions than one change may touch
    picks_before = len(srv.bulk_calls)
    srv.fake_total = 842
    page.select_option("#qb-difficulty", "easy"); page.wait_for_function("document.querySelector('.head .sub').textContent.includes('842')")
    page.check("#qb-pick-all")
    check("the offer names the whole filtered result", "Select all 842 matching questions" in page.inner_text(".bulk-all"), page.inner_text(".bulk-all"))
    calls_before = len(srv.calls)
    page.click(".bulk-all .link-btn")
    page.wait_for_selector(".bulk-note:not(:empty)")
    check("it says the filter is too wide instead of quietly changing the first 500",
          "a bulk change works on up to 500 at a time" in page.inner_text(".bulk-note"), page.inner_text(".bulk-note"))
    check("nothing was fetched or changed while refusing", len(srv.calls) == calls_before and len(srv.bulk_calls) == picks_before)
    srv.fake_total = None
    page.click(".bulkbar button:has-text('Clear')")
    page.select_option("#qb-difficulty", ""); wait_rows(page, 25)

    # --- putting the ticked questions on an exam, and taking them off (F-18)
    def exam_e(eid, title, **over):
        e = {"id": eid, "title": title, "description": None, "status": "draft", "duration_minutes": 30,
             "passing_grade": 60, "availability_mode": "manual", "starts_at": None, "ends_at": None,
             "late_start_policy": "full_duration", "access_code": title[:4].upper(), "selection_mode": "manual",
             "is_template": False, "created_at": "2026-09-21T00:00:00Z", "questions": [], "session_count": 0}
        e.update(over); return e
    EX = "00000000-0000-4000-8000-0000000000f1"
    srv.exams = {
        # deliberately empty: every id the checks below tick is read off the page, so no assumption is made
        EX: exam_e(EX, "UAS Narrative"),
        "00000000-0000-4000-8000-0000000000f2": exam_e("00000000-0000-4000-8000-0000000000f2", "Running quiz", status="open"),
        "00000000-0000-4000-8000-0000000000f3": exam_e("00000000-0000-4000-8000-0000000000f3", "Already taken", session_count=2),
        "00000000-0000-4000-8000-0000000000f4": exam_e("00000000-0000-4000-8000-0000000000f4", "Drawn by filter", selection_mode="auto"),
    }
    # The ids are read off the page rather than assumed, so these checks do not depend on how the mock orders
    # its rows or on what an earlier section happened to leave archived.
    rows_now = page.eval_on_selector_all(".qtable tbody tr", "els => els.map(e => e.dataset.id)")
    check("the page has rows to work with", len(rows_now) >= 8, str(len(rows_now)))
    THREE = rows_now[:3]
    FRESH = rows_now[3]

    def tick(question_id): page.check(f"tr[data-id='{question_id}'] input.pick")
    def settle(): page.wait_for_timeout(250)   # an applied change reloads the list underneath the ticks

    for i in THREE: tick(i)
    check("the bulk bar offers to put the selection on an exam and take it off",
          page.is_visible(".bulkbar button:has-text('Add to exam')") and page.is_visible(".bulkbar button:has-text('Remove from exam')"))
    page.click(".bulkbar button:has-text('Add to exam')")
    page.wait_for_selector("dialog.exam-questions-dialog[open]")
    check("the dialog asks which exam and names how many will move",
          "Add 3 questions to an exam" in page.inner_text("dialog.exam-questions-dialog")
          and "You selected 3 questions." in page.inner_text("dialog.exam-questions-dialog"))
    options = page.eval_on_selector_all("#exq-exam option", "els => els.map(e => e.textContent)")
    check("only an exam that can take the change is offered, and it says how many questions it has",
          len(options) == 1 and "UAS Narrative" in options[0] and "0 questions" in options[0], str(options))
    check("nothing is sent while the exam is only being chosen", not srv.exam_bulk_calls)
    calls_before = len(srv.calls)
    page.click("dialog.exam-questions-dialog button:has-text('Preview')")
    preview = page.inner_text("dialog.exam-questions-dialog")
    check("the preview names the exam and what will happen before it happens",
          "UAS Narrative" in preview and "3 questions will be added to" in preview, preview[:300])
    check("the preview can be backed out of", page.is_visible("dialog.exam-questions-dialog button:has-text('Back')"))
    check("still nothing has been sent", not srv.exam_bulk_calls and len(srv.calls) == calls_before)
    page.click("dialog.exam-questions-dialog button:has-text('Add to exam')")
    page.wait_for_selector(".toast:has-text('3 questions added to the exam')")
    page.wait_for_function("document.querySelector('dialog.exam-questions-dialog') === null")
    sent = srv.exam_bulk_calls[-1]
    check("one request names the exam, the mode and every ticked id",
          sent["action"] == "bulk_questions" and sent["exam_id"] == EX and sent["mode"] == "add"
          and sorted(sent["ids"]) == sorted(THREE), str(sent))
    check("the questions really joined that exam, in one act",
          [q["question_id"] for q in srv.exams[EX]["questions"]] == THREE)
    check("the bar goes with the applied selection", page.is_hidden(".bulkbar"))

    # removing is the same act the other way round
    settle()
    check("the list comes back the same, with the ticks gone",
          page.eval_on_selector_all(".qtable tbody tr", "els => els.map(e => e.dataset.id)")[:3] == THREE
          and page.is_hidden(".bulkbar"))
    for i in THREE[:2]: tick(i)
    page.click(".bulkbar button:has-text('Remove from exam')")
    page.wait_for_selector("dialog.exam-questions-dialog[open]")
    page.click("dialog.exam-questions-dialog button:has-text('Preview')")
    check("removing says what it will take off",
          "2 questions will be taken off" in page.inner_text("dialog.exam-questions-dialog"),
          page.inner_text("dialog.exam-questions-dialog")[:250])
    page.click("dialog.exam-questions-dialog button:has-text('Remove from exam')")
    page.wait_for_selector(".toast:has-text('2 questions taken off the exam')")
    check("the request carries the mode remove", srv.exam_bulk_calls[-1]["mode"] == "remove" and srv.exam_bulk_calls[-1]["exam_id"] == EX)
    check("and the exam really lost exactly those two",
          [q["question_id"] for q in srv.exams[EX]["questions"]] == [THREE[2]])

    # a question that is already on the exam is reported, not silently skipped
    settle()
    tick(THREE[2])
    page.click(".bulkbar button:has-text('Add to exam')")
    page.wait_for_selector("dialog.exam-questions-dialog[open]")
    page.click("dialog.exam-questions-dialog button:has-text('Preview')")
    page.click("dialog.exam-questions-dialog button:has-text('Add to exam')")
    page.wait_for_selector(".toast:has-text('Nothing to do')")
    check("adding a question the exam already has says so instead of claiming success",
          "already on the exam" in page.inner_text(".toasts"), page.inner_text(".toasts"))

    # a refusal from the server is explained where the choice is
    settle()
    tick(FRESH)
    page.click(".bulkbar button:has-text('Add to exam')")
    page.wait_for_selector("dialog.exam-questions-dialog[open]")
    page.click("dialog.exam-questions-dialog button:has-text('Preview')")
    srv.fail_bulk_questions = "This exam already has attempts, so its questions stay as they were. Duplicate the exam to change them."
    page.click("dialog.exam-questions-dialog button:has-text('Add to exam')")
    page.wait_for_selector("dialog.exam-questions-dialog .notice.error")
    check("a refused change is explained inside the dialog, which stays open",
          "already has attempts" in page.inner_text("dialog.exam-questions-dialog .notice.error"))
    check("the buttons come back so it can be tried again",
          page.is_enabled("dialog.exam-questions-dialog button:has-text('Add to exam')"))
    check("the exam was not touched", [q["question_id"] for q in srv.exams[EX]["questions"]] == [THREE[2]])
    srv.fail_bulk_questions = None
    page.click("dialog.exam-questions-dialog button:has-text('Add to exam')")
    page.wait_for_selector(".toast:has-text('1 question added to the exam')")
    check("trying again after the server recovers works",
          [q["question_id"] for q in srv.exams[EX]["questions"]] == [THREE[2], FRESH])

    # closing without applying keeps the ticks
    settle()
    tick(rows_now[4]); tick(rows_now[5])
    check("the ticks build up again after an applied change", "2 questions selected" in page.inner_text(".bulkbar"), page.inner_text(".bulkbar"))
    page.click(".bulkbar button:has-text('Add to exam')")
    page.wait_for_selector("dialog.exam-questions-dialog[open]")
    page.keyboard.press("Escape"); page.wait_for_function("document.querySelector('dialog.exam-questions-dialog') === null")
    check("closing without applying keeps the ticks", "2 questions selected" in page.inner_text(".bulkbar"), page.inner_text(".bulkbar"))
    page.click(".bulkbar button:has-text('Clear')")

    # --- errors
    srv.fail_list = 1; page.select_option("#qb-difficulty", "easy"); page.wait_for_selector(".list-status.error")
    check("a failed load shows a message and a retry button", "Could not load questions" in page.inner_text(".list-status") and page.is_visible(".list-status button:has-text('Try again')"))
    page.click(".list-status button:has-text('Try again')"); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length > 0")
    check("retry loads the list", page.query_selector(".list-status.error") is None)
    page.select_option("#qb-difficulty", ""); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 25")

    # --- a scan that fails must not take the list down with it
    srv.fail_duplicates = True
    page.click("a[data-route='#/dashboard']"); page.wait_for_selector("h1:has-text('Dashboard')")
    page.click("a[data-route='#/questions']"); page.wait_for_selector(".qtable"); wait_rows(page, 25)
    page.wait_for_function("document.querySelector('.banner').hidden === true")
    check("a scan that fails only hides the notice", not page.query_selector(".list-status.error") and len(rows(page)) == 25
          and page.query_selector(".banner[hidden]") is not None)
    srv.fail_duplicates = False

    # --- navigation
    page.click("a[data-route='#/dashboard']"); page.wait_for_selector("h1:has-text('Dashboard')")
    check("dashboard link works", page.get_attribute("a[data-route='#/dashboard']", "aria-current") == "page" and page.is_hidden(".qtable") if page.query_selector(".qtable") else True)
    page.evaluate("location.hash = '#/nowhere'"); page.wait_for_selector("h1:has-text('Dashboard')")
    check("unknown address falls back to the dashboard", True)
    page.click("a[data-route='#/questions']"); page.wait_for_selector(".qtable"); wait_rows(page, 25)
    check("filters start fresh when coming back", page.input_value("#qb-search") == "")

    # --- phone
    page.set_viewport_size({"width": 375, "height": 800})
    page.click("tr:first-child .qlink"); page.wait_for_selector(".preview .qtext")
    check("no sideways scrolling on a phone", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
    check("preview shows under the list on a phone", page.is_visible(".preview"))
    check("preview has a close button", page.is_visible("#qb-preview-close"))
    page.click("#qb-preview-close")
    check("clicking preview close hides the preview panel", page.is_hidden(".preview"))
    pick(page, 1); page.wait_for_selector(".bulkbar:not([hidden])")
    check("the bulk bar fits a phone without sideways scrolling", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
    check("the bulk actions are all on screen on a phone",
          page.is_visible(".bulkbar button:has-text('Edit')") and page.is_visible(".bulkbar button:has-text('Archive')") and page.is_visible(".bulkbar button:has-text('Clear')"))
    page.click(".bulkbar button:has-text('Edit')"); page.wait_for_selector("dialog.bulk-dialog[open]")
    check("the bulk dialog stays inside a phone screen",
          page.evaluate("(() => { const r = document.querySelector('dialog.bulk-dialog').getBoundingClientRect(); return r.left >= 0 && r.right <= window.innerWidth && r.top >= 0 && r.height <= window.innerHeight; })()"))
    page.keyboard.press("Escape"); page.wait_for_function("document.querySelector('dialog.bulk-dialog') === null")
    page.click(".bulkbar button:has-text('Clear')")
    check("a phone can start over", page.is_hidden(".bulkbar"))
    page.set_viewport_size({"width": 1280, "height": 900})

    # --- Folder Explorer sidebar: All questions, Uncategorized, + New / Rename / Delete, auto-carry, Create exam
    page.wait_for_selector("#qb-folder-bar:not([hidden]) .folder-chip")
    folder_chips = page.query_selector_all("#qb-folder-bar .folder-chip")
    check("folder sidebar lists All questions, Uncategorized, plus each folder", len(folder_chips) >= 3, str(len(folder_chips)))
    real_folder_chip = page.query_selector("#qb-folder-bar .folder-chip[data-topic-id]")
    check("real folders appear in the sidebar with topic ids", real_folder_chip is not None)
    real_folder_name = real_folder_chip.get_attribute("data-folder") or ""
    real_folder_chip.click()
    page.wait_for_function(f"document.querySelector('#qb-topic').value === {real_folder_name!r}")
    check("clicking a folder in the sidebar filters by that folder and shows its action banner",
          page.eval_on_selector("#qb-topic", "e => e.classList.contains('active')")
          and page.is_visible("#qb-reset-filters")
          and page.is_visible("#qb-folder-banner")
          and real_folder_name in page.inner_text("#qb-folder-banner"))

    # 1-click Create exam directly from the active folder banner
    page.click("#qb-folder-create-exam")
    page.wait_for_selector("#ee-title")
    page.wait_for_function("document.querySelectorAll('.chosen-item').length >= 1")
    check("Create exam from folder banner pre-populates the Exam Editor with that folder's questions",
          len(page.query_selector_all(".chosen-item")) >= 1)
    def accept_leave_folder(d):
        d.accept()
        page.remove_listener("dialog", accept_leave_folder)
    page.on("dialog", accept_leave_folder)
    page.goto(BASE + "#/questions"); page.wait_for_selector(".qtable")

    # + New folder creates an empty folder, switches into it, and carries folder into + Add question & Import
    page.click("#qb-new-folder")
    page.wait_for_selector("dialog.folder-name-dialog[open]")
    page.fill("#fn-folder-input", "Grammar Review")
    page.click("#fn-submit")
    page.wait_for_selector("#qb-folder-banner:has-text('Grammar Review')")
    check("creating a new empty folder selects it and shows the empty-folder state",
          "Grammar Review" in page.inner_text(".list-status"))

    # Auto-carry active folder to + Add question
    page.click(".head-actions a[href='#/questions/new']")
    page.wait_for_selector("#q-topic")
    check("Add question from inside a folder pre-fills the Folder field and shows context pill",
          page.input_value("#q-topic") == "Grammar Review" and page.is_visible("#q-folder-pill"))
    page.goto(BASE + "#/questions"); page.wait_for_selector("#qb-folder-bar .folder-chip[data-folder='Grammar Review']")

    # Auto-carry active folder to Import
    page.click("#qb-folder-bar .folder-chip[data-folder='Grammar Review']")
    page.wait_for_selector("#qb-folder-banner:has-text('Grammar Review')")
    page.click(".head-actions a[href='#/questions/import']")
    page.wait_for_selector("#imp-folder-pill")
    check("Import from inside a folder pre-fills the default folder and shows context pill",
          page.eval_on_selector("#imp-default-topic", "e => e.value") == "Grammar Review"
          and "Grammar Review" in page.inner_text("#imp-folder-pill"))
    page.goto(BASE + "#/questions"); page.wait_for_selector("#qb-folder-bar .folder-chip[data-folder='Grammar Review']")

    # Rename folder updates the sidebar and banner
    page.click("#qb-folder-bar .folder-chip[data-folder='Grammar Review']")
    page.wait_for_selector("#qb-folder-rename")
    page.click("#qb-folder-rename")
    page.wait_for_selector("dialog.folder-name-dialog[open]")
    page.fill("#fn-folder-input", "Grammar Core")
    page.click("#fn-submit")
    page.wait_for_selector("#qb-folder-banner:has-text('Grammar Core')")
    check("renaming a folder updates the sidebar and active banner",
          page.query_selector("#qb-folder-bar .folder-chip[data-folder='Grammar Core']") is not None)

    # Delete folder removes it cleanly without losing questions
    page.click("#qb-folder-delete")
    page.wait_for_selector("dialog[open]")
    check("deleting a folder reassures that questions move to Uncategorized",
          "Uncategorized" in page.inner_text("dialog[open]"))
    page.click("dialog[open] button:has-text('Delete folder')")
    page.wait_for_function("document.querySelector(\"#qb-folder-bar .folder-chip[data-folder='Grammar Core']\") === null")
    check("deleted folder is removed from the sidebar and view resets to All questions",
          page.input_value("#qb-topic") == "")

    # Uncategorized filter works cleanly and Reset filters clears it
    page.click("#qb-folder-bar .folder-chip[data-folder='__none__']")
    page.wait_for_function("document.querySelector('#qb-topic').value === '__none__'")
    check("Uncategorized sidebar item filters by __none__ and shows Reset filters",
          page.is_visible("#qb-reset-filters") and "Uncategorized" in page.inner_text("#qb-folder-banner"))
    page.click("#qb-reset-filters")
    page.wait_for_function("document.querySelector('#qb-topic').value === ''")
    check("Reset filters clears active filters and hides itself", page.is_hidden("#qb-reset-filters"))

    # selecting questions and clicking Create exam hands them off to the exam editor
    pick(page, 1); pick(page, 2)
    page.wait_for_selector("#qb-bulk-create-exam")
    page.click("#qb-bulk-create-exam")
    page.wait_for_selector("#ee-title")
    page.wait_for_function("document.querySelectorAll('.chosen-item').length === 2")
    check("Create exam from Question Bank pre-populates the Exam Editor with selected questions",
          len(page.query_selector_all(".chosen-item")) == 2)
    # discard unsaved prefilled draft and return to Question Bank for isolation tests
    def accept_leave(d):
        d.accept()
        page.remove_listener("dialog", accept_leave)
    page.on("dialog", accept_leave)
    page.goto(BASE + "#/questions"); page.wait_for_selector(".qtable")

    # --- teacher data isolation (TASK-048, DEC-041): the bank is scoped on the server.
    # A fresh seed makes the numbers exact: 30 questions, the admin's (u1) every third one, so for a
    # signed-in teacher the admin's ten must be exactly as invisible as missing ones.
    dup_before = srv.dup_groups
    srv.qs = make_questions()
    srv.passages = [
        {"id": "pa1", "title": "The Lost Wallet", "body": "Dina found a <u>brown</u> wallet.", "question_count": 3, "created_by": "u1"},
        {"id": "pa2", "title": "The Smart Monkey", "body": "A clever monkey sat on a branch.", "question_count": 1, "created_by": "u2"}]
    srv.role = "teacher"; page.reload(); page.wait_for_selector(".qtable")
    page.wait_for_function("['20 questions','30 questions'].includes(document.querySelector('.head .sub')?.textContent)")
    teacher_count = page.inner_text(".head .sub")
    check("a teacher's count is their own (the admin's ten are not theirs)", teacher_count == "20 questions", teacher_count)
    check("a teacher's list hides the admin's questions", page.query_selector(f"tr[data-id='{qid(3)}']") is None)
    foreign = page.evaluate("""async () => {
        const call = (body) => fetch('/functions/v1/question-bank', { method: 'POST',
            headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
        const get = await call({ action: 'get', id: '%s' });
        const save = await call({ action: 'save', id: '%s', type: 'multiple_choice', difficulty: 'medium',
            topic: 'Simple Past', body: 'Hijack attempt',
            options: [{ body: 'a', is_correct: true }, { body: 'b', is_correct: false }] });
        const bulk = await call({ action: 'bulk_update', ids: ['%s', '%s'], changes: { difficulty: 'easy' } });
        return { get: get.status, save: save.status, bulk: await bulk.json() };
    }""" % (qid(3), qid(3), qid(1), qid(3)))
    check("reading the admin's question reads like a missing one", foreign["get"] == 404, str(foreign))
    check("editing the admin's question is refused the same way", foreign["save"] == 404, str(foreign))
    check("a bulk change simply does not see the admin's questions",
          foreign["bulk"].get("matched") == 1 and foreign["bulk"].get("missing") == 1, str(foreign))
    dup = page.evaluate("""async () => {
        const r = await fetch('/functions/v1/question-bank', { method: 'POST',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify({ action: 'check_duplicates', body: 'wallet', options: [] }) });
        return (await r.json()).matches;
    }""")
    check("the duplicate check does not match against the admin's questions", dup == [], str(dup))
    srv.dup_groups = {"question_count": 4, "exact_groups": [], "similar_pairs": [
        {"kind": "similar", "similarity": 0.9, "questions": [
            {"id": qid(1), "body": "the teacher's own", "used_in_exams": 0},
            {"id": qid(3), "body": "the admin's", "used_in_exams": 0}]},
        {"kind": "similar", "similarity": 0.8, "questions": [
            {"id": qid(1), "body": "the teacher's own", "used_in_exams": 0},
            {"id": qid(4), "body": "also the teacher's", "used_in_exams": 0}]}]}
    scan = page.evaluate("""async () => (await (await fetch('/functions/v1/question-bank',
        { method: 'POST', headers: { 'content-type': 'application/json' },
          body: JSON.stringify({ action: 'duplicate_groups' }) })).json())""")
    scan_ids = [q["id"] for pair in scan.get("similar_pairs", []) for q in pair.get("questions", [])]
    check("the whole-bank scan keeps the teacher's own pair and drops the cross-owner one",
          qid(1) in scan_ids and qid(4) in scan_ids and qid(3) not in scan_ids, str(scan))
    srv.dup_groups = dup_before
    passages_seen = page.evaluate("""async () => {
        const call = (body) => fetch('/functions/v1/question-bank', { method: 'POST',
            headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
        const list = await (await call({ action: 'passages' })).json();
        const foreign = await call({ action: 'passage_get', id: 'pa1' });
        return { titles: (list.passages || []).map((p) => p.title), foreign: foreign.status };
    }""")
    check("a teacher's reading-text list is their own", passages_seen["titles"] == ["The Smart Monkey"], str(passages_seen))
    check("the admin's reading text is as good as missing", passages_seen["foreign"] == 404, str(passages_seen))
    srv.role = "admin"; page.reload(); page.wait_for_selector(".qtable")
    page.wait_for_function("document.querySelector('.head .sub')?.textContent === '30 questions'")
    check("the admin still sees every question in the school", page.query_selector(f"tr[data-id='{qid(3)}']") is not None)

    # --- session ended while on the page
    srv.status_all = 401; page.select_option("#qb-difficulty", "hots")
    page.wait_for_selector(".login"); 
    check("an ended session sends the person to sign in with an explanation", "session has expired" in page.inner_text(".notice.info"))

    check("no JavaScript errors in the console", not errors, "; ".join(errors[:3]))
    browser.close()

suite.finish()
