# Running the list automation prototype locally

This walks through the prototype on a local machine, in two halves:

- **v1 — guided moderation.** A submitted list opens already split into the
  rows to remove and the rows to approve. A moderator moves rows between
  them, reads the contributor email, and approves or rejects.
- **v2 — automation.** Behind a switch, a list whose checks leave nothing to
  judge is approved with no moderator: its clean rows go live and its
  flagged rows are *held* for the contributor to fix. A contributor can ask
  a person to look at a held row, and a moderator answers.

Everything below is local development only. Email is printed to the console
in development rather than sent, and nothing here reaches a real
contributor.

## What you need

A checkout of this branch and Docker. The usual local setup from
[`README.md`](../../README.md) applies; nothing extra is required.

## 1. Start the system

```bash
docker compose up -d
```

## 2. Apply the migrations

Eight migrations ship with this work, `0294` through `0301`. `0294` also
seeds the error tag catalog with the twenty codes the list-cleaning
pipeline emits today, and `0299` creates the auto-approval switch in the
off position.

```bash
./scripts/manage migrate
```

## 3. Make yourself a moderator

Guided moderation is superuser-only. If you do not already have a superuser
on this database:

```bash
./scripts/manage createsuperuser
```

Enter an email and password. A user created this way has no
email-confirmation record, which the app treats as confirmed, so you can
sign in straight away.

## 4. Create a demo list

```bash
./scripts/manage seed_guided_moderation_demo
```

It prints the list id and the URL to open. The list it creates carries the
shapes a moderator actually meets:

| Row | What is wrong with it | Section |
| --- | --- | --- |
| 2 | Nothing | To approve |
| 3 | A PO box where a street address should be | To remove |
| 4 | No name | To remove |
| 5 | No address | To remove |
| 6 | A country code nothing recognises | To remove |
| 7 | A phone number pasted into a column that gets published | To remove |
| 8 | Blank | To remove |
| 9 | A spelling the checks were unsure about — a suggestion, not a blocker | To approve |
| 10 | The checks did not finish for this row | To approve |
| 11 | Nothing | To approve |

Row numbers are as the uploaded file counts them, with the header as row 1,
which is how the page labels them too.

The command does not write the error tags itself. It builds the hand-off
payload a finished list-cleaning run would produce and puts it through the
real ingest, so what you are looking at is the path that would ship rather
than a shortcut around it.

Useful flags: `--name` to name the list, and `--contributor-email` to set
who the feedback email would go to. Run it again for a second list.

## 5. Open the page

Sign in as the superuser, then either:

- go to **Dashboard → View Contributor Lists** and click **Guided** in the
  Moderate column of the demo list, or
- go straight to `/dashboard/guided-moderation/<list id>`.

---

# v1: guided moderation

**The two sections.** The list opens split. Six rows sit in *Rows to
remove*, each because of a specific critical error. Four sit in *Rows to
approve* — including row 9, whose spelling note is a suggestion rather than
a blocker, and row 10, which is marked in the row itself as not fully
checked.

**Move a row down.** Tick row 3 (the PO box), choose *PO Box address* from
the picker and press **Remove tag**. The row moves to *Rows to approve* and
the counts change. You have just overruled the automated check, and that is
recorded.

**Move a row up.** Tick a clean row, choose a critical tag and press **Add
tag**. It moves to *Rows to remove*.

**Several at once.** Tick two rows and apply a tag to both in one action.

**Nothing is stored twice.** Add a tag a row already has: the row is
reported unchanged and nothing is written. A no-op in the override log
would later read as a moderator disagreeing with the checks when they did
not.

**Sort and scroll.** The whole list is in one scrolling box with the
headers pinned. Every column sorts, including the contributor's own
submitted columns and the number of errors on a row. The **Show as one
list** toggle folds the two sections into a single table with a Section
column, sortable too — for reading the list in file order rather than
section by section. Sorting happens in the browser on rows already
fetched, so it never refetches and never loses a selection.

**Read the email before deciding.** Press **Approve list** or **Reject
list**. Neither carries the decision out: both open the generated
contributor email for you to read and edit. The two buttons ask for
different drafts, because approving and rejecting cannot truthfully say the
same thing, and the dialog states in plain words what the button will do
first. What is sent is your wording, never the draft. Cancel changes
nothing.

Note that **Approve is what loads the rows** — a list left undecided never
reaches the site — so you press it even when there is nothing to remove.

**Confirm.** The page reports what it did, including whether an email went
out and to whom, and stops offering the buttons. In development the email
is printed to the Django container's console:

```bash
docker compose logs -f django
```

**See the evidence.** Every real change writes one row:

```bash
./scripts/manage shell -c "
from api.models import ListModerationOverride
for o in ListModerationOverride.objects.all():
    print(o.created_at, o.action, o.error_tag_code,
          'critical' if o.was_critical else 'suggestion',
          'row', o.facility_list_item.row_index + 2)
"
```

This is what v2 rests on: how often, and for which error types, a moderator
disagrees with the automated verdict.

---

# v2: automation

v2 ships **off**. Everything below needs the switch turned on, and turning
it on changes what happens to lists submitted from then on.

## Turn the switch on

```bash
./scripts/manage shell -c "
from waffle.models import Switch
Switch.objects.update_or_create(
    name='enable_list_auto_approval', defaults={'active': True})
print('on')
"
```

