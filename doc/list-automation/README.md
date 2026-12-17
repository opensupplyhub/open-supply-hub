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
printed. A submitted list arrives split into sections: the rows an
automated check found a serious problem in, the rows it did not, and — when
the checks did not finish on some rows — those, first, because they are the
only group the checks cannot speak for.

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
printed with `held` above zero. This is the v2 flow: the list was approved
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

**`has no contributor record, so it cannot own a list`** from
`seed_sample_lists --contributor-email <your own address>`. A list needs a
contributor to own it, and an account made with `createsuperuser` has none.
You do not need one for the demo — sign in as the moderator and open the
lists by id. If you want them in your own `/lists`, first see which
accounts exist, since `User matching query does not exist` means the
address you typed is not one of them:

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

Then give that account a contributor, **by the id printed above** rather
than by address, since the address is what the failing lookup already
disagreed with you about:

```bash
./scripts/manage shell -c "
from api.models import User, Contributor
u = User.objects.get(id=1)
c, made = Contributor.objects.get_or_create(
    admin=u,
    defaults={'name': 'Local demo', 'contrib_type': Contributor.OTHER_CONTRIB_TYPE},
)
print('created' if made else 'already had one', '->', u.email, '->', c.name)
"
```

Then seed a set onto that account, which is what puts them in `/lists`:

```bash
./scripts/manage seed_sample_lists --prefix mine \
    --contributor-email you@example.com
```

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
