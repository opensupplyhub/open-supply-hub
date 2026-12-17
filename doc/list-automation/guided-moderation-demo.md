# Running the guided moderation prototype locally

This walks through the v1 guided moderation prototype on a local machine: a
submitted list opening already split into the rows to remove and the rows to
approve, and a moderator moving rows between them.

Everything below is local development only. Nothing here sends email, changes
a list's state, or approves anything.

## What you need

A checkout of this branch and Docker. The usual local setup from
[`README.md`](../../README.md) applies; nothing extra is required.

## 1. Start the system

```bash
docker compose up -d
```

## 2. Apply the migrations

Three migrations ship with this work. `0241` also seeds the error tag
catalog with the twenty codes the list-cleaning pipeline emits today.

```bash
./scripts/manage migrate
```

## 3. Make yourself a moderator

Guided moderation is superuser-only. If you do not already have a superuser
on this database:

```bash
./scripts/manage createsuperuser
```

Enter an email and password. A user created this way has no email-confirmation
record, which the app treats as confirmed, so you can sign in straight away.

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

Run it again for a second list; pass `--name` to name it.

## 5. Open the page

Sign in as the superuser, then either:

- go to **Dashboard → View Contributor Lists** and click **Guided** in the
  Moderate column of the demo list, or
- go straight to `/dashboard/guided-moderation/<list id>`.

## What to try

**The two sections.** The list opens split. Six rows sit in *Rows to remove*,
each because of a specific critical error. Four sit in *Rows to approve* —
including row 9, whose spelling note is a suggestion rather than a blocker,
and row 10, which is marked in the row itself as not fully checked.

**Move a row down.** Tick row 3 (the PO box), choose *PO Box address* from the
picker and press **Remove tag**. The row moves to *Rows to approve* and the
counts change. You have just overruled the automated check, and that is
recorded.

**Move a row up.** Tick a clean row, choose a critical tag and press
**Add tag**. It moves to *Rows to remove*.

**Several at once.** Tick two rows and apply a tag to both in one action.

**Nothing is stored twice.** Add a tag a row already has: the row is reported
unchanged and nothing is written. A no-op in the override log would later read
as a moderator disagreeing with the checks when they did not.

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

This is what phase 2 rests on: how often, and for which error types, a
moderator disagrees with the automated verdict.

## Running the tests

```bash
docker compose exec django python manage.py test api.tests.test_list_error_tag_catalog \
  api.tests.test_list_error_tag_rows api.tests.test_list_automation_contract \
  api.tests.test_list_automation_ingest api.tests.test_list_moderation \
  api.tests.test_guided_moderation api.tests.test_seed_guided_moderation_demo

docker compose exec react yarn test --watchAll=false \
  --testPathPattern GuidedModeration
```

## What this prototype does not do

- **Approve and reject are untouched.** They remain the moderator's, through
  the controls that exist today. Nothing on this page approves anything.
- **No contributor feedback email.** The catalog carries the
  contributor-facing text each error should produce, but nothing assembles or
  sends it yet.
- **Nothing calls the ingest in production.** The hand-off from the
  list-cleaning pipeline is implemented and tested on both sides, but no
  pipeline run reaches it; the demo command is the only caller.
- **The page does not paginate.** It renders a whole list at once, because
  the two sections only mean anything against the whole list, and so it
  refuses lists over 2,000 rows rather than hanging the browser. Paginating
  the two sections is the remaining work before this meets a real list.
- **The critical list is still the pipeline's.** `is_critical` starts as a
  copy of the pipeline's own must-fix split. v1 requires it to cover every
  error a moderator removes a row for today, which is a data change — an
  `UPDATE` on the catalog, not a deploy — and ships separately.