To turn it off again, set `active` to `False`. Note that the hand-off
endpoint **refuses with a 409** if you turn the switch off while a list
still has rows held: nothing else would ever release them.

## Auto-approval and held rows

Seed a fresh list and put a hand-off through it with the switch on:

```bash
./scripts/manage seed_guided_moderation_demo --name "V2 demo"
```

With the switch on, the seeded hand-off approves the list itself. The rows
with no critical error go live; the flagged rows become **held** — still on
the list, off Open Supply Hub, waiting for the contributor to fix them.
That is the difference v2 makes: today a bad row is deleted and the only
way back is to upload the list again, whereas a held row is still the
contributor's to correct.

A list is only ever auto-approved when every row got a verdict *and* a run
actually covered the list. A row whose checks did not finish sends the
whole list to a moderator — "never looked at" must not read as "clean".

Open the list in guided moderation. It is approved, but not finished: the
page says so, counts the rows still waiting, and names the sections after
what holds a row rather than what will happen to it. Checkboxes are offered
only on the held rows; the rows that have gone out are shown without a
working one. Clear the last critical error on a held row and it is
released onto Open Supply Hub.

## Speak to human

Sign in as the list's **contributor** (not the superuser) and open their
list at `/lists/<list id>`. A list holding rows now carries a **"N rows
waiting"** button; it is the only way into the page, and until contributors
are emailed it is also the only way they would learn anything is waiting.

The page leads with what they would not otherwise guess: the rows were not
deleted, they are still theirs to fix, and fixing one publishes it without
anyone approving the list again. Each row says what to change in the
wording written for contributors rather than an internal code. A row held
because its checks did not finish carries no tag and says so, and says it
is not something they did. A row held with nothing listed to act on — a tag
with no contributor wording, or one whose code has since stopped being
critical — says a person is needed rather than showing an empty card.

The endpoints behind it are `GET /api/facility-lists/<list id>/held-rows/`
and `POST .../held-rows/request-review/`, if you would rather drive it
directly.

Asking does **not** release the row. It stays off Open Supply Hub until the
tag holding it is gone; all the request changes is that a person is now
expected to decide.

Back on the guided moderation page as the moderator, the request now
appears in **Rows a contributor has asked about**, above the sections, with
what the contributor wrote and how long they have waited. There is one
button — **Keep waiting** — and it needs a reason. Saying yes is not a
button: delete the error tag in the sections below, which releases the row
and answers them as a consequence of the row actually moving.

## The report

```bash
./scripts/manage list_automation_report
./scripts/manage list_automation_report --window-days 90 --json
```

Or as a superuser in the browser: **What the Automated Checks Are Doing**
on the dashboard (`/dashboard/list-automation-report`), which reads
`/api/list-automation/report/`.

It answers three questions: how much is being decided without a person,
where humans disagreed with the checks and about which error codes, and who
is still waiting. **It publishes no accuracy rate**, deliberately — nothing
records how often a code was applied over time, so the denominator does not
exist, and the gap is named in the `caveats` that travel with the numbers
rather than papered over with a figure that looks like accuracy. The page
shows those caveats beside the figures rather than behind a control, keeps
the two ways one disagreement is recorded in separate columns with a note
that they must not be added, and says so when its numbers are not yet the
window selected above them.

---

## Running the tests

```bash
docker compose exec django python manage.py test \
  api.tests.test_list_error_tag_catalog api.tests.test_list_error_tag_rows \
  api.tests.test_list_automation_contract api.tests.test_list_automation_ingest \
  api.tests.test_list_moderation api.tests.test_guided_moderation \
  api.tests.test_seed_guided_moderation_demo api.tests.test_feedback_email \
  api.tests.test_list_automation_handoff_api api.tests.test_pending_rows \
  api.tests.test_auto_approval api.tests.test_row_review_requests \
  api.tests.test_held_rows_api api.tests.test_automation_report

docker compose exec react yarn test --watchAll=false \
  --testPathPattern "GuidedModeration|RowReviewQueue|HeldRows|heldRows|AutomationReport"
```

That is 308 Django tests and 156 Jest tests.

The pre-existing `api.tests.test_facility_list_item` and
`api.tests.test_facility_list_view` are worth running too, since this work
touches both — 328 in total with them.

## What this prototype does not do

- **Nobody is told their rows are being held.** This is the main thing
  standing between v2 and something usable: a held row is only the
  contributor's to fix if they know it is waiting, and the v1 email is
  written for a moderator to read and edit before it goes, which the
  automatic path has no moderator to do. Which emails contributors get and
  when is an open decision in the spec, so it is not guessed at here.
- **Nothing calls the ingest in production.** The hand-off from the
  list-cleaning pipeline is implemented and tested on both sides, but no
  pipeline run reaches it; the demo command and
  `./scripts/manage ingest_list_handoff` are the only callers.
- **The page does not paginate.** It renders a whole list at once, because
  the two sections only mean anything against the whole list, and so it
  refuses lists over 2,000 rows rather than hanging the browser.
- **The critical list is still the pipeline's.** `is_critical` starts as a
  copy of the pipeline's own must-fix split. v1 requires it to cover every
  error a moderator removes a row for today, which is a data change — an
  `UPDATE` on the catalog, not a deploy — and ships separately.
- **How long a row may stay held is undecided**, as is how a re-upload
  replaces held rows without duplicating the ones already published. A
  rejected or deactivated list keeps its held rows forever today; the
  report counts those apart from the live backlog rather than pretending
  they are work someone can do.
