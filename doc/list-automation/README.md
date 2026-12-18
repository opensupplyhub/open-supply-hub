# Running the list automation demo

Everything needed to see the list automation prototype on your own
machine: clone, run one script, open a browser. No API keys, no data from
anywhere else, nothing to fill in by hand.

The demo seeds twelve lists of invented data. It only runs against a local
database — the seeders refuse to start unless `DJANGO_ENV` is `Local`,
because they create accounts whose passwords are printed below.

## What you need

- Docker, with `docker compose`
- About 4 GB of free disk and a few minutes for the first image pull

## Setting it up

```bash
git clone git@github.com:opensupplyhub/open-supply-hub.git
cd open-supply-hub
git checkout list-automation/v1-error-tag-models

./scripts/demo_list_automation
```

That script creates `.env` from `.env.sample` if you have no `.env` yet,
starts the containers, waits for Django, migrates, and seeds. It is safe to
run again — on a database that is already seeded it adds another set of
lists rather than breaking.

It takes about ten minutes the first time, nearly all of it pulling images,
and longer on an Apple Silicon Mac, where the images run under emulation.
**Do not press Ctrl-C while it runs.** See *When it will not start* below
if you already have.

When it finishes it prints every seeded list with its id, and the URLs to
open them at. To see that again at any time:

```bash
./scripts/manage show_demo_lists
```

## Signing in

Open **http://localhost:6543** — the React dev server, which is the site.
Port 8081 is Django: it serves the API and `/admin/`, but none of the pages
below.

| Role | Email | Password |
| --- | --- | --- |
| Moderator (a superuser) | `demo-moderator@example.com` | `demo-pass-12345` |
| Contributor | `demo-contributor@example.com` | `demo-pass-12345` |

They have to be two accounts. A superuser can read any list, so signing in
as the moderator would walk through the contributor's pages without ever
exercising the ownership check that keeps one contributor out of another's
list — it would look right and prove nothing.

## What to look at

### As the moderator

**Guided moderation**, the v1 flow, at
`/dashboard/guided-moderation/<list id>` for any list id the seeder
printed. A submitted list arrives split into sections. When the checks did not
finish on some rows, those come first and hold every such row, whatever
else was found on it — they are the only group the checks cannot speak
for. Then the rows an automated check found a serious problem in, then the
rows it did not.

Where the checks did not finish, that section also carries **Re-run the
checks on these rows**. It records the request against those rows and
nothing else; what answers it locally is `check_list_locally --recheck`
below, standing in for the pipeline. Press it, then run:

```bash
./scripts/manage check_list_locally <list id> --recheck
```

Reload the page and the rows have verdicts. Add `--incomplete-rows 1` to
that command to see the case worth seeing: a row that comes back without a
verdict a second time, and stays where it was rather than being read as
clean.

Press **+ Edit** at the end of a row to open it. You see what the
contributor submitted, every error found on the row, and the controls to
add or remove one. Taking the last critical error off a row moves it to the
rows to approve; adding one moves it back. There is no button that moves a
row directly: which section it is in follows from its errors.

Then **Approve list** or **Reject list**. Neither carries the decision out
straight away — both open the generated contributor email for you to read
and edit first. Approve even when there is nothing to remove: with lists as
OS Hub stores them, approving is the step that loads the rows, so a list
left undecided never reaches the site.

**The automation report** at `/dashboard/list-automation-report` — what the
checks have been finding across every list, and how often a moderator
overruled them.

### As the contributor

**Held rows** at `/lists/<list id>/held-rows`, for any list the seeder
printed with `held` above zero. This is the v2 flow: the list was decided
with no moderator involved, the rows that passed are already on the site,
and these are the ones being held back. The contributor can see why, and
ask a person about any of them.

Asking puts the row in the moderator's review queue, which appears at the
top of that list's guided moderation page. Sign back in as the moderator to
answer.

`/lists` shows only the signed-in account's own lists, so the seeded ones
are not there when you are signed in as the moderator. The moderation pages
take any list id.

