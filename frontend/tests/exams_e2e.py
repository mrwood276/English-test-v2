"""Browser test of the exams list and editor with a mocked server.
Run: python3 frontend/tests/exams_e2e.py  (expects dev-server on 8123, like the other suites)
"""
import json, sys, time
sys.path.insert(0, "frontend/tests")
from playwright.sync_api import sync_playwright
from mock_server import Server

BASE = "http://127.0.0.1:8123/teacher/index.html"
from e2e_harness import Suite

suite = Suite("exams_e2e", base=BASE)
suite.install()          # a crash reports itself (CRASH block + log, exit 2) - ISSUE-039
check = suite.check      # the suite's own check(), now counted and located

EXAM1 = "00000000-0000-4000-8000-0000000000e1"
EXAM2 = "00000000-0000-4000-8000-0000000000e2"
USED = "00000000-0000-4000-8000-0000000000e8"
TMPL = "00000000-0000-4000-8000-0000000000e9"

def seed(server):
    q1, q2 = server.qs[0], server.qs[1]
    server.exams[EXAM1] = {
        "id": EXAM1, "title": "Narrative Text, Daily Test 3", "description": None, "status": "open",
        "duration_minutes": 45, "passing_grade": 70, "availability_mode": "scheduled",
        "starts_at": "2026-09-22T09:45:00Z", "ends_at": "2026-09-22T10:30:00Z", "late_start_policy": "cut_at_end",
        "access_code": "K7M2QX", "selection_mode": "manual", "auto_filter": None, "pool_size": None,
        "draw_per_student": False, "randomize_questions": True, "randomize_options": False,
        "result_visibility": "score_and_review", "essay_pending_display": "show_partial",
        "tab_switch_warn_limit": 1, "tab_switch_flag_limit": 3, "tab_switch_autosubmit_limit": 5,
        "is_template": False, "created_at": "2026-09-21T00:00:00Z",
        "questions": [
            {"question_id": q1["id"], "position": 0, "weight": 2, "body": q1["body"], "type": q1["type"]},
            {"question_id": q2["id"], "position": 1, "weight": 1, "body": q2["body"], "type": q2["type"]},
        ],
    }
    server.exams[EXAM2] = {
        "id": EXAM2, "title": "Template, Term 4 exam", "description": None, "status": "draft",
        "duration_minutes": 60, "passing_grade": 65, "availability_mode": "manual",
        "starts_at": None, "ends_at": None, "late_start_policy": "full_duration",
        "access_code": "TERM46", "selection_mode": "auto",
        "auto_filter": {"topic": "Simple Past"}, "pool_size": 20, "draw_per_student": True,
        "randomize_questions": False, "randomize_options": False,
        "result_visibility": "score", "essay_pending_display": "hide_score",
        "tab_switch_warn_limit": 1, "tab_switch_flag_limit": 3, "tab_switch_autosubmit_limit": 5,
        "is_template": True, "created_at": "2026-09-20T00:00:00Z",
        "questions": [],
    }

