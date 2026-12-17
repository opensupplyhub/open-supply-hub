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

Nine migrations ship with this work, `0294` through `0302`. `0294` also
seeds the error tag catalog with the twenty codes the list-cleaning
pipeline emits today, and `0299` and `0302` create the two waffle
switches, both in the off position.

```bash
./scripts/manage migrate
```

## 3. Seed the demo

```bash
./scripts/manage seed_guided_moderation_demo --with-v2
```

That is the whole setup. It creates both accounts you need, sets a password
on each, seeds a list for v1 and a second one for v2, and prints what to
open as whom:

```
Sign in as either account with the password "demo-pass-12345".

  Moderator (superuser): demo-moderator@example.com
    /dashboard/guided-moderation/1     the two sections, the email, approve or reject
    /dashboard/list-automation-report  what the checks have been doing
    /dashboard/guided-moderation/2     the queue of rows a contributor has challenged

  Contributor: demo-contributor@example.com
    /lists/2                           the list, with a button to the held rows
    /lists/2/held-rows                 what is being held, and asking a person

  Row 3 of list 2 ("PO Box 4417, Dhaka") already has a question waiting on
  it, so neither the held rows nor the moderator queue starts empty.
```

Accounts created this way have no email-confirmation record, which the app
treats as confirmed, so you can sign in straight away.