### The twelve lists

Two walkthrough lists, then five shapes seeded twice — once to moderate by
hand (`V1 …`), once approved automatically (`V2 …`):

| Shape | What it is for |
| --- | --- |
| Sample 1 — nothing to remove | Approve still has to be pressed; it is what loads the rows |
| Sample 2 — one of every problem | Every error code the local checks can find, several rows carrying more than one |
| Sample 3 — a realistic mix | What an ordinary list looks like |
| Sample 4 — the checks did not finish | Three rows nothing finished judging. **Automatic approval refuses this one** — open it to see why a person is still needed |
| Sample 5 — long enough to scroll | 45 rows, for sorting and the scrolling box |

## The three reviews side by side

To compare what a moderator does today against what the automation changes,
seed the matched pair:

```bash
./scripts/manage seed_sample_lists --compare
```

It seeds the same rows twice and prints the three ways to review them:

| | Where | What it is |
| --- | --- | --- |
| **Normal review** | `/lists/<waiting id>` | Today's page. Every row looks alike; the moderator reads all of them |
| **Guided review** | `/dashboard/guided-moderation/<waiting id>` | The same list, in the same state, split into what to remove and what to approve. Nothing is decided — a moderator still presses Approve |
| **Automatic review** | `/dashboard/guided-moderation/<approved id>` | No moderator at all. The clean rows went out; the flagged ones are held |

The first two are **one list**, so every difference between them is the
automation and nothing else. The third is the one that is genuinely in a
different state. `/lists/<approved id>/held-rows` is what the contributor
sees of it, signed in as the account that owns it.

`./scripts/manage show_demo_lists` prints the ids and state of everything
seeded, along with both switches, whenever the output above has scrolled
away.

## What a list's status means

| Status | What it says |
| --- | --- |
| `PENDING` | Nobody has decided it. It is waiting on a **moderator** |
| `IN_PROGRESS` | Decided, and not finished: some rows are on Open Supply Hub and others are held. It is waiting on the **contributor** |
| `APPROVED` | Decided, and nothing is waiting. Everything that was going out has gone |
| `REJECTED` | Decided against. Nothing from it goes out |

`IN_PROGRESS` exists because `APPROVED` was answering two questions at
once — *was this list allowed through?* and *is there anything left to do
with it?* A list automatic approval took could be approved with every one
of its rows held back, which read in the moderator's queue as a finished
list. A list becomes `APPROVED` the moment nothing is waiting on it, by
whichever route the last held row left the hold.

Outside the moderator's queue an in-progress list counts as an approved
one — the contributor-lists APIs, the profile page and the automation
report all include it — because the rows it released really are live. The
queue is the one place the difference is the point, so `In progress` is
its own filter there beside Pending, Approved and Rejected.

## Starting the demo over

Re-running a seeder adds lists, it does not replace them, so a queue with
four copies of each sample is the usual way a demo database goes wrong. To
clear it out:

```bash
./scripts/manage reset_demo_lists
```

It lists what it is about to delete and waits for you to type `delete`.
Add `--noinput` to skip the prompt, or `--contributor-email <address>` to
delete only one contributor's lists and leave everyone else's alone. It
deletes lists, their rows and their tags; the accounts stay, so the
seeders still have a contributor to attach to afterwards.

## Both halves at once

The feature is behind two waffle switches, which the seeders turn on:

- `enable_guided_moderation` — the pages and endpoints. Off, they answer
  404 rather than 403, so the feature is not discoverable when it is off.
- `enable_list_auto_approval` — whether a decided list goes through
  automatic approval. **This applies to every list decided on the database,
  not only the seeded ones.**

Turn either off in the Django admin at http://localhost:8081/admin/ under
*Waffle switches* (sign in as the moderator). Turning auto-approval off and
on does not change lists already seeded: approval happens when a list is
handed over, so a switch flipped afterwards leaves them where they are.

## Moderating a list of your own