with sync_playwright() as pw:
    browser = pw.chromium.launch()
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    errors = []
    suite.watch(page, errors)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    srv = Server()
    seed(srv)
    page.route("**/fonts.googleapis.com/**", lambda r: r.fulfill(status=200, body="", content_type="text/css"))
    page.route("**/functions/v1/**", srv.handle)
    page.goto(BASE)
    page.evaluate("sessionStorage.setItem('ENGLISH_TEST_V2_STAFF_SESSION', JSON.stringify({accessToken:'AT',refreshToken:'RT',expiresAt:%d}))" % (int(time.time()) + 3600))
    page.goto(BASE + "#/exams"); page.reload(); page.wait_for_selector(".qtable")
    page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 2")

    # --- list
    check("shows the count", page.inner_text(".head .sub") == "2 exams")
    check("menu marks Exams active", page.get_attribute("a[data-route='#/exams']", "aria-current") == "page")
    row1 = page.query_selector("tr[data-id='" + EXAM1 + "']")
    check("open exam shows its code", "K7M2QX" in row1.inner_text())
    check("status pill", row1.query_selector(".pill.ok") is not None)
    check("question and point totals", "2 · 3 pts" in row1.inner_text())
    check("schedule summary", "Scheduled" in row1.inner_text())
    check("template flagged", "template" in page.query_selector("tr[data-id='" + EXAM2 + "']").inner_text())

    # --- TASK-032: a template cannot be opened
    # A template exists to be duplicated; exam_join refuses it outright, so opening one from the list
    # would produce a live exam nobody can join. The refusal says what to do instead.
    page.click("tr[data-id='" + EXAM2 + "'] button:has-text('Open')")
    deadline = time.time() + 5
    while time.time() < deadline and srv.exams[EXAM2]["status"] == "draft":
        if any("template" in t.inner_text().lower() for t in page.query_selector_all(".toast.bad")): break
        page.wait_for_timeout(100)
    refused = next((t for t in page.query_selector_all(".toast.bad") if "template" in t.inner_text().lower()), None)
    check("opening a template is refused in words that say what to do",
          refused is not None and "duplicate" in refused.inner_text().lower(),
          refused.inner_text() if refused else f"status={srv.exams[EXAM2]['status']}")
    check("the template stays a draft", srv.exams[EXAM2]["status"] == "draft")

    # --- cannot open an exam without questions
    srv.exams["e3"] = dict(srv.exams[EXAM2], id="e3", title="Empty exam", status="draft", questions=[], is_template=False, access_code="EMPTY1", selection_mode="manual", auto_filter=None)
    page.fill("#ex-search", "Empty"); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 1")
    page.click("button:has-text('Open')")
    # Read the toast by its words, not the first on screen: the TASK-032 refusal may still be up.
    page.wait_for_function("Array.from(document.querySelectorAll('.toast.bad')).some(t => t.textContent.toLowerCase().includes('questions'))")
    refusal_toast = next(t for t in page.query_selector_all(".toast.bad") if "questions" in t.inner_text().lower())
    check("server refusal is shown", "questions" in refusal_toast.inner_text().lower(), refusal_toast.inner_text())
    check("nothing was opened", srv.exams["e3"]["status"] == "draft")
    page.fill("#ex-search", ""); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 3")

    # --- TASK-031: two drafts may share a code, but opening the second must be refused in words
    srv.exams["e5"] = dict(srv.exams[EXAM2], id="e5", title="Twin code A", status="draft",
                           access_code="TWIN01", is_template=False, session_count=0,
                           selection_mode="manual", auto_filter=None, questions=list(srv.exams[EXAM1]["questions"]))
    srv.exams["e6"] = dict(srv.exams["e5"], id="e6", title="Twin code B")
    page.fill("#ex-search", "Twin"); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 2")
    page.click("tr[data-id='e5'] button:has-text('Open')")
    page.wait_for_function("(document.querySelector('tr[data-id=\"e5\"] .pill') || {}).textContent === 'Open'")
    check("the first draft with the shared code opens", srv.exams["e5"]["status"] == "open")
    page.click("tr[data-id='e6'] button:has-text('Open')")
    deadline = time.time() + 5
    while time.time() < deadline and srv.exams["e6"]["status"] == "draft":
        if any("TWIN01" in t.inner_text() for t in page.query_selector_all(".toast.bad")): break
        page.wait_for_timeout(100)
    refused = next((t for t in page.query_selector_all(".toast.bad") if "TWIN01" in t.inner_text()), None)
    check("the duplicate code is refused in words that name it",
          refused is not None and "already used" in refused.inner_text().lower(),
          refused.inner_text() if refused else f"status={srv.exams['e6']['status']}")
    check("the second exam stays a draft after the refusal", srv.exams["e6"]["status"] == "draft")
    del srv.exams["e5"]; del srv.exams["e6"]
    page.fill("#ex-search", ""); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 3")

    # --- delete
    page.click("tr[data-id='e3'] button:has-text('Delete')")
    page.wait_for_selector(".dialog, [role=dialog]")
    page.click(".dialog button:has-text('Delete'), [role=dialog] button:has-text('Delete')")
    page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 2")
    check("delete removed the exam", "e3" not in srv.exams)
    check("an exam without attempts is deleted without asking for a permanent delete",
          [c for c in srv.exam_calls if c.get("action") == "remove" and c.get("id") == "e3"][0].get("hard") is False)

    # --- filters
    # EXAM2 is still a draft now (TASK-032 refused to open a template), so the empty state is proven
    # with a status nothing is in, and the draft filter finds what the refusal left behind.
    page.select_option("#ex-status", "closed"); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 0")
    check("a status nothing is in shows the empty state", "No exams match these filters." in page.inner_text(".list-status"))
    page.select_option("#ex-status", "draft"); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 1")
    check("the draft filter still finds the template that could not be opened", "Template, Term 4 exam" in page.inner_text(".qtable"))
    page.select_option("#ex-status", ""); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 2")
    page.check("#ex-templates"); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 1")
    check("template filter", srv.exam_calls[-1].get("template_only") is True and "Template" in page.inner_text(".qtable"))
    page.uncheck("#ex-templates"); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 2")

    # --- ISSUE-023: an exam that already has attempts is kept, and says so
    srv.exams["e4"] = dict(srv.exams[EXAM1], id="e4", title="Mid Term, Weekly 2", status="closed",
                           access_code="KEPT11", is_template=False, session_count=2)

    # a teacher: the row reports the attempts and offers no Delete at all
    srv.role = "teacher"; page.reload(); page.wait_for_selector(".qtable")
    page.fill("#ex-search", "Mid Term"); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 1")
    row = page.query_selector("tr[data-id='e4']")
    check("an exam with attempts shows how many it has", "2 attempts" in row.inner_text(), row.inner_text())
    check("a teacher is not offered Delete for an exam with attempts",
          row.query_selector("button:has-text('Delete')") is None, row.inner_text())
    check("a teacher is told the attempts are kept", "kept for the results" in row.inner_text(), row.inner_text())
    before = len([c for c in srv.exam_calls if c.get("action") == "remove"])
    check("a teacher cannot delete it through the API either", not any(c.get("hard") for c in srv.exam_calls) and before == 1)

    # the admin: the same row offers a permanent delete that names what is lost
    srv.role = "admin"; page.reload(); page.wait_for_selector(".qtable")
    page.fill("#ex-search", "Mid Term"); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 1")
    page.click("tr[data-id='e4'] button:has-text('Delete')")
    page.wait_for_selector(".dialog")
    message = page.inner_text(".dialog")
    check("the admin dialog names the attempts and the loss",
          "2 attempts" in message and "cannot be undone" in message.lower(), message)
    page.click(".dialog button:has-text('Cancel')")
    page.wait_for_function("document.querySelector('.dialog') === null")
    check("cancelling keeps the exam", "e4" in srv.exams and srv.exams["e4"]["status"] == "closed")
    page.click("tr[data-id='e4'] button:has-text('Delete')")
    page.wait_for_selector(".dialog")
    page.click(".dialog button:has-text('Delete permanently')")
    page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 0")
    check("the permanent delete is asked for explicitly",
          any(c.get("action") == "remove" and c.get("id") == "e4" and c.get("hard") is True for c in srv.exam_calls))
    check("the exam is gone", "e4" not in srv.exams)
    page.fill("#ex-search", ""); page.wait_for_function("document.querySelectorAll('.qtable tbody tr').length === 2")

    # --- editor: new exam
    page.click("a:has-text('New exam')")
    page.wait_for_url("**#/exams/new")
    page.wait_for_selector("#ee-title")
    check("editor starts with a suggested 6-character code", bool(page.eval_on_selector(".code-input", "el => /^[A-Z0-9]{6}$/.test(el.value)")))
    check("summary warns about the missing title", page.query_selector(".summary-list .pill.warn") is not None)
    check("the leave rule is explained where the limits are set",
          "Counts only when the page is hidden" in page.inner_text("body")
          and "recorded but never count" in page.inner_text("body"))

    page.fill("#ee-title", "Simple Past, Quiz 1")
    page.click("button[data-sel='auto']")
    page.fill("input[placeholder*='topic']", "Simple Past")
    page.wait_for_function("document.querySelector('.summary-list').textContent.includes('match')")
    page.fill(".code-input", "TAKEN1")
    page.dispatch_event(".code-input", "input")
    page.wait_for_function("document.querySelector('.pill.bad') && document.querySelector('.pill.bad').textContent.includes('used')")
    check("taken code is flagged", "already used" in page.inner_text(".pill.bad").lower())

    # --- TASK-031: a code held by another draft is named at the code field before Open can fail
    srv.exams["e7"] = dict(srv.exams[EXAM2], id="e7", title="Draft code holder", status="draft",
                           access_code="DRFT01", is_template=False)
    page.fill(".code-input", "DRFT01")
    page.dispatch_event(".code-input", "input")
    deadline = time.time() + 5
    while time.time() < deadline and not any(c.get("action") == "check_code" and c.get("code") == "DRFT01" for c in srv.exam_calls):
        page.wait_for_timeout(100)
    page.wait_for_timeout(150)
    held = page.inner_text(".row.gap .pill[role=status]")
    check("a code another draft holds is named at the code field", "draft" in held.lower(), held)
    del srv.exams["e7"]
    page.click("button:has-text('Make a new one')")
    page.wait_for_function("document.querySelector('.code-input').value !== 'TAKEN1'")
    page.wait_for_function("document.querySelector('.pill.bad') === null || !document.querySelector('.pill.bad').textContent.includes('used')")

    # save as draft; the mock assigns the first free uuid id (the deleted exam's slot is reused)
    page.click("button:has-text('Save as draft')")
    page.wait_for_url("**#/exams/edit/00000000-0000-4000-8000-000000000003")
    saved = srv.exams["00000000-0000-4000-8000-000000000003"]
    NEW_ID = "00000000-0000-4000-8000-000000000003"
    check("draft was saved with the new title", saved["title"] == "Simple Past, Quiz 1" and saved["status"] == "draft")
    check("auto filter persisted", saved.get("auto_filter", {}).get("topic") == "Simple Past" and saved["selection_mode"] == "auto")
    check("a fresh code replaced the taken one", saved["access_code"] != "TAKEN1")
    # --- editor: reload the saved draft and check the loaded values
    page.reload(); page.wait_for_selector("#ee-title")
    page.wait_for_function("document.querySelector('#ee-title').value !== ''")
    check("reloaded editor keeps the saved values", page.input_value("#ee-title") == "Simple Past, Quiz 1")
    page.wait_for_function("Array.from(document.querySelectorAll('.summary-list .pill')).every(p => p.classList.contains('ok'))")
    check("summary turns green after filling in", page.eval_on_selector_all(".summary-list .pill.warn", "els => els.length") == 0)
    page.wait_for_selector("#ee-readiness .pill")
    readiness_text = page.inner_text("#ee-readiness")
    check("readiness indicator confirms ready to open", "Ready to open" in readiness_text, readiness_text)
    check("open button is available for a ready draft", page.is_visible("#ee-open-btn"))

    # --- editor: existing manual exam shows questions and their weights
    # Fresh document on the existing exam. Reload only once this screen is the one on the URL: a reload
    # straight after a hash change is a race, because the router holds the URL on the current screen while
    # it hands the navigation to the leave guard - the reload then loads the PREVIOUS screen. That is how
    # this suite failed CI twice: the just-saved draft came back, and a draft saved "by filter" has no
    # .chosen-item to wait for. Reloading an UNTOUCHED editor also pins the guard fix: registering a leave
    # guard used to warn "Leave site?" on sight, which blocked even this reload.
    page.goto(BASE + "#/exams"); page.wait_for_selector(".qtable")   # leave the editor and its guard
    page.goto(BASE + "#/exams/edit/" + EXAM1)
    page.wait_for_function("document.querySelector('#ee-title').value === 'Narrative Text, Daily Test 3'")
    # A dialog listener makes the browser's own beforeunload warning visible to us: this reload of an
    # untouched editor must not produce one (registering a leave guard used to warn on sight), and it
    # must not hang either. Remove the listener again before the leave-guard checks further down.
    dialogs = []
    ondialog = lambda d: (dialogs.append(d.type), d.dismiss())[1]
    page.on("dialog", ondialog)
    page.reload(timeout=10_000); page.wait_for_selector("#ee-title")
    page.remove_listener("dialog", ondialog)
    page.wait_for_function("document.querySelector('#ee-title').value !== ''")
    check("an untouched editor reloads without a leave warning", dialogs == [], str(dialogs))
    check("existing exam title loaded", page.input_value("#ee-title") == "Narrative Text, Daily Test 3")

    # --- TASK-032: a live exam cannot be turned into a template
    # The checkbox is disabled while the exam is open, with the reason on screen.
    box = page.query_selector("#ee-template")
    check("the template box is disabled on an open exam", box is not None and box.is_disabled(),
          "no #ee-template" if box is None else "enabled")
    note_el = page.query_selector("#ee-template-note")
    note = note_el.text_content() if note_el else ""
    check("and its reason says to close the exam first",
          "open" in note.lower() and "close" in note.lower(), note)
    # The same for an exam whose students have already joined: duplicate it instead.
    srv.exams[USED] = dict(srv.exams[EXAM2], id=USED, title="Used draft", status="draft",
                           access_code="USED01", is_template=False, session_count=2)
    page.goto(BASE + "#/exams/edit/" + USED)
    page.wait_for_function("(document.querySelector('#ee-title') || {}).value === 'Used draft'")
    used_box = page.query_selector("#ee-template")
    check("the template box is disabled once students have joined",
          used_box is not None and used_box.is_disabled(),
          "no #ee-template" if used_box is None else "enabled")
    used_note_el = page.query_selector("#ee-template-note")
    used_note = used_note_el.text_content() if used_note_el else ""
    check("and that reason points at Duplicate", "duplicate" in used_note.lower(), used_note)
    # The mock mirrors the SQL gate: even a direct save cannot mark an open exam as a template. A
    # throwaway open exam is the target, so a pre-fix mock overwrites that and not the shared seed.
    srv.exams[TMPL] = dict(srv.exams[EXAM2], id=TMPL, title="Throwaway open", status="open",
                           access_code="TMPL01", is_template=False)
    refusal = page.evaluate("""async () => {
        const r = await fetch('/functions/v1/exams', { method: 'POST',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify({ action: 'save', id: '%s', title: 'Throwaway open',
                status: 'draft', duration_minutes: 45, access_code: 'TMPL01', selection_mode: 'auto',
                auto_filter: { topic: 'x' }, pool_size: 1, is_template: true }) });
        return { status: r.status, error: (await r.json()).error || '' };
    }""" % TMPL)
    check("the server refuses to save an open exam as a template",
          refusal["status"] == 400 and "template" in refusal["error"].lower(), str(refusal))
    del srv.exams[TMPL]
    del srv.exams[USED]
    page.goto(BASE + "#/exams/edit/" + EXAM1)
    page.wait_for_function("document.querySelector('#ee-title').value === 'Narrative Text, Daily Test 3'")

    page.click("button[data-sel='manual']")
    page.wait_for_selector(".chosen-item")
    page.click("button[data-sel='auto']")
    page.click("button[data-sel='manual']")
    page.wait_for_selector(".chosen-item")
    check("picker search results appear", page.eval_on_selector_all(".picker-list:not(.chosen) .picker-item", "els => els.length") > 0)
    check("picker folder dropdown is present", page.query_selector("#ee-picker-folder") is not None)

    # --- editor: adding and removing questions in bulk (F-18)
    # Both halves of the picker are tick-and-act, with a preview between choosing and applying. Nothing
    # reaches the server until Save: the exam list is the editor's own draft and save_exam writes it whole.
    def picker_pick(i): return page.check(f".picker-list:not(.chosen) .picker-item[data-id='{srv.qs[i]['id']}'] input.pick")
    def chosen_pick(i): return page.check(f".picker-list.chosen .picker-item[data-id='{srv.qs[i]['id']}'] input.pick")
    saves_before = len([c for c in srv.exam_calls if c.get("action") == "save"])
    chosen_before = len(page.query_selector_all(".chosen-item"))
    check("the two questions already on the exam are marked and cannot be ticked again",
          page.is_disabled(f".picker-list:not(.chosen) .picker-item[data-id='{srv.qs[0]['id']}'] input.pick")
          and "On this exam" in page.inner_text(f".picker-list:not(.chosen) .picker-item[data-id='{srv.qs[0]['id']}']"))
    check("no bulk bar until something is ticked", page.is_hidden("#ee-add-bar") and page.is_hidden("#ee-remove-bar"))
    picker_pick(2); picker_pick(3)
    page.wait_for_selector("#ee-add-bar:not([hidden])")
    check("ticking bank questions offers to add exactly those",
          "2 questions selected" in page.inner_text("#ee-add-bar") and page.is_visible("#ee-add-bar button:has-text('Add 2 to this exam')"),
          page.inner_text("#ee-add-bar"))
    page.click("#ee-add-bar button:has-text('Add 2 to this exam')")
    page.wait_for_selector("dialog.exam-questions-dialog[open]")
    form = page.inner_text("dialog.exam-questions-dialog")
    check("the dialog names the count and skips straight to the preview for the exam being edited",
          "Add 2 questions to an exam" in form and "You selected 2 questions." in form, form[:200])
    check("the preview names the exam and what will happen",
          "Narrative Text, Daily Test 3" in form and "2 questions will be added to" in form, form[:300])
    check("nothing is sent to the server before Apply",
          len([c for c in srv.exam_calls if c.get("action") == "save"]) == saves_before)
    page.click("dialog.exam-questions-dialog button:has-text('Add to exam')")
    page.wait_for_function(f"document.querySelectorAll('.chosen-item').length === {chosen_before + 2}")
    page.wait_for_selector(".toast:has-text('added to the exam')")
    check("the questions join the exam's list", len(page.query_selector_all(".chosen-item")) == chosen_before + 2)
    check("adding still has not saved anything",
          len([c for c in srv.exam_calls if c.get("action") == "save"]) == saves_before)
    check("the bank list now says those two are on this exam",
          "On this exam" in page.inner_text(f".picker-list:not(.chosen) .picker-item[data-id='{srv.qs[2]['id']}']")
          and page.is_disabled(f".picker-list:not(.chosen) .picker-item[data-id='{srv.qs[2]['id']}'] input.pick"))

    check("adding cleared the ticks and closed the bar", page.is_hidden("#ee-add-bar"))
    chosen_pick(2); chosen_pick(3)
    page.wait_for_selector("#ee-remove-bar:not([hidden])")
    check("ticking chosen questions offers to take those off",
          page.is_visible("#ee-remove-bar button:has-text('Remove 2 from this exam')") and "2 of 4 on this exam" in page.inner_text("#ee-remove-bar"),
          page.inner_text("#ee-remove-bar"))
    page.click("#ee-remove-bar button:has-text('Remove 2 from this exam')")
    page.wait_for_selector("dialog.exam-questions-dialog[open]")
    check("removing asks for the same look-before-you-leap step",
          "Remove 2 questions from an exam" in page.inner_text("dialog.exam-questions-dialog")
          and "2 questions will be taken off" in page.inner_text("dialog.exam-questions-dialog"))
    page.click("dialog.exam-questions-dialog button:has-text('Remove from exam')")
    page.wait_for_function(f"document.querySelectorAll('.chosen-item').length === {chosen_before}")
    page.wait_for_selector(".toast:has-text('taken off the exam')")
    check("the two questions leave the exam's list", len(page.query_selector_all(".chosen-item")) == chosen_before)
    check("the remaining questions, their order and their points are untouched",
          [t.get_attribute("data-id") for t in page.query_selector_all(".chosen-item")] == [srv.qs[0]["id"], srv.qs[1]["id"]])
    check("the remove bar goes with the applied selection", page.is_hidden("#ee-remove-bar"))

    # --- editor: reordering the exam's questions (drag, and the keyboard)
    # The order of this list IS the order the exam asks its questions in (save_exam numbers the list from the
    # payload it is given), so the control that changes it is the control that decides that. A drag moves the
    # row for real - the list is the preview - and, like every other edit on this screen, nothing is sent
    # until Save.
    def chosen_ids(): return [t.get_attribute("data-id") for t in page.query_selector_all(".chosen-item")]
    def chosen_pos(): return page.eval_on_selector_all(".chosen-item .pos", "els => els.map(e => e.textContent)")
    def save_calls(): return [c for c in srv.exam_calls if c.get("action") == "save"]
    def stored_order(): return [q["question_id"] for q in srv.exams[EXAM1]["questions"]]
    def drag_first_grip_to_bottom():
        """Press on the first row's grip, drag it past the last row, and stop (the caller releases)."""
        grips = page.query_selector_all(".chosen-item .grip")
        grips[0].scroll_into_view_if_needed()   # Saving may have scrolled the page; a mouse drag needs it on screen
        g0, g1 = grips[0].bounding_box(), grips[-1].bounding_box()
        page.mouse.move(g0["x"] + g0["width"] / 2, g0["y"] + g0["height"] / 2)
        page.mouse.down()
        page.mouse.move(g0["x"] + g0["width"] / 2, g1["y"] + g1["height"], steps=8)
        return chosen_ids()

    q0, q1 = srv.qs[0]["id"], srv.qs[1]["id"]
    saves_before_edit = len(save_calls())
    check("every question on the exam has a reorder grip",
          page.eval_on_selector_all(".chosen-item .grip", "els => els.length") == chosen_before)
    check("the grip is a button that says what it does, and each row is numbered where it sits",
          "Reorder" in (page.get_attribute(".chosen-item .grip", "aria-label") or "")
          and page.get_attribute(".chosen-item .grip", "title") == "Drag to reorder, or press ↑ ↓"
          and chosen_pos() == ["1", "2"], str(chosen_pos()))
    check("the drag hint is on screen", page.is_visible("#ee-reorder-hint"))

    page.focus(f".chosen-item[data-id='{q0}'] .grip")
    page.keyboard.press("ArrowDown")
    check("ArrowDown on the focused grip moves that question down one place",
          chosen_ids() == [q1, q0], str(chosen_ids()))
    check("the numbers follow the new order", chosen_pos() == ["1", "2"], str(chosen_pos()))
    check("the focus stays on the grip that moved, so the next press keeps going",
          page.evaluate("document.activeElement.classList.contains('grip')"))
    check("and the move is announced to a screen reader",
          "question 2 of 2" in (page.text_content("#ee-reorder-note") or ""), page.text_content("#ee-reorder-note"))
    page.keyboard.press("ArrowDown")
    check("ArrowDown at the bottom does nothing (and does not scroll the page away)", chosen_ids() == [q1, q0])
    page.keyboard.press("Home")
    check("Home sends the focused question to the top", chosen_ids() == [q0, q1], str(chosen_ids()))
    page.keyboard.press("End")
    check("End sends it to the bottom", chosen_ids() == [q1, q0], str(chosen_ids()))
    check("reordering has still not saved anything",
          len(save_calls()) == saves_before_edit, str(len(save_calls())))

    mid = drag_first_grip_to_bottom()
    check("while the mouse is down the row is marked as being dragged",
          page.locator(".chosen-item.dragging").count() == 1)
    check("the row follows the pointer to where it will land", mid == [q0, q1], str(mid))
    page.mouse.up()
    check("dropping the row below the other one swaps them", chosen_ids() == [q0, q1], str(chosen_ids()))
    check("the dragged row keeps the keyboard focus afterwards",
          page.evaluate("document.activeElement.classList.contains('grip')"))
    check("a drag still has not saved anything", len(save_calls()) == saves_before_edit)

    drag_first_grip_to_bottom()
    check("the row really moved before Escape", chosen_ids() == [q1, q0], str(chosen_ids()))
    check("and it is still marked as being dragged", page.locator(".chosen-item.dragging").count() == 1)
    page.keyboard.press("Escape")
    page.mouse.up()
    check("Escape puts the order back", chosen_ids() == [q0, q1], str(chosen_ids()))
    check("and says so", "cancelled" in (page.text_content("#ee-reorder-note") or ""), page.text_content("#ee-reorder-note"))

    # Save writes the order on screen; the mock stores the payload order, like save_exam numbers it.
    def save_now(want_order):
        n = len(save_calls())
        page.click("button:has-text('Save changes')")
        for _ in range(240):
            if len(save_calls()) > n and stored_order() == want_order: break
            page.wait_for_timeout(25)
        page.wait_for_timeout(150)   # let the reply land, so the editor is not left dirty

    save_now([q0, q1])
    check("Save writes the order the screen showed", stored_order() == [q0, q1], str(stored_order()))
    check("and the exam's questions are numbered 1..n from it",
          [q["position"] for q in srv.exams[EXAM1]["questions"]] == [0, 1],
          str([q["position"] for q in srv.exams[EXAM1]["questions"]]))

    mid = drag_first_grip_to_bottom()
    check("the second drag picks the row up too", page.locator(".chosen-item.dragging").count() == 1, str(chosen_ids()))
    check("and it follows the pointer", mid == [q1, q0], str(mid))
    page.mouse.up()
    check("the drag swapped them again", chosen_ids() == [q1, q0], str(chosen_ids()))
    save_now([q1, q0])
    page.reload(); page.wait_for_selector("#ee-title")
    page.wait_for_function("document.querySelectorAll('.chosen-item').length === 2")
    check("the order survives a reload - it is the order the exam really asks", chosen_ids() == [q1, q0], str(chosen_ids()))
    # The number and the grip are two more controls on a row that already had five; a phone must not end up
    # with a row that scrolls sideways.
    page.set_viewport_size({"width": 380, "height": 780})
    page.wait_for_timeout(120)
    wide = page.eval_on_selector_all(".chosen-item, .picker-list.chosen", "els => els.filter(e => e.scrollWidth > e.clientWidth + 1).length")
    check("the extra controls do not make the list scroll sideways on a phone", wide == 0, str(wide))
    page.set_viewport_size({"width": 1280, "height": 900})

    # One question has nowhere to move to, so the grip goes with the choice.
    page.click(f".chosen-item[data-id='{q1}'] button[aria-label^='Remove']")
    page.wait_for_function("document.querySelectorAll('.chosen-item').length === 1")
    check("with one question left the grip is disabled",
          page.eval_on_selector_all(".chosen-item .grip[disabled]", "els => els.length") == 1)
    check("and the hint goes with it", page.is_hidden("#ee-reorder-hint"))
    check("the question that is left is still number 1", chosen_pos() == ["1"], str(chosen_pos()))

    # visual folder chips bar in picker filters the bank and syncs with #ee-picker-folder
    chosen_count_before = len(page.query_selector_all(".chosen-item"))
    page.wait_for_selector("#ee-folder-bar:not([hidden]) .ee-folder-chip[data-folder='Narrative Text']")
    page.click("#ee-folder-bar .ee-folder-chip[data-folder='Narrative Text']")
    page.wait_for_selector("#ee-add-folder-btn:not([hidden])")
    check("clicking a visual folder chip filters the picker without silently adding",
          len(page.query_selector_all(".chosen-item")) == chosen_count_before
          and page.input_value("#ee-picker-folder") == "Narrative Text"
          and "Narrative Text" in page.inner_text("#ee-add-folder-btn"))

    # 1-click "+ Add" button on a picker row adds that single question immediately
    first_quick = page.query_selector(".picker-item .ee-quick-add")
    check("each unchosen picker row has a 1-click + Add button", first_quick is not None)
    if first_quick:
        first_quick.click()
        page.wait_for_function(f"document.querySelectorAll('.chosen-item').length === {chosen_count_before + 1}")
        check("1-click + Add appends the question directly", True)

    # clicking "+ Add all in folder" adds the remaining questions from that folder
    after_single = len(page.query_selector_all(".chosen-item"))
    page.click("#ee-add-folder-btn")
    page.wait_for_selector(".toast:has-text('added to the exam')")
    check("clicking + Add all in folder adds the remaining folder questions",
          len(page.query_selector_all(".chosen-item")) > after_single)

    # difficulty filter narrows the picker list cleanly
    page.select_option("#ee-picker-folder", "")
    page.select_option("#ee-picker-diff", "hots")
    page.wait_for_timeout(200)
    check("difficulty filter marks itself active",
          page.eval_on_selector("#ee-picker-diff", "e => e.classList.contains('active')"))
    page.select_option("#ee-picker-diff", "")

    # Auto-balance 100 pts distributes weights evenly to sum to 100
    page.wait_for_selector("#ee-balance-pts:not([hidden])")
    page.click("#ee-balance-pts")
    page.wait_for_selector(".toast:has-text('Points balanced to 100')")
    weights = page.eval_on_selector_all(".chosen-item .weight-input", "els => els.map(e => Number(e.value))")
    check("Auto-balance 100 pts makes weights sum to 100", abs(sum(weights) - 100) < 0.01, str(weights))

    # leave guard on unsaved changes
    page.fill("#ee-title", "Changed but unsaved")
    def accept_once(d):
        d.accept()
        page.remove_listener("dialog", accept_once)
    page.on("dialog", accept_once)
    page.goto(BASE + "#/exams")
    page.wait_for_selector(".qtable")
    check("unsaved title was not saved", srv.exams[EXAM1]["title"] == "Narrative Text, Daily Test 3")

    # --- New Exam auto-splits 100 pts evenly as questions are added/removed, and Save & Open enforces 100 pts
    page.goto(BASE + "#/exams/new")
    page.wait_for_selector("#ee-title")
    page.fill("#ee-title", "Quick Open Quiz")
    page.wait_for_selector(".picker-item .ee-quick-add")
    page.click(".picker-item .ee-quick-add")
    page.wait_for_function("document.querySelectorAll('.chosen-item').length === 1")
    check("new exam has Auto-split 100 pts enabled by default", page.is_checked("#ee-auto-balance"))
    w1 = page.eval_on_selector_all(".chosen-item .weight-input", "els => els.map(e => Number(e.value))")
    check("adding 1st question auto-sets it to 100 pts", w1 == [100], str(w1))
    page.click(".picker-item .ee-quick-add")
    page.wait_for_function("document.querySelectorAll('.chosen-item').length === 2")
    w2 = page.eval_on_selector_all(".chosen-item .weight-input", "els => els.map(e => Number(e.value))")
    check("adding 2nd question auto-splits to 50 pts each", w2 == [50, 50], str(w2))
    page.click(".picker-item .ee-quick-add")
    page.wait_for_function("document.querySelectorAll('.chosen-item').length === 3")
    w3 = page.eval_on_selector_all(".chosen-item .weight-input", "els => els.map(e => Number(e.value))")
    check("adding 3rd question auto-splits to 33.34/33.33/33.33 (= 100)",
          w3 == [33.34, 33.33, 33.33] and abs(sum(w3) - 100) < 0.001, str(w3))
    # Removing a question rebalances the remaining questions back to 100 pts
    page.click(".chosen-item:last-child button:has-text('✕')")
    page.wait_for_function("document.querySelectorAll('.chosen-item').length === 2")
    w2_after = page.eval_on_selector_all(".chosen-item .weight-input", "els => els.map(e => Number(e.value))")
    check("removing a question auto-rebalances remaining questions to 50 pts each",
          w2_after == [50, 50], str(w2_after))
    check("Save & Open button is shown for a new non-template exam", page.is_visible("#ee-save-open-btn"))
    # Manually editing a weight turns off Auto-split so custom weights are preserved, and Save & Open warns if != 100
    page.fill(".chosen-item:first-child .weight-input", "10")
    page.dispatch_event(".chosen-item:first-child .weight-input", "change")
    check("editing a weight manually turns off Auto-split 100 pts", not page.is_checked("#ee-auto-balance"))
    page.click("#ee-save-open-btn")
    page.wait_for_selector(".toast.bad:has-text('expected 100')")
    check("Save & Open saves draft and warns when points do not total 100",
          page.query_selector("dialog.exam-opened-dialog") is None)
    # Auto-balance to 100 pts and click Save & Open again -> opens immediately
    page.click("#ee-balance-pts")
    page.click("#ee-save-open-btn")
    page.wait_for_selector("dialog.exam-opened-dialog[open]")
    opened_text = page.inner_text("dialog.exam-opened-dialog")
    opened_code = page.inner_text("dialog.exam-opened-dialog .opened-code").strip()
    check("Save & Open opens the exam and shows the join code dialog with inline QR",
          "Exam is open" in opened_text and len(opened_code) == 6
          and page.is_visible("dialog.exam-opened-dialog .opened-url")
          and page.query_selector("dialog.exam-opened-dialog .opened-qr-box .qr-svg path") is not None
          and page.is_visible("#ee-opened-projector"),
          opened_text[:200])
    page.click("#ee-opened-projector")
    page.wait_for_selector("dialog.projector-dialog[open]")
    check("Projector / QR button from opened dialog launches full projector modal",
          page.query_selector("dialog.projector-dialog .qr-svg path") is not None
          and page.inner_text("dialog.projector-dialog .projector-code").strip() == opened_code)
    page.click("#projector-close")
    page.wait_for_selector("dialog.projector-dialog", state="detached")
    page.wait_for_function("document.querySelector('dialog.exam-opened-dialog') === null")
    page.goto(BASE + "#/exams")
    page.wait_for_selector(".qtable")

    # --- duplicate
    n_exams = len(srv.exams)
    page.click("tr[data-id='" + EXAM2 + "'] button:has-text('Duplicate')")
    page.wait_for_function(f"Object.keys({json.dumps(list(srv.exams.keys()))}).length > 0 || true") if False else None
    page.wait_for_timeout(800)
    check("duplicate created a draft copy", any(c.get("action") == "duplicate" and c.get("id") == EXAM2 for c in srv.exam_calls) and len(srv.exams) == n_exams + 1)
    dup = [e for e in srv.exams.values() if e["title"].endswith("(copy)")]
    check("the copy is a draft", dup and dup[0]["status"] == "draft")

    check("no page errors", errors == [], "; ".join(errors[:3]))

suite.finish()