Drop `--with-v2` for v1 only. With it, the command **turns the
`enable_list_auto_approval` switch on** and says so — see
[v2: automation](#v2-automation) for what that changes.

Because it creates a superuser whose password it prints, the command
refuses to run unless `DJANGO_ENV` is `Local`. The moderator and the
contributor must be different addresses, and the contributor cannot be an
existing superuser: a superuser reads any list, so one account playing both
parts would walk the contributor pages without ever exercising the
ownership checks.

### Turning the feature on

The whole feature sits behind the **inactive** `enable_guided_moderation`
waffle switch. While it is off, every endpoint here answers 404 and none of
the UI appears — no dashboard entry, no Moderate column, no rows-waiting
button, and `/lists/<id>/held-rows` falls through to the not-found page. The
seed command turns it on for you. To do it by hand, go to Django admin →
Waffle → Switches, or:

```bash
./scripts/manage shell -c "
from waffle.models import Switch
Switch.objects.update_or_create(
    name='enable_guided_moderation', defaults={'active': True}
)"
```

Turn it off again the same way, with `'active': False`, and the site is
exactly as it was before this work.

Useful flags: `--name` names the list, `--contributor-email` and
`--moderator-email` choose the accounts, and `--password` sets the
password. Run it again for more lists; the accounts are reused.

### What is on the v1 list

The list it creates carries the shapes a moderator actually meets:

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

### Five lists to work through

One list shows the page works; a queue of them is what a moderator meets,
and the shapes that matter are not all in one list.

```bash
./scripts/manage seed_sample_lists
```

That creates five submitted lists, already checked and waiting, and prints a
link to each:

| List | What it is for |
| --- | --- |
| Sample 1 - nothing to remove | Approve still has to be clicked when the to-remove section is empty |
| Sample 2 - one of every problem | Every tag the stand-in rules can find, one per row |
| Sample 3 - a realistic mix | Mostly fine, a few rows to decide on - the ordinary case |
| Sample 4 - the checks did not finish | Three unjudged rows, so this one cannot be approved automatically |
| Sample 5 - long enough to scroll | 45 rows with the problems spread through them, for sorting and the scrolling box |

They belong to the contributor `seed_guided_moderation_demo` creates, so run
that first; `--contributor-email` points them at another account. `--prefix`
puts a word in front of every name, which is how you tell one run from
another on a database you have seeded before.

`--auto-approve` hands each list to automatic approval afterwards, the way
the hand-off endpoint does, instead of leaving it for a moderator. Seed the
set twice to see both halves side by side:

```bash
./scripts/manage seed_sample_lists --prefix v1
./scripts/manage seed_sample_lists --prefix v2 --auto-approve
```

The v2 run approves four of the five with no moderator - their clean rows go
live and their flagged rows are held for the contributor - and leaves
*Sample 4* waiting, because a list with rows the checks did not judge is
refused by design. The refusal is printed, not raised: a list automatic
approval will not take is a normal outcome, not a failed run. It also turns
the `enable_list_auto_approval` switch on, which changes how every list
decided on that database behaves.

### Moderating a list of your own

One fixed list is a demonstration, not a trial. To moderate a list you
uploaded yourself, or one already in your local database, run the stand-in
checks over it:

```bash
./scripts/manage check_list_locally <list id>
```

It reads the list's own rows, applies a set of deterministic rules, and puts
the result through the same ingest. Afterwards the list opens in guided
moderation like any other. Find the id under **Dashboard → View Contributor
Lists**, or in the URL of the list's own page.

Useful flags: `--incomplete-rows N` marks the first N rows as rows the checks
did not finish, which is what stops a list being approved automatically; and
`--write <path>` writes the hand-off to a file instead of applying it, so you
can edit the verdicts by hand and feed the result to `ingest_list_handoff`.
Running it again replaces its own tags and leaves a moderator's alone.

**These rules are a stand-in, not the pipeline.** They catch what is obvious
from the text - a PO box, a missing name or address, a blank row, a phone
number or email in a published column, a name in a non-Roman script, several
addresses in one cell, a name repeated across rows - and nothing that needs a
model. A row they leave clean is only clean of those. The command refuses to
run unless `DJANGO_ENV` is `Local`, because on a real database these verdicts
would be indistinguishable from the pipeline's and a contributor would be
asked to fix things no check found.

## 4. Open the page

Sign in as the moderator, then either:

- go to **Dashboard → View Contributor Lists** and click **Guided** in the
  Moderate column of the demo list, or
- go straight to `/dashboard/guided-moderation/<list id>`.

---

# v1: guided moderation

**Checks that did not finish.** A list with rows the checks never finished
on opens with a third section above the other two, **Checks did not
finish**. These rows may well carry errors - the deterministic rules report
as they go, and it is the judgment pass that can fail to come back - so
what is listed on them is real and what is missing is unknown.

Every unfinished row is here, including the ones carrying a critical error:
whatever else is true of such a row was said by a pass that never ended, so
that is what the page leads with. Those rows still come off the list when
you approve it, and each one says so on itself; *Rows to remove* says how
many of them there are, because its own count no longer covers them. Sample
4 is the list to open for this.

**Asking for a re-run.** That section carries a button to run the checks
again over those rows alone. It does not run them - nothing in OS Hub can,
because the list-cleaning pipeline runs outside it and calls in - it
records the request, against those rows, so a dispatcher can pick it up and
report back through it. Locally `check_list_locally <id> --recheck` is what
answers one. The rows are snapshotted when the request is made rather than
recomputed when the answer lands: a moderator tags a row, a contributor
fixes one, and the set of unfinished rows is different by the time the
result arrives, so applying it to whatever is unfinished then would write
one row's verdict onto another.

**The two sections.** The list opens split. Six rows sit in *Rows to
remove*, each because of a specific critical error. Four sit in *Rows to
approve* — including row 9, whose spelling note is a suggestion rather than
a blocker, and row 10, which is marked in the row itself as not fully
checked.

**Move a row down.** Press **+ Edit** at the right-hand end of row 3 (the
PO box), or click anywhere on the row. It opens, showing what the
contributor submitted and the errors found on it. Press **Remove** beside
*PO Box address*. The row moves to *Rows to approve* and the counts change.
You have just overruled the automated check, and that is recorded.

**Move a row up.** Open a clean row, choose a critical error under *Add an
error* and press **Add**. It moves to *Rows to remove*. A row that has
already gone out offers **View** instead of **+ Edit** and opens
read-only.

**The row decides, not a control.** There is no button that moves a row
between the sections, because nothing about a row is a moderator's opinion
of where it belongs — which section it is in follows from the errors on it.
The dialog says so above the picker.

**Nothing is stored twice.** An error already on the row is left out of the
picker rather than offered and refused: the server collapses a repeat add,
so offering it would promise an effect that cannot happen.

**Sort and scroll.** The whole list is in one scrolling box with the
headers pinned. Every column sorts, including the contributor's own
submitted columns and the number of errors on a row. The **Show as one
list** toggle folds the two sections into a single table with a Section
column, sortable too — for reading the list in file order rather than
section by section. Sorting happens in the browser on rows already
fetched, so it never refetches.

**Read the email before deciding.** Press **Approve list** or **Reject
list**. Neither carries the decision out: both open the generated
contributor email for you to read and edit. The two buttons ask for
different drafts, because approving and rejecting cannot truthfully say the
same thing, and the dialog states in plain words what the button will do
first. What is sent is your wording, never the draft. Cancel changes
nothing.

Note that **Approve is what loads the rows** — a list left undecided never
reaches the site — so you press it even when there is nothing to remove.

Locally, "loads" stops one step short of the site. Approving hands the list
to AWS Batch for geocoding and matching, and with `DEBUG` on there is no
Batch to hand it to, so the rows stay `PARSED` and nothing appears on the
map. The same is true of releasing a held row. What the walkthrough shows
is the decision and everything that follows from it in the database, not
the rows going live.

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

v2 ships **off**. `--with-v2` turned the `enable_list_auto_approval` switch
on, which changes how every list on this database is decided from then on.
Turn it off in the Django admin under **Waffle switches**, or:

```bash
./scripts/manage shell -c "
from waffle.models import Switch
Switch.objects.update_or_create(
    name='enable_list_auto_approval', defaults={'active': False})
print('off')
"
```

Note that the hand-off endpoint **refuses with a 409** if you turn the
switch off while a list still has rows held: nothing else would ever
release them.

## Auto-approval and held rows

The second list the seed created is already in this state. Nobody approved
it — the automation did, and the list records no decider, which is what the
report counts. The rows with no critical error went live; the flagged rows
became **held** — still on the list, off Open Supply Hub, waiting for the
contributor to fix them. That is the difference v2 makes: today a bad row
is deleted and the only way back is to upload the list again, whereas a
held row is still the contributor's to correct.

Its payload differs from the v1 list's in one way: the checks finished on
every row. A list with even one unjudged row cannot be approved
automatically, so the v1 list's timed-out row would have blocked it.

A list is only ever auto-approved when every row got a verdict *and* a run
actually covered the list. A row whose checks did not finish sends the
whole list to a moderator — "never looked at" must not read as "clean".

Open the list in guided moderation. It is approved, but not finished: the
page says so, counts the rows still waiting, and names the sections after
what holds a row rather than what will happen to it. Only the held rows are
shown: the rest went out when the list was approved and nothing on this
page can act on them, and sending them anyway is what made a list over the
2,000-row cap unopenable at the one moment a moderator needed it. The
summary still counts the whole list.

Clear the last critical error on a held row and it is released — locally
that means back to `PARSED` and handed on, which under `DEBUG` goes
nowhere, as above.

## Speak to human

Sign in as the **contributor** (not the moderator) and open their list at
`/lists/<list id>`. A list holding rows now carries a **"N rows waiting"**
button; it is the only way into the page, and until contributors are
emailed it is also the only way they would learn anything is waiting.

One row already has a question on it, so the page and the moderator's queue
both start with something in them. Ask about another to see the loop from
the beginning.

The page leads with what they would not otherwise guess: the rows were not
deleted and are still theirs to correct, and a corrected row goes up the
next time the automated checks run over the list, without anyone approving
the list again.

**It does not offer them a way to correct one.** There is no contributor
path in this repository that edits a held row or re-runs its checks: the
hand-off endpoint is superuser-only, and no pipeline run calls it yet. What
a contributor can do from here is ask a person to look at a row. To finish
the loop in the walkthrough, go back to the moderator and either answer the
request or delete the error tag, which is what actually releases the row.

Each row says what to change in the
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
  api.tests.test_held_rows_api api.tests.test_automation_report \
  api.tests.test_list_decision api.tests.test_guided_moderation_switch

docker compose exec react yarn test --watchAll=false \
  --testPathPattern "GuidedModeration|RowReviewQueue|HeldRows|heldRows|AutomationReport|KeepRow|guidedModeration"
```

That is 377 Django tests and 175 Jest tests.

The pre-existing `api.tests.test_facility_list_item` and
`api.tests.test_facility_list_view` are worth running too, since this work
touches both — 398 in total with them.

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
  refuses lists over 2,000 rows rather than hanging the browser. A list
  that is releasing sends only the rows it is still holding, so the cap
  measures what is on screen rather than what the list once held.
- **A failed hand-off to the worker cannot be retried on its own.** Both
  approval and the release of a held row commit the decision and then hand
  the list to AWS Batch on commit. If that hand-off raises — no enabled
  queue, say — the decision stands, the email may not go, and nothing has
  been submitted; deciding again is refused, because the list is already
  decided. Recovering needs a durable dispatch record that is cleared only
  on a successful submission, which is not built here.
- **A contributor cannot correct a held row from the site.** The held-rows
  page shows what is holding a row and lets them ask a person; there is no
  edit, and nothing a contributor can reach re-runs the checks. A
  corrected row is released by the next hand-off an operator posts, or by
  a moderator deleting the error.
- **The critical list is still the pipeline's.** `is_critical` starts as a
  copy of the pipeline's own must-fix split. v1 requires it to cover every
  error a moderator removes a row for today, which is a data change — an
  `UPDATE` on the catalog, not a deploy — and ships separately.
- **How long a row may stay held is undecided**, as is how a re-upload
  replaces held rows without duplicating the ones already published. A
  rejected or deactivated list keeps its held rows forever today; the
  report counts those apart from the live backlog rather than pretending
  they are work someone can do.