To run the checks over a list already in your database — one you uploaded,
or one from a restored dump — rather than only the seeded ones:

```bash
./scripts/manage check_list_locally <list id>
```

That runs a set of deterministic rules over the list's rows and puts the
result through the same ingest the real pipeline's output goes through, so
the list opens in guided moderation. The rules are a stand-in: they catch a
PO box, a missing name or address, a blank row, personal data in a
published column, a non-Roman script, several addresses in one cell and a
name repeated across rows — nothing that needs a model. The real pipeline
needs Bedrock and lives in
[automated-single-location-contribution](https://github.com/opensupplyhub/automated-single-location-contribution).

Add `--incomplete-rows 3` to mark rows the checks did not finish on.

Add `--recheck` to answer the recheck a moderator asked for instead of
checking the whole list: it runs the rules over the rows that recheck
named, and applies the result to those rows only. This is the one thing
standing in for a dispatcher OS Hub does not have - the list-cleaning
pipeline runs outside OS Hub and calls in, so nothing here can send it
work.

## When it will not start

**`EOFError: marshal data too short`** in `docker compose logs django`.
A `.pyc` was half-written, usually by Ctrl-C during startup, and it lives
in a bind mount so it survives `docker compose down`. Clear it:

```bash
find src/django -name '__pycache__' -type d -prune -exec rm -rf {} +
find src/django -name '*.pyc' -delete
docker compose restart django
```

`./scripts/demo_list_automation` does this before it starts anything.

**"An error prevented logging in"** on the sign-in page. That message means
no response or a 5xx — never a wrong password, which says so. Check
`docker compose logs --tail=50 django`; the usual cause is that Django is
not up yet.

**The page does not change after `git pull`.** `src/react` is bind-mounted
and Vite watches it, so a pull is enough. Hard-reload the browser first. A
change under `src/django` needs `docker compose restart django`, because
gunicorn does not reload. Only a change to `package.json` or `yarn.lock`
needs `docker compose build react`.

**`No account for <address>`** from `seed_sample_lists
--contributor-email <your own address>`. The address is not one in the
database. Nothing else is wrong: the command creates the contributor
record an account needs to own a list if it has none, so the only thing it
needs from you is an address that exists. To see which do:

```bash
./scripts/manage shell -c "
from api.models import User
print('USERS:', User.objects.count())
for u in User.objects.order_by('id'):
    print(' ', u.id, u.email, '(superuser)' if u.is_superuser else '')
"
```

The count is printed because an empty database prints no accounts and no
error, which is indistinguishable from output that scrolled. `USERS: 0`
means the database was dropped — `docker compose down -v` does that — so
run `./scripts/demo_list_automation` again.

Then seed a set onto one of them, which is what puts lists in your own
`/lists`:

```bash
./scripts/manage seed_sample_lists --prefix mine \
    --contributor-email you@example.com
```

If that account had no contributor record, the command makes one, names it
after the address, and says so. Rename it in the Django admin under
*Contributors* if you want it to read as something else.

## Messages that look like failures and are not

**`The requested image's platform (linux/amd64) does not match the detected
host platform (linux/arm64/v8)`** on an Apple Silicon Mac. The image is
built for amd64 and Docker emulates it. Everything works; it is slower.

**`13 objects could not be automatically imported`**, listing
`api.Historical…` models, from any `./scripts/manage shell -c` command.
Django's shell pre-imports your models as a convenience and skips those; it
has nothing to do with the command you ran, which runs normally after it.

**`staticfiles.W004 ... /usr/local/src/static/static ... does not exist`**.
A directory only the production image builds. Nothing in this demo serves
static files through Django.

## Starting over

```bash
docker compose down -v    # -v drops the database volume too
./scripts/demo_list_automation
```

## Where the rest of it is written down

- [guided-moderation-demo.md](guided-moderation-demo.md) — a longer
  walkthrough of each screen and what it is for
- [`doc/release/RELEASE-NOTES.md`](../release/RELEASE-NOTES.md) — every
  change on the branch and why
