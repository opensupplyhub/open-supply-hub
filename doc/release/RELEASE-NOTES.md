# Release Notes
All notable changes to this project will be documented in this file.

This project adheres to [Semantic Versioning](http://semver.org/spec/v2.0.0.html). The format is based on the `RELEASE-NOTES-TEMPLATE.md` file.

## Release 2.34.0

## Introduction
* Product name: Open Supply Hub
* Release date: _Provide release date_

### Database changes

#### Migrations
* `0285_index_facility_name_search.py` - Builds the trigram GIN index `api_facilityindex_name_search_trgm` on `UPPER(public.immutable_unaccent(name::text))` `CONCURRENTLY` (non-atomic, as 0268), so a free-text search can be answered from an index instead of reading every production location. The expression is exactly what the ORM emits, because Postgres only uses an expression index when the expression matches the predicate, and it is schema-qualified so `pg_restore` can rebuild it with an empty `search_path` (as 0264). Measured on a production-sized restore: 30 s to build and 191 MB, about 2% of the table. See [OSDEV-3793](https://opensupplyhub.atlassian.net/browse/OSDEV-3793).
* `0286_index_sector_search.py` - Builds the plain GIN index `api_facilityindex_sector_gin` on `sector` `CONCURRENTLY` (non-atomic, as 0285), so a sector-filtered search stops reading the whole table. No ORM change: the filter already emits `sector && ARRAY[...]` and neither side transforms the value (the index function stores the list item's or claim's sector as written, and the query passes the chosen facet value through unchanged), so matching is exact string equality and a plain GIN serves the overlap operator directly. Measured on a production-sized restore: 5,757 ms to 8.3 ms for an Aerospace filter grouped by country; index size 11 MB. See [OSDEV-3801](https://opensupplyhub.atlassian.net/browse/OSDEV-3801).
* `0287_index_facet_arrays.py` - Builds plain GIN indexes on `product_type`, `number_of_workers` and `parent_company_name` on `api_facilityindex`, `CONCURRENTLY` (non-atomic, as 0286), so searches narrowed by those facets stop reading the whole table. The ORM emits `column && ARRAY[...]` for all three and the columns are compared untransformed, so a plain GIN serves each directly. Measured on a production-sized restore: ~90 s to build all three, 8.6 MB + 3.5 MB + 18 MB. See [OSDEV-3897](https://opensupplyhub.atlassian.net/browse/OSDEV-3897).
* `0288_add_claim_status_detail_fields.py` - Adds four nullable columns to `api_facilityclaim` and its history table: `waiting_on`, `denial_type`, `ai_decision` and `ai_decision_reason`. Existing rows start empty, then one data step sets `waiting_on` on `PENDING` claims in two `UPDATE` statements: `CLAIMANT` when the claim has a review note of type `CLAIMANT_MESSAGE` and the claimant has not updated the claim since, `OS_HUB` otherwise (a message stored under any other note type is not counted). Decided claims and history rows stay empty, and no past denial is classified. The last step gives `waiting_on` its `OS_HUB` default for new claims; the default lives in Django, so it emits no SQL. Non-atomic, like `0265`: the columns are added under a 5 s `lock_timeout` and the lock on `api_facilityclaim` (which location pages read) is released before the data step, which runs in its own transaction. Every step can be repeated, so after a timeout the recovery is rerunning `migrate`. The reverse drops the columns. See [OSDEV-3795](https://opensupplyhub.atlassian.net/browse/OSDEV-3795).
* `0289_facility_claim_live_check.py` - Creates the `api_facilityclaimlivecheck` table (one row per live check of a claim: `claim` FK with `ON DELETE CASCADE`, `status`, `fixes`, `review_requested`, `emailed_at`, timestamps) and the `claim_live_check` waffle switch (off). No existing table is changed. See [OSDEV-3804](https://opensupplyhub.atlassian.net/browse/OSDEV-3804).
* `0290_facility_claim_live_check_no_result_reason.py` - Adds `no_result_reason` (text, default empty) to `api_facilityclaimlivecheck`: why the claims automation pipeline ended a live check without a result. A constant default on a table created by `0289`, so no row is rewritten. See [OSDEV-3911](https://opensupplyhub.atlassian.net/browse/OSDEV-3911).

#### Schema changes
* [OSDEV-3795](https://opensupplyhub.atlassian.net/browse/OSDEV-3795) - `FacilityClaim` gains four fields that refine `status` without adding values to it: `waiting_on` (`OS_HUB` / `CLAIMANT`, set only while the claim is `PENDING`), `denial_type` (`NO_RESPONSE` / `NOT_ELIGIBLE`, empty on a denial that has not been classified), `ai_decision` (`APPROVED` / `HELD`) and `ai_decision_reason`. `status` keeps its four values (`PENDING`, `APPROVED`, `DENIED`, `REVOKED`).
* [OSDEV-3804](https://opensupplyhub.atlassian.net/browse/OSDEV-3804) - New `FacilityClaimLiveCheck` model: `claim`, `status` (`CHECKING` / `PASSED` / `NOT_PASSED` / `UNAVAILABLE`), `fixes` (string array of preset fix keys), `review_requested` (false when the pipeline could not be asked), `emailed_at` and timestamps. `FacilityClaim` is unchanged.

### Code/API changes
* [OSDEV-3795](https://opensupplyhub.atlassian.net/browse/OSDEV-3795) - Claims now record who has the next move and why a claim was closed, next to an unchanged `status`. `GET /api/facility-claims/` and `GET /api/facility-claims/{id}/` (moderators only) return `waiting_on`, `denial_type`, `ai_decision` and a readable `status_label` ("Waiting on OS Hub", "Waiting on claimant", "Approved", "Closed, no response", "Denied, not eligible", "Denied", "Revoked"); the detail response also returns `ai_decision_reason`. Claimant-facing responses do not carry them.
    * While the claim is `PENDING`, `waiting_on` becomes `CLAIMANT` on `POST /api/facility-claims/{id}/message-claimant/` (moderator or the claims automation account), unless the claimant updated the claim while that message was being sent; a message on a decided claim changes nothing. It returns to `OS_HUB` when the claimant edits the pending claim or adds or removes a document, and is emptied when the claim is approved, denied, revoked or denied by a merge.
    * `POST /api/facility-claims/{id}/deny/` accepts an optional `denial_type` (`NO_RESPONSE` or `NOT_ELIGIBLE`). A missing, `null` or empty-string value counts as not sent; any other value returns 400 and leaves the claim pending. When none is sent, a denial by the account named in `CLAIMS_AUTOMATION_ACCOUNT_EMAIL` is recorded as `NO_RESPONSE` and a moderator's denial stays unclassified.
    * `ai_decision` becomes `HELD`, with the reason, when the automation account posts its automated-review note on a pending claim, and `APPROVED` when that account approves the claim.
* [OSDEV-3804](https://opensupplyhub.atlassian.net/browse/OSDEV-3804) - Live claim check, behind the new `claim_live_check` switch (off): a claimant can have the claim they just submitted reviewed by the claims automation pipeline right away instead of waiting for its scheduled run. It is the same review, so nothing new decides a claim.
    * `POST /api/facility-claims/{id}/live-check/` asks the pipeline to review the claim (an asynchronous Lambda invocation carrying the claim id) and returns at once; `GET` on the same URL reports where the check stands: the claim form polls it while it waits, and the pending claim edit page reads it when it opens. Both return `{status, fixes, checks_left}` and nothing a moderator or the pipeline wrote. Only the claim's own contributor may call them (anyone else gets 404, as does everyone while the switch is off).
    * `status` is `PASSED` once the claim is `APPROVED`, `NOT_PASSED` once the automation account has posted its review note and left the claim pending, `UNAVAILABLE` after 60 seconds without an answer or on any failure, and `CHECKING` until then. `fixes` holds one to five keys of preset lines (`upload_document`, `unreadable_document`, `name_and_company_document`, `company_name_document`, `company_address_document`), chosen in `api/services/claim_live_check_fixes.py` from the checks the review failed.
    * Fixes are returned only while they are current. Once the claimant has edited the pending claim since the check started (`claimant_updated_at` is later than the check's `created_at`), a check that did not pass is answered as `UNAVAILABLE` with no fixes, so fixes for an older version of the claim are never shown again. The check row itself is kept as it ended.
    * A claim gets at most three live checks. A check whose review could not be requested does not count towards the three. One that already answered is not repeated until the claimant edits the pending claim. The check never changes the claim and every failure is answered as `UNAVAILABLE`, so a submission is never blocked or lost.
    * **Do not turn on `claim_live_check` until `CLAIMS_LIVE_REVIEW_FUNCTION` is set, the app has permission to invoke that function, and the pipeline's guards for reviewing a single claim (OSDEV-3803) are deployed.** Until then every check fails to start and the claim form falls back to its usual "submitted" screen.
    * The review is requested after the new check row has committed and the claim row lock is released. A `POST` with `timed_out` set starts nothing: the claim form sends it when it gives up after its minute, and the check is recorded as `UNAVAILABLE`.
    * Every check that does not pass is emailed to the claimant, whether or not their page was still waiting. When the automation account posts its review note (`POST /api/facility-claims/{id}/note/`) on a claim whose live check is still waiting or has already timed out, the check is settled at once and the new "Your claim on Open Supply Hub needs one more step" email (`mail/claim_live_check_not_passed_*`) goes to the claimant with the preset fix lines ("Fix this:" or "Fix these N things:") and a link to the pending claim edit page, which marks every flagged field. A check that is settled by the claimant's own read instead is emailed the same way. A late result is emailed only within 24 hours of the check starting, and never for a check whose review could not be requested. When the review names nothing there is a preset line for, the email says a person will review the claim. The check row is locked while it is settled or emailed and the email is sent on commit. At most one per check, never with the switch off, and a failed send never fails the note. A pass sends nothing new: the existing approval email covers it. A check that never gets a result sends nothing new.
    * `POST /api/facilities/{os_id}/claim/` also returns `claim_id` while the switch is on. With it off the response is unchanged.
* [OSDEV-3911](https://opensupplyhub.atlassian.net/browse/OSDEV-3911) - The live claim check now knows when the pipeline ends a check without a result (it skipped the claim, the review failed, or it validated the claim without approving it). The pipeline says so in a short note on the claim, posted by the automation account, with the marker line `--- live check status, do not edit ---` and a JSON block naming the check and the reason. It is never read as a review.
    * A check the page is still waiting on ends at once as `UNAVAILABLE`, and `GET /api/facility-claims/{id}/live-check/` adds `no_result: true` to its answer (the key is absent otherwise). The page then says a person will review the claim and promises no email.
    * A check the page had already given up on was answered "we will email you the result", so that claimant is emailed that the check could not be finished and a person will review the claim.
    * A check the pipeline skipped without reviewing the claim does not use up one of the claimant's three checks. One that ended after a review ran does. A claim can never have more than six checks in all.
    * A run that hits the pipeline's time limit can post nothing. The nightly run then reviews the claim, and its note settles the check and emails the result as before.

### Architecture/Environment changes
* [OSDEV-3804](https://opensupplyhub.atlassian.net/browse/OSDEV-3804) - Three new optional Django environment variables for the live claim check. `CLAIMS_LIVE_REVIEW_FUNCTION` is the name or ARN of the claims automation pipeline's Lambda function; empty (the default) means the live check is not configured and nothing is called. `CLAIMS_LIVE_REVIEW_REGION` is the AWS region that function runs in (default `us-east-1`). No task definition, IAM policy or Terraform is changed here: how the app is allowed to call the pipeline is still to be decided, and until it is set the check answers "not available". `CLAIMS_LIVE_REVIEW_DEV_STUB` (`pass`, `timeout`, `not_pass:<fix>,<fix>` or `late_not_pass:<fix>,<fix>`) fakes the answer for local development and is read only in the `Local` environment.
* [OSDEV-3913](https://opensupplyhub.atlassian.net/browse/OSDEV-3913) - The production app can now call the claims automation pipeline for the live claim check (OSDEV-3804). New Terraform variable `claims_live_review_function` (the full ARN of the pipeline's review function, empty by default) reaches the app task as `CLAIMS_LIVE_REVIEW_FUNCTION`, with the region taken from that ARN as `CLAIMS_LIVE_REVIEW_REGION` (the Lambda client does not read the region from the ARN, and the task's own region is `eu-west-1`); when it is set, the app task role gains `lambda:InvokeFunction` on that one function, and nothing otherwise. It is set for production only, to `auto-claims-moderate-claim` in `us-east-1`, because the pipeline has one stack that reads production claims whichever environment calls it. The function is in another account, so the `auto-claims` stack must also name the production app task role in its `LiveCheckCallerRoleArn` parameter before a call is accepted. The variable accepts only the ARN of one function, with no wildcard, version or alias. Turn the `claim_live_check` switch on only after the pipeline's single-claim guards (OSDEV-3803) are deployed, since without them a live call and the nightly batch can review the same claim twice. Nothing is called until the switch is turned on.
* [OSDEV-3994](https://opensupplyhub.atlassian.net/browse/OSDEV-3994) - The inline tests embedded in the logstash Ruby filter scripts now run on every PR touching `src/logstash/**`. Sixteen of those scripts already carried tests in logstash's script-test DSL, but nothing ever executed them: they only run when a pipeline loads the script with testing enabled, which no CI job and no deployed pipeline does. A dependency-free runner (`src/logstash/tests/run_filter_tests.rb`, wrapped by `scripts/run_logstash_filter_tests`) executes all 51 of them plus 10 new ones seeded for `coordinates.rb`, `sector.rb` and `parent_company.rb`, and holds the number of filter scripts with no tests at its current 15. This is the layer behind OSDEV-3462 and the earlier claim-facility-types search gap, where fixes shipped with tests that never ran. No runtime change: the filter scripts' behavior is untouched.

### Architecture/Environment changes
* [OSDEV-3961](https://opensupplyhub.atlassian.net/browse/OSDEV-3961) - The `reset_database` command no longer seeds the fixture users' API tokens from values committed in the repository. It reads `ADMIN_API_TOKEN` and `USER_API_TOKEN` from the environment and generates a token when they are unset, which is the case in every deployed environment, so the seeded admin token is no longer a published value. `scripts/reset_database` generates a pair per developer into `.env`, so the local stack and its integration tests still agree on the same tokens. The seeded key is also no longer printed by that command, because its deployed run is echoed into a build log this public repository publishes, which would have republished the generated token; minting a token by hand still reports the key. The two tokens that were previously committed remain valid on any environment already seeded with them and have to be revoked there separately. The `make_token` command's `--is-admin` flag now reads its value instead of treating every value as true, so `--is-admin false` no longer grants staff and superuser rights; it accepts `true` or `false` and rejects anything else. A supplied token is also checked to be 40 hexadecimal characters before any reset runs, so a malformed value fails the command up front instead of after the database has been torn down.
* [Improvement] Every pull request description now includes an AI Prompt Log: a summary of the prompts the author gave AI tools for the work, or "No AI assistance used." It lets reviewers give feedback on how the work was directed, not only on the code. The log goes in a new `## AI Prompt Log` section at the end of `pull_request_template.md`, produced with the team's [standard prompt](https://opensupplyhub.atlassian.net/wiki/spaces/SD/pages/1595998209/Pull+Request+PR+Prompt+Log+Attachment) and scrubbed of credentials, customer data and personal info because the repository is public. The checklist gains an item for it and moves to the top of the template. `AGENTS.md` and the `pr-description` skill follow the new section order.

### Bugfix
* [OSDEV-3790](https://opensupplyhub.atlassian.net/browse/OSDEV-3790) - A search for several words now finds production locations whose name contains all of them in any order, so "Interloop Hosiery" finds "Interloop Limited (Hosiery Division I)" and "shahi exports 07" finds "Shahi Exports Pvt Ltd. Unit-07". The search previously matched the whole typed string as one literal substring and returned nothing for either. The deprecated `name` API parameter matches per word the same way. Results can only be added by this change, never removed, and misspellings are still not matched.
* [OSDEV-3793](https://opensupplyhub.atlassian.net/browse/OSDEV-3793) - A free-text search is now answered from an index rather than by reading every production location. On a production-sized database a typical search went from about four seconds to under ten milliseconds. Which locations match is unchanged, including accent-insensitive matching; a search whose words are all shorter than three characters is still read from the table. The map-extent query of a search matching hundreds of thousands of locations runs under a transaction-local `work_mem` raised to 32MB, which keeps its TID bitmap exact; a lossy bitmap rechecked whole heap blocks through `immutable_unaccent()` and was slower than the sequential scan it replaced.
* [OSDEV-3801](https://opensupplyhub.atlassian.net/browse/OSDEV-3801) - A search filtered by sector is answered from a new index instead of reading every production location. On a production-sized database a sector-filtered search went from about six seconds to under ten milliseconds. Which locations match is unchanged.
* [OSDEV-3897](https://opensupplyhub.atlassian.net/browse/OSDEV-3897) - Searches filtered by product type, number of workers, or parent company name are answered from new indexes instead of reading every production location. On a production-sized database a product-type-filtered search went from about seven seconds to under a second. Which locations match is unchanged.
* [OSDEV-3907](https://opensupplyhub.atlassian.net/browse/OSDEV-3907) - A search for a unit number written as a roman numeral now also finds the arabic spelling and vice versa: "Texport Unit IV" finds "Texport Industries Pvt. Ltd. (Unit 4)", and "Texport 4" finds a name ending in "- IV". Applies to II–XX and 2–20. "1"/"I" has no general expansion because a standalone "I" is the India marker in thousands of company names; a query saying "unit 1" does additionally match an "I" written directly after "unit", which covers the 62 names like "Brandix Apparel India (Pvt) Ltd - Unit I". Results can only be added, never removed.
* [OSDEV-3906](https://opensupplyhub.atlassian.net/browse/OSDEV-3906) - A misspelled search now falls back to close matches instead of returning nothing: "Texoport" finds the Texport facilities. The fallback runs only when the typed words match no name at all, so a search with results gains no fuzzy additions, and it is answered from the OSDEV-3793 trigram index at the database's default strict word-similarity threshold. Words shorter than four characters are matched exactly, so a typo in them is still not rescued.
* [OSDEV-3894](https://opensupplyhub.atlassian.net/browse/OSDEV-3894) - The frontend deploy now uploads the React build with explicit Cache-Control headers: hashed assets under `/assets/` are cached for a year as immutable, while `index.html` and the other non-hashed files are `no-cache`, so browsers revalidate on every load and pick up each release without a hard refresh.
* [OSDEV-3895](https://opensupplyhub.atlassian.net/browse/OSDEV-3895) - The frontend deploy no longer deletes the previous release's hashed assets, so a tab open across a release keeps loading its lazy chunks instead of failing with ChunkLoadError. Files outside `assets/` are still removed from the bucket when they leave the build, as before. Each deploy instead identifies retired assets by membership (not part of the build just uploaded and retired for 14+ days, so the live site's files can never qualify however long between deploys) and for now only logs what it would delete; deletion is enabled in a follow-up once the logs have been reviewed.
* [OSDEV-3896](https://opensupplyhub.atlassian.net/browse/OSDEV-3896) - The CloudFront behavior for the React app no longer forwards cookies or query strings to S3 (they fragmented the cache key per user) and its TTLs now follow the origin's Cache-Control headers, and the deploy invalidates only `/index.html` and `/` instead of `/*`, so the long-lived `tile/*` and `api/*` caches survive each release instead of going cold.
* [OSDEV-3966](https://opensupplyhub.atlassian.net/browse/OSDEV-3966) - The Contributor field on the Partner data file upload admin page is now a search box instead of a dropdown listing every contributor, so typing any part of a contributor's name narrows the list to the matching contributors. Previously the dropdown only responded to typing that matched the beginning of a contributor's full name, so a contributor whose familiar name sits in the middle of its legal name could not be found by typing it.
* [OSDEV-3934](https://opensupplyhub.atlassian.net/browse/OSDEV-3934) - A contributor can now download the fixed list (CSV) from the list page once the list-cleaning review has closed, and reopening the closed review offers the same download. The button appears only when the file differs from the upload (changes were applied, or rows the parser could not read or dropped as exact repeats are tagged in it); the cleaning summary gains `rows_unread` and `rows_duplicate` for that.
* [OSDEV-3967](https://opensupplyhub.atlassian.net/browse/OSDEV-3967) - The `direct_data_load` command now accepts partner field columns, so a bulk partner dataset can be loaded in a single run instead of going through the Google Sheet upload and waiting for the scheduled approval job. Columns are named the same way as in the sheet upload (`{field_name}_{property}` for an object field), are validated against the partner field's schema, and are rejected if the contributor is not authorized to write them rather than being silently ignored as before. A partner field that is not yet active is accepted, matching the API.
* [OSDEV-3914](https://opensupplyhub.atlassian.net/browse/OSDEV-3914) - A claimant can change the parent company on the claimed-facility dashboard again: a newly typed value made the save fail with a 404 and discarded every change in it. The save now returns a field error for an unknown parent company id, a parent company name over 200 characters, or a percentage of female workers that is not a whole number from 0 to 100, and the dashboard keeps the form on screen when a save is rejected.

### What's new
* [OSDEV-3798](https://opensupplyhub.atlassian.net/browse/OSDEV-3798) - The claim form and its intro page now say in plain words which proof is reviewed fastest. Under the email field, which shows the account email and cannot be edited, the form says that claims from a work email are reviewed fastest. In the Employment Verification and Company Address Verification dropdowns, documents come first, and the website and LinkedIn choices come last with a "Can delay review" tag. The two intro page lists follow the same order. No choice is removed, and the value saved on the claim for each choice is unchanged.
* [OSDEV-3805](https://opensupplyhub.atlassian.net/browse/OSDEV-3805) - Behind the `claim_live_check` switch (off), the last step of the claim form has one button, "Submit and check my claim". The claim is submitted as before and checked right away. The page asks the claimant to stay for the result ("We are checking your claim. Stay for your result.") and waits up to one minute, showing a progress bar, the steps of the check starting with a ticked "Claim submitted", and one fact at a time (the bar and steps follow elapsed time and only finish when the result arrives). One plain line at the bottom says the result is also emailed and that fixing later can delay approval. The result is one of three: the claim is approved; the claim is submitted but did not pass, with one to five preset things to fix ("Fix this:" or "Fix these N things:") and a choice to go back and fix them or leave the claim for review; or "This is taking longer than usual", shown when the page stops waiting after its minute, which says the result will be emailed. The pending claim edit page now reads the claim's latest check when it opens, so it marks every flagged field however the claimant arrives (the result screen, the email link or My Claims): a banner counts the things to fix and links to each field, and each field has a red outline with its preset lines under it. Fixes about the same field are grouped under it. The marks go away once the claim has been edited since that check, and saving checks the claim again while checks are left. A submission is never blocked or lost. When the check cannot start (not set up, or the request to start it fails) the claimant gets the usual "submitted" dialog and is told nothing about a check. All claimant-facing text is preset in the app; nothing the API returns is shown as text. With the switch off the form and the edit page are unchanged ("Submit Claim").

### What's new
* [OSDEV-3940](https://opensupplyhub.atlassian.net/browse/OSDEV-3940) - The "Why beta?" explanation on a production location page is now a tooltip on the Beta chip beside a beta dataset's title, instead of a fixed dark card at the end of the Spotlight section. It opens when the pointer rests on the chip for a moment and stays open while the pointer moves into it, so the "Send us your suggestions" link can be clicked; it closes when the pointer leaves both. The chip is a disclosure button: Enter, Space, a click or a tap toggles the tooltip without moving focus, and a screen reader announces the explanation; Tab from the open chip moves into its link, Tab from the link moves on past the chip, Shift+Tab and Escape return to it, and however the tooltip closes, focus never stays inside it. On a touch screen a tap elsewhere closes it. Only one Beta chip tooltip is open at a time (the section info icons are not part of that rule). The copy is unchanged; the claim form's own BETA badge and its tooltip are untouched. In Google Analytics the `LOCATION_PARTNER_BETA_FEEDBACK_LINK_CLICK` event's `link_placement` is now `beta_chip_tooltip` (it was `why_beta_card`), and `partner_field_name` names the one field the chip belongs to rather than every beta field in the section.

### What's new
* [OSDEV-3777](https://opensupplyhub.atlassian.net/browse/OSDEV-3777) - A partner field's JSON schema can mark an object as a table with `"format": "table"` and a `table` block (`columns`, optional `rows`, optional `delimiter`). The Spotlight card and the contributions drawer then show the listed properties as one row each, labelled by the property's title, with one column per header. A row value can be a delimited string (`"234 | 246 | 260 | 274"`) or an object keyed by column; a missing part leaves its cell empty, and the table scrolls sideways inside the card when it is wider than the card. Properties outside the table, and schemas without the marker, render exactly as before. No backend change: the Django admin accepts the marker as is, and the API and downloads serve the stored values unchanged.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
* Applying the Terraform for this release lets the production app call the claims automation pipeline (OSDEV-3913). Before turning on the `claim_live_check` switch, confirm that the pipeline's stack names the production app task role in its `LiveCheckCallerRoleArn` parameter and that the pipeline's single-claim guards (OSDEV-3803) are deployed. Until the switch is on, nothing is called.
* Revoke the two API tokens that were previously committed, on every environment already seeded with them (Development confirmed). They remain valid until deleted; this release only stops them being recreated. See [OSDEV-3961](https://opensupplyhub.atlassian.net/browse/OSDEV-3961).


## Release 2.33.0

## Introduction
* Product name: Open Supply Hub
* Release date: November 18, 2026

### Database changes

#### Migrations
* `0261_claim_admin_form_blank_fields.py` - Marks `facility_description`, `facility_location` and `parent_company` on `api_facilityclaim`, and `facility_description` and `facility_location` on its history table, as `blank=True`. Form-level only: every column already accepts the empty value a claim submission gives it, so all five operations emit no SQL (`sqlmigrate` reports `(no-op)` for each) and no data changes. See [OSDEV-1065](https://opensupplyhub.atlassian.net/browse/OSDEV-1065).
* `0262_add_claim_profile_options.py` - Creates the `api_claimaffiliation` and `api_claimcertification` tables (plus their `simple_history` tables) that now hold the claim form's Affiliations and Certifications/Standards/Regulations options, and drops the hard-coded `choices` from `FacilityClaim.facility_affiliations` / `facility_certifications`; the claim columns themselves are unchanged, so those `AlterField`s emit no SQL. See OSDEV-2219.
* `0263_seed_claim_profile_options.py` - Seeds both tables with the lists the claim form offered until now (`European Outdoor Group` and any other value already stored on a claim but not offered are added inactive), and rewrites `Sustainable Apparel Coalition` to `Cascale` on existing claims and their history rows, bumping `updated_at` on the affected facilities so the Logstash sync re-indexes them. See OSDEV-2219.
* `0264_qualify_facility_processing_search_functions.py` - Re-creates the `immutable_unaccent` and `facility_processing_search_text` helper functions added by 0233 with every name in their bodies schema-qualified, so `pg_restore` can rebuild the expression indexes that inline them. Signatures and results are unchanged, so the existing indexes stay valid and no reindex is needed. See [OSDEV-3714](https://opensupplyhub.atlassian.net/browse/OSDEV-3714).
* `0265_widen_facility_name_and_address.py` - Widens `name` and `address` from `varchar(200)` to `varchar(300)` on `api_facility`, `api_historicalfacility`, `api_facilitylistitem`, `api_facilitylistitemtemp` and `api_facilityindex`, one `ALTER TABLE` per table. Raising a varchar limit only updates the catalog: no table is rewritten and the `api_facilityindex` name/address indexes are kept. Each `ALTER` still takes an `ACCESS EXCLUSIVE` lock on these large, busy tables, so the migration runs non-atomically under `lock_timeout = '5s'` (as 0237 does): each lock is released as soon as its table is done, and an `ALTER` that cannot get its lock fails instead of queueing behind a long-running query and blocking every query after it. The change is idempotent, so the migration can simply be rerun. Rolling it back fails once any stored value is longer than 200 characters. See [OSDEV-1085](https://opensupplyhub.atlassian.net/browse/OSDEV-1085).
* `0266_announcement_banner.py` - Creates the `api_announcementbanner` table and seeds its single row. See [OSDEV-3723](https://opensupplyhub.atlassian.net/browse/OSDEV-3723).
* `0267_add_zone_set_ids_to_facility_index.py` - Adds the `zone_set_ids` integer array column to `api_facilityindex` (default empty, as `contributors_id`): the ids of every zone set with a zone covering the row's location. Adds the `index_zone_set_ids(location)` SQL function (the same `ST_Covers` test as `ZoneSet.resolve_zone`, answered from the GiST index on `api_zone.geom`; a location with no coordinates gets an empty array) and re-creates `index_facilities_by(ids)` / `index_facilities()` from 0254 with the column added, so every facility save, including a coordinate correction through `update_location`, refreshes it with no new trigger. Existing rows are left empty for the post-deploy backfill. Runs under a 5s `lock_timeout`; the reverse restores the 0254 procedures and drops the function. As with 0171 and 0254, every `FacilityIndex` query selects the new column, so search and profiles can fail between the new image going live and this migration finishing. See [OSDEV-3743](https://opensupplyhub.atlassian.net/browse/OSDEV-3743).
* `0268_index_zone_set_ids_search.py` - Builds the GIN index `api_facilityindex_zone_set_ids_gin` on `zone_set_ids` `CONCURRENTLY` (non-atomic, as 0255), so `api_facilityindex` stays writable while it builds. See [OSDEV-3743](https://opensupplyhub.atlassian.net/browse/OSDEV-3743).
* `0269_create_claim_campaign.py` - Creates the `api_claimcampaign` table (its `contributor` FK is nullable with `ON DELETE SET NULL`, so a brand that owns campaigns can still be deleted), adds a nullable `campaign` FK and a `via_link` boolean to `api_facilityclaim` (and its history table), and creates the `claim_campaigns` waffle switch (off). See [OSDEV-2967](https://opensupplyhub.atlassian.net/browse/OSDEV-2967).
* `0270_claim_campaign_supplier_roster.py` - Creates `api_claimcampaignsupplier` (a campaign's chosen suppliers, unique per campaign and facility), adds a `uses_roster` boolean to `api_claimcampaign` (default false: v1 campaigns keep covering the brand's lists; set once suppliers are chosen, so an emptied roster stays empty), limits `ClaimCampaign.code` to `[A-Z0-9-]` (validator only, no SQL), and creates two waffle flags, each with an auth group of the same name and on for superusers only: `claim_campaign_access` (premium access to claims campaigns, given per brand user) and `claim_campaign_self_serve` (the brand can also create its own campaigns). See [OSDEV-2966](https://opensupplyhub.atlassian.net/browse/OSDEV-2966).
* `0271_subdivide_zones.py` - Adds `piece_index` (default 0) to `api_zone` and replaces the `zone_unique_feature_index_per_set` constraint with `zone_unique_piece_per_feature_per_set` over `(zone_set, feature_index, piece_index)`. Schema only: the `ALTER TABLE`s take an `ACCESS EXCLUSIVE` lock on `api_zone` that is held until the migration commits, and `api_zone` is read by the facility indexing trigger on every facility save, by every location page and by the `zone_set_ids` recompute, so the row rewrite is kept in a separate migration rather than done under that lock. Sets `lock_timeout` to 5 s (as 0267) so the `ALTER TABLE`s fail fast and can be retried rather than queue behind a reader. The reverse restores the old constraint and drops the column, after 0272's reverse has merged each feature's pieces back into one row. See [OSDEV-3744](https://opensupplyhub.atlassian.net/browse/OSDEV-3744).
* `0272_subdivide_existing_zones.py` - Re-cuts every existing zone in place with `ST_Subdivide` at 64 vertices per piece, the value of `ZONE_PIECE_MAX_VERTICES` when the migration was written (the SQL file carries the number so the migration stays frozen if the constant moves), so no zone set needs re-uploading. Every piece keeps its feature's `value`, `feature_index` and `created_at`; only row ids change. Runs in its own transaction under a `SHARE ROW EXCLUSIVE` lock on `api_zone`, which blocks other writers (only `ZoneSet.replace_zones`, so an upload cannot commit between the copy and the delete and be lost) and no reader, so facility saves, location pages and the recompute see the old rows until it commits and the new rows after, never a gap or a wait. Coverage is unchanged except for a location lying exactly on a feature edge that is not axis-aligned (`ST_Subdivide` adds a vertex where a cut line meets such an edge, which can move it by a floating-point rounding); the parity run on the production-derived dump found none, so `zone_set_ids` on `api_facilityindex` is not recomputed. Reversing merges each feature's pieces back into one row with `ST_UnaryUnion` (which can differ from the uploaded geometry by floating-point noise along the former cut lines). See [OSDEV-3744](https://opensupplyhub.atlassian.net/browse/OSDEV-3744).
* `0273_zone_set_value_property_optional.py` - Drops `NOT NULL` from `value_property` on `api_zoneset`: a set that feeds an object-type partner field reads one feature property per key of the field's JSON schema, so it has no single value property (the admin form still requires one for a string field). No row changes. Runs under the same 5 s `lock_timeout` as 0271 because the registry reads `api_zoneset` on every location page. Reversing re-adds `NOT NULL` and fails while any object-field set has an empty value property. See [OSDEV-3659](https://opensupplyhub.atlassian.net/browse/OSDEV-3659).
* `0274_zone_set_filters.py` - Adds the `filters` JSON column to `api_zoneset` (default `{}`, meaning no filters) so a zone set can be limited to locations matching chosen sectors, product types and other location attributes. A single `ADD COLUMN`; no row changes, so every existing zone set behaves as before. Runs under the same 5 s `lock_timeout` as 0273 because the provider registry reads `api_zoneset` on every location page. Reversing drops the column and any filters set since. See [OSDEV-3813](https://opensupplyhub.atlassian.net/browse/OSDEV-3813).
* `0275_partner_field_beta.py` - Adds the `beta` boolean (default `False`) to `api_partnerfield`. A column with a constant default is a catalog-only change, so no row is rewritten. See [OSDEV-3778](https://opensupplyhub.atlassian.net/browse/OSDEV-3778).
* `0276_list_cleaning_feedback.py` - Creates the `api_listcleaningrun` and `api_listcleaningsuggestion` tables for the contributor-facing list-cleaning feedback and creates the `enable_list_cleaning_feedback` waffle switch, inactive. See [OSDEV-3726](https://opensupplyhub.atlassian.net/browse/OSDEV-3726).
* `0277_list_cleaning_removed_decision.py` - Adds `REMOVED` to the `decision` choices on `api_listcleaningsuggestion` (a contributor dropping a flagged row instead of fixing it); choices only, so no SQL. See OSDEV-3726.
* `0278_list_cleaning_review_window.py` - Adds `review_until`, `submitted_at`, `closed_at` and `closed_reason` to `api_listcleaningrun` and creates the `api_listcleaningevent` table that records how contributors use the review screen. See OSDEV-3726.
* `0279_list_cleaning_advisory_severity.py` - Adds `advisory` to the `severity` choices on `api_listcleaningsuggestion` (shown to the contributor as worth a look, does not block approval); choices only, so no SQL. See OSDEV-3726.
* `0280_list_cleaning_clean_close.py` - Adds `clean` to the `closed_reason` choices on `api_listcleaningrun` (the checks found nothing, so the window closed on arrival); choices only, so no SQL. See OSDEV-3726.
* `0281_list_cleaning_failed_close.py` - Adds `failed` to the `closed_reason` choices on `api_listcleaningrun` (the run failed, so the window closed and the list went to moderation as uploaded); choices only, so no SQL. See OSDEV-3726.
* `0282_list_cleaning_tour_dismissed.py` - Adds `tour_dismissed` to the `kind` choices on `api_listcleaningevent` (the contributor closed the review walkthrough, remembered per user); choices only, so no SQL. See OSDEV-3726.
* `0283_list_cleaning_pipeline_meta.py` - Adds the `pipeline` JSON column (default `{}`) to `api_listcleaningrun`: what the state machine said about the run as a whole (execution name, batches total and failed, the rows the model never judged, whether the report is rules-only for half the list or more, how many model suggestions the contract rejected). See OSDEV-3726.
* `0284_zone_set_last_upload_sha256.py` - Adds `last_upload_sha256` (text, default empty) to `api_zoneset`: the digest of the GeoJSON file the set's zones were last stored from, which the Zone sets admin reads to refuse adding the same file twice. A column with a constant default, so no row is rewritten and every existing set behaves as before until its next upload. Runs under the same 5 s `lock_timeout` as 0274 because the provider registry reads `api_zoneset` on every location page. Also rewords the `help_text` of `api_zone.feature_index` (model state only, no SQL). Reversing drops the column. See [OSDEV-3812](https://opensupplyhub.atlassian.net/browse/OSDEV-3812).

#### Schema changes
* [OSDEV-3723](https://opensupplyhub.atlassian.net/browse/OSDEV-3723) - New `AnnouncementBanner` model: `is_active`, rich-text `content`, timestamps; a single row managed in the Django admin.
* [OSDEV-2219](https://opensupplyhub.atlassian.net/browse/OSDEV-2219) - New `ClaimAffiliation` and `ClaimCertification` models (`name` unique and case-insensitively unique, max 50 characters; `is_active`; `sort_order`; timestamps; history tables). `FacilityClaim.facility_affiliations` and `facility_certifications` stay string arrays and lose their `choices`.
* [OSDEV-3743](https://opensupplyhub.atlassian.net/browse/OSDEV-3743) - New `zone_set_ids` integer array column on `api_facilityindex` with a GIN index, materialising which zone sets cover each location (every set, active or not: "active" is applied when a search resolves the ids to look for, so toggling it needs no recompute). `FACILITY_INDEX_FIELD_SPECS` gains the `zone_set_ids` group, which only rewrites rows whose membership differs from `index_zone_set_ids(location)`.
* [OSDEV-3744](https://opensupplyhub.atlassian.net/browse/OSDEV-3744) - `Zone` gains `piece_index`; a zone row is now one piece of one uploaded feature rather than the whole feature, and the unique constraint is over `(zone_set, feature_index, piece_index)`. `Zone.Meta.ordering` and `ZoneSet.resolve_zone` order by `feature_index, piece_index`.
* [OSDEV-3659](https://opensupplyhub.atlassian.net/browse/OSDEV-3659) - `ZoneSet.value_property` is nullable and blank. `ZoneSet` gains `feeds_object_field` and `schema_keys`; `PartnerField` gains `object_schema_properties()`. `Zone.value` keeps its `{label, properties}` shape: for an object-field set the label is the first required schema property (or empty) and the served values are read from `properties` by schema key. `ZoneSet` also gains `feature_count` and `features_lacking(keys)` (evaluated with the same `is_usable_zone_value` the provider serves by, one row per feature), which the Partner fields admin form uses: while a zone set with zones feeds a field, the field's type cannot change, an object field must keep a schema with a `properties` map, every key in its `required` list must be defined under `properties` (the form names the stray keys), and a property can be made required only when every stored feature already carries a usable value for it (the form names the property and the count of features lacking it); other schema edits are unrestricted. `api.helpers.geojson_zones` gains `schema_required_keys` and `required_keys_outside_properties`, the one reading of a schema's `required` list shared by the parser and both admin forms.
* [OSDEV-3813](https://opensupplyhub.atlassian.net/browse/OSDEV-3813) - `ZoneSet` gains `filters` (JSON, default `{}`, blank allowed): a dict from an allowed key (`country`, `sector`, `facility_type`, `processing_type`, `product_type`, `parent_company`) to a list of values. `ZoneSet.passes_filters(production_location)` applies it to one location.
* [OSDEV-3812](https://opensupplyhub.atlassian.net/browse/OSDEV-3812) - `ZoneSet` gains `add_zones(pieces)`, the counterpart of `replace_zones`: it stores a validated and cut file's pieces after the zones already stored, numbering its features from the set's current maximum `feature_index` plus one (so the `(zone_set, feature_index, piece_index)` constraint holds and the pieces of one feature stay together), locks the set's row for the transaction so two adds cannot collide, schedules the same `zone_set_ids` recompute, and returns the first index used. `replace_zones` is unchanged in behaviour and shares the insert. In add mode the admin form parses the file first and then locks the set's row for the rest of the save (the admin POST is one transaction, so one upload never waits out another's parse) and refuses the add if another save changed the set's `value_property` or `partner_field` since the form was loaded, so a concurrent replace under a different key or schema cannot end up with zones read two ways in one set; the key and schema change refusal runs before the parse, when the set has zones, and again under the lock, in case a set that had none gained zones meanwhile. `ZoneSet` gains `last_upload_sha256`, the digest of the file the zones were last stored from, written by the admin with every replace or add; under the same lock the form refuses an add whose file has that digest, so a double-click or a resubmitted page cannot store a file twice (only the last upload is remembered: a repeat of an earlier file is not caught). A save without a file re-reads the digest under the row lock before writing the row, so an edit page loaded before another upload cannot write a stale digest back over it. The upload mode is a form field only; `feature_index` now means a feature's position across the set's uploads rather than within its own file, and its help text says so.
* [OSDEV-1085](https://opensupplyhub.atlassian.net/browse/OSDEV-1085) - `name` and `address` on `Facility`, `HistoricalFacility`, `FacilityListItem`, `FacilityListItemTemp` and `FacilityIndex` now hold up to 300 characters (was 200). Contributors are still limited to 200 characters; the extra room holds what ContriCleaner adds while cleaning, which is at most 99 characters for a 200-character value.
* [OSDEV-2966](https://opensupplyhub.atlassian.net/browse/OSDEV-2966) - New `ClaimCampaign` and `ClaimCampaignSupplier` models; `FacilityClaim` gains `campaign` and `via_link`. Neither new table is synchronised by `sync_databases`.
* [OSDEV-3778](https://opensupplyhub.atlassian.net/browse/OSDEV-3778) - `PartnerField` gains `beta` (boolean, default `False`), editable as a checkbox in the Partner fields Django admin and shown in its list and filters.
* [OSDEV-3726](https://opensupplyhub.atlassian.net/browse/OSDEV-3726) - New `ListCleaningRun` (one per list upload: runner, status, pipeline `file_pass` and usage, the review window `review_until` / `submitted_at` / `closed_at` / `closed_reason`), `ListCleaningSuggestion` (one per correction, issue or row removal, with `original_value`, `corrected_value`, `severity` `must_fix` / `advisory` / `internal_note`, the contributor's `decision`, `decided_value`, `decided_by`, `decided_at` and `applied`) and `ListCleaningEvent` (opened / resumed / left / submitted / lapsed, with `meta`). Decisions are stored per suggestion so per-code agreement rates can be computed later. `ListCleaningRun.pipeline` keeps the state machine's run-level report (`execution`, `batches_total`, `batches_failed`, `model_error_rows`, `degraded`, `rejected`), and a suggestion's `extra` keeps which layer made it (`source`: `rules`, `model` or `rules+model`, with `rules_value` when both touched the field), the rules flags a model fix withdrew, and `model_error` on the rows the model never judged.

### Architecture/Environment changes
* [OSDEV-3726](https://opensupplyhub.atlassian.net/browse/OSDEV-3726) - The list review runs against the `auto-lists-cleaning` Step Functions state machine (OSDEV-3724, the `auto-lists` stack in the automated-single-location-contribution repo: a deterministic rules pass, every batch of rows through the model at once, one merged result written to S3). New Terraform variables `list_cleaning_state_machine_arn`, `list_cleaning_results_bucket`, `list_cleaning_results_bucket_owner` and `list_cleaning_aws_region` (default `us-east-1`) reach the app and CLI tasks as `LIST_CLEANING_STATE_MACHINE_ARN`, `LIST_CLEANING_RESULTS_BUCKET`, `LIST_CLEANING_RESULTS_BUCKET_OWNER` and `LIST_CLEANING_AWS_REGION`; when the ARN is set, the app task role gains `states:StartExecution` on that state machine, `states:DescribeExecution` on its executions, `s3:GetObject` on the bucket's `lists/*` and `s3:PutObject` on its `inbox/*`, and nothing otherwise. A stack in another account must also name the app task role in its `ResultsReaderPrincipal` parameter. A list whose rows exceed the 200 KB inline budget is uploaded to `inbox/<list id>/run-<run id>.json` and the execution started with a pointer. Results are read only from the configured bucket with `ExpectedBucketOwner`. Locally, `LIST_CLEANING_AWS_PROFILE` names the AWS CLI profile to use, since docker-compose sets the `AWS_*` variables to the MinIO credentials; the default local runner stays the stub. A run the model did not finish logs `[List Cleaning] Run <id> is rules-only for N rows` at WARNING, for an alarm.
* [OSDEV-3872](https://opensupplyhub.atlassian.net/browse/OSDEV-3872) - Every environment is now pointed at the `auto-lists` stack for the contributor-facing list review. Until now none of the files under `deployment/environments/` set `list_cleaning_state_machine_arn`, `list_cleaning_results_bucket` or `list_cleaning_results_bucket_owner`, so with `enable_list_cleaning_feedback` on, every upload on test created a `ListCleaningRun` that failed inside `start_run` with `LIST_CLEANING_STATE_MACHINE_ARN is not set` (the deployed runner is Step Functions, while local development uses the stub and never reads the ARN), the review window closed as `failed`, and the contributor saw "Automatic checks unavailable" with the list going to moderation as uploaded. Development, test and pre-prod are in the stack's account and call it directly. Staging and production are in another account, and Step Functions cannot grant `StartExecution` across accounts, so a new Terraform variable `list_cleaning_role_arn` (`LIST_CLEANING_ROLE_ARN` on the app and CLI tasks) names the stack's caller role (`auto-lists-caller`, created by the stack when its `ResultsReaderPrincipal` parameter lists those environments' task roles); when set, the task role gets `sts:AssumeRole` on it and the app assumes it for its Step Functions and S3 calls, caching the temporary credentials until five minutes before they expire. Because all environments share one state machine, and Step Functions refuses a repeated execution name for 90 days while test is an anonymised copy of production with the same list and run ids, the execution name is now `<environment>-list-<list id>-run-<run id>` and the large-list inbox key `inbox/<environment>/<list id>/run-<run id>.json`, with the environment taken from `DJANGO_ENV` (lower-cased, non-alphanumerics to `-`); the results prefix follows the execution name. A run that fails to start is now also reported to Rollbar with the run and list ids, since a configuration gap would otherwise show only as the contributor's fallback screen. The run is started at the end of the parse, which executes in the default AWS Batch job definition, so that job definition now receives the same `LIST_CLEANING_*` variables and the EC2 container-instance role it runs under (the job has no job role) gets the same grants as the app task; the stack's caller role must trust the container-instance roles as well as the task roles. The feature stays behind the switch everywhere; the stack side of the cross-account role is in the automated-single-location-contribution repo.
* [OSDEV-3723](https://opensupplyhub.atlassian.net/browse/OSDEV-3723) - New CloudFront cache behavior routing `/api-announcement-banner/*` to the ALB. Without it the path falls through to the S3 origin and returns the React app instead of the endpoint.
* [OSDEV-3664](https://opensupplyhub.atlassian.net/browse/OSDEV-3664) - `deployment/run_cli_task` propagates the exit code of the command it runs, so a management command that fails now fails the step that invoked it. It previously waited for the ECS task to stop, printed the log stream and exited 0 whatever the container returned, which let a deploy report success while `post_deployment` had aborted partway through `migrate`, leaving later migrations unapplied against the new image. The exit code is read before the log stream is fetched, so a failed log retrieval cannot mask the container's own result, and a task killed before its container ran (OOM, ENI failure, image pull error), which reports no exit code, counts as a failure. The log stream is still printed in full before the script exits. This brings it in line with `run_kafka_cmd`, which already propagated its exit code. A deploy whose post-deploy step fails now stops there instead of continuing into `clear_opensearch` and `start_logstash`.
* [OSDEV-3912](https://opensupplyhub.atlassian.net/browse/OSDEV-3912) - Pre-submit CI now covers the paths that previously ran no checks: Terraform under `deployment/**` (`fmt` and `validate`, via `scripts/run_terraform_checks`), the workflow files (actionlint), every PR for committed secrets (gitleaks with `.gitleaks.toml`, which scans the working tree rather than the PR's commit history, so a secret added and then removed within the same PR is not reported), new migrations for the `lock_timeout` convention (`scripts/lint_migrations.py`, which requires a `SET LOCAL lock_timeout` operation before the first schema-altering one), model/migration drift against a recorded baseline (`scripts/check_migration_drift`; main's 46 pre-existing pending changes are tolerated, new drift fails), ContriBot with pyright at zero errors (`scripts/check_contribot_types`; the 109-error backlog was cleared with no behavior change), and shellcheck for `deployment/`, `src/kafka-tools` and `src/anon-tools` (their backlog is fixed) plus executable-bit checks for the scripts in `scripts/` and `deployment/`. ESLint now fails on new warnings (capped at the current 49 `react-hooks/exhaustive-deps`). Base-branch coverage is cached by commit SHA (`base_coverage.yml`) instead of re-running every suite twice per PR, which also runs the suites on every push to main for the first time. `configure-aws-credentials` in the deploy workflow is upgraded from the deprecated v1 to v4 (identical static-key inputs).

### Bugfix
* [OSDEV-3864](https://opensupplyhub.atlassian.net/browse/OSDEV-3864) - The map is faster to load. Every tile request was building both
  map layers and discarding one; it now builds only the layer it needs. Which tile is returned is unchanged.
* [OSDEV-2680](https://opensupplyhub.atlassian.net/browse/OSDEV-2680) - Fixed the company website and phone entered in the claim form never appearing on the production location profile after approval. The profile shows them only when `facility_website_publicly_visible` / `facility_phone_number_publicly_visible` are set, and the claim form never set either flag, so both stayed private until the claimant found the toggles on the claimed-details page. The form's "Open Supply Hub Profile" step now has a "show on profile" switch for each, off by default, and a website given as company address verification is shown there read-only instead of being hidden. Claims created before this release are unchanged.
* [OSDEV-3742](https://opensupplyhub.atlassian.net/browse/OSDEV-3742) - Toggling a Waffle switch or flag now takes effect on every Django process without a restart: django-waffle reads its state from a shared memcached cache instead of the per-process in-memory default, with staleness bounded at five minutes.
* [OSDEV-3758](https://opensupplyhub.atlassian.net/browse/OSDEV-3758) - Reassigning a source's contributor in the Django admin no longer returns a 504 on large lists. The extended-field re-attribution now runs as an AWS Batch job (new `batch_process` action `reassign_extended_fields`, reusing the standard list-processing job definition), the previous inline run remains the fallback when Batch is unavailable, and the change view returns immediately with a message that the re-attribution is under way.
* [OSDEV-3714](https://opensupplyhub.atlassian.net/browse/OSDEV-3714) - Restoring the anonymized database dump no longer fails on the two trigram indexes added by 0233. `pg_dump` writes an empty `search_path` into every dump, and the helper functions those indexes are built on referred to `unaccent` and `immutable_unaccent` without a schema, so `pg_restore` could not resolve them while creating the indexes and exited non-zero. Their bodies are now schema-qualified.
* [OSDEV-3149](https://opensupplyhub.atlassian.net/browse/OSDEV-3149) - Identical `POST /api/facilities/` requests no longer return different results, such as `MATCHED` with low-confidence candidates and no `os_id`. Django answers by polling the list item's status and reading its matches once the status is final, but dedupe-hub committed the status before writing the matches and then wrote the matches one row at a time, with the automatic match last. A read in between returned a partial set (or `ERROR_MATCHING` when no rows were written yet). dedupe-hub's `Writer` now commits each item's match rows, the facility created for it, its extended fields and its final status in a single transaction. It also locks the item and skips any item that is no longer `GEOCODED`, so an item processed by two dedupe-hub tasks is written once. Django uses the automatic match the item points at if an item still has more than one. The match-request wait loop in `ProcessingFacilityAPI` also sleeps between checks now: the `asyncio.sleep(1)` there was never awaited.
* [OSDEV-1065](https://opensupplyhub.atlassian.net/browse/OSDEV-1065) - Fixed the Django admin facility claim form refusing to save, reporting "No geometry value provided" on Location plus required-field errors on Contributor parent company / supplier group and Description. `FacilityClaimAdmin` builds a default ModelForm over every editable field and none of those three columns carried `blank=True`, so the form required values that a claim submission routinely leaves empty and a moderator could not correct a mis-filled claim before approving it.
* [OSDEV-3600](https://opensupplyhub.atlassian.net/browse/OSDEV-3600) - Claim attachments whose file name contains non-Roman characters now download instead of opening an S3 `InvalidArgument` error page. The presigned URL asked S3 for a `Content-Disposition` holding the name verbatim, and such a name cannot be represented in ISO-8859-1, the encoding HTTP header values use; the header now carries the RFC 5987 `filename*` form, which preserves the name exactly, alongside a transliterated ASCII fallback for older clients.
* [OSDEV-1085](https://opensupplyhub.atlassian.net/browse/OSDEV-1085) - A name or address of up to 200 characters is no longer rejected with "Ensure this value has at most 200 characters. (it has 201)". ContriCleaner checked the limit after cleaning the value, and cleaning adds a space after each comma, so a valid submission could go over the limit. The limit is now checked against the value the contributor sent, and cleaning still applies to every field. Values copied in from the location are not checked against it. The v1 PATCH copies the stored name, address and country when the request sends none of them, and claim approval or a claimed-details edit copies the stored name or address when the claim gives only the other. Those values are already cleaned and can now be longer than 200 characters, so checking them would fail the PATCH with a 422 and roll back the claim approval.
* [OSDEV-3775](https://opensupplyhub.atlassian.net/browse/OSDEV-3775) - The production database anonymizer task (`database_anonymizer_scheduled_task`) no longer fails to connect to its temporary RDS instance with `AttributeError: module 'scramp' has no attribute 'make_channel_binding'`. `pg8000==1.31.5` does not pin its `scramp` dependency, so the image installed scramp 1.5.0, which removed a function that pg8000 1.31.5 calls when connecting. The image now uses `pg8000==1.31.6`, which no longer calls it and pins `scramp==1.5.0` itself, so the task can create the anonymized production snapshot and share it with the Test account.
* [OSDEV-3744](https://opensupplyhub.atlassian.net/browse/OSDEV-3744) - Uploading a GeoJSON file whose features have thousands of polygon parts (a basin layer dissolved per value, or an archipelago) no longer hangs the Zone sets and Polygons admin forms until the gunicorn worker is killed. `geojson_polygon.py` merged each feature's parts with `union()` one part at a time, which re-processed the growing result for every part: 250 parts took 0.3 s, 1,000 took 11.7 s, and the largest feature of the 25-country Aqueduct layer dissolved per water-stress label (11,755 parts) ran for more than 20 minutes without finishing. The parts are now merged with one cascaded `unary_union`, which gives the same geometry (touching parts merged, separate parts kept, enclosed gaps left unmapped) in 0.6 s for 1,000 parts; the whole 7-feature dissolved file parses in 26 s and is cut into 33,575 pieces in 4 s more. Without this fix the dissolved layers that the subdivision work exists for could not be uploaded at all.
* [OSDEV-3861](https://opensupplyhub.atlassian.net/browse/OSDEV-3861) - Fixes the CodeRabbit findings on the contributor-facing list-cleaning review that OSDEV-3726 shipped switched off (behind `enable_list_cleaning_feedback`, so no contributor was affected). A sweep that waited on the run lock while the pipeline result arrived no longer closes the window that result had just opened. A database error while starting the cleaning run is kept to its own savepoint, so it no longer aborts the list-create transaction and rolls the parsed rows back. An uploaded column named `row` no longer overwrites the row number in the state-machine input. The local stub's duplicate key keeps letters of any script, so two different non-Latin addresses are no longer removed as an exact repeat. When a review that was opened lapses while the list page is on screen, the rows table reloads with the applied values. The React store ignores a cleaning reply for another list and one fetched before a later decision, submission or restart (the fetch actions now carry the `listID` and a mutation count). When a correction and a flag on the same column are both accepted or edited, the value is resolved per column before writing: a typed value beats an accepted one, then the latest decision wins; only the written suggestion is marked applied and the others get `extra.superseded_by`. Repeated-name group membership is stored once on the run (`file_pass.repeated_names`); each flag carries `extra.group = {name, index}` instead of a copy of the rows. A superuser restart (`POST /api/facility-lists/<id>/cleaning/start/`) locks the facility list row before reading its current run, so two restarts at once cannot both create one; the `list_cleaning` management command gets the same guard and a `--force` flag to override it. A review event is recorded under the run lock with the window checked again there, so an `opened` event can no longer land on a run a sweep is closing at the same moment.

### Architecture/Environment changes
* [OSDEV-3039](https://opensupplyhub.atlassian.net/browse/OSDEV-3039) - Adds an optional CloudFront function that refuses identity record registration for any OS ID outside an allowlist, driven by `identity_record_allowlist` (empty by default, so the function is attached to nothing and no request reaches it where it is not set). Registration is a write that goes live with no moderation behind it, unlike a production location submission; the OS ID is in the URL path, so the bound is applied at the edge rather than in the application.
* [OSDEV-3747](https://opensupplyhub.atlassian.net/browse/OSDEV-3747) - Sets `identity_record_allowlist` on production to the three head-office production locations taking part in the identity-resolver pilot, which attaches the CloudFront function added for OSDEV-3039. Registration against any other OS ID is refused at the edge with `403`. Every other environment leaves the list empty, so the function stays attached to nothing and no request reaches it.
* [OSDEV-3722](https://opensupplyhub.atlassian.net/browse/OSDEV-3722) - Bump dependency version of backend service: `dj-rest-auth`, `djangorestframework-gis`, `djangorestframework`.
* [OSDEV-3398](https://opensupplyhub.atlassian.net/browse/OSDEV-3398) - ContriBot: `process_list` now receives `OS_HUB_API_URL` and `OS_HUB_API_TOKEN_SECRET_ARN` (the same superuser token `fetch_lists` uses) to read a list's cleaning run and the post-review list from the platform; `fetch_lists` receives `CONTRIBOT_MIN_LIST_AGE_MINUTES` from the new Terraform variable `contribot_min_list_age_minutes` (default 90). No new secrets.

### Code/API Changes
* [OSDEV-3919](https://opensupplyhub.atlassian.net/browse/OSDEV-3919) - New jest suites pin the exact API payloads the claim and contribution forms send (claim create multipart body, pending-claim edit PATCH, SLC v1 POST/PATCH, approved-claim edit PUT) and the submit state machines (a failed submission resets the submitting flag and never reads as success). A shared helper rejects any `{value,label}` option object or `[object Object]` coercion reaching a request body - the ISIC-rollout regression class. Test-only; no runtime change.
* [OSDEV-3754](https://opensupplyhub.atlassian.net/browse/OSDEV-3754) - `GET /api/v1/production-locations/candidates/` gains a paged list mode for the Earth Genome candidate review page. `page` selects the mode: a `bbox` request without it keeps the map-viewport contract from OSDEV-3249 unchanged whatever else it carries, and a request with `page`, or with no `bbox` at all, lists every live candidate: `page` (default 1), `limit` (default 50, capped at 500), `sort` (`id`, `confidence`, `created_at`, `nearby_count`, `nearest_m`, each with a `-` prefix for descending), an optional uncapped `bbox`, `confidence_min` / `confidence_max`, `state` (comma-separated validation states, derived from the live vote tallies so it agrees with the detail endpoint), `country` (comma-separated alpha-2 codes), `source` and `has_nearby`. The body is the same GeoJSON FeatureCollection wrapped in a `count` / `next` / `previous` envelope, and each Feature additionally carries `nearby_count` and `nearest_m` (confirmed facilities within `CANDIDATE_SUGGESTION_RADIUS_M`, computed on read with the same two-step index-backed query as the detail endpoint's suggested matches, widened by each candidate's own latitude so the two agree at every latitude; the shared metres-per-degree constant is lowered from 111,320 to 111,000, which also stops the detail endpoint's suggested matches from missing a facility in the last ~0.6 m of the radius), `nearest` (`{os_id, name, distance_m}` or `null`), `created_at`, `country_code` and `external_id`. Nearby figures are computed for the whole filtered set only when the request sorts or filters on them; otherwise only the page's rows are annotated. That whole-set computation probes the location index once per candidate (measured at 1.9 s on production with every page warm), so the ordered OS IDs of a nearby-sorted or nearby-filtered request are kept for `CANDIDATE_LIST_ORDER_CACHE_SECONDS` (new env-backed setting, default 600, 0 disables) in a new `candidate_lists` memcached cache alias shared by every Django process, keyed by the filters and by the settings the order depends on (suggestion radius, vote threshold and margins), with a logged warning if the list does not fit memcached's item cap; the rows of each page are always read live and re-checked against the filters (including `has_nearby`), so a row promoted out of candidacy or no longer matching them is dropped, and only membership in a state-filtered set that is nearby-sorted or `has_nearby`-filtered can lag a vote by that window. A confidence filter leaves out candidates that have no confidence value. The alternative of storing the nearby figures per candidate at ingest (a small table refreshed by `ingest_satellite_detections` and a management command) was not built; it is documented in `api/services/candidate_listing.py` as the step to take if the candidate set grows to around 50k. A page past the end is `404`, an invalid parameter is `400`, a nearby sort or `has_nearby` filter is `401` for an anonymous caller (it annotates the whole set, which is kept off the anonymous burst rate; the plain list stays open), and the mode shares the map mode's gating (`404` while the `earth_genome_candidates` switch is off), throttling and `Cache-Control: private` / `X-Robots-Tag: noindex` headers. Confirmed facilities and retired candidates are never returned.
* [OSDEV-3755](https://opensupplyhub.atlassian.net/browse/OSDEV-3755) - New React route `/candidates` (`CandidateReviewPage` in `src/react/src/components/Candidate/`), rendered inside the `earth_genome_candidates` `FeatureFlag` (not found while the switch is off) and login-gated in the page (an anonymous visitor sees the existing `CandidateLoginDialog` and no list request is sent). It reads one page at a time from the OSDEV-3754 list mode through a new `useCandidateList` hook; the filter, sort and page state lives in the URL search string with the API's parameter names, so a filtered view is shareable. The validation panel (`CandidateValidationPanel`) is reused inline with Previous / Next controls that step through the current page, and a vote updates the row's state and tally in place through the existing `onValidationChange` callback. The map is a plain Leaflet view of the page's centroids with a draw mode that turns a drag into the `bbox` filter; it uses no candidate tile or polygon layer. The page is not linked from the navigation or the user menu (it is reached by URL) and adds `<meta name="robots" content="noindex">` while mounted.
* [OSDEV-3723](https://opensupplyhub.atlassian.net/browse/OSDEV-3723) - New public `GET /api-announcement-banner/` returns `{is_active, content}`; the React app fetches it at boot and renders the banner above the header on every non-embed page.
* [OSDEV-2680](https://opensupplyhub.atlassian.net/browse/OSDEV-2680) - `POST /api/facilities/{os_id}/claim/` accepts the optional booleans `facility_website_publicly_visible` and `facility_phone_number_publicly_visible` (default `false`). `GET`/`PATCH /api/facility-claims/{id}/pending/` read and update both. The Claims team notice and `CLAIMANT_UPDATE` review note for a pending-claim edit now name each changed field by the same labels as the contributor update notice (the field's verbose name, or its `CLAIM_CHANGE_LABELS` override in `mail.py`) instead of the raw field name, and show a change to a visibility flag with its direction, e.g. "Website shown on profile: No → Yes". `GET /api/facility-claims/{id}/` adds `facility_phone_number` and both flags, shown as "Shown on profile" / "Not shown on profile" in the v1 claim details and the v2 claims dashboard. Approved-claim updates are unchanged.
* [OSDEV-2219](https://opensupplyhub.atlassian.net/browse/OSDEV-2219) - The claim form's Affiliations and Certifications/Standards/Regulations lists are now managed in the Django admin (**Claim affiliations** and **Claim certifications/standards/regulations**) instead of being hard-coded in `FacilityClaim`, `api/constants.py` and the React claim form. Options can be added, reordered, renamed and deactivated, but not deleted. Renaming an option rewrites every claim (and claim history row) holding the old name and bumps `updated_at` on the affected facilities so OpenSearch picks the change up; the claim's own `updated_at` is left alone because the sync reads it as the claimed-at date. New public `GET /api/claim-profile-options/` returns the active options in display order. `POST /api/facilities/{os_id}/claim/` now validates `facility_affiliations` / `facility_certifications` against the active options (and drops repeated values), and the approved-claim serializer's `affiliation_choices` / `certification_choices` come from the database, plus any value the claim already holds that is no longer offered. The claim form's Profile step loads both dropdowns from that endpoint (the hard-coded `AFFILIATIONS_OPTIONS` / `CERTIFICATIONS_OPTIONS` were removed, as were the `Affiliations` and `Certifications` constant classes) and shows a "Don't see your affiliation/certification in the list? Contact us" link to support@opensupplyhub.org under each.
* [OSDEV-3660](https://opensupplyhub.atlassian.net/browse/OSDEV-3660) - Zone-set-backed Spotlight partners are now searchable, closing the gap OSDEV-3551 shipped with (zone sets were display-only, so a zone-set partner appeared in the Spotlight Partners dropdown but every search returned "No facilities matching this search" and its contributor profile listed no locations). `apply_partner_fields_or_filter` in `partner_contributor_filter.py` gains a zone-set branch: every requested field name linked to an active `ZoneSet` is matched by location (through the materialised `zone_set_ids` column of [OSDEV-3743](https://opensupplyhub.atlassian.net/browse/OSDEV-3743), computed with the same `ST_Covers` test as the location page's `ZoneSet.resolve_zone`, so a point on a zone edge resolves the same way on both). Zone-set names are excluded from the `ExtendedField` subquery so a name is never matched twice, and the branch ORs with the contributed, WageIndicator, MIT Living Wage and India Labour Line branches as before, so a partner holding both a zone-set field and a contributed field returns the union. This applies to `GET /api/facilities/` through both `facility_manager.py` and `facility_manager_index_new.py`; the v1 OpenSearch endpoint has no Spotlight Partners filter and is unchanged. `GET /user-profile/{id}/facilities/?spotlight=true` gets the same branch before its `ExtendedField` fallback, so the profile Spotlight list shows the covered locations (whoever contributed them) and unions them with contributed-field locations. Both surfaces share two helpers in `zone_set_provider.py`, `get_active_zone_sets_for_fields` and `build_zone_sets_covered_q` (the counterpart of the India Labour Line's `build_covered_locations_q`), so search, profile and the location page cannot drift apart; `ZONE_SETS_SWITCH` moves there and is re-exported from the registry. While the `enable_zone_sets` switch is off, or a zone set is inactive, the field matches nothing (never everything) and `api_zoneset` is not queried. A location whose coordinates are corrected into a zone appears on the next search with no manual reindex.
* [OSDEV-1085](https://opensupplyhub.atlassian.net/browse/OSDEV-1085) - In ContriCleaner, `RowRequiredFieldsSerializer` now checks the 200-character name/address limit against the row as submitted. It receives the original row through the new `RowSerializer.validates_raw_row` flag, while every other serializer still gets the cleaned row. `ContriCleaner` takes a new optional `skip_length_check_fields` argument (empty by default, so list uploads and the legacy facilities API are unchanged). `ProductionLocationDataProcessor` passes the event's `backfilled_fields` to it and leaves those fields out of the v1 schema serializer.
* [OSDEV-3751](https://opensupplyhub.atlassian.net/browse/OSDEV-3751) - `GET /api/facilities/` accepts a new boolean query param, `detail_provenance_data` (default `false`), used together with `detail=true`. When set, the `provenance` key every extended field already carries (until now always `null` on this endpoint) is filled with the source details of the `FacilityListItem` the value came from, as `GET /api/facilities/{os_id}/` already does. It applies to every extended field, data center or not. Provenance is loaded in one query per page rather than one per facility, and requests without the param are unchanged. Sending it without `detail=true` returns a `400`. Provenance on both endpoints now also includes `added_on_date` (the date the list item was added, as in the `data_center_information` download column), so a contribution with no other source details returns `{"added_on_date": ...}` instead of `null`. The UI only renders the labelled source fields, so the facility profile is unchanged.
* [OSDEV-3580](https://opensupplyhub.atlassian.net/browse/OSDEV-3580) - Documented the second `409` case on `POST /api/v1/production-locations/{os_id}/identity-records/`: a repeat whose `record_type`, `issuer` or `registrant_reference` differs from the stored association is refused rather than answered `200`. No behavior change.
* [OSDEV-3743](https://opensupplyhub.atlassian.net/browse/OSDEV-3743) - A zone-set Spotlight partner search now runs from the `zone_set_ids` column instead of a point-in-polygon test over the whole result. Against the 2.5M-row production-derived dump the OSDEV-3660 `Exists` on `api_zone` took 26.1 s for the whole-result `count()`, 8.4 s for the map `ST_Extent` and 0.43 s for the first page; with the materialised column and its GIN index those are 0.50 s, 0.71 s and 0.07 s, which is what any broad search costs (an unfiltered `count(*)` is 4.2 s). `build_zone_sets_covered_q` in `zone_set_provider.py`, shared by `apply_partner_fields_or_filter` and the `?spotlight=true` profile list, now returns `Q(zone_set_ids__overlap=[ids])`; the active sets still come from `get_active_zone_sets_for_fields`, so the switch-off and inactive-set behaviour (match nothing, never everything, no query against `api_zoneset`) is unchanged, and `ZoneSet.resolve_zone` stays live for the location page, so only `zone_set_ids` is stored. The column is kept fresh two ways: `index_facilities_by` computes it on every facility save (so a coordinate correction is picked up with no reindex), and `ZoneSet.replace_zones` schedules a recompute of every row once its transaction commits, since new zones change membership without touching any facility row. The recompute is `backfill_facility_index --fields zone_set_ids`, a new field group that writes only the rows whose membership changed (`api/facility_index_backfill/zone_set_ids_recompute.py`): in local development it runs in-process; everywhere else it is submitted to the default AWS Batch queue (`BATCH_JOB_QUEUE_NAME` / `BATCH_JOB_DEF_NAME`, already in the Django environment) with the container command overridden, so no new job definition is needed. A submission failure is logged and reported to Rollbar rather than failing the save; the recovery is to run the command by hand. The Zone sets admin tells staff after an upload that search results reflect the previous zones until the recompute finishes, while location pages show the new zones at once. Deleting a zone set leaves its id in `zone_set_ids` until the next recompute; that id is never searched for, so results are unaffected.
* [OSDEV-2966](https://opensupplyhub.atlassian.net/browse/OSDEV-2966) - Claims campaigns (OSDEV-2967..2971, plus per-campaign rosters and self-serve), all behind the `claim_campaigns` switch:
    * `GET /api/claim-campaigns/` lists the requesting contributor's campaigns with each supplier's public claim status. A campaign's suppliers are its chosen roster, or, when it has none, every facility on the contributor's active lists.
    * `POST /api/claim-campaigns/` and `GET /api/claim-campaigns/candidates/[?list=id]` (behind the `claim_campaign_self_serve` flag) let a brand create a campaign from OS IDs on one of its own active lists, public or private, with a generated code.
    * The claim submission accepts an optional `campaign` code. A claim is attributed to the campaign whose link was used, or else to the single active campaign whose roster has the facility. The code is matched case-insensitively, and a malformed or over-long code is ignored rather than rejecting the claim.
    * `GET /api/facility-claims/` (moderators) accepts a `campaigns` filter and returns each claim's `campaign_code`. Claimant-facing claim payloads (e.g. `GET /api/facilities/claimed/`) don't include it.
    * `GET /api/claim-campaigns/lookup/?code=` tells any registered user whether a code belongs to an active campaign (`{code, active}`, nothing else about the campaign), so the claim form shows its campaign banner only for a real, active campaign. It needs neither the access flag nor a contributor.
    * The campaign endpoints other than `lookup` return 403 for a user without a contributor.
    * Deleting a contributor that owns campaigns (e.g. with `delete_user_and_contributor`) no longer fails with `ProtectedError`: its campaigns are closed and kept without an owner, so the claims attributed to them keep their campaign. Django admin won't reopen an ownerless campaign until it has an owner again.
    * The candidates list gives each list's `supplier_count` and a `pending` flag (the list is still in moderation or its rows are still being processed). A brand that contributed through the API also gets one entry with id `api` for those submissions; `?list=api` returns their suppliers and `POST` accepts `list_id: "api"`.
    * Each candidate source also gives `awaiting_confirmation`: rows waiting for the brand to confirm or reject a possible match, which can't be invited until then. The API entry appears as soon as the brand has any submissions matched, processing or awaiting confirmation.
    * `POST /api/claim-campaigns/` leaves out chosen suppliers that have been claimed or closed since they were chosen, creates the campaign with the rest, and lists them in `skipped` (`{os_id, reason}`); it returns 400 only if none are left. Campaign suppliers carry `is_closed`, shown as a Closed tag on the dashboard.
    * `GET /api/claim-campaigns/candidates/search/` returns facilities matching the public search filters (closed ones excluded, at most 500, by name), so a brand can add suppliers it didn't contribute. Creating a campaign refuses closed and already-claimed facilities.
    * Claims campaigns are premium: every `/api/claim-campaigns/` endpoint returns 404 unless the user has the `claim_campaign_access` flag (Django admin → Claim campaigns → "Give these brands campaign access", or add the user to the group of the same name). Creating also needs `claim_campaign_self_serve`. The current-user payload (`/user-login/`) gains `claim_campaigns: {access, self_serve}`, which the React app uses for the menu item and pages. Django admin can also close and reopen campaigns in bulk.
    * A campaign can't be started from a list of more than 20,000 production locations: the candidates list marks such a source `too_large`, and `GET /api/claim-campaigns/candidates/?list=id` and `POST /api/claim-campaigns/` return 400 for it (search still works). Django admin refuses a campaign without chosen suppliers when the brand's active lists together exceed the same limit. A claim on a location the brand has removed from its list or dissociated from is no longer attributed to its list-based campaign.
    * `POST /api/claim-campaigns/{id}/close/` closes one of the requester's own campaigns (no self-serve flag needed; another brand's campaign is a 404). A closed campaign stops attributing new claims.
* [OSDEV-3792](https://opensupplyhub.atlassian.net/browse/OSDEV-3792) - A Spotlight partner field property rendered as a link can now show its schema `title` as a label, by setting `showTitle` (that exact spelling) on that property in the field's JSON Schema. Properties that do not set it are unchanged, so existing partner cards keep displaying exactly as they do today.
* [OSDEV-3744](https://opensupplyhub.atlassian.net/browse/OSDEV-3744) - Zone geometry is subdivided at upload so a dissolved layer no longer slows facility indexing. PostGIS answers `ST_Covers(zone, point)` by finding the zones whose bounding box contains the point from the GiST index and then walking each candidate's vertices, so the cost scales with the candidate's vertex count. A layer dissolved per value (a few multipolygons of hundreds of thousands of vertices whose bounding boxes span continents) therefore costs about 100 times more per point than the same coverage as thousands of small basins, and that test runs in the facility indexing trigger on every facility save (`index_zone_set_ids`), on the location page (`ZoneSet.resolve_zone`) and over every row in the `zone_set_ids` recompute after an upload. The Zone sets admin form passes the validated features to PostGIS in one statement while it validates the upload and hands `ZoneSet.replace_zones` what `ST_Subdivide(geom, ZONE_PIECE_MAX_VERTICES)` returns (`api/helpers/zone_subdivision.py`), so a feature PostGIS returns no piece for is refused as a form error like any other bad file rather than failing after validation: the pieces partition each feature exactly and each carries the feature's label, properties and `feature_index`, so `resolve_zone` returns the same label for every point, overlap precedence still follows file order, a point on a cut line is covered by two pieces of the same value, and `zone_set_ids` (which deduplicates by set id) is unchanged. Measured locally against the real Aqueduct 4.0 layer (68,506 basins, 13.3M vertices) for 20,000 facility points: the raw basins took 1.2 s, the layer dissolved per country and value (890 features, up to 1.28M vertices) 340 s, and the layer dissolved per value (7 features, up to 1.52M vertices) exhausted the database server's memory; subdivided, all three took 0.43-0.64 s with no label differing from the raw basins. `ZONE_PIECE_MAX_VERTICES` is 64: budgets of 32 to 256 were within noise of each other and 64 was slightly ahead on the raw basins. Migrations 0271 and 0272 add the column and re-cut zones uploaded before this change in place (schema and data in separate transactions, so the exclusive lock of the `ALTER TABLE`s is not held across the row rewrite); on the 2.5M-row production-derived dump it turned the 8,357-feature Aqueduct set into 29,266 pieces in 4 s, after which `index_zone_set_ids(location)` returned the same set ids for every one of the 2,531,470 rows and `resolve_zone` the same feature and label for every one of the 335,682 covered rows as the undivided zones had. The Zone sets admin reports "N zone(s) stored as M piece(s)" and its list counts source features; the read-only Zones admin lists pieces with their feature and piece index. The 10 MB upload cap is unchanged.
* [OSDEV-3659](https://opensupplyhub.atlassian.net/browse/OSDEV-3659) - A zone set can now feed an `object`-type Spotlight partner field, so one upload serves several data points per zone as one block on the location page (the WRI Aqueduct water-risk block: overall risk, water stress today and in 2050, flood and drought risk, atlas link) instead of one card and one attribution line per data point. The Zone sets admin form accepts an object field that has a JSON schema with a `properties` map (an object field without one is refused with "schema is required"; one whose `required` list names a key not defined under `properties` is refused with the stray keys named, since the upload would demand a key the provider never serves; `int`/`float` fields and the hard-wired providers' fields are still refused). For an object field the set reads one feature property per schema key, matched by name; `value_property` is ignored, cleared and no longer required (it is still required for a string field). Upload validation refuses a file in which any feature lacks a key the schema's `required` array lists, or has a blank or non-scalar value for it, with the key and the count of offending features in the message (every failing key is reported at once); keys in the schema but not required may be absent; properties outside the schema are stored but never served. Changing a set with zones to, from or between object fields without re-uploading is refused, as changing `value_property` already was. `ZoneSetProvider` emits `{'raw_values': {key: value}}` for an object field, limited to the schema's keys and leaving out null and blank values, and treats a zone with no servable value at all (every key optional and absent) as no data rather than an empty block under the field's heading; the string path still emits `{'raw_value': label}` unchanged, so existing sets need no re-upload. The admin's Zone summary says so when an object set's field has lost its schema keys, instead of ending in an empty list. The location page renders the block through `PartnerFieldSchemaValue` (one line per schema property by its `title`, `uri` properties as links) and the v1 production-locations endpoint flattens it by schema, both with no front-end change. The admin's Zone summary lists the schema keys an object set serves. Zone-set fields stay out of the facility downloads either way (only the MIT Living Wage and Wage Indicator download helpers call `fetch_only_raw_values`, each on its own provider); whether they should appear there is the downloads ticket's call.
* [OSDEV-3813](https://opensupplyhub.atlassian.net/browse/OSDEV-3813) - A zone set can now be limited to the production locations that match its `filters`. A location inside a zone that fails the filters gets no value on the location page, in `GET /api/v1/production-locations/{os_id}/`, in the Spotlight Partners search filter and in the contributor profile spotlight. The provider checks the single location after a zone matches, with one existence query by id against `FacilityIndex` (so both the `Facility` and `FacilityIndex` callers work), and skips it for locations outside every zone. `build_zone_sets_covered_q` ANDs the same conditions onto the `zone_set_ids` match, and sets without filters keep one shared array overlap. The filters are applied when a location is served and are not stored with the zones, so changing them needs no re-upload and no `zone_set_ids` recompute.
* [OSDEV-3813](https://opensupplyhub.atlassian.net/browse/OSDEV-3813) - The list of filterable fields moved from `Polygon.FILTERABLE_FIELDS` to the new `api/helpers/location_filters.py`, shared by polygons and zone sets (`Polygon.FILTERABLE_FIELDS` still exists and points at it). The module also provides `clean_filters` (validation and normalization) and `build_filters_q`, and `Polygon.get_production_locations` now uses them instead of its own loop, so a filter means the same thing on a polygon as on a zone set: polygon product types are lower-cased, and an empty list, a blank value or more than 200 values is refused where it used to be passed through. Values inside one key are alternatives and the keys combine with AND; richer rules (OR between keys, nested groups, exclusions) are noted there as future work. Product types are lower-cased, because the index stores them lower-case and a capitalised value could never match. Sectors and the other keys must match exactly. Unknown keys, empty lists and blank values are refused, and each key accepts at most 200 values. A stored filter setting that cannot be used (possible only outside the admin form) is logged and matches nothing, never everything, so it cannot break a location page or search.
* [OSDEV-3778](https://opensupplyhub.atlassian.net/browse/OSDEV-3778) - Every entry under `properties.partner_fields` in `GET /api/facilities/{os_id}/` carries a `beta` boolean, read from the partner field alongside `label`, `base_url` and `display_text` (so API users see it too; data downloads are unchanged). On the production location page a field whose flag is set shows a "Beta" chip beside its title, and a Spotlight section holding at least one such field ends its right column with a "Why beta?" card that links to a feedback email. The chip is rendered next to the title rather than appended to it, so the contributions drawer title and the Google Analytics Spotlight event names are unchanged; the chip does not appear in the drawer or the sidebar navigation. The flag is page metadata only: it is not part of the v1 production-locations payload. The sidebar's old facility page (`PartnerFieldsSection`) ignores the flag. Saving a partner field in the admin now drops the cached partner field list on every save, not only when `active` changes, so a `beta` (or `label`, `display_text`) edit shows on the next page load rather than after the 60-second cache TTL. Entries under `properties.extended_fields` also carry `beta`, always `false`, so every entry has the same shape. A click on the card's "Send us your suggestions" link sends a new Google Analytics event, `LOCATION_PARTNER_BETA_FEEDBACK_LINK_CLICK` (link placement `why_beta_card`, with the partner group, `os_id`, the beta field label(s) and the viewer's user id), after tracking consent like the other Spotlight events, so use of the beta feedback loop can be measured.
* [OSDEV-3726](https://opensupplyhub.atlassian.net/browse/OSDEV-3726) - Prototype of the contributor-facing list-cleaning review (Cornell pipeline), gated by the `enable_list_cleaning_feedback` switch; with the switch off the upload path is unchanged. When a list finishes parsing, `ProcessingFacilityList` starts a `ListCleaningRun` through the runner named by `LIST_CLEANING_RUNNER` (`stub` runs local rules with no AWS, the default when `DEBUG`; `stepfunctions` starts the OSDEV-3724 state machine at `LIST_CLEANING_STATE_MACHINE_ARN` in `LIST_CLEANING_AWS_REGION`). New `FacilityListViewSet` actions: `GET /api/facility-lists/{id}/cleaning/` (run, summary, suggestions grouped by error type and by row), `POST .../cleaning/decisions/` (accept, reject, edit or remove, per suggestion or per error type), `POST .../cleaning/submit/` (the single submission: applies the decisions in place on the PENDING items and closes the window; `{"as_uploaded": true}` sends the list unchanged), `POST .../cleaning/events/` (review-screen usage, including `tour_dismissed`, which `GET .../cleaning/` reports back as `tour_seen` for that user on every list), `GET .../cleaning/download/` (CSV of the list as it now stands, every column followed by its "(as uploaded)" value, removed rows last), `POST .../cleaning/start/` and `GET /api/facility-lists/cleaning-metrics/` (superusers). Nothing changes on the list before submit, the pre-accepted formatting fixes included. The review window (`LIST_CLEANING_REVIEW_MINUTES`, default 60) starts when the pipeline's result arrives, not when the run was started, so the pipeline's latency is never taken out of the contributor's time; the deadline set at start only caps how long the list waits for the pipeline, and a result that arrives after that deadline has lapsed is discarded (the run is marked `FAILED`) so the list, already with the moderator as uploaded, never gets a review nobody can act on. A window that lapses applies whatever the contributor had decided by then if they opened the review (the pre-accepted fixes they saw included) and sends a review nobody opened as uploaded; the `lapsed` event's `meta` records `opened` and `applied`, lapses are noticed lazily on reads or by `manage.py list_cleaning_release`, and the metrics totals count lapsed runs too, while runs that closed with nothing to review (`clean`, `failed`) are reported as `nothing_to_review` and stay out of the lapse counts and the submit rate. The events endpoint is gated by the switch, accepts `opened`, `resumed` and `left` only from the contributor who uploaded the list and only while the window is open (since whether the review was opened decides what a lapse applies), and `tour_dismissed` from that contributor at any time. A correction from the pipeline that names no column, or a column the row does not have, is dropped at ingest and logged, and an edit of a flag on such a column is refused, so nothing is ever added to a row's `raw_json` that was not uploaded. After a submission applies changes, each touched row is re-parsed through ContriCleaner so its sector, cleaned name and address and `ExtendedField` rows (worker count, parent company, product, facility and processing types, ids) come from the corrected values, stamped with `origin_source` like the ones parse creates; removed rows lose theirs, matched rows keep their facility link and the facility's `updated_at` is bumped for the search index. A run that finds nothing to review closes its window at once (`closed_reason` `clean`), so moderation is not held up; a run that fails closes its window the same way (`closed_reason` `failed`); approve, reject, row removal, a restart and `manage.py list_cleaning_release` poll a run still waiting on the pipeline first, so one that failed out there does not hold the list. An exact repeat the parser already dropped at upload is shown as removed but cannot be put back. A typed country must be a recognised ISO name or code, and the item's `country_code` follows it on submit. The decisions endpoint returns the summary and groups in full but only the rows the request changed (`rows_partial`). Approve, reject, the owner's row removal and a superuser restart of the checks are refused (400) while a window is open. Cells in the downloaded CSV that a spreadsheet would run as a formula are prefixed with an apostrophe. `manage.py list_cleaning_metrics` prints submit-versus-click-away counts and how much changed, split into automatic fixes and changes made through review. Name and address are never pre-accepted. `manage.py list_cleaning -l <id> --records file.json` imports a pipeline result by hand. Ingest reads the state machine's record shape: every issue the pipeline files as `internal_note` (a moderator note) is stored as `advisory`, so the contributor sees it and can fix the value or remove the row; the `internal_note` severity remains only on runs ingested before this; a header problem reported as `{column, expected, issue}` is given a sentence; a flag the model withdrew travels on the fix that resolved it; and the run's batch counts, the rows the model never judged and `degraded` are kept on `ListCleaningRun.pipeline` and returned under `run.pipeline`.
* [OSDEV-3812](https://opensupplyhub.atlassian.net/browse/OSDEV-3812) - The Zone sets admin form gains an upload mode next to the file field: "Replace all zones" (the default, today's behaviour) or "Add to the existing zones", which keeps the stored zones and appends the file's after them, so a whole-world dataset such as WRI Aqueduct 4.0 (58 MB at a usable simplification, against a 10 MB per-file cap) can be loaded into one set as several files and show as one Spotlight card with one attribution line, instead of one card per file. An added file goes through exactly the checks a replacement does (the 10 MB cap, geometry validity, the `value_property` check for a string field, the schema `required` keys check for an object field) and a file that fails leaves the stored zones untouched. Overlap precedence follows `feature_index`, so a location covered by zones from two uploads resolves to the earlier upload; the mode's help text says so. Add mode is refused together with a `value_property` change or a move to, from or between object fields, by the same rule that already requires a re-upload for those changes without a file; moving between string fields is allowed. On the add page, or a set with no zones, add mode stores the file as a replace would. After an add the `zone_set_ids` recompute runs exactly as after a replace, and the success message says which feature numbers the upload was stored as and how many features the set now holds. Adding a file identical to the set's last upload (replace or add) is refused on the file field, so a double-click or a resubmitted page while a large file parses cannot store its zones twice; the set remembers only its last upload, so a repeat of an earlier file is not caught. The Zone summary and the Zones listing already total every stored zone, so they cover all uploads with no change. The per-file cap stays at 10 MB: a 58 MB file would parse and cut for around 40 s, past CloudFront's 30 s origin timeout. Removing one upload's zones from a set is not supported; replace the whole set.
* [OSDEV-3398](https://opensupplyhub.atlassian.net/browse/OSDEV-3398) - Moderator report of the post-review list. `GET /api/facility-lists/{id}/cleaning/download/?shape=contribot` returns the list as the contributor left it in the shape ContriBot reads: current values only, every row where it was uploaded, with the `os_hub_cleaning` column tagging removed rows (`removed: ...`) and rows the parser could not read (`not read: ...`); the default `shape=paired` is unchanged. `GET .../cleaning/` returns `breakdown` to superusers (the change counts recorded when the review closed: automatic fixes applied and turned off, fixes offered / accepted / kept as uploaded, values typed, rows removed, flags offered / resolved / left) and each suggestion now carries `source`. ContriBot: `fetch_lists` stops at the first list uploaded less than `CONTRIBOT_MIN_LIST_AGE_MINUTES` (90) ago and leaves the cursor before it, so a list is normally picked up only after its review window (60 minutes from the end of the parse) has closed. The age is counted from the upload, so a long parse can leave the window open past the filter; `process_list` reads the cleaning run and raises `ListUnderReview` if the window is still open (the state machine catches it by name, so no failure is notified, and the list is left for the retry schedule without spending one of its `CONTRIBOT_MAX_ATTEMPTS`), reports on the post-review list from the platform when the run completed and on the S3 upload otherwise (no run, failed run, switch off, or no API access), and returns `cleaning` counts that `notify` adds to the Slack message. In the workbook, rows removed in review are kept in place and struck through, nothing is reported on them, `num_lines` and the error ratio count only kept rows, the `os_hub_cleaning` column is not an unrecognised column, and a new Cleaning sheet after Summary lists the run's outcome, the breakdown, and every suggestion by row (field, kind, code, source, severity, original, suggested, decision, final value, who decided, note, with a link to the cell on the Fixes sheet), `internal_note` findings and silent automatic fixes exactly like the rest; the Summary's Key Metrics gain `cleaning_must_fix_unresolved` and `cleaning_corrections_rejected`.

### What's new
* [OSDEV-3751](https://opensupplyhub.atlassian.net/browse/OSDEV-3751) - API users can get data center details, and the source details behind every extended field, for a whole page of production locations from `GET /api/facilities/?detail=true&detail_provenance_data=true`, without using the facility download (which counts against their download limit).
* [OSDEV-3755](https://opensupplyhub.atlassian.net/browse/OSDEV-3755) - Logged-in users can review Earth Genome satellite detections from one page at `/candidates` (reached by URL while the pilot switch is on): every unconfirmed detection in a sortable, filterable, paged table with a map, sorted by confidence, how many confirmed production locations sit within 500 m or how close the nearest one is, filtered by validation state, confidence, country or a rectangle drawn on the map, and voted on in place without leaving the list.
* [OSDEV-3723](https://opensupplyhub.atlassian.net/browse/OSDEV-3723) - OS Hub staff can turn a site-wide announcement banner on and off and edit its text and links from the Django admin, without a deploy.
* [OSDEV-2219](https://opensupplyhub.atlassian.net/browse/OSDEV-2219) - OS Hub staff can add, rename, reorder and retire the claim form's Affiliations and Certifications/Standards/Regulations options from the Django admin without a code change. Existing claims that recorded "Sustainable Apparel Coalition" now show "Cascale", and claimants who can't find their affiliation or certification get a link to contact support.
* [OSDEV-3660](https://opensupplyhub.atlassian.net/browse/OSDEV-3660) - Selecting a Spotlight partner whose dataset is a zone set (such as WRI Aqueduct water stress) in the Spotlight Partners search filter now returns the production locations whose coordinates fall inside the partner's zones, and the partner's contributor profile lists those same locations under Spotlight, so a zone-set-backed partner behaves like every other Spotlight partner.
* [OSDEV-3743](https://opensupplyhub.atlassian.net/browse/OSDEV-3743) - Searching by a zone-set Spotlight partner (such as WRI Aqueduct water stress) returns its results, result count and map extent as quickly as any other broad search, instead of timing out on large datasets. After OS Hub staff upload new zones for a dataset, search results catch up within a few minutes while location pages show the new zones immediately.
* [OSDEV-2966](https://opensupplyhub.atlassian.net/browse/OSDEV-2966) - Claims Campaigns (behind the `claim_campaigns` switch): brands see which of their invited suppliers have claimed, are pending or haven't started, copy each supplier's claim link or download them all as a CSV. Brands in the `claim_campaign_self_serve` group can create a campaign themselves by picking suppliers from one of their lists. A campaign invites up to 5,000 suppliers: the picker explains the limit, never selects more (from a list or a search), and lets the brand pick a larger list in batches of 5,000 for separate campaigns. The claim form shows a campaign banner when opened from a link to an active campaign, and remembers the code for a week (like claim invite codes) so it survives logging in. Moderators can filter the claims queue by campaign; the Campaign column and filter only show while the switch is on.
* [OSDEV-3744](https://opensupplyhub.atlassian.net/browse/OSDEV-3744) - OS Hub staff can upload a Spotlight zone dataset in whichever shape fits under the file-size cap, dissolved into a few large shapes or split into many small ones, without slowing facility saves or the search recompute: large shapes are stored as small pieces automatically and locations resolve to the same values as before.
* [OSDEV-3340](https://opensupplyhub.atlassian.net/browse/OSDEV-3340) - The Industry Classification search field only suggests categories that have at least one location, so picking a suggestion no longer leads to an empty result list just from the category. When the words typed match only categories without locations, the field says that no locations are classified under a matching category.
* [OSDEV-3659](https://opensupplyhub.atlassian.net/browse/OSDEV-3659) - OS Hub staff can serve a multi-value climate dataset such as WRI Aqueduct water risk as one Spotlight block per production location: link a zone set to an object-type partner field whose schema names the values, upload one GeoJSON file carrying those values per zone, and the location page shows the field's heading once with one line per value, links rendered as links, and a single attribution line, instead of one card per value.
* [OSDEV-3813](https://opensupplyhub.atlassian.net/browse/OSDEV-3813) - OS Hub staff can limit a Spotlight zone dataset to the production locations it is relevant to, from the Django admin Zone sets screen: choose any number of sectors from the full OS Hub list, list product types one per line, and optionally filter by country, facility type, processing type or parent company. With no filters a dataset shows on every location inside its zones, as before. Filters can be changed at any time without re-uploading the zones, and apply to the location page, search and the partner's profile. Product types are not case sensitive, but spaces, hyphens and plurals matter, so `sugar` does not match `sugarcane`. When a zone set is saved, a warning appears if a filter matches no location on OS Hub (for example a misspelled product), without blocking the save.
* [OSDEV-3778](https://opensupplyhub.atlassian.net/browse/OSDEV-3778) - OS Hub staff can mark a Spotlight partner field as beta in the Django admin. Flagged datasets show a "Beta" chip beside their title on the production location page, and the section explains what beta means with a link to send suggestions, so readers know which data is provisional before relying on it. Unflagged fields look exactly as before.
* [OSDEV-3726](https://opensupplyhub.atlassian.net/browse/OSDEV-3726) - Prototype, behind the `enable_list_cleaning_feedback` switch (off by default): after uploading a list, a contributor sees a full-screen review step showing the issues the automated checks found, grouped by type and split into required fixes (personal information, PO Box addresses, missing details), which must be made before the list can be approved, and recommended fixes, with guidance on why each matters and how to fix it; formatting issues that need no input are fixed automatically and can be undone. They can accept, keep, edit or remove rows one at a time, by type or in bulk, or press "Resolve everything" on the Needs review tab to accept every fix and remove every row with a required fix they have not made themselves in one request (rows decided by hand are left alone), see how much of the review is done, download the current list, and submit once within the review window. After that the list goes to a human moderator; if the window lapses first, it goes with whatever they had decided by then (as uploaded if they never opened the review), and the list page says which. Submitting with many required fixes still unmade, or without any changes, asks for confirmation. The list page shows where the submission stands and lets the owner resume the review while the window is open. A short walkthrough opens the first time a user reaches the review, ending on the clock with what the one-hour submission window means; closing it is remembered per user, so later reviews start without it, and "Show me around" in the header brings it back. The checks are now the deployed auto-lists state machine's (formatting rules plus the model's judgment pass, prompt `02`) rather than the local stub rules; the per-type guidance covers the codes it emits (repeated words, a business name in the address, a sector or facility type matched to the supported list, and the moderator-only notes), and when part of the model pass was unavailable the review says which rows show only the formatting checks, and that a human moderator still reviews every row. The waiting screen says the checks usually take under a minute, names the phase it is in (reading the rows, then checking them) and shows an estimated progress bar against that minute. "Resolve everything" also keeps the rows that are only worth a look as uploaded, so one click leaves nothing to review and the readiness bar reaches 100%. Rows that share a name are shown together under that name, each cluster with a "Keep row N, remove the other copies" button and, when there are several names, one button for all of them; nothing is removed automatically, since one name at two addresses may be two sites. Every flag type has the explainer box and a line saying what to do (named advice for each code, otherwise "fix the value so it holds only the <column>, or remove the row"), and the pipeline's moderator notes (a thin address, a name with extra details, a possible misspelling and the rest) now reach the contributor as recommended fixes they can make or dismiss, rather than staying with the moderator. The waiting screen also says that making fixes to the issues makes it more likely the list will be accepted, and that the checks usually take under a minute (in bold).
* [OSDEV-3812](https://opensupplyhub.atlassian.net/browse/OSDEV-3812) - OS Hub staff can load a Spotlight zone dataset that is too large for one upload, such as the whole-world WRI Aqueduct 4.0 layer, as several GeoJSON files into one zone set: upload the first file as usual, then each further file with "Add to the existing zones" selected. The dataset shows as one Spotlight card with one attribution line, every file is checked the same way before it is stored, where two files overlap the earlier upload wins, and adding the same file twice in a row is refused.
* [OSDEV-3398](https://opensupplyhub.atlassian.net/browse/OSDEV-3398) - When a list went through the contributor's list-cleaning review, the ContriBot report moderators get is of the list as the contributor left it, not the original upload, and ContriBot waits until the review window has closed before producing it. The report gains a Cleaning tab, after Summary, showing how the review ended, what the contributor did (fixes accepted, kept or typed over, rows removed, required fixes resolved or left), and every suggestion row by row with its original and suggested value and the decision taken, including the findings kept for moderators only and the formatting fixes applied without asking. Rows the contributor removed stay in the sheet, struck through, so row numbers still match. The Slack notification says how many required fixes were left unresolved and how many suggested fixes were turned down.
* [OSDEV-3836](https://opensupplyhub.atlassian.net/browse/OSDEV-3836) - On a production location's registered record page, the link to the credential file is now labeled "Raw signed credential", and the page states that everything shown above it is from that credential, decoded, so the two are not read as two different records.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
    * `backfill_facility_index --fields zone_set_ids` (one-off fill of the new column for existing rows; wired into `post_deployment` for this release, remove once every environment has deployed). It only writes rows inside some zone, so it is quick while no zone set is loaded.
* [OSDEV-3714](https://opensupplyhub.atlassian.net/browse/OSDEV-3714) - A dump carries the function bodies that were in Production when it was taken, so `DB - Apply Anonymized DB` keeps failing until this migration has run on Production and a dump has been saved after that. The first `DB - Save Anonymized DB` run following this release produces the first restorable dump.
* [OSDEV-1085](https://opensupplyhub.atlassian.net/browse/OSDEV-1085) - If `migrate` fails on `0265_widen_facility_name_and_address` with `canceling statement due to lock timeout`, a long-running query was holding one of the tables. Rerun `post_deployment` promptly: tables already widened are left as they are, and the rest are widened on the rerun. Until it succeeds, the new code is live against 200-character columns, so a cleaned name or address over 200 characters fails to save.
* OSDEV-3726 is a prototype and ships switched off: leave the `enable_list_cleaning_feedback` switch inactive except on Test, where it is on for the OSDEV-3396 evaluation and OSDEV-3872 supplies the configuration below for every environment. Turning it on in another environment needs `LIST_CLEANING_STATE_MACHINE_ARN`, `LIST_CLEANING_RESULTS_BUCKET` (the results bucket name) and `LIST_CLEANING_RESULTS_BUCKET_OWNER` (the account id that owns the results bucket; the Django task role must be allowed to start and describe executions of that state machine and read that bucket); `LIST_CLEANING_RUNNER`, `LIST_CLEANING_AWS_REGION` and `LIST_CLEANING_REVIEW_MINUTES` have defaults. Nothing is required for this release.
* No Terraform or environment variable changes are required. The zone-set recompute reuses the default AWS Batch job definition (`BATCH_JOB_QUEUE_NAME` / `BATCH_JOB_DEF_NAME`) with a command override.


## Release 2.32.0

## Introduction
* Product name: Open Supply Hub
* Release date: October 30, 2026

### Database changes

#### Migrations
* `0247_add_zone_set_and_zone.py` - Creates the `api_zoneset` and `api_zone` tables for the zone ingestor (OSDEV-3551); the zone geometry column gets the default GiST spatial index. Also adds the `enable_zone_sets` waffle switch, created inactive, that gates the zone set providers in the partner field registry so location pages rendered before `migrate` runs in post-deploy never query the new table.
* `0248_identity_record_association.py` - Adds the `IdentityRecordAssociation` model and its history table, storing the link between an OS ID and the Resolver URI of a record published about that location by an external issuer. Holds `resolver_uri`, `record_type`, `issuer`, an optional `registrant_reference`, `origin_source` and `live_from`. No credential content is stored. See [OSDEV-3579](https://opensupplyhub.atlassian.net/browse/OSDEV-3579).
* `0249_identity_record_switches.py` - Creates the `enable_identity_resolver` and `enable_identity_record_registration` waffle switches, inactive, where they are not already present, so the levers are visible in the Django admin of every environment. An absent switch already reads as inactive, so this changes no behavior. See [OSDEV-3579](https://opensupplyhub.atlassian.net/browse/OSDEV-3579).
* `0250_exclude_candidates_from_facility_index.py` - Re-creates the `index_facilities_by(ids)` and `index_facilities()` SQL procedures (last revised in 0171) so that candidate facilities (`api_facility.is_candidate = true`, added in 0237) never get an `api_facilityindex` row: the api_facility insert/update/delete triggers call `index_facilities_by`, so a candidate is skipped on insert, inserted when it graduates (`is_candidate` flips to false), removed when it reverts to a candidate and removed on delete. Also deletes any candidate rows already in `api_facilityindex` (none exist yet: candidate ingest is OSDEV-3244). No schema change. See OSDEV-3243.
* `0251_facility_alias_tombstone.py` - Lets a `FacilityAlias` be a terminal `NOT_A_FACILITY` tombstone instead of a redirect: makes `api_facilityalias.facility_id` nullable, widens `reason` to `varchar(14)` for the new choice, adds the nullable `retired_source`, `retired_external_id` and `retirement_tally` (jsonb) columns, and builds the partial index `api_facilityalias_retired_idx` on `(retired_source, retired_external_id) WHERE retired_external_id IS NOT NULL`; the `api_historicalfacilityalias` history table gets the same column changes. Atomic migration of plain Django operations: `api_facilityalias` is small and every `ALTER` is metadata-only on Postgres, but each takes a brief `ACCESS EXCLUSIVE` lock guarded by a 5s `lock_timeout` so it fails fast instead of queueing behind the logstash sync's long read of this table — if `migrate` fails with a lock timeout, rerun it.
* `0252_facility_candidate_vote.py` - Creates the `api_facilitycandidatevote` table (community existence votes on candidate facilities) and the `api_facilitycandidateretirementrequest` table (the pilot's moderator gate on candidate retirement). Both start empty; nothing on `api_facility` changes. Runs under `SET LOCAL lock_timeout = '5s'` for the whole transaction, including the foreign-key constraints Django adds after the last operation, because each new foreign key briefly locks the referenced `api_facility`/`api_user` tables; atomic, so a timeout rolls back and rerunning `migrate` is the recovery. Depends on `0249_facility_alias_tombstone`. See OSDEV-3245.
* `0253_add_earth_genome_candidates_switch.py` - Creates the `earth_genome_candidates` waffle switch, **inactive**, the kill switch for the Earth Genome candidate pilot (OSDEV-3627). Reversible (the reverse deletes the switch). No schema change.
* `0254_add_isic_taxonomy.py` - Adds the ISIC Rev 4 (`isic_section` … `isic_class`) and Rev 5 (`isic5_section` … `isic5_class`) arrays to `api_facilityindex`, and the `enable_isic_taxonomy` switch, created inactive, which hides ISIC on the site and doubles as a kill switch. As with 0171, the new `api_facilityindex` columns are selected by every location query, so search and profiles can fail between the new image going live and this migration finishing. Adds the `index_isic_*` SQL functions, which read only the `isic_4` / `isic_5` ExtendedFields visible on a location (an approved claim's, or an active match's from an active source, as for processing type). Re-creates `index_facilities_by` / `index_facilities` from 0250 (candidates stay excluded), `perform_extended_field_indexing` from 0131, and the list item, match and source (0235) and claim (0236) indexing procedures, each with the eight ISIC columns. The re-created procedures aggregate `extended_fields` in ExtendedField id order (it was unordered, so multi-value embed download columns could flip). Runs under a 5s `lock_timeout`; the reverse restores every prior definition. See [OSDEV-3340](https://opensupplyhub.atlassian.net/browse/OSDEV-3340).
* `0255_index_isic_search.py` - Builds one multicolumn GIN index per revision, `api_facilityindex_isic_gin` and `api_facilityindex_isic5_gin`, `CONCURRENTLY` (non-atomic, as 0233), so `api_facilityindex` stays writable while they build; an invalid index left by an interrupted build is dropped first. See [OSDEV-3340](https://opensupplyhub.atlassian.net/browse/OSDEV-3340).
* `0256_isic_crosswalk.py` - Creates the `api_isiccrosswalkentry` table, seeded from `api/isic_taxonomy/data/os_hub_to_isic4_crosswalk.csv` (the OS Hub Facility Type / Processing Type to ISIC Rev 4 crosswalk). Adds the `isic_mapped_section`, `isic_mapped_division`, `isic_mapped_group` and `isic_mapped_class` arrays to `api_facilityindex`, the `isic_mapped_entries()` / `isic_mapped_codes()` SQL functions, and `BEFORE INSERT` / `BEFORE UPDATE OF facility_type, processing_type` triggers on `api_facilityindex` that fill them, so every procedure that rewrites those columns refreshes them. Existing rows are filled by the post-deploy backfill, not the migration. Runs under a 5s `lock_timeout`. See [OSDEV-3382](https://opensupplyhub.atlassian.net/browse/OSDEV-3382).
* `0257_index_isic_mapped_search.py` - Builds `api_facilityindex_isic_mapped_gin` on the four mapped arrays `CONCURRENTLY`, as 0255. See [OSDEV-3382](https://opensupplyhub.atlassian.net/browse/OSDEV-3382).
* `0258_facility_claim_isic.py` - Adds nullable `isic_4` and `isic_5` JSON fields to `api_facilityclaim` and its history table. See [OSDEV-2974](https://opensupplyhub.atlassian.net/browse/OSDEV-2974).
* `0259_facility_claim_invite.py` - Creates the `api_facilityclaiminvite` table, adds the nullable `claim_invite` foreign key to `api_facilityclaim` and its history table, and creates the `claim_invite` waffle switch, **inactive**. See OSDEV-3649.
* `0260_isic_sector_crosswalk.py` - Adds the Sector part of the OS Hub to ISIC Rev 4 crosswalk: a `sector` column on `api_isiccrosswalkentry` (`facility_type` may now be blank, since a row names either a sector or a facility type), seeded from `api/isic_taxonomy/data/os_hub_sector_to_isic4_crosswalk.csv`. Replaces `isic_mapped_entries()` / `isic_mapped_codes()` with versions that also take the location's sectors, and the update trigger from 0256 now also fires on `UPDATE OF sector`. A sector's value is added alongside the location's Facility Type / Processing Type values; neither takes precedence over the other. Existing rows are filled by the post-deploy `isic_4_mapped` backfill, which now also covers locations that have only a sector. Runs under a 5s `lock_timeout`. See [OSDEV-3382](https://opensupplyhub.atlassian.net/browse/OSDEV-3382).

#### Schema changes
* [OSDEV-3245](https://opensupplyhub.atlassian.net/browse/OSDEV-3245) - New model `FacilityCandidateVote` (`api_facilitycandidatevote`): `facility` FK to `Facility` (CASCADE: retirement copies the final tally onto the tombstone first), `user` FK to `User` (CASCADE), `vote` (`confirmed` / `not_a_facility`), `created_at`, `updated_at`, with a unique constraint on `(facility, user)` so an account holds exactly one vote per candidate and a changed vote updates that row in place (design decision D4; no reason or documentation fields). New model `FacilityCandidateRetirementRequest` (`api_facilitycandidateretirementrequest`): one-to-one `facility` (CASCADE), `tally` JSON, `created_at`, `updated_at`; a row exists exactly while a candidate at consensus-no awaits a moderator. The validation state itself is not stored anywhere: it is derived from the live tally (design decision D6).
* [OSDEV-3246](https://opensupplyhub.atlassian.net/browse/OSDEV-3246) - `FacilityAlias` can now be a tombstone as well as a redirect. `facility` is nullable and `reason` gains `NOT_A_FACILITY`: such a row records that its `os_id` was retired because the community determined the candidate is not a facility, and points nowhere. The tombstone carries what must outlive the hard-deleted `Facility` row (design decision D5): `retired_source` and `retired_external_id` (the detection key copied from `Facility.source`/`external_id`, indexed so the Earth Genome ingest in OSDEV-3244 can refuse to re-create a rejected detection) and `retirement_tally` (the final vote counts plus `retired_at` and `retired_by`, for audit and the feedback export). Existing `MERGE`/`DELETE` rows are unchanged; nothing writes tombstones yet except the new retirement service.
* [OSDEV-3551](https://opensupplyhub.atlassian.net/browse/OSDEV-3551) - New `ZoneSet` model (`name`, `description`, `partner_field` one-to-one to `PartnerField` with `PROTECT`, `value_property`, `active`, timestamps) and `Zone` model (`zone_set` foreign key, `feature_index`, `geom` MultiPolygon in EPSG:4326, `value` JSON, `created_at`).
* [OSDEV-3579](https://opensupplyhub.atlassian.net/browse/OSDEV-3579) - New `api_identityrecordassociation` table, plus its `simple_history` companion. A unique constraint on (`os_id`, `resolver_uri`) stops the same resolver being registered twice against one identifier. Restricting an identifier to a single *live* resolver is enforced in the registration endpoint rather than by the database, deliberately: issuers beyond RBA are still an open question, and a database constraint would foreclose that decision.
* [OSDEV-3649](https://opensupplyhub.atlassian.net/browse/OSDEV-3649) - New model `FacilityClaimInvite` (`api_facilityclaiminvite`), one row per invite to claim a production location sent from its profile: `uuid` (the code carried in the claim link), `facility` (CASCADE), `sent_by_user`, `recipient_email`, an optional plain-text `note` (up to 500 characters) and `created_at`. `FacilityClaim` gains a nullable `claim_invite` foreign key (SET_NULL), set when a claim is submitted from an invite link, so the claims each invite produced can be counted.
* [OSDEV-3340](https://opensupplyhub.atlassian.net/browse/OSDEV-3340) - New ISIC Rev 4 and Rev 5 array columns and GIN indexes on `api_facilityindex`.
* [OSDEV-3382](https://opensupplyhub.atlassian.net/browse/OSDEV-3382) - New `api_isiccrosswalkentry` table (Facility Type / Processing Type and Sector rows), and four `isic_mapped_*` array columns with a GIN index on `api_facilityindex`. Mapped codes are kept apart from the contributor-submitted `isic_*` columns; no `api_extendedfield` rows are written and Facility Type, Processing Type and Sector values are unchanged.
* [OSDEV-2974](https://opensupplyhub.atlassian.net/browse/OSDEV-2974) - New `isic_4` and `isic_5` columns on `api_facilityclaim`.

### Architecture/Environment changes
* [OSDEV-3588](https://opensupplyhub.atlassian.net/browse/OSDEV-3588) - The anonymized database restore (`DB - Apply Anonymized DB` and the `restore_database` job of `Deploy to AWS`) now runs as a one-off Fargate task inside the target environment's VPC instead of through the bastion's SSM port forward, which was too slow for the multi-GB dump. New `deployment/terraform/database_restore.tf` (enabled for Test and Preprod with `database_restore_enabled`) adds the task definition, its ECR repository (`database-restore` image, built for Test and Preprod), log group, task role and security group. The restore jobs run on `ubuntu-latest` and stream the task log through `deployment/run_restore_task`. `do_restore.sh` connects to RDS directly and restores with `pg_restore -j 8`.
* [OSDEV-3609](https://opensupplyhub.atlassian.net/browse/OSDEV-3609) - Resolved the Vanta vulnerability findings on the `opensupplyhub-database-restore-*` ECR repositories. The `database-restore` image (`src/anon-tools/Dockerfile.restore`) was built on `postgis/postgis:16-3.4-alpine`, a tag that is no longer rebuilt and is based on Alpine 3.20, which reached end of life in April 2026. It now builds on `alpine:3.24` with only `postgresql16-client` and `aws-cli`, since the task connects to RDS and never runs a local server. This removes the `gosu` binary (the Go 1.18.2 stdlib, `golang.org/x/sys` and `moby/sys/user` findings) and the PostgreSQL server and PostGIS libraries (`libxml2`, `libxslt`, `icu`, `libpng`, `lcms2`, `libarchive`, `curl`), and takes `busybox` and `musl` from Alpine 3.24 with their fixes. The client stays on PostgreSQL 16 to match RDS and the `pg_dump` that creates the dump. Unused build arguments and `POSTGRES_*` variables were also removed.
* [OSDEV-3243](https://opensupplyhub.atlassian.net/browse/OSDEV-3243) - Logstash: `src/logstash/sql/sync_production_locations.sql` adds `AND NOT af.is_candidate` to its driving `WHERE` clause, so candidate facilities never produce a document in the `production-locations` OpenSearch index (`/api/v1/production-locations/`); `sync_moderation_events.sql` does not read `api_facility` and is unchanged. Candidates have no OpenSearch document, so the `post_delete` signal that removes a location's document will log a `not_found` data-inconsistency error when a candidate is hard-deleted; the retirement flow (OSDEV-3246) should skip that call for candidates. Dedupe-hub: the SQLAlchemy `Facility` model gains the five candidate columns (`is_candidate`, `polygon`, `confidence`, `external_id`, `source`) with the Django model's types and defaults, so facilities dedupe-hub creates for unmatched list items are written explicitly as non-candidates, and every match-target query excludes `is_candidate = true` rows: the gazetteer's canonical set and its incremental facility/match index (`gazetteer_data_fetcher.get_canonical_items`, `GazetteerCache`), the post-match `facility_exists` guard that drops stale Dedupe results, and the exact matcher's list-item lookup (joined to `api_facility`, so a candidate's empty-name synthetic list item cannot exact-match an upload with an empty name and address). Matching is one-directional: a candidate is never proposed as a match for a contributor upload and dedupe-hub never creates a `FacilityMatch` to a candidate. No new environment variables; both the logstash image and the dedupe-hub image must be redeployed with this release for the exclusions to take effect.
* [OSDEV-3245](https://opensupplyhub.atlassian.net/browse/OSDEV-3245) - Four new optional Django settings, read from the environment with pilot defaults so nothing needs to be set to deploy (added commented-out to `.env.sample`; the numeric values are placeholders pending Product sign-off, see "Remaining open knobs" in `doc/prototypes/earth-genome/option3-design-decisions.md`): `CANDIDATE_VOTE_THRESHOLD` (default `3`, minimum total votes before a candidate leaves `unverified`), `CANDIDATE_CONFIRM_MARGIN` (default `0.6`) and `CANDIDATE_RETIRE_MARGIN` (default `0.75`, deliberately higher because retiring is irreversible), each the minimum share of the total that side needs for consensus, and `CANDIDATE_AUTO_RETIRE` (default `False`: consensus-no opens a moderator request instead of deleting; `True`/`1`/`yes` retires on the spot). They are not yet wired through Terraform task definitions; do that when Product picks the production values.
* [OSDEV-2138](https://opensupplyhub.atlassian.net/browse/OSDEV-2138) - Added infrastructure-level rate limiting for the API to the CloudFront WAF web ACL (`deployment/terraform/waf.tf`), so abusive traffic is stopped before it reaches Django. Two rate-based rules count `/api/` requests per source IP: `ApiRateLimitPerIp` (all requests) and `ApiRateLimitAnonPerIp` (requests without an `Authorization: Token ...` header, i.e. the web client path used by scripts and scrapers). This also covers the `/api/` endpoints that Django does not throttle. When blocking, the rules return `429` with `{"detail": "Request was throttled."}`, the same response Django gives. New Terraform variables: `waf_rate_limit_enabled`, `waf_rate_limit_action` (`count` or `block`), `waf_api_rate_limit_per_ip`, `waf_api_anon_rate_limit_per_ip`, `waf_rate_limit_evaluation_window_sec`, and `waf_rate_limit_exempt_ips` / `waf_rate_limit_exempt_ips_secret_name` for IPs that skip both rules. Enabled in all environments in `count` mode, to be switched to `block` after reviewing the counted requests.
* [OSDEV-3248](https://opensupplyhub.atlassian.net/browse/OSDEV-3248) - New environment variable `EARTH_GENOME_CONTRIBUTOR_ID` for the Django app: the integer id of the `api_contributor` row (the Contributor named "Earth Genome" that the candidate ingest writes under) that is allowed to create candidate production locations. It is read into the `EARTH_GENOME_CONTRIBUTOR_ID` Django setting (`None` when unset or blank, which disables candidate creation for everyone). A blank or non-numeric value also resolves to `None`, with a warning in the log, so a typo cannot stop the service from booting. It is declared in `docker-compose.yml` (blank for local development), `.env.sample`, and in all three ECS/Batch container definitions that run Django code, `deployment/terraform/task-definitions/app.json`, `task-definitions/app_cli.json` (management commands via `deployment/run_cli_task` and the AppCLI step function) and `job-definitions/db_sync.json` (RBA database sync), through the new Terraform variable `earth_genome_contributor_id` (string, default `""`). **Set it per environment in `deployment/environments/terraform-<env>.tfvars` after the Earth Genome contributor exists in that environment and before the candidate ingest (OSDEV-3244) first runs**; until then the ingest is refused, which is the intended fail-closed behaviour. Contributor ids differ per database, so the RBA environment needs its own value (the id of the Earth Genome contributor row in the RBA database, not the OS Hub one).
* [OSDEV-3244](https://opensupplyhub.atlassian.net/browse/OSDEV-3244) - Two new optional Django settings read from environment variables of the same name, both added to `.env.sample`: `CANDIDATE_SUGGESTION_RADIUS_M` (default `500`), the radius in metres within which confirmed facilities are suggested as possible existing records for a candidate, and `CANDIDATE_SUGGESTION_LIMIT` (default `5`), the maximum number of suggestions returned. Neither needs a Terraform change; leave them unset to keep the defaults.
* [OSDEV-3244](https://opensupplyhub.atlassian.net/browse/OSDEV-3244) - Three new optional environment variables let the candidate ingest pull detections straight from the Earth Index API (the service that hosts Earth Genome's deep searches) instead of a hand-made file: `EARTH_INDEX_API_KEY` (an Earth Index API key, sent as a bearer token; unset means the command can only read `--file` input), `EARTH_INDEX_PROJECT_ID` (the Earth Index project `--project` uses when given no value) and `EARTH_INDEX_API_URL` (default `https://api.earthindex.ai`). They are read into Django settings of the same name, listed in `.env.sample`, and reach the **CLI task only** (`task-definitions/app_cli.json`, where management commands run) through the new Terraform variables `earth_index_api_url`, `earth_index_api_key` (sensitive, default `""`) and `earth_index_project_id`, passed as plain container environment values the way `hubspot_api_key` is, so an environment without a key still registers its task definition. **Set `earth_index_api_key` and `earth_index_project_id` in `deployment/environments/terraform-<env>.tfvars` (the key from the environment's secret store, never committed) before running `ingest_satellite_detections --project` there.** The web and Batch containers do not get them: nothing outside the ingest command talks to Earth Index. The CLI task also gets `AWS_S3_EXPECTED_BUCKET_OWNER`, set by Terraform to the deploying AWS account id: when present, the `--file s3://...` download passes it as `ExpectedBucketOwner`, so a bucket name that another account has taken over is refused instead of read (SonarCloud S6303); unset locally, where MinIO has no account id.
* [OSDEV-3647](https://opensupplyhub.atlassian.net/browse/OSDEV-3647) - Convert plaintext environment variables into secret values, storing EARTH_INDEX_API_KEY, EARTH_INDEX_PROJECT_ID, and EARTH_GENOME_CONTRIBUTOR_ID as secret values using AWS.
* [OSDEV-3607](https://opensupplyhub.atlassian.net/browse/OSDEV-3607) - Adds CloudFront ordered cache behaviors routing `/osid/*` and `/.well-known/*` to the application load balancer rather than the S3 origin, with caching disabled. Without this the edge rewrites the extensionless resolver paths to `/index.html` and the resolver is unreachable in a deployed environment.
* [OSDEV-3587](https://opensupplyhub.atlassian.net/browse/OSDEV-3587) - Adds CloudWatch metric filters and alarms for resolver server errors and for throttled resolver requests, with the throttling threshold configurable.

### Bugfix
* [OSDEV-3737](https://opensupplyhub.atlassian.net/browse/OSDEV-3737) - Fixed the claim form losing submissions after a validation error. `useClaimFormSubmission` only cleared its submitting flag on success, so after a failed submit, editing any field (which clears the server error) was mistaken for a successful submission: the form reset and showed the "Thank you for submitting your claim request!" dialog although no claim was created. The flag is now cleared whenever a request finishes, and the dialog shows only when the request succeeded; after an error the claimant keeps their data and must submit again. In the same flow, ISIC values were sent as their titles (e.g. "Manufacture of wearing apparel, except fur apparel") instead of their codes (`class:1410`), so every claim with an ISIC value was rejected by the API's 20-character limit or ISIC code check; the claim form now sends the codes. The form also now checks the API's limits of 15 ISIC codes per revision and 200 characters for the claimant's name and job title before submitting, so these errors show next to the field instead of after Submit.
* [OSDEV-3740](https://opensupplyhub.atlassian.net/browse/OSDEV-3740) - Fixed editing a pending claim with ISIC values. The pending-claim edit page shares the claim form's profile step, so it shows the ISIC picker, but it sent the picker's option objects instead of their codes, and the API rejected every save that included an ISIC value with "Not a valid string." The page now sends the codes (e.g. `class:1410`), and an empty list when every value is removed, which clears the stored values. `GET /api/facility-claims/{id}/pending/` now returns `isic_4` and `isic_5`, so the picker shows the values a claim already holds; before, it always opened empty. An empty ISIC list is stored as null, so saving a claim without ISIC values no longer counts as a change.
* [OSDEV-3588](https://opensupplyhub.atlassian.net/browse/OSDEV-3588) - Cancelling or failing a DB or `clear_opensearch` workflow no longer leaves the SSM session active or the container or restore task running: `if: always()` steps now clean up, and `ssm_tunnel.sh stop` terminates the session in AWS. The S3 copies in the anon-tools scripts no longer print transfer progress, and the Session Manager plugin download enforces HTTPS.
* [OSDEV-3603](https://opensupplyhub.atlassian.net/browse/OSDEV-3603) - Added `scripts/set_logstash_last_run.sh` and the `doc/ops/logstash_last_run_runbook.md` runbook as a workaround for the Logstash `production_locations` pipeline staying at `sql_last_value` `1970-01-01` on AWS, which makes every run re-read all facilities. The script stops the Logstash ECS service, rewrites `production_locations_jdbc_last_run` on the Logstash EFS through the bastion (SSM Run Command, keeping a `.bak` copy) and starts Logstash again. The runbook covers querying the `production-locations` OpenSearch index through the SSM tunnel and bumping `api_facility.updated_at` so facilities missing from the index are re-indexed. No deployed code or infrastructure changes.
* [OSDEV-2139](https://opensupplyhub.atlassian.net/browse/OSDEV-2139) - Closed facility download limit bypasses. The limit was checked only on page 1 and charged only on the last page, so requesting other pages directly (e.g. `page=2` from Postman) or never requesting the last page skipped the limit, and `embed=1` or anonymous requests skipped it entirely. The full result set is now checked and charged on page 1 under a row lock, and later pages can only be fetched within that paid session.
* [OSDEV-3625](https://opensupplyhub.atlassian.net/browse/OSDEV-3625) - Fixed the `bastion<Project><Env>SsmUserAccess` policy denying every SSM session on the bastion: its `StartSession` statement checked `ssm:SessionDocumentAccessCheck` with `Bool`, which treats the usually missing key as false, so it now uses `BoolIfExists`. The same fix is applied to `bastion<Project><Env>SsmCiAccess`.
* [OSDEV-3643](https://opensupplyhub.atlassian.net/browse/OSDEV-3643) - Fixed ContriBot timing out on large facility lists, which left them with no `~PROCESSED` report and, because the notify step never ran, no Contributor List Approval Queue card at all. Two quadratic paths were responsible: `check_name_address_duplicates` scored every row pair in an interpreted Python loop and now builds the same `token_set_ratio` matrix in C via `rapidfuzz.process.cdist` in bounded blocks, and `_get_height_for_row` re-materialised every cell in the sheet on each of its four per-row call sites and is now passed the already-walked rows. On the real 4,992-row list 9724 this takes the run from 623s to 227s with identical findings.
* [OSDEV-3645](https://opensupplyhub.atlassian.net/browse/OSDEV-3645) - Fixed a single control character in contributor data aborting an entire ContriBot upload: characters such as U+0002 are legal in a CSV but openpyxl refuses to write them, so the list produced no report and no approval-queue card. `_csv_to_xlsx` now strips `openpyxl.cell.cell.ILLEGAL_CHARACTERS_RE` before escaping a leading `=`, so a value that only becomes formula-shaped once the control character is removed is still written as text. This covers the CSV branch only; a native `.xlsx` upload is copied verbatim and may still raise when the report workbook is written.
* [OSDEV-3605](https://opensupplyhub.atlassian.net/browse/OSDEV-3605) - Allowed partner field values submitted while a field is inactive to be stored in the back end, only going live once the partner field is marked as active. Previously, only active partner fields would be accepted via API - the permission processor rejected a submission that included an inactive field name even when the contributor was assigned to it, the field-type processor skipped inactive fields when building the cleaned payload, and `create_partner_extendedfields_for_single_item` used the active-only `partner_fields` manager when writing `api_extendedfield` rows at approval time. All three processes now use `all_partner_fields` (an unfiltered manager), so a contributor with the needed permissions who submits a valid partner field submission may submit for an inactive field, the value passes through cleaning and is written on approval. The display filter (`field.active` in the facility details serializer) is unchanged: inactive field values are stored but not shown until the field is activated, at which point the data appears without requiring resubmission. `GET /api/partner-fields/` now accepts `?include_inactive=true` (superusers only; non-superusers receive 403). Without the parameter, or with any value other than `true`, the endpoint continues to return only active fields. Staff can now also assign inactive partner fields to contributors in the Django admin (previously the inline listed only active fields).
* [OSDEV-3652](https://opensupplyhub.atlassian.net/browse/OSDEV-3652) - `POST /api/facility-lists/` rejects a file that is not a `.csv` or `.xlsx` with a 400, instead of accepting it and failing later in the parse job. No facility list, source, or submission confirmation email is created for an upload with an unsupported filename extension, and the upload form shows the same message without a round trip. The supported extensions and the rejection message moved to `contricleaner/constants.py`, read by both the endpoint and the parser.

### Code/API Changes
* [OSDEV-2139](https://opensupplyhub.atlassian.net/browse/OSDEV-2139) - `GET /api/facilities-downloads/` now opens a download session on page 1 and returns its `download_id` in the `next`/`previous` links. Pages after the first require that `download_id` and the same filters and `pageSize` (otherwise `400`); `pageSize` is clamped to 1–250. Non-embed downloads require a logged-in user (`401` otherwise), and `embed=1` is only honoured for exactly one contributor with an embedded map enabled, with results restricted to that contributor. Sessions are kept in the new `facility_downloads` memcached cache alias. The web client follows `next` links, so it needs no changes. Retrying page 1 for the same query within 30 minutes of the charge (e.g. after an aborted download) reuses the live session instead of charging again, as long as the result count is unchanged.
* [OSDEV-3551](https://opensupplyhub.atlassian.net/browse/OSDEV-3551) - Zone ingestor for polygon-based Spotlight datasets (the enabling build for the Cohort 3 climate datasets such as Aqueduct water stress and LHASA landslide susceptibility). A new **Zone sets** Django admin accepts a GeoJSON FeatureCollection and saves one `Zone` per feature, keeping each feature's geometry and properties (unlike the Polygon admin, which dissolves features into one boundary); the admin names the feature property that supplies each zone's value, and features missing it are rejected with a count. Uploads reuse the existing GeoJSON validation (WGS 84 only, longitude/latitude bounds, valid geometry, 10 MB cap) via a new `parse_feature_collection_polygons` helper, and a re-upload replaces a set's zones atomically so the old zones keep serving until the new file has fully validated. A new config-driven `ZoneSetProvider` is instantiated by the system partner field registry for every active zone set that has a partner field linked, resolving the covering zone at request time with a PostGIS `geom__covers` query (a location exactly on a zone edge still resolves; lowest `feature_index` wins when zones overlap or share an edge) and emitting the zone's label as a string partner field value. The zone set providers sit behind the new `enable_zone_sets` switch (created inactive) and the registry skips the `ZoneSet` query entirely while it is off, so turn it on after the release to serve them; a location outside every zone gets no value and, unlike the hard-wired providers, no warning log line. System providers now look up their partner field and contributor once per instance (the registry hands out fresh instances per request), so serializing many locations costs one query per location per provider instead of three. The admin only lets a set feed a `string`-typed partner field that no built-in provider already serves, and lists inactive partner fields too, so a set can be staged against a field before it is switched on and still edited or retired after its field is deactivated. Values appear in the existing `partner_fields` of the facility details endpoint and of `GET /api/v1/production-locations/{os_id}/` with no front-end change and no reindex; a location in no zone gets no field. The field's title, attribution and source link are the linked `PartnerField`'s `label`, `source_by` and `base_url`/`display_text`. A read-only **Zones** admin lists what an upload produced.
* [OSDEV-3380](https://opensupplyhub.atlassian.net/browse/OSDEV-3380) - `Facility.objects` now excludes candidate rows (`is_candidate=True`) by default; `Facility.including_candidates` is the explicit opt-in manager that returns every row. `Facility.objects` stays the model's `_default_manager`, so `get_object_or_404`, the Django admin changelist, `dumpdata` and DRF's auto-generated `ModelSerializer` FK fields all hide candidates without further changes. `_base_manager` is left as Django's plain `Manager` on purpose: forward FK access (`claim.facility`), reverse one-to-one access (`list_item.created_facility`), `refresh_from_db()` and the UPDATE issued by `save()` still reach a candidate, so nothing that already holds a candidate breaks. Filters that JOIN to `Facility` from another model (`FacilityClaim.objects.filter(facility__name=...)`) never apply the target model's manager and therefore still include candidates; code that must exclude them filters `facility__is_candidate=False` itself. Form-level validation (`validate_unique()`, ModelForm and admin FK fields) also runs through `_default_manager`, so it cannot see candidates; the database constraints still hold. OS ID generation in `Facility.save()` now checks collisions against `including_candidates`, since candidates hold OS IDs too. Every one of these traversal rules is pinned by `api/tests/test_facility_default_manager.py`. No schema change and no migration. Nothing creates candidates yet (ingest is OSDEV-3244); the remaining ORM audit, `FacilityIndex`/download surfaces and admin follow in OSDEV-3376, OSDEV-3378 and OSDEV-3379.
* [OSDEV-3248](https://opensupplyhub.atlassian.net/browse/OSDEV-3248) - Pilot guardrail: only the designated Earth Genome contributor may create candidate or nameless production locations. The database accepts an empty string for `Facility.name` and `Facility.address` (the candidate sentinel chosen for the Earth Genome pilot), so until now any direct `Facility.objects.create()` could write a nameless row. `Facility.save()` now checks every insert that has `is_candidate=True`, an empty (or whitespace-only) name or an empty address and requires `created_from.source.contributor_id` to equal the new `EARTH_GENOME_CONTRIBUTOR_ID` setting; a missing `created_from`, source or contributor is rejected rather than trusted, and while the setting is unset nobody may create such rows. The check raises `api.services.candidate_guard.CandidateCreationNotAllowed`, a `PermissionDenied` subclass that Django and DRF already map to a 403 carrying the reason. Named non-candidate facilities are never checked, and updates to an existing candidate are not re-checked. Contributor uploads are unchanged and still rejected earlier, at the API boundary: a blank name fails ContriCleaner for list uploads and the legacy `POST /api/facilities/` (`name cannot consist solely of punctuation or whitespace.`) and fails the v1 schema serializer for SLC / `POST /api/v1/production-locations/` (`This field may not be blank.`); `api/tests/test_candidate_pilot_guardrails.py` pins each of these. dedupe-hub inserts `api_facility` through its own SQLAlchemy model outside the Django ORM, but only for ContriCleaner-validated list items, so it cannot produce a nameless row. The helper `is_earth_genome_contributor()` is what the ingest pipeline (OSDEV-3244) should use to pick its contributor. The one sanctioned bypass is the context manager `candidate_guard.suspended()` (thread/task scoped), which the RBA `sync_databases` command wraps around each row insert: the sync replays rows the source instance already validated, and RBA's own setting must not reject them and block the post-sync promotion reassert. No schema change and no migration.
* [OSDEV-3243](https://opensupplyhub.atlassian.net/browse/OSDEV-3243) - Candidate facilities (Earth Genome satellite detections, `is_candidate = true`) are excluded from the pipelines that read `api_facility` outside the Django ORM. `api_facilityindex` no longer contains candidate rows (migration 0248), which keeps them out of every surface served from that table — the facility search and map (`/api/facilities/`), the CSV/XLSX downloads service, the vector tiles, the facilities-within-polygon lookup and the processing-type typeahead counts — without each reader needing its own filter. The per-table `perform_*_indexing` procedures and the `backfill_facility_index` command only update existing index rows, so they remain no-ops for candidates. A candidate that graduates to a confirmed facility is indexed by the same trigger on the update that flips the flag. The `post_delete` signal that removes a facility's `production-locations` document now skips candidates, which never have one; previously the missing document raised `NotFoundError` and aborted the delete. No API contract changes.
* [OSDEV-3246](https://opensupplyhub.atlassian.net/browse/OSDEV-3246) - OS ID retirement flow for Earth Genome candidates with a `NOT_A_FACILITY` tombstone (design decision D3, builds on OSDEV-3380). New service `api/services/candidate_retirement.py`: `retire_candidate(facility, tally, retired_by=None)` refuses with `NotACandidateError` unless `facility.is_candidate` is true, and otherwise, in one transaction, deletes the candidate's synthetic `FacilityMatch` -> `FacilityListItem` -> `Source` graph in PROTECT-safe order, writes the tombstone alias (`os_id` = the candidate's OS ID, `facility=None`, detection key and tally copied onto it) and hard-deletes the `Facility` row; the existing index trigger drops the `api_facilityindex` row and the OpenSearch `post_delete` signal removes the search document. That signal now tolerates a document that does not exist (opensearch-py raises `NotFoundError` on a 404 rather than returning `result='not_found'`): for a candidate, which may never have been indexed, it logs and continues instead of aborting the deleting transaction; for a confirmed facility it keeps reporting the inconsistency to Rollbar. `is_retired_detection(source, external_id)` is the lookup ingest (OSDEV-3244) calls before creating a candidate. The vote model that decides when to call `retire_candidate` is OSDEV-3245; nothing triggers retirement yet. Retired OS IDs answer **410 Gone** with `{"detail": "This OS ID was retired: the community determined it is not a facility.", "os_id": ..., "retired_at": ...}` on `GET /api/facilities/{os_id}/` (where a redirect alias still 302s) and on `GET /api/v1/production-locations/{os_id}/` (an OpenSearch miss is followed by one primary-key lookup on `api_facilityalias`, so the 404 path costs one cheap query more; unknown OS IDs still 404). Searching `/api/facilities/?q=<retired os id>` (or `id=`) matches nothing instead of redirecting. The logstash `historical_os_id` aggregation in `sync_production_locations.sql` excludes `NOT_A_FACILITY` aliases explicitly (they have no target facility, so the `facility_id = af.id` join already dropped them; the filter makes the intent visible). The `FacilityAlias` admin renders tombstones (all fields read-only, filter by reason, search by OS ID or external id).
* [OSDEV-3245](https://opensupplyhub.atlassian.net/browse/OSDEV-3245) - Candidate validation votes, the write API and the derived state (Earth Genome Phase 1, design decisions D4 and D6). `POST /api/v1/production-locations/{os_id}/candidate-votes/` (registered accounts with a confirmed email, `IsRegisteredAndConfirmed`, the same bar as the other v1 write actions; rate limited by the per-user `data_upload` throttle) takes `{"vote": "confirmed"|"not_a_facility"}` and records or changes the caller's single vote on that candidate (201 on first vote, 200 on a change; the change-in-place behavior is the implemented reading of the ticket's "TBD confirm with Product"). It answers 401 unauthenticated and 403 for an account whose email is not confirmed (no row written either way), 400 for any other `vote` value, 404 for an unknown OS ID or one that is not a candidate and 410 for a retired OS ID (the NOT_A_FACILITY tombstone body from OSDEV-3246); voting never closes while the candidate row exists. `GET` on the same path is open and returns the same body: `{"os_id", "your_vote" (the caller's vote, `null` when anonymous or not yet voted), "tally": {"confirmed", "not_a_facility"}, "state"}`. The state is derived from the live tally by `api/services/candidate_validation.py` (`tally()`, pure `derive_state()`), never stored: `unverified` below `CANDIDATE_VOTE_THRESHOLD` total votes; `confirmed` when the confirmed share is at least `CANDIDATE_CONFIRM_MARGIN`, a label rather than a verdict: voting stays open, every vote is stored, and later votes can move the candidate back to `disputed`; `disputed` when the threshold is reached without consensus, a visible open state that keeps accepting votes; and consensus-no (not-a-facility share at least `CANDIDATE_RETIRE_MARGIN`) retires the candidate. Retirement is moderator-gated during the pilot: with `CANDIDATE_AUTO_RETIRE` off (default) the vote that reaches consensus-no deletes nothing, opens or refreshes the candidate's single `FacilityCandidateRetirementRequest` (idempotent: one per candidate; a later vote that breaks the consensus deletes it again) and the API reports `"state": "retirement_pending"`; with it on, the vote calls `retire_candidate` (hard delete + tombstone, OSDEV-3246) with the final tally and the voter as `retired_by`, and the API reports `"state": "retired"`. Moderators execute the gate through the new `GET /api/v1/candidate-retirement-requests/` (open requests, oldest first: `{id, os_id, tally, created_at, updated_at}`) and `POST /api/v1/candidate-retirement-requests/{id}/approve/` (superusers only, the same `IsSuperuser` permission as the moderation-events actions), which re-checks under the candidate's row lock that the request is still open and that the live tally still reaches consensus-no (404 and 409 otherwise; a 409 closes the request without deleting anything), then retires the candidate with the live tally and credits the moderator; the request and the votes cascade away with the facility row, and the tombstone keeps the tally, `retired_by` and `retired_at`. A dedicated request model was chosen over a new `ModerationEvent` request type because that model needs a contributor, is indexed into OpenSearch for the moderation dashboard and feeds the external auto-approval automation while PENDING. Both new models are listed read-only in the Django admin. Concurrent votes on the same candidate serialize on a row lock so the retirement decision is made on a consistent tally. Nothing in the React app calls these endpoints yet.
* [OSDEV-3244](https://opensupplyhub.atlassian.net/browse/OSDEV-3244) - New management command `ingest_satellite_detections` turns Earth Genome satellite detections into candidate facilities. Its primary input is the Earth Index API: `--project [<project id>]` (the id defaults to `EARTH_INDEX_PROJECT_ID`) looks the project up with `GET /v1/projects/{id}`, takes every deep search whose status is `success` (oldest first; `--layer <layer id>` narrows that to one layer and `--deep-search <id>`, repeatable, names them explicitly and skips the lookup) and streams `GET /v1/projects/{id}/export?format=geojson&include_deep_search_results=true&deep_search_ids=...` to a temporary file, which is then parsed exactly like a `--file` export; the new module `api/services/earth_index.py` holds that client (bearer-token auth, timeouts, no key in any message), and every HTTP or API error becomes a `CommandError` with the status and the API's `Detail`. Earth Index export features are `deep_search_result` features carrying `properties.id` (the detection id, used as `external_id`), `properties.confidence`, `deepSearchId`, `layerId`, `projectId` and `mgrs_id`; the deep search id is recorded as the detection's `eg_model_version` (one deep search is one trained model run), the full properties land in `raw_json`, and features of any other `featureType` (the project area, labelled points) are skipped and counted as `skipped_not_detection`. New `--facility-type <name>` records a facility type on detections that do not carry one (Earth Index exports do not), which picks the sector of the synthetic list item (`poultry` maps to `Animal Production`); when pulling from the API it defaults to the project's `targetLabel`. Alternatively it accepts `--file` as either a GeoJSON `FeatureCollection` as exported by Earth Index / Earth Genome (`properties.id`, `properties.confidence`, a `Polygon` geometry; features with a `null` geometry are skipped and counted) or the prototype JSON list format (`eg_id`, `polygon`, `centroid_lat`/`centroid_lng`, `confidence_score`, `probable_facility_type`, `eg_model_version`), plus `--source` (default `earth_genome`), `--country-code` (default `US`), `--limit` and `--dry-run`. Each detection is written in its own transaction following the SLC approval pattern (design decision D2), so no schema change is needed: a synthetic `SINGLE` `Source` owned by the Earth Genome contributor, a `MATCHED` `FacilityListItem` with empty name/address, the detection centroid as its geocoded point and the full detection payload in `raw_json`, the `Facility` row itself (`is_candidate=True`, `polygon`, `confidence`, `external_id`, `source`, OS ID minted by the existing algorithm, empty name/address per decision D1) and an `AUTOMATIC` `FacilityMatch`. Ingest is idempotent on `(source, external_id)`: re-running updates the polygon, confidence, location and payload of the existing row in place, keeps its OS ID and never changes `is_candidate` (a candidate the community has since confirmed stays confirmed); a detection retired as `NOT_A_FACILITY` (OSDEV-3246 tombstone) is never re-created (decision D5). The command refuses to run unless `EARTH_GENOME_CONTRIBUTOR_ID` names an existing contributor (the OSDEV-3248 guard would reject every row otherwise), reports `created` / `updated` / `skipped_retired` / `skipped_no_geometry` / `skipped_not_detection` / `errors` counts and exits non-zero when any detection errored. Also new: `api.services.candidate_matches.suggested_matches(candidate)` returns the confirmed facilities within `CANDIDATE_SUGGESTION_RADIUS_M` metres of a candidate (nearest first, at most `CANDIDATE_SUGGESTION_LIMIT`) as `{os_id, name, address, distance_m}`; it queries `Facility.objects`, whose default manager hides candidates, so a candidate is never suggested. Suggestions are computed on read (GiST-backed `dwithin` pre-filter plus an exact spherical distance) rather than stored, so they need no table and are always current; the ingest summary reports how many candidates have suggestions and `--dry-run` / `--verbosity 2` list them. Exposing them on the candidate detail payload is OSDEV-3249. No migration. `--file` also accepts an `s3://<bucket>/<key>` URI, downloaded through the configured S3 endpoint (MinIO locally), because the deployed CLI task cannot receive a local file. An invalid polygon ring is repaired with `buffer(0)` and reported as a warning (`repaired=N` in the summary) instead of failing the row; the command exits non-zero only for rows it cannot ingest at all.
* [OSDEV-3249](https://opensupplyhub.atlassian.net/browse/OSDEV-3249) - Candidate-aware detail responses with provenance and confidence labeling (Earth Genome Phase 1). Candidates have no `api_facilityindex` row and no OpenSearch document, so until now both detail endpoints answered 404 for a candidate OS ID; both now serve it labeled from `api_facility`, with no schema change. `GET /api/v1/production-locations/{os_id}/` falls back to the database only when OpenSearch misses and the id is a candidate, and returns `{"os_id", "is_candidate": true, "name": "", "address": "", "country": {"alpha_2", "name"}, "coordinates": {"lat", "lng"}, "source", "external_id", "confidence", "polygon" (GeoJSON geometry or null), "created_at", "updated_at", "validation": {"state": unverified|disputed|confirmed|retirement_pending, "tally": {"confirmed", "not_a_facility"}, "your_vote" (the caller's vote or null), "voting_open"}, "suggested_matches": [{"os_id", "name", "address", "distance_m"}]}`. `GET /api/facilities/{os_id}/` (the endpoint the React detail page uses) returns a candidate as the usual GeoJSON Feature with `name`/`address` empty, `properties.is_candidate: true`, `properties.candidate` (the same validation block plus `source`, `external_id`, `confidence`, `polygon`, `suggested_matches`) and safe empties for every other key the confirmed-facility serializer emits (`contributors: []`, `claim_info: null`, `extended_fields` with empty lists, `is_closed: null`, ...), so the existing page renders without changes; the shape lives in one file, `api/serializers/facility/facility_candidate_details_serializer.py`. Confirmed facilities are byte-for-byte unchanged on both endpoints (no `is_candidate` key), a retired candidate still answers 410 and an unknown id 404. New open, read-only `GET /api/v1/production-locations/candidates/?bbox=minLng,minLat,maxLng,maxLat[&limit=N]` (default v1 read throttles) returns a GeoJSON FeatureCollection of the candidates whose polygon (or point, when there is no polygon) intersects the box, each Feature `{"type": "Feature", "id": os_id, "geometry": polygon-or-point, "properties": {"os_id", "confidence", "source", "state", "tally", "centroid": {"lat", "lng"}}}`; `limit` defaults to 200 and is clamped to 500, and a malformed, inverted, out-of-range or oversized bbox (more than 2 degrees on a side) is 400 with a field-level message. Candidate responses from all three endpoints carry `X-Robots-Tag: noindex` (the SPA has no server-rendered head, so the header is the only crawler signal) and `Cache-Control: private`, which keeps the per-caller `your_vote` out of the two shared response caches on the legacy endpoint (`cache_view_response` now skips `private` responses, the rule Django's `cache_page` already applies). Brand/CSO consumer contract, recorded here and in the `/api/facilities/{os_id}/` Swagger description: candidates are excluded from `/api/facilities/` search, `/api/facilities-downloads/`, the vector tiles, the CSV export and the v1 `/api/v1/production-locations/` search; they are reachable only by direct OS ID lookup (both detail endpoints) and the candidates bbox endpoint, and are always distinguishable there by `is_candidate`, `source`, `confidence` and the `validation` state, so no download or search contract ever receives a candidate. Nothing in the React app reads the new fields yet (OSDEV-3247 does).
* [OSDEV-3247](https://opensupplyhub.atlassian.net/browse/OSDEV-3247) - Wires the Earth Genome validation panel to the candidate vote API (React only). The production location detail map now draws satellite-detected candidate footprints for the current viewport from `GET /api/v1/production-locations/candidates/?bbox=...&limit=200` (new `CandidatePolygonsLayer`: debounced on `moveend`, only at zoom 12 and above, stale requests cancelled), styled by validation state; clicking one opens the new `CandidateValidationPanel` (replaces the prototype's `SatelliteDetectionPopup`), which shows the candidate badge, source and confidence, state label and vote tally (the split for disputed candidates), the user's current vote and suggested nearby matches (the "I know this facility" link into the Single Location Contribution update flow is wired but hidden behind `CANDIDATE_SLC_ENRICHMENT_ENABLED` until a candidate promotion path exists). "This is a facility" / "This isn't a facility" now record a vote via `POST /api/v1/production-locations/{os_id}/candidate-votes/` with an optimistic tally update reconciled against the response; a returning user sees their vote highlighted and clicking the other option changes it in place; a confirmed candidate keeps its vote buttons (voting never closes while the row exists; the state chip says later votes can still change it), a defensive 409 disables the buttons with "Voting closed" and re-reads the candidate detail so the state and tally match the server, 410 shows "This candidate was retired", anonymous users get the login prompt with no request sent, and the buttons stay disabled with "Checking your session…" until the session check has finished. A candidate OS ID page (`properties.is_candidate` on the legacy detail payload) renders the placeholder title "Unnamed location (satellite-detected)", the badge, a provenance line (source, confidence, external id) and the panel inline, and hides the claim banner, contributor/extended fields, operational details, partner data and sidebar contribute actions. All copy and the state colours are interim and live in `src/react/src/util/candidateCopy.js` pending Design review (OSDEV-3192).
* [OSDEV-3250](https://opensupplyhub.atlassian.net/browse/OSDEV-3250) - Phase 1 QA coverage for the Earth Genome candidate pipeline; no product code changes. `api/tests/test_candidate_lifecycle_e2e.py` runs the whole lifecycle in one place: `ingest_satellite_detections` on a four-detection file (two polygons, one point-only, one without geometry) creates three candidates with OS IDs under the Earth Genome contributor, which are absent from `GET /api/facilities/`, `/api/facilities/count/` and `/api/facilities-downloads/` yet served by the candidates bbox endpoint and both detail endpoints; three split votes make a candidate `disputed`, consensus-yes makes it `confirmed` while voting stays open and a later vote can move it back to `disputed`; consensus-no opens a `FacilityCandidateRetirementRequest` that a superuser approves, after which both detail endpoints answer 410, the tombstone carries `(source, external_id)` and the final tally, the `api_facilityindex` row and the synthetic Source / FacilityListItem / FacilityMatch graph are gone and the missing OpenSearch document is tolerated; re-running the ingest skips the retired detection and updates the others in place with the same OS IDs. A second test covers `CANDIDATE_AUTO_RETIRE=True` (immediate 410) and a regression test creates a confirmed facility through the legacy `POST /api/facilities/` path with candidates present and shows the confirmed detail / list / count / download surfaces are unchanged. `api/tests/test_candidate_consumer_contract.py` pins the brand/CSO consumer contract: `/api/facilities-downloads/` rows, `GET /api/facilities/`, both vector tile layers, the `export_csv` command and the v1 `/api/v1/production-locations/` search never emit a candidate OS ID even when a stale candidate row sits in `api_facilityindex`, and the logstash sync SQL keeps its `NOT af.is_candidate` clause. A staging runbook for the manual pass lives at `doc/prototypes/earth-genome/phase1-qa-runbook.md` (prerequisites, ingest files and expected counts, UI and API checks, retirement approval, re-ingest suppression, index/OpenSearch checks, rollback notes and the PR merge order).
* [OSDEV-3627](https://opensupplyhub.atlassian.net/browse/OSDEV-3627) - The Earth Genome candidate pilot is behind one waffle switch, `earth_genome_candidates` (`api/services/candidate_switch.py`, exposed to the React app through `/api-feature-flags/`). While it is inactive: `ingest_satellite_detections` refuses to run (non-zero exit, nothing written); `GET`/`POST /api/v1/production-locations/{os_id}/candidate-votes/`, `GET /api/v1/production-locations/candidates/?bbox=` and the moderator `GET`/`POST /api/v1/candidate-retirement-requests/` answer 404; a candidate OS ID answers 404 on `GET /api/facilities/{os_id}/` and `GET /api/v1/production-locations/{os_id}/`, exactly as before the pilot, while a retired OS ID keeps answering 410; and the React map does not request or draw the candidate footprint layer. Deliberately **not** behind the switch: every candidate exclusion (default manager, index trigger, logstash, downloads, reports, admin) and the contributor guard (OSDEV-3248), which are safety behaviours that must hold whenever candidate rows exist. The pilot test modules opt into the switch with `override_switch`; `api/tests/test_candidate_pilot_switch.py` pins both states for each gated surface.
* [OSDEV-3376](https://opensupplyhub.atlassian.net/browse/OSDEV-3376) - Audited every ORM-backed read surface against the candidate-excluding default manager from OSDEV-3380 and pinned the results in `api/tests/test_candidate_orm_surface_audit.py`: with a candidate present, `GET /api/facilities/count/` does not count it; `POST /api/facilities/{os_id}/claim/`, `PATCH /api/v1/production-locations/{os_id}/`, the moderation-event approval `PATCH /api/v1/moderation-events/{id}/production-locations/{os_id}/` (the event stays `PENDING` and no item or match is written), the superuser `destroy`/`split`/`update-location`/`promote`/`move`/`link`/`merge` actions and the `report`/`dissociate` actions all answer for a candidate OS ID exactly as they do for an OS ID that was never issued (404, or 400 where the ID is a parameter); ContriCleaner's OS ID lookup and the partner data-file upload do not resolve a candidate; the tile cache key ignores candidate updates; the v1 partner-field providers are not run for a candidate; and claimed-facility listings cannot contain one because a candidate can never acquire a claim. Three leaks were found and fixed. `GET /api/facilities/{os_id}/history/` reads `Facility.history`, which is not the default manager, so it returned a candidate's history; it now responds 404 while the location's latest history record is a candidate (a location that has since been confirmed keeps its full history, and a deleted one keeps its DELETE entry). `GET /api/contributors/` and `GET /api/contributors/active_count/` reach `Facility` through the `Source -> FacilityListItem -> Facility` join, which never applies `Facility.objects`, so a contributor whose only complete item belongs to a candidate (the shape the Earth Genome ingest writes: an active, public `SINGLE` source with a MATCHED item and an AUTOMATIC match) was listed and counted as active with zero visible facilities; a contributor now counts as active only through an item whose facility is not a candidate (items with no facility at all are still accepted, as before). `GET /api/sectors/?embed=1&contributor=<id>` likewise returned the sectors of a contributor's candidate items and now excludes items whose facility is a candidate. Surfaces that read `FacilityIndex` (the `/api/facilities/` list and detail, downloads, tiles, sectors, parent companies, profile facilities) are deliberately not covered here: today's index trigger still writes a row for a candidate, so those surfaces show it until OSDEV-3243 and OSDEV-3378 land.
* [OSDEV-3248](https://opensupplyhub.atlassian.net/browse/OSDEV-3248) - Pilot guardrail: only the designated Earth Genome contributor may create candidate or nameless production locations. The database accepts an empty string for `Facility.name` and `Facility.address` (the candidate sentinel chosen for the Earth Genome pilot), so until now any direct `Facility.objects.create()` could write a nameless row. `Facility.save()` now checks every insert that has `is_candidate=True`, an empty (or whitespace-only) name or an empty address and requires `created_from.source.contributor_id` to equal the new `EARTH_GENOME_CONTRIBUTOR_ID` setting; a missing `created_from`, source or contributor is rejected rather than trusted, and while the setting is unset nobody may create such rows. The check raises `api.services.candidate_guard.CandidateCreationNotAllowed`, a `PermissionDenied` subclass that Django and DRF already map to a 403 carrying the reason. Named non-candidate facilities are never checked, and updates to an existing candidate are not re-checked. Contributor uploads are unchanged and still rejected earlier, at the API boundary: a blank name fails ContriCleaner for list uploads and the legacy `POST /api/facilities/` (`name cannot consist solely of punctuation or whitespace.`) and fails the v1 schema serializer for SLC / `POST /api/v1/production-locations/` (`This field may not be blank.`); `api/tests/test_candidate_pilot_guardrails.py` pins each of these. dedupe-hub inserts `api_facility` through its own SQLAlchemy model outside the Django ORM, but only for ContriCleaner-validated list items, so it cannot produce a nameless row. The helper `is_earth_genome_contributor()` is what the ingest pipeline (OSDEV-3244) should use to pick its contributor. The one sanctioned bypass is the context manager `candidate_guard.suspended()` (thread/task scoped), which the RBA `sync_databases` command wraps around each row insert: the sync replays rows the source instance already validated, and RBA's own setting must not reject them and block the post-sync promotion reassert. No schema change and no migration.
* [OSDEV-3378](https://opensupplyhub.atlassian.net/browse/OSDEV-3378) - Candidate production locations (`is_candidate=True`) are now excluded from the surfaces that read `FacilityIndex` instead of `Facility`, which the OSDEV-3380 default manager cannot reach because `api_facilityindex` has no `is_candidate` column. `FacilityIndex.objects.without_candidates()` is a `NOT EXISTS` against the partial `api_facility_is_candidate_idx` index, and `FacilityIndexNewManager.filter_by_query_params()` now starts from it, so `GET /api/facilities-downloads/` (the brand/CSO CSV/XLSX download), `GET /api/facilities/` list and search, and the vector-tile hex grid all omit candidates even when a candidate row is present in the index; the `export_csv` management command uses the same filter. This is a Django-side guard that holds regardless of whether the index trigger has been taught to skip candidates (OSDEV-3243). `FacilityIndex.objects` itself is unchanged, so the details endpoint can still resolve a candidate for the labeled candidate view (OSDEV-3249). The one-way RBA database sync (`sync_databases`, run as the `DbSync` AWS Batch job on the RBA instance) already read `Facility` through `Facility.objects` and so skipped candidates; each `SYNC_MODELS` entry with a path to `Facility` now also declares a `candidate_lookup` (`is_candidate` / `facility__is_candidate`) applied through the new `api.candidate_exclusion.exclude_candidate_rows()` helper, so list items, matches, locations, claims, extended fields, activity reports and aliases that hang off a candidate are not transferred either. Without that, a child row of a candidate failed to insert on the target (the FK kept its source-database instance), counted as a sync error and blocked the post-sync `reassert_rba_promotions`. No schema change and no migration.
* [OSDEV-3379](https://opensupplyhub.atlassian.net/browse/OSDEV-3379) - Candidate treatment in the Django admin (builds on OSDEV-3380). The Facility admin changelist keeps showing confirmed facilities only, through a new default-on "Candidate status" filter whose other choices, "Candidates only" and "All", let staff opt in; a boolean "Candidate" column badges candidate rows wherever they can appear. The admin's queryset now comes from `Facility.including_candidates`, so a candidate's change, history and delete URLs resolve instead of returning 404, but candidates are view-only: the change view renders read-only and refuses a POST, and the delete view and the history revert form are refused (promotion and rejection belong to the moderation flow, OSDEV-3249). `is_candidate`, `source` and `external_id` are read-only on every facility in the admin, so staff cannot flip a row's candidate state or enter a `(source, external_id)` clash that form validation cannot see. Every other registered admin whose model points at Facility (FacilityClaim, FacilityMatch, FacilityListItem, FacilityAlias, ExtendedField) already declares that FK read-only, so saving a candidate-linked row never builds a Facility choice field from `Facility.objects`; `api/tests/test_admin_candidates.py` pins this. Sitemap: this repository generates no sitemap and serves no `robots.txt` (the React app is a client-rendered SPA with no facility URL enumeration), so there is no sitemap entry for a candidate to appear in; nothing to change. The public detail endpoint reads `FacilityIndex`, whose exclusion of candidates is OSDEV-3378, and a `noindex` for candidate pages is deferred to the moderation UI work in OSDEV-3249 since the SPA has no server-rendered meta tags. No schema change and no migration.
* [OSDEV-3377](https://opensupplyhub.atlassian.net/browse/OSDEV-3377) - Excluded Earth Genome candidate locations from the raw-SQL admin reports (`/admin/reports/`). These reports run the `.sql` files in `api/reports/` directly through a database cursor, so the `Facility` default-manager filter never applies to them. 27 of the 47 report queries would have counted or listed candidates (`api_facility.is_candidate = true`) or their synthetic list item, match or source rows; each now carries an explicit `is_candidate = false` predicate, joined through to `api_facility` where the report only reaches facilities via `api_facilitymatch`, `api_facilitylistitem` or `api_source`. The remaining 20 reports never touch candidate-linked rows. Report output is unchanged for existing data; candidates simply stop appearing. Added `api/tests/test_reports_exclude_candidates.py`, which runs every fixed report with and without a candidate present and asserts identical output.
* [OSDEV-3239](https://opensupplyhub.atlassian.net/browse/OSDEV-3239) - The production location profile's data-source legend no longer sits full width directly under the OS ID. `OsIdBadge` and `DataSourcesInfo` now share a row laid out with the same `Grid` container, `spacing={16}` and `lg={7}`/`lg={5}` columns as the General Information / map row below it, so the OS ID card and the legend line up exactly with the containers underneath them at every width and stack at the same breakpoint. Each is its own card carrying the page's shared panel treatment from `ProductionLocation/commonStyles` (white fill, `0 1px 3px` shadow; the OS ID keeps its lavender fill) rather than the two sharing one outer border, and the row stretches both to equal height. The legend is retitled "Understanding Data Labels" and typed at 14px body / 12px uppercase title in `DARK_GREY` on a `DARK_SLATE_GREY` heading, one step below the 16px page content, so it reads as explanatory chrome through colour rather than through a size small enough to be hard to read (4.9:1 and 10.1:1 on white, both clearing WCAG AA). Its single open/close toggle is replaced by a two-slide panel: selecting Claimed, Crowdsourced or Spotlight Partners slides in that label's definition and its Learn more link, with a back control returning to the list. Definition copy and destination URLs are unchanged. Both slides share one grid cell, so the panel is always as tall as the taller slide: the row height stays stable while sliding and content is never clipped, and `safe center` keeps content that outgrows the panel from being pushed above its top edge. Focus follows the panel, the off-screen slide leaves the tab order and is hidden with `visibility` once it has moved, and the detail is an `aria-label`led group with `aria-expanded`/`aria-controls` on the labels.
* [OSDEV-3579](https://opensupplyhub.atlassian.net/browse/OSDEV-3579) - Declares the two waffle switches that gate the UNTP identity record pilot, `enable_identity_record_registration` and `enable_identity_resolver`, and creates them inactive. Nothing reads them yet: each gate ships in the change that introduces the surface it protects, so no part of the pilot can reach production ungated. The switches are separate because the two sides become safe to expose at different moments, registration first so pilot records can be created and checked in a deployed environment while nothing about them is reachable from outside.
* [OSDEV-3547](https://opensupplyhub.atlassian.net/browse/OSDEV-3547) - Each row of the `data_center_information` column in facility downloads (`GET /api/facilities-downloads/`) now carries a `provenance` object with the values stored on the `FacilityListItem` it was contributed through: `source_name`, `source_link`, `information_source_type`, `date_of_source`, `notes`, `data_collection_methodology`, `ai_usage_notes` and `added_on_date` (the item's `created_at` date). The column keeps its `{contributor: [row, ...]}` shape, and rows without a list item have no `provenance` key. Provenance is not in `FacilityIndex`, so it is read from `api_facilitylistitem` in one batched query per download page, and only for pages that contain data centers; pages without data centers make no extra query.
* [OSDEV-3580](https://opensupplyhub.atlassian.net/browse/OSDEV-3580) - Adds `POST /api/v1/production-locations/{os_id}/identity-records/` for an issuer to register a Resolver URI against an OS ID, and `GET .../identity-records/{moderation_id}/` for the resulting registration status. Gated on the `enable_identity_record_registration` switch, which ships off.
* [OSDEV-3583](https://opensupplyhub.atlassian.net/browse/OSDEV-3583) - Adds retrieval of a registered record from the issuer's resolver, following the redirect to the record and unwrapping an `EnvelopedVerifiableCredential` JWT. Retrieval is bounded by a 10 second timeout and fails closed, so an unreachable or malformed record leaves the page showing nothing rather than erroring. Signatures are decoded but not verified; nothing is presented as verified.
* [OSDEV-3582](https://opensupplyhub.atlassian.net/browse/OSDEV-3582) - Publishes the Open Supply Hub link type vocabulary at `/api/v1/voc/`, defining `productionLocation` and `registeredRecord`, with each term dereferencing to its own definition at `/api/v1/voc/{term}`. UNTP defines `linkType` as a plain string and enumerates no values, so each resolver declares its own terms at a resolvable namespace. Gated on `enable_identity_resolver`, which ships off. The link-set additionally carries the registered record under `untp:dfr`, the relation type the issuer's own resolver uses, pointing at the same target as `registeredRecord`. RFC 9264 places no limit on how many relations carry a target, and a client written against the issuer's vocabulary looks for that term alone, so offering both removes the case where a conforming client reads the link-set and finds no record. It appears only when a record is registered.
* [OSDEV-3581](https://opensupplyhub.atlassian.net/browse/OSDEV-3581) - Adds the public resolver at `/osid/{os_id}` with content negotiation: `application/linkset+json` returns a link-set, `text/html` redirects a browser to the relevant page. Unsupported Accept values fall back rather than returning `406`. An OS ID this instance cannot resolve returns a `404` that does not assert the identifier is invalid, and is identical whether it exists on another instance or nowhere. Error bodies are JSON whatever the caller asked for.
* [OSDEV-3649](https://opensupplyhub.atlassian.net/browse/OSDEV-3649) - New endpoint `POST /api/facilities/{os_id}/claim-invite/` (registered users with a confirmed email only; `404` while the `claim_invite` switch is off) takes `recipient_email` and an optional `note`, records a `FacilityClaimInvite` and emails the recipient a claim link carrying `?invite=<uuid>`, naming the sender's organization. It returns `400` with a message shown to the sender when the location is closed, already claimed or has a pending claim, has invited the same address in the last 30 days, or has received 5 invites in the last 7 days; locations whose claims were denied can still be invited. Notes containing a link (a URL scheme, `www.` or a bare domain on a common TLD) are rejected with `400`, since the note goes out in an OS Hub-branded email. Each user can send up to 20 invites a day (new `claim_invite` throttle scope); only sent invites count, so refused attempts don't use up the limit. The location row is locked while an invite is checked, so concurrent requests can't exceed the limits. The claim create endpoint accepts an optional `claim_invite` code and links the claim to the invite; a missing, malformed or wrong-location code is ignored and never blocks the claim. `GET /api/facility-claims/{id}/` now includes `claim_invite` (`null` for claims not made from an invite) with the sender's contributor id and name, user id and email, the recipient's email, the note and the date the invite was sent.
* [OSDEV-3587](https://opensupplyhub.atlassian.net/browse/OSDEV-3587) - Applies the default API throttle to the public resolver endpoints.
* [OSDEV-3340](https://opensupplyhub.atlassian.net/browse/OSDEV-3340) - `GET /api/facilities/` accepts repeatable `isic_4=level:code` and `isic_5=level:code` filters (e.g. `division:13`, `class:1104`); each matches locations classified under that category in its own revision and, through the UN ISIC Rev 4 ↔ Rev 5 correspondence, values uploaded under the other revision. Values combine with OR, and with the other filters with AND. New `GET /api/taxonomy/isic/` serves the ISIC 4 and ISIC 5 categories the search field offers (one entry per level and title, from the UN files in `api/isic_taxonomy/data/`), and `GET /api/taxonomy-counts/?kind=isic` the locations per category. Codes are only read within their revision: `1104` is soft drinks in ISIC 4 and malt in ISIC 5.
* [OSDEV-3382](https://opensupplyhub.atlassian.net/browse/OSDEV-3382) - Location search and ISIC counts include the ISIC Rev 4 values Open Supply Hub contributes for each location, mapped from its Facility Type, Processing Type and Sector through the crosswalk (`isic_mapped_*` columns, kept apart from contributor data). The `isic_4` filter matches them directly and the `isic_5` filter through the UN correspondence; there is no opt-in. `load_isic_crosswalk` reloads the crosswalk from its two CSVs and refreshes existing locations.
* [OSDEV-3622](https://opensupplyhub.atlassian.net/browse/OSDEV-3622) - `GET /api/facilities/{os_id}/` returns `properties.isic_4_mapped`: the ISIC Rev 4 values Open Supply Hub contributes for the location, mapped from its Facility Type, Processing Type and Sector, each with what it came from (`sector`, or `facility_type` and `processing_type`) and its path (level, code and title), read through the same `isic_mapped_entries()` SQL function as search. Empty until the `enable_isic_taxonomy` switch is on.
* [OSDEV-3442](https://opensupplyhub.atlassian.net/browse/OSDEV-3442) / [OSDEV-3443](https://opensupplyhub.atlassian.net/browse/OSDEV-3443) - List and legacy API uploads accept `isic_4` and `isic_5` columns of ISIC codes or official titles, each matched only against its own revision (the UN files in `api/isic_taxonomy/data/`): exact code, exact title, or a title at least 90% similar. Several values are separated by `|`; commas split a cell only between bare codes (`1311, 1312`), since many titles contain commas. At most 15 values per cell, the v1 API limit. Text that matches nothing is not stored. A three-digit number that is not a group code gets back the leading zero Excel drops from class codes (`111` → `0111`). Matches are stored in the existing ISIC ExtendedField shape, with the input and how it matched, so search, profiles and downloads read them unchanged. The v1 API accepts `isic_5` objects like `isic_4`; ISIC 5 values are stored with every level filled in. Structured `isic_4` objects (v1 API, RBA) are unchanged.
* [OSDEV-2974](https://opensupplyhub.atlassian.net/browse/OSDEV-2974) - `POST /api/facilities/{os_id}/claim/` accepts repeatable `isic_4` and `isic_5` values as `level:code` (e.g. `class:1410`), checked against their own revision, and `GET`/`PUT /api/facility-claims/{id}/claimed/` return and update them; `PUT` also accepts the stored entries `GET` returned, and leaves a revision unchanged when its key is absent. Values are stored with every level filled in and, as with other claim fields, publish as the claim's ISIC ExtendedFields when the claim is approved, and right away when an approved claim is edited. Single-level `isic_4` objects with a valid code (as the single-location form sends) are stored with their parent levels filled in.

### What's new
* [OSDEV-3425](https://opensupplyhub.atlassian.net/browse/OSDEV-3425) - Rename navbar label from `Explore` to `Map`, so users are able to intuitively navigate between the new home page and the info site, and update redirect link in `Introduction` label pointing to the new home page.
* [OSDEV-3551](https://opensupplyhub.atlassian.net/browse/OSDEV-3551) - Programs staff can add, refresh and retire polygon-based climate datasets on Spotlight from the Django admin by uploading a zoned GeoJSON file, with each production location's zone value shown automatically in its Spotlight section.
* [OSDEV-3239](https://opensupplyhub.atlassian.net/browse/OSDEV-3239) - On a production location profile, the explanation of the Claimed, Crowdsourced and Spotlight Partners data labels now sits in a compact panel beside the OS ID instead of as a full-width section underneath it, and is titled "Understanding Data Labels". Suppliers and brands opening a profile during a claim campaign had been reading the "Claimed" entry in that legend as the location's own claim status; it is now clearly secondary to the CLAIMED PROFILE indicator at the top of the page. The panel sits in the same column as the Geographic Information container below it, and its text is small and grey enough to read as an explanation of the platform's labels while still being comfortable to read. Selecting any of the three labels opens its definition in place, with the same wording and Learn more links as before.
* [OSDEV-3649](https://opensupplyhub.atlassian.net/browse/OSDEV-3649) - Logged-in users can send someone at an unclaimed production location a link to claim its profile. A "Send a link to claim this profile" option in the claim area at the top of the profile opens a dialog for the recipient's email address and an optional personal note. The recipient gets an email from OS Hub, naming the sender's organization, with the claim link and a guide to the claim process. On the claim details page in the claims moderation dashboard, moderators see who invited the claimant, the address the invite went to, when it was sent and the inviter's note. Ships behind the `claim_invite` switch.
* [OSDEV-3584](https://opensupplyhub.atlassian.net/browse/OSDEV-3584) - Adds the identity record page at `/facilities/{os_id}/identity-record`, showing a record registered against the location by an external issuer, with the issuer, record type and the fields carried in the record. The resolver sends a browser here when a live record exists and to the ordinary location page otherwise.
* [OSDEV-3585](https://opensupplyhub.atlassian.net/browse/OSDEV-3585) - Adds an entry point to the identity record page from both the production location page and the facility profile, shown only when a live record exists.
* [OSDEV-3340](https://opensupplyhub.atlassian.net/browse/OSDEV-3340) - Facility search has an Industry Classification field. Users type words to search ISIC 4 and ISIC 5 titles together at every level; each suggestion shows its level, the broader categories it sits under, how many locations it covers, and tags for the revisions it belongs to. A picked category shows by title and covers every location classified beneath it, under either revision. Not shown on embedded maps, and hidden until the `enable_isic_taxonomy` switch is on.
* [OSDEV-3382](https://opensupplyhub.atlassian.net/browse/OSDEV-3382) - Open Supply Hub contributes ISIC 4 values for existing locations, worked out from their Location Type, Processing Type and Sector through the OS Hub to ISIC 4 crosswalk. For example, a location in the Mining sector is found by an Industry Classification search for Mining and quarrying. Industry Classification search and its counts always include them.
* [OSDEV-3622](https://opensupplyhub.atlassian.net/browse/OSDEV-3622) - The production location profile has an Industry Classification section after Operational Details, which opens and closes the same way. It has one field per ISIC revision a location has data under (ISIC Rev. 4, ISIC Rev. 5), each showing the code and title of the level reported (e.g. 1430 · Manufacture of knitted and crocheted apparel); the data sources panel shows the full path with a code at each level. Open Supply Hub's mapped values appear in the ISIC Rev. 4 field as its contributions, after values organizations submitted. The value shown follows the usual order (claim, agreement, most recent); when values tie on it, the more specific one (more levels) is shown. This tie-break applies only to the ISIC fields. The section's tooltip names Sector among the sources of Open Supply Hub's values. Hidden until the `enable_isic_taxonomy` switch is on.
* [OSDEV-3442](https://opensupplyhub.atlassian.net/browse/OSDEV-3442) / [OSDEV-3443](https://opensupplyhub.atlassian.net/browse/OSDEV-3443) - Contributors can add ISIC 4 and ISIC 5 columns to their lists using codes or category names (close misspellings are accepted). The values are searchable and appear on profiles under their revision, like any other contribution.
* [OSDEV-2974](https://opensupplyhub.atlassian.net/browse/OSDEV-2974) - The claim form, the claimed-location editor and the single-location contribution form have an Industry Classification (ISIC) field: contributors choose ISIC 4 or ISIC 5, then search categories by title or code. Hidden until the `enable_isic_taxonomy` switch is on.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `backfill_facility_index --fields isic_4,isic_5,isic_4_mapped`
* [OSDEV-3340](https://opensupplyhub.atlassian.net/browse/OSDEV-3340) - `backfill_facility_index --fields isic_4,isic_5` fills the ISIC columns of existing locations; it is a one-time call in `post_deployment` to remove after this release. `reindex_database` is not needed. To turn ISIC on, turn on the `enable_isic_taxonomy` switch.
* [OSDEV-3382](https://opensupplyhub.atlassian.net/browse/OSDEV-3382) - `backfill_facility_index --fields isic_4_mapped` fills the mapped ISIC columns of existing locations, also a one-time call in `post_deployment`; after that the triggers keep them current. To change the crosswalk later, edit its CSVs, deploy, and run `load_isic_crosswalk`, which reloads the table and refreshes the mapped columns.
* [OSDEV-3622](https://opensupplyhub.atlassian.net/browse/OSDEV-3622) - After `enable_isic_taxonomy` is turned on, profiles already in the response cache can take up to 10 minutes to show mapped ISIC values.
* [OSDEV-3425](https://opensupplyhub.atlassian.net/browse/OSDEV-3425) - After the deployment, update the infosite in Craft to match the navbar labels with the product.
* [OSDEV-3551](https://opensupplyhub.atlassian.net/browse/OSDEV-3551) - Nothing from the zone ingestor is served until someone acts: the `enable_zone_sets` waffle switch is created **inactive** by `0247`, and while it is off every zone set (even one uploaded, linked and marked active) shows nothing on location pages; the Zone sets admin screens say so. Once Programs has uploaded the Cohort 3 datasets and is ready for them to go live, turn `enable_zone_sets` on in the Django admin (Waffle → Switches). No deploy is needed, and turning it back off pulls every zone-set-backed field at once.
* [OSDEV-3245](https://opensupplyhub.atlassian.net/browse/OSDEV-3245) - `migrate` applies `0250_facility_candidate_vote.py` (two new empty tables, seconds). No reindex is needed: votes and derived states are served from Postgres, not OpenSearch. Leave `CANDIDATE_AUTO_RETIRE` unset (gated) for the pilot.
* [OSDEV-3244](https://opensupplyhub.atlassian.net/browse/OSDEV-3244) - Nothing runs automatically on deploy. To load Earth Genome detections into an environment, first make sure `EARTH_GENOME_CONTRIBUTOR_ID` is set on the Django service to the id of the Earth Genome contributor in that environment (the command refuses to start otherwise) and that `EARTH_INDEX_API_KEY` and `EARTH_INDEX_PROJECT_ID` are set on the CLI task (Terraform variables `earth_index_api_key` / `earth_index_project_id`), then run `python manage.py ingest_satellite_detections --project --dry-run` to see which deep searches would be exported and the create / update / skip counts and proximity suggestions without writing, and repeat without `--dry-run` to ingest. Locally that is `docker compose exec django python manage.py ingest_satellite_detections --project` with the three `EARTH_INDEX_*` values in `.env`; on a deployed environment run the same `manage.py` command the way other one-off management commands (such as `backfill_facility_index`) are run there (`deployment/run_cli_task <Env> "python manage.py ingest_satellite_detections --project"`). The project must have at least one deep search with status `success` (the command says so and stops otherwise); Earth Index API keys are per user and only see that user's organisation's projects, so the project has to be owned by or shared with the Open Supply Hub organisation. A file remains accepted for one-off deliveries: copy it onto the host or into the container and pass `--file <path>`. It is deliberately **not** added to `post_deployment`: it needs an input file and should be run on purpose, per environment. The command is idempotent, so it can be re-run on the same file after a partial failure; it exits non-zero if any detection errored and names each one on stderr. The Phase 1 pilot files are US-only, which is what the `--country-code` default assumes; pass another ISO 3166-1 alpha-2 code for a file from a different country. Upload the export to the environment's S3 bucket and pass it as `--file s3://<bucket>/<key>`.
* [OSDEV-3250](https://opensupplyhub.atlassian.net/browse/OSDEV-3250) - Earth Genome rollout order, per environment, before any candidate is visible: (1) `migrate` has applied `0246_exclude_candidates_from_facility_index`, `0247_facility_alias_tombstone` and `0248_facility_candidate_vote`; (2) create the "Earth Genome" Contributor (service-account admin user, type Other) and set `EARTH_GENOME_CONTRIBUTOR_ID` to its id on the Django service (Terraform variable `earth_genome_contributor_id` → `app.json`; the ingest command refuses to start and `Facility.save()` rejects candidates while it is unset, see OSDEV-3248); (3) leave the OSDEV-3245 thresholds at their defaults (`CANDIDATE_VOTE_THRESHOLD=3`, `CANDIDATE_CONFIRM_MARGIN=0.6`, `CANDIDATE_RETIRE_MARGIN=0.75`) and `CANDIDATE_AUTO_RETIRE` unset unless Product has signed off other values; (4) run `python manage.py ingest_satellite_detections --file <detections> --country-code US --dry-run`, check the `created / updated / skipped_retired / skipped_no_geometry / errors` summary, then run it without `--dry-run` (OSDEV-3244; it is deliberately not part of `post_deployment`; the full Earth Genome delivery file exits non-zero because of one invalid ring, `AL674`, while the other rows are written). Then follow `doc/prototypes/earth-genome/phase1-qa-runbook.md` for the staging checks.
* [OSDEV-3627](https://opensupplyhub.atlassian.net/browse/OSDEV-3627) - The `earth_genome_candidates` switch ships **inactive in every environment** and nothing turns it on. When an environment is ready for the pilot (contributor created, `EARTH_GENOME_CONTRIBUTOR_ID` set, thresholds reviewed), a staff member activates it in the Django admin under Waffle > Switches; the ingest command refuses to run until then. To pause the pilot, deactivate the switch: existing candidates immediately answer 404, voting stops and the map stops drawing footprints, with no deploy and no data loss. Re-activating restores everything as it was.
* [OSDEV-3579](https://opensupplyhub.atlassian.net/browse/OSDEV-3579) - The identity record pilot ships off. Neither `enable_identity_resolver` nor `enable_identity_record_registration` should be turned on in production as part of this release; turning on `enable_identity_resolver` makes `/osid/{os_id}` answer for every OS ID on the instance, not only the ones carrying a registered record.
* [OSDEV-3649](https://opensupplyhub.atlassian.net/browse/OSDEV-3649) - The `claim_invite` switch is created **inactive** by `0259`, so the invite option and endpoint stay hidden after the deployment. Turn it on in the Django admin (Waffle → Switches) when the claims team is ready; turning it off hides the option and makes the endpoint return 404 again, with no deploy needed.
* [OSDEV-3647](https://opensupplyhub.atlassian.net/browse/OSDEV-3647) - Before deploying this release, create the earth genome variables as secrets in AWS console.


## Release 2.31.1

## Introduction
* Product name: Open Supply Hub
* Release date: October 13, 2026

### Bugfix
* [Hotfix][OSDEV-3606](https://opensupplyhub.atlassian.net/browse/OSDEV-3606) - Fixed `GET /api/contributors/` raising `pylibmc.TooBig` in production: the list of all active contributors outgrew memcached's 1 MB per-item limit, so the `cache_page` write failed on every request and the endpoint was never cached. The endpoint was converted from a function-based `api_view` to an `AllContributors(APIView)` class using the `cache_view_response` decorator, which compresses the response before caching and serves it uncached (fail-open) when it is still too large or the cache errors. The URL, URL name, response format and throttling are unchanged. Same fix as [OSDEV-3062](https://opensupplyhub.atlassian.net/browse/OSDEV-3062) and [OSDEV-3030](https://opensupplyhub.atlassian.net/browse/OSDEV-3030).
* [Hotfix][OSDEV-3606](https://opensupplyhub.atlassian.net/browse/OSDEV-3606) - Lowered the default `VIEW_RESPONSE_CACHE_MAX_BYTES` from 4 MB to 900 KB to match the 1 MB `max_item_size` configured for ElastiCache (`ec_memcached_max_item_size`). The previous default assumed a ~5 MB limit, so compressed responses between 1 MB and 4 MB were rejected by memcached and silently left uncached on every endpoint using `cache_view_response`.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
* No Terraform, migration or environment variable changes are required.


## Release 2.31.0

## Introduction
* Product name: Open Supply Hub
* Release date: October 9, 2026

### Database changes

#### Migrations
* `0241_add_claim_name_address_edit_switch.py` - Adds the `enable_claim_name_address_edit` waffle switch, created inactive, gating editable Company Name and Company Address fields in the claim form. See OSDEV-3404.
* `0242_claim_contribution_events.py` - Changes `ModerationEvent.claim` from a one-to-one to a plain foreign key (reverse name `moderation_events`) so a claim can produce one CLAIM-type moderation event at approval and one per later name or address edit, and updates the stale "Not editable" help text on `FacilityClaim.facility_name_english` and `facility_address` (and their history table columns). No data changes. See OSDEV-3510.
* `0243_add_claim_address_pin_move_switch.py` - Adds the `enable_claim_address_pin_move` waffle switch, created inactive, gating whether an approved claim's changed address moves the production location pin. See OSDEV-3406.
* `0244_add_relaxed_claim_eligibility_switch.py` - Adds the `relaxed_claim_eligibility` waffle switch, created inactive, gating the employee-eligibility wording across the claim form, facility claim banner, confirmation emails and moderator message templates.
* `0245_add_claim_quality_check_switch.py` - Adds the `claim_quality_check` waffle switch, created active, that is the kill switch for the LLM call behind the claim name/address quality check; the check also requires `enable_claim_name_address_edit`, so deploying changes nothing. See OSDEV-3489.
* `0246_add_cascale_affiliation.py` - Adds `Cascale` to the `facility_affiliations` choices on `api_facilityclaim` and its history table. The migration is state-only (`SeparateDatabaseAndState` with no database operations) and emits no SQL. `Sustainable Apparel Coalition` is deliberately kept as a valid choice so the claims already storing that string keep validating. See OSDEV-2219.

#### Schema changes
* [OSDEV-3510](https://opensupplyhub.atlassian.net/browse/OSDEV-3510) - `api_moderationevent.claim_id` loses its unique constraint (one-to-one → foreign key) and gains a plain non-unique index in its place, built by a regular `CREATE INDEX` inside the migration's transaction; the table is small, so the write lock it holds is brief. No new tables or columns.

### Code/API changes
* [OSDEV-3357](https://opensupplyhub.atlassian.net/browse/OSDEV-3357) - Claims dashboard v2 pilot polish (all behind the `enable_claims_v2_dashboard` switch): `/dashboard/claims-v2?claim={id}` now deep-links to a specific claim — the queue preselects it on load, and the browser URL mirrors the current selection as a shareable link (this is the hop from a Claims Tracker Jira ticket, and the format the eventual old-route redirect will map ids onto); refreshing the queue after an action keeps the current list on screen instead of blanking the page (full-page spinner only before the first load); the message templates' action links (e.g. the SLC address-update form) are built from the current environment's origin, so a message composed on Test no longer directs the claimant to production. Claim-details notes now carry `is_automated` (author is the claims-automation account, configurable via `CLAIMS_AUTOMATION_ACCOUNT_EMAIL`), and the queue's reply-window stage ignores automated messages — the pipeline's reminder emails no longer flip an overdue claim back to "awaiting claimant" on reminder day.
* [OSDEV-3320](https://opensupplyhub.atlassian.net/browse/OSDEV-3320) - Relaxed claim-eligibility language, behind the new inactive `relaxed_claim_eligibility` waffle switch. With the switch on: the claim form intro states claim requests must be submitted by an authorized employee of the production location or its parent company (previously: owner or manager) and drops the obsolete supervisor-verification path, with buyers, contractors and other stakeholders still directed away; the eligibility option reads "I am an employee working at this production location" (previously the supervisor-verification caveat) and the manager option is removed — managers are employees under the relaxed policy (a pending claim's stored manager selection stays valid and displayed); the facility-page claim banner reads "claimed by an owner or authorized employee"; the claim-submitted and message-claimant emails (normal and pause versions) swap their owner/senior-management sentence to the authorized-employee wording; and the claims dashboard v2 person/relationship message templates do the same. With the switch off, every surface keeps today's wording — the eligibility gate itself is unchanged in both states (employees could already proceed).
* [OSDEV-3357](https://opensupplyhub.atlassian.net/browse/OSDEV-3357) - Claims dashboard v2 pilot polish (all behind the `enable_claims_v2_dashboard` switch): `/dashboard/claims-v2?claim={id}` now deep-links to a specific claim — the queue preselects it on load, and the browser URL mirrors the current selection as a shareable link (this is the hop from a Claims Tracker Jira ticket, and the format the eventual old-route redirect will map ids onto); refreshing the queue after an action keeps the current list on screen instead of blanking the page (full-page spinner only before the first load); the message templates' action links (e.g. the SLC address-update form) are built from the current environment's origin, so a message composed on Test no longer directs the claimant to production.
* [OSDEV-3404](https://opensupplyhub.atlassian.net/browse/OSDEV-3404) - The claim form's Business step can now let a claimant edit the Company Name and Company Address fields, behind the new inactive `enable_claim_name_address_edit` waffle switch. When the switch is on, both fields are prefilled from the production location, required and non-empty (200 characters max), and submitted with the claim as `facility_name_english` and `facility_address` (stored on the claim, see OSDEV-3405 below). A warning under the fields tells claimants that the entered name and address will be shown on the production location page once the claim is approved, that they must match the document or web page submitted for verification, and points them to the Single Location Contribution form when the location has moved and needs a new OS ID. The document-upload note also reads "as entered above" instead of "as listed on Open Supply Hub" while the switch is on. With the switch off the fields stay read-only and nothing changes.
* [OSDEV-3405](https://opensupplyhub.atlassian.net/browse/OSDEV-3405) - Store the claim form's name and address on the claim. `POST /api/facilities/{os_id}/claim/` and the pending-claim edit endpoint `PATCH /api/facility-claims/{id}/pending/` now accept optional `facility_name_english` and `facility_address` (200 characters max; blank is stored as NULL). A value is rejected when ContriCleaner's `clean()` helper reduces it to nothing, which means it is made up only of whitespace and the characters that helper strips: newlines, `-`, `/`, `'`, `,`, `:` and surrounding quotes. Other punctuation is not stripped by that helper, so a value such as `...` or `!!!` is accepted here exactly as it would be in a list upload. The claimant-facing pending read model and the moderator details endpoint `GET /api/facility-claims/{id}/` now return both keys on every claim; they are `null` on claims that were created without them, which includes every claim submitted while the `enable_claim_name_address_edit` switch is off. The stored values are unchanged for those claims: the form sends the fields blank when the switch is off, blank normalizes to NULL, and NULL is also what Django's default for these nullable columns wrote before this change. Promotion on the production location page already keys off these two claim fields (the NAME extended field of the approved claim and `approved_claim.facility_address`), so once the claim is approved the claimant's edited name and address are promoted with no further change. Recording them as a contribution in the location's submission history is OSDEV-3510.
* [OSDEV-3510](https://opensupplyhub.atlassian.net/browse/OSDEV-3510) - Record a claimant's name and address as a contribution (builds on OSDEV-3405). While the `enable_claim_name_address_edit` switch is on (the same switch that makes the form fields editable, so the feature ships dark as one unit; nothing is recorded or backfilled while it is off), when a moderator approves a claim that asserts a name or address, `POST /api/facility-claims/{id}/approve/` records the values as a contribution from the claimant: a `ModerationEvent` with `request_type=CLAIM` linked to the claim is created already `APPROVED` (never pending, so it does not enter the moderation queue or the external auto-approval automation) and processed through the same approval path as an SLC contribution to an existing location, producing a `SINGLE` `Source`, a `CONFIRMED_MATCH` `FacilityListItem` and a `CONFIRMED` `FacilityMatch` under the claimant's contributor. The claim fields keep driving promotion on the production location page as before; the contribution adds the submission history behind them, lists the claimant among the location's contributors and is not subject to SLC anonymization: a CLAIM event carries no source type, and the anonymization rule applies only to SLC-sourced events. A value the claim does not assert is backfilled from the production location (recorded in `backfilled_fields`), and the item carries the claim's sectors when the `Sector` table knows them. The same contribution is recorded again each time the claimant changes the name or address through `PUT /api/facility-claims/{id}/claimed/` (append-only history; earlier contributions stay active). Approval or edit fails and rolls back if the contribution cannot be recorded, rather than going live with missing history.
* [OSDEV-3406](https://opensupplyhub.atlassian.net/browse/OSDEV-3406) - The production location pin follows a claimed address (builds on the OSDEV-3510 contribution recording), behind the new inactive `enable_claim_address_pin_move` waffle switch; while it is off the contribution is placed at the current pin and nothing is geocoded. When the switch is on and an approved claim's address differs from the location's (compared case- and punctuation-insensitively) and the claimant has not already placed a pin, approval geocodes the address and moves `Facility.location` (recorded in facility history with a `FacilityClaim (<id>)` change reason) and sets `FacilityClaim.facility_location`. The pin is left where it is, and an internal `FacilityClaimReviewNote` explains why. When the geocoder returns no result or errors, the contribution's list item retains the current pin as a manual location. When the result is Google `APPROXIMATE` (a locality or region centroid), the list item records the geocoded point, so a moderator can promote it later. A geocoder failure never fails the approval. An unchanged address is never re-geocoded, so hand-placed pins survive claims that only confirm the existing address. Revoking a claim leaves the pin and the contributions in place, matching the existing claimed-details behavior.
* [OSDEV-3455](https://opensupplyhub.atlassian.net/browse/OSDEV-3455) - The claimed-facility details form (My Account > My Facilities > edit) now lets a claimant update the location's name and address after approval, completing the OSDEV-3404/3405 claim form fields. While the `enable_claim_name_address_edit` switch is on, the Facility Details section gains required Facility name (English) and Facility address fields (200 characters max; a value that is only punctuation is flagged before submit) and the same warning note as the claim form. A claim that does not assert its own name or address (every claim approved before the fields existed) shows the values the production location currently lists, and saving those back unchanged is not an edit: the claim keeps holding no value, nothing is recorded and the claimed section's "last updated" date does not move. With the switch off the form is unchanged. Saving a changed value records it as a contribution through the existing claimed-details `PUT /api/facility-claims/{id}/claimed/` path (OSDEV-3510), attributed to the claimant, approved on the spot and never entering the moderation queue. A changed address is now geocoded by the backend inside that recording, with the same guards as claim approval (OSDEV-3406): nothing is geocoded while `enable_claim_address_pin_move` is off, the pin is not moved on a Google `APPROXIMATE` result or a geocoder failure and an internal review note says why, and a geocoder failure never fails the save. The form no longer geocodes in the browser; previously every save of a claim holding an address but no pin re-geocoded the address and moved the pin without those guards. A pin the claimant supplies with the request (`facility_location` differing from the stored one) is kept as is and not geocoded. Only an edit that changes the address geocodes: a name-only save never calls the geocoder, even when the claim's address holds no pin from an earlier blocked result, so it cannot add review notes or move the pin on its own. Deliberately, an address edit made while `enable_claim_address_pin_move` is off drops the claim's stored pin along with the address it belonged to and leaves the location pin, without a review note; the two switches are meant to be on together, and the pin-move switch is only expected to be off alone if the pin move itself misbehaves. The claim geocode preview endpoint `GET /api/facility-claims/{id}/geocode/`, which only the form called, is removed along with the form's client-side geocoding code; it required an approved claim owned by the caller, so any remaining request to it now returns 404. The `claimed` PUT validates `facility_name_english` and `facility_address` with the claim submission rules: stripped, 200 characters max, a value that is only punctuation or whitespace rejected with a 400 keyed by field, and while the switch is on a blank value rejected with `This field is required.` (with the switch off blank is stored as NULL, as before). The claim-updated notice emailed to the location's other contributors no longer goes to the claimant, who becomes one of those contributors once a claimed name or address is recorded, labels the name change `Facility name (English)`, and says that the production location page now displays the new name and address when either changed.
* [OSDEV-3489](https://opensupplyhub.atlassian.net/browse/OSDEV-3489) - Added an LLM-backed, advisory data-quality check of the name and address a claimant asserts, modelled on the SLC submission quality check (OSDEV-3118/3445). A new `POST /api/facilities/{os_id}/claim/quality-check/` (registered and confirmed users, rate limited by the facilities viewset's `DataUploadThrottle` like the claim POST, plus `DuplicateThrottle` so a byte-identical repeat within its window gets a `429` instead of a second model call) takes `facility_name_english` and `facility_address` (each limited to its claim column's length; a blank stands for the listed value) and returns `200 {"warnings": [{type, title, message}]}`, the same warning shape as the SLC `409`, empty when nothing is flagged. Unlike SLC the check is a separate call before the write rather than a `409` on it, because the claim form enters these values two steps before the multipart claim submission with its document uploads. A single Bedrock call through a new `ClaimQualityService` (sharing the Bedrock/agent wiring, fail-open handling and token logging now extracted into an `LLMQualityService` base of `SubmissionQualityService`) returns the four SLC verdicts (`name_quality`, `address_quality`, `address_country_mismatch`, `multiple_locations`, judged against the location's country) plus a claim-specific `different_location`: the model is given the currently listed name and address and flags claimed details that look like a different production location rather than a correction of the same one. "Currently listed" means what the location page shows: the approved claim's name and address where it asserts them (approval records them as a contribution but never rewrites `Facility.name`/`address`), otherwise the facility's own, so a claimant re-saving an approved claim is not judged against the pre-claim listing. No model call is made when both claimed values equal the listing under the write path's own comparison (`same_claimed_value`, ContriCleaner normalisation ignoring case, whitespace, punctuation and periods, so the check never warns about an edit the write treats as a no-op), and when only one value is new the single-field verdicts for the other (`name_quality`, or `address_quality` and `address_country_mismatch`) are not reported. The check fails open (any model error or timeout returns no warnings) and sits behind a new `claim_quality_check` switch (migration `0245`, created active) in addition to `enable_claim_name_address_edit`. For monitoring after launch, every evaluation logs one INFO line, `Claim quality check evaluated`, with the contributor and facility ids, `model=ok|failed` (so a fail-open failure is not read as a clean verdict), the warning types raised and the judged name, address and country (never any other field), and a call with the listed values logs `Claim quality check skipped (values unchanged)`; see `doc/ops/monitoring.md`. Nothing calls the endpoint yet: recording the warnings a claimant continues past is OSDEV-3537 and the forms are OSDEV-3538.
* [OSDEV-3537](https://opensupplyhub.atlassian.net/browse/OSDEV-3537) - Record the claim quality warnings a claimant continues past (builds on OSDEV-3489). `POST /api/facilities/{os_id}/claim/` accepts an optional `dismissed_warnings` JSON-encoded list (the claim form posts multipart form data) and `PUT /api/facility-claims/{id}/claimed/` an optional `dismissed_warnings` list, each entry `{type, message}` with a warning type the check can raise, no duplicates and a message of at most 500 characters; anything else is a `400` keyed by `dismissed_warnings`, rejected before any write. When the list is non-empty the backend writes an INTERNAL `FacilityClaimReviewNote` through the shared `create_review_note` helper, authored by the claimant, listing the dismissed warning titles (looked up server side from the type, never taken from the client) and reasons and the submitted name and address, so the moderator deciding the claim sees exactly what the claimant was told. The list is trusted from the client rather than re-checked: it is advisory, capped and typed, only moderators read it, and re-running the model on the write could return different warnings. The claimed-details PUT records the note only when the name or address actually changed, since only a changed value was checked; nothing is recorded while `enable_claim_name_address_edit` is off; the pending-claim `PATCH` ignores the field (that form has no check). Every claim POST or claimed-details PUT that stores a name or address logs `Claim quality check outcome` with the contributor, facility and claim ids, the form (`claim_form` / `claimed_details`), the dismissed warning types and the submitted name, address and country, so a `Claim quality check evaluated` line can be compared with the write that followed it; see `doc/ops/monitoring.md`.
* [OSDEV-3538](https://opensupplyhub.atlassian.net/browse/OSDEV-3538) - Show the claim quality warnings (OSDEV-3489) on the claim form and the claimed-facility details form, and report dismissals (OSDEV-3537). While `enable_claim_name_address_edit` is on, leaving the claim form's Business step with a name or address that differs from what the location lists calls the check endpoint first (the Continue button reads "Checking..." meanwhile) and shows any warnings in the SLC `ContributionWarningDialog` with "Go back and edit" and "Continue anyway"; continuing stores the dismissed warnings together with the values they were shown for, so the claim submission reports them as `dismissed_warnings` only while those values are unchanged, and editing either field runs the check again. The claimed-facility details form does the same on Save ("Save anyway"), checking only a name or address that differs from what the form loaded, and passes the dismissed list on the `PUT`. Values that match the listing or an earlier dismissal are not checked, and each form re-shows its last check's answer when the same values are submitted again ("Go back and edit" and then continuing with nothing changed) rather than repeating the request, which the endpoint's `DuplicateThrottle` would answer with a `429`. A failed check request never blocks: the step advances or the save proceeds as if nothing had been flagged, matching the backend's fail-open behavior. `ContributionWarningDialog` gains an optional `submitAnywayLabel` prop (default unchanged); a shared `util/claimQualityCheck.js` holds the request and a case- and whitespace-insensitive comparison that approximates the backend's own (which is looser), used only to skip requests that cannot be needed.
* [OSDEV-3239](https://opensupplyhub.atlassian.net/browse/OSDEV-3239) - The production location profile's data-source legend no longer sits full width directly under the OS ID. `OsIdBadge` and `DataSourcesInfo` now share one grid row in `ProductionLocationDetailsContent` — the OS ID takes two thirds (with Copy OS ID / Copy Link moved underneath the value) and the legend one third, stacking below the `md` breakpoint. The legend is retitled "Understanding Data Labels" and restyled to 11–12px muted text so it reads as explanatory chrome rather than a page section, and its single open/close toggle is replaced by a two-slide panel: selecting Claimed, Crowdsourced or Spotlight Partners slides in that label's definition and its Learn more link, with a back control returning to the list. Definition copy and destination URLs are unchanged. Both slides share one grid cell, so the panel is always as tall as the taller slide: the row height stays stable while sliding and content is never clipped, and `safe center` keeps content that outgrows the panel from being pushed above its top edge. Focus follows the panel, the off-screen slide leaves the tab order and is hidden with `visibility` once it has moved, the detail is an `aria-label`led group with `aria-expanded`/`aria-controls` on the labels, and the row now carries a single border instead of the two panels meeting on a purple/grey seam.
* [OSDEV-3551](https://opensupplyhub.atlassian.net/browse/OSDEV-3551) - Zone ingestor for polygon-based Spotlight datasets (the enabling build for the Cohort 3 climate datasets such as Aqueduct water stress and LHASA landslide susceptibility). A new **Zone sets** Django admin accepts a GeoJSON FeatureCollection and saves one `Zone` per feature, keeping each feature's geometry and properties (unlike the Polygon admin, which dissolves features into one boundary); the admin names the feature property that supplies each zone's value, and features missing it are rejected with a count. Uploads reuse the existing GeoJSON validation (WGS 84 only, longitude/latitude bounds, valid geometry, 10 MB cap) via a new `parse_feature_collection_polygons` helper, and a re-upload replaces a set's zones atomically so the old zones keep serving until the new file has fully validated. A new config-driven `ZoneSetProvider` is instantiated by the system partner field registry for every active zone set that has a partner field linked, resolving the covering zone at request time with a PostGIS `geom__covers` query (a location exactly on a zone edge still resolves; lowest `feature_index` wins when zones overlap or share an edge) and emitting the zone's label as a string partner field value. The zone set providers sit behind the new `enable_zone_sets` switch (created inactive) and the registry skips the `ZoneSet` query entirely while it is off, so turn it on after the release to serve them; a location outside every zone gets no value and, unlike the hard-wired providers, no warning log line. System providers now look up their partner field and contributor once per instance (the registry hands out fresh instances per request), so serializing many locations costs one query per location per provider instead of three. The admin only lets a set feed a `string`-typed partner field that no built-in provider already serves, and lists inactive partner fields too, so a set can be staged against a field before it is switched on and still edited or retired after its field is deactivated. Values appear in the existing `partner_fields` of the facility details endpoint and of `GET /api/v1/production-locations/{os_id}/` with no front-end change and no reindex; a location in no zone gets no field. The field's title, attribution and source link are the linked `PartnerField`'s `label`, `source_by` and `base_url`/`display_text`. A read-only **Zones** admin lists what an upload produced.

### Architecture/Environment changes
* [OSDEV-3489](https://opensupplyhub.atlassian.net/browse/OSDEV-3489) - The claim name/address quality check reuses the SLC check's Bedrock model (`BEDROCK_SUBMISSION_QUALITY_MODEL_ID`), IAM grant, invocation alarm and budget, so no Terraform change is needed. Its system instructions are overridable per environment through a new optional `CLAIM_QUALITY_INSTRUCTIONS` env var (added to `.env.sample`; empty or unset uses the default baked into `ClaimQualityService`), separate from `SUBMISSION_QUALITY_INSTRUCTIONS` because the framing differs. The two checks share the fail-open and token-usage log lines, now suffixed with `check=slc` or `check=claim`, so the existing `SubmissionQualityCheckFailures` metric filter and alarm (OSDEV-3369) cover both and Logs Insights can tell them apart. `doc/ops/monitoring.md` documents the shared alarms and the claim check's log lines.
* [OSDEV-3525](https://opensupplyhub.atlassian.net/browse/OSDEV-3525) - Updated the local-development `minio` service image from `quay.io/minio/minio` to `ghcr.io/opensupplyhub/minio` (same pinned tag `RELEASE.2025-09-07T16-13-09Z`). Quay.io began blocking anonymous pulls on 2026-09-23, breaking `start_code_quality_dev` and every other workflow that runs `docker compose up` locally. MinIO has no official AWS ECR Public Gallery image (`public.ecr.aws/minio/minio` does not exist — their request for it was closed as out of scope). The fix is a mirror pushed to OS Hub's GitHub Container Registry namespace (`ghcr.io/opensupplyhub/minio`), which allows anonymous pulls without credentials. The long-term fix (automated mirroring to OS Hub's own ECR account) is tracked in [OSDEV-3453](https://opensupplyhub.atlassian.net/browse/OSDEV-3453).
* [OSDEV-3530](https://opensupplyhub.atlassian.net/browse/OSDEV-3530) - Updated terraform global configuration to enable `Block Public Access` setting for account-level.
* [OSDEV-3375](https://opensupplyhub.atlassian.net/browse/OSDEV-3375) - New `contribot_schedule_enabled` Terraform variable (bool, default `true`) governs both ContriBot EventBridge schedules — the fetch rule and the FAILED-list retry rule — via `state = "ENABLED" | "DISABLED"`, so the instance can be paused without destroying anything. Both rules are deliberately governed by the one flag: disabling only the fetch rule leaves the retry rule re-driving `FAILED` lists straight into the state machine, which looks like the pause did not work. Pausing leaves the DynamoDB `__CURSOR__` untouched, so re-enabling resumes from where it stopped rather than backfilling every list uploaded in the meantime. The variable exists because the AWS instance posts to the live Contributor List Approval Queue alongside the legacy Airflow instance and every list was being carded twice, so the schedules were disabled by hand on 2026-09-21; this makes that state declared rather than drift. Previously neither rule set `state` at all, so the provider default (`ENABLED`) meant a hand-disabled rule was drift and the next apply silently switched ContriBot back on. For the Production value in this release see the OSDEV-3545 entry below.
* [OSDEV-3497](https://opensupplyhub.atlassian.net/browse/OSDEV-3497) - Updated transitive dependencies to a safe version: `js-yaml` from `3.15.1` to `3.15.2` and `4.3.1` to `4.3.2`.
* [OSDEV-3531](https://opensupplyhub.atlassian.net/browse/OSDEV-3531) - Bastion access moves from SSH to AWS SSM Session Manager, so tcp/22 can be closed. The bastion gets an IAM instance profile with `AmazonSSMManagedInstanceCore`, and the DB dump/restore and `clear_opensearch` workflow jobs now use SSM port forwarding and Run Command (`deployment/ssm/ssm_tunnel.sh`) instead of SSH. New IAM policies `bastion<Project><Env>SsmCiAccess` (CI) and `bastion<Project><Env>SsmUserAccess` (people) are created but not attached.
* [OSDEV-3545](https://opensupplyhub.atlassian.net/browse/OSDEV-3545) - Set `contribot_schedule_enabled = true` for Production, re-enabling both AWS ContriBot EventBridge schedules. They were disabled by hand on 2026-09-21 after the 2026-09-18 activation carded every list twice on the live Contributor List Approval Queue; the duplicate cards from that window were reconciled the same day under [OSDEV-3540](https://opensupplyhub.atlassian.net/browse/OSDEV-3540) (12 duplicates deleted, 3 AWS-only cards completed by hand), and the blank-column defect that made those cards near-useless is fixed in this same release. ⚠️ **This variable alone does not determine which lists the instance picks up.** The resume point is the DynamoDB `__CURSOR__` item, which takes precedence over `contribot_last_list_id` and was left untouched by the pause, so applying this change on its own resumes from 2026-09-21 and re-cards every list the legacy Airflow instance has processed since. Advancing `__CURSOR__` is a manual deploy-day step that must be performed immediately before the apply, not earlier — see the release instructions below. `contribot_last_list_id` is also refreshed from `9684` to `9721`, the highest list the legacy instance had processed at the code freeze. That variable is not the lever for this change and is never read while the cursor exists — `ListsRepository.get_last_list_id()` consults it only when the `__CURSOR__` item is missing or unparseable — but it had been left three weeks stale, so if the DynamoDB state table were ever recreated the fallback would have fired and re-carded every list still `PENDING` above `9684`. Replacing the silent fallback with a loud failure on a missing cursor is deferred to [OSDEV-2545](https://opensupplyhub.atlassian.net/browse/OSDEV-2545).

### Bugfix
* [OSDEV-3356](https://opensupplyhub.atlassian.net/browse/OSDEV-3356) - Claims dashboard v2 evidence fixes, found on the first real claims after the pilot switch flip (all behind `enable_claims_v2_dashboard`). Links submitted as claim evidence now appear in the Evidence panel as link chips that open in a new tab and show the pipeline-fetched page text inline when the automation note block carries it — previously a claim whose only evidence was a website was shown with none. The chips cover all four URL fields across both claim-flow generations (`facility_website`, `website`, `linkedin_profile` and the new flow's `claimant_linkedin_profile_url`, which `GET /api/facility-claims/{id}/` now returns), normalized and deduplicated exactly as the automation pipeline does so the text lookup keys agree; the claimant-details panel also gains the missing URL rows (v1 dashboard parity). The evidence viewer's extracted/translated text lookup now falls back to a stem match for the note block's legacy evidence keys: the pipeline keyed evidence by derived artifact names (`badge.pdf` → `badge.json`), so the dashboard's exact-name lookup missed on every attachment of every claim — PDFs always showed "No extracted text for this document" and images never showed their translation tabs; the stem fallback recovers the text for every already-posted block, and the pipeline now keys new blocks by the real attachment name. The Verification table's "Claimant Account" row (and its consistency chip) falls back to the claimant's contributor account name when the claim has no `company_name` — new-flow claims never set that field, so the row was blank on all of them.
* [OSDEV-3375](https://opensupplyhub.atlassian.net/browse/OSDEV-3375) - ContriBot approval-queue items created by the AWS instance are no longer near-empty. `MondayBoard` resolves column ids by matching column *titles* against a hardcoded alias list, and the aliases had never been checked against the live Contributor List Approval Queue: only `Processed Data` matched, so **Contributor**, **Link on OS Hub** and **# List Size** were silently left blank on every item the AWS instance created — the write path returns early when a title is unmapped, with no error and no log line, so nothing surfaced. The board's own titles are now the first alias for each column (`Contributor`, `Link on OS Hub`, `# List Size`), with the previous names kept so copies of the board used for parallel runs still resolve; `# Errors` is now populated from the error ratio the notify step already received; and where a board has no separate ID column the contributor id is folded into the contributor text as `Name (1234)`, matching what moderators already read on the live board. Items are also now named `<list name> <contributor email>` rather than the bare list name, matching the convention every existing item on the board follows and which moderators search by — the email was already on the DynamoDB row `notify` reads for its Slack message. The unit tests had asserted against the same invented titles as the code, so the mismatch passed them; the live board's real column ids, titles and types are now pinned as a fixture asserting every column is filled, so title drift fails the suite instead of shipping blank items.

### What's new
* Moderators see complete ContriBot items on the Contributor List Approval Queue again — contributor, OS Hub link, list size and error ratio are populated, and items are named the same way as every other item on the board. No user-facing changes outside the internal moderation queue.
* [OSDEV-3425](https://opensupplyhub.atlassian.net/browse/OSDEV-3425) - Update Navbar icon link to redirect the user to the landing page at `https://info.opensupplyhub.org/home-page` so the user will be able to go back to the home page instead of getting stuck in the platform.
* [OSDEV-2219](https://opensupplyhub.atlassian.net/browse/OSDEV-2219) - The Affiliations dropdown in the claim form now offers **Cascale**, the current name of the organization previously called the Sustainable Apparel Coalition, and no longer offers the former name, so new claims can only record Cascale. Claims submitted before this release keep their stored `Sustainable Apparel Coalition` value and continue to display and save normally, because that value remains valid on the backend. Converting those existing records to the new name, aligning the Certifications/Standards/Regulations list with StandardsMap, and making both lists editable from the Django admin all remain open on OSDEV-2219 and are not part of this release.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
* [OSDEV-3531](https://opensupplyhub.atlassian.net/browse/OSDEV-3531) - After applying Terraform, attach `bastion<Project><Env>SsmCiAccess` to the IAM user whose keys the workflows use for each environment, and `bastion<Project><Env>SsmUserAccess` to people who need bastion access.
* This release sets `contribot_schedule_enabled = true` for Production, so applying it **re-enables** both AWS ContriBot EventBridge schedules (the fetch rule and the FAILED-list retry rule). The legacy Airflow instance is unaffected and continues to process lists; the two run in parallel until [OSDEV-3454](https://opensupplyhub.atlassian.net/browse/OSDEV-3454) retires the legacy DAG.
* ⚠️ **Before applying, advance the ContriBot DynamoDB `__CURSOR__` item to the current maximum facility-list id.** The cursor, not `contribot_last_list_id`, is what the instance resumes from, and it still points at where processing stopped on 2026-09-21. Applying without advancing it makes the AWS instance walk forward through every list the legacy instance has already processed and carded since that date, producing a second batch of duplicate cards on the live Contributor List Approval Queue. This must be done immediately before the apply — doing it earlier leaves a gap covering any list uploaded in between. Record the value set and the time it was set on [OSDEV-3545](https://opensupplyhub.atlassian.net/browse/OSDEV-3545).
* After applying, confirm in the AWS console that **both** EventBridge rules show `ENABLED` — the fetch rule and the FAILED-list retry rule. A successful "Deploy to AWS" workflow run does not prove the `apply` job ran; check the job itself.
* Check the Contributor List Approval Queue and the ContriBot failures Slack channel after the first scheduled run rather than the next working day, so an unexpected backfill is caught after one run instead of accumulating.

## Release 2.30.0

## Introduction
* Product name: Open Supply Hub
* Release date: September 17, 2026

### Database changes

#### Migrations
* `0234_add_note_type_to_facility_claim_review_note.py` - Adds the `note_type` column (`INTERNAL` | `CLAIMANT_MESSAGE` | `CLAIMANT_UPDATE`, default `INTERNAL`) to `api_facilityclaimreviewnote` and its `api_historicalfacilityclaimreviewnote` mirror. See OSDEV-3351.
* `0235_fix_taxonomy_index_triggers.py` - Re-creates the `perform_facility_list_item_indexing`, `perform_facility_match_indexing`, and `perform_source_indexing` procedures with the `facility_type` and `processing_type` columns added to the set they recompute, since [OSDEV-3189](https://opensupplyhub.atlassian.net/browse/OSDEV-3189) made those columns depend on matches and sources. See OSDEV-3428.
* `0236_fix_claim_trigger_taxonomy_columns.py` - Re-creates `perform_facility_claim_indexing` with the `facility_type` and `processing_type` columns added, since approved-claim extended fields count toward both (claim approval/revocation otherwise left them stale). See OSDEV-3430.
* `0237_add_facility_candidate_fields.py` - Adds five candidate columns (`is_candidate`, `polygon`, `confidence`, `external_id`, `source`) to `api_facility` and `api_historicalfacility`. Builds three **partial** indexes `CONCURRENTLY` on `api_facility` only (candidate filter, footprint GiST, and the unique index enforcing the conditional `(source, external_id)` constraint) — each stores only candidate/sourced rows, so they start near-empty and grow with candidate count rather than table size; `api_historicalfacility` gets no new indexes. Also attaches `api_facility_source_requires_external_id` (CHECK: a row with a non-empty `source` must carry an `external_id`, so sourced rows always have an idempotency key). Non-atomic migration. Index builds avoid write blocking entirely; the `ALTER TABLE` statements take brief `ACCESS EXCLUSIVE` locks guarded by a 5s `lock_timeout` — if `migrate` fails with a lock timeout during deployment, rerun it (every statement is idempotent). See OSDEV-3242.
* `0238_add_claims_v2_dashboard_switch.py` - Adds the `enable_claims_v2_dashboard` waffle switch, created inactive, gating the new `/dashboard/claims-v2` route. See OSDEV-3355.
* `0239_add_claimant_updated_at.py` - Adds the nullable `claimant_updated_at` column to `api_facilityclaim` and `api_historicalfacilityclaim`. See OSDEV-3371.
* `0240_claim_attachment_cascade_and_upload_prefix.py` - Changes `FacilityClaimAttachments.claim` from `on_delete=PROTECT` to `CASCADE` (a claim with attachments previously raised `ProtectedError` and aborted the whole facility deletion) and moves the `claim_attachment` FileField's `upload_to` to the `claim_attachments/` prefix. See OSDEV-3370.

#### Schema changes
* [OSDEV-3242](https://opensupplyhub.atlassian.net/browse/OSDEV-3242) - `Facility` gains candidate-distinguishing columns for the Earth Genome satellite-detection integration: `is_candidate` (default `false`, indexed), `polygon` (nullable `geometry(Polygon,4326)` detection footprint, GiST-indexed), `confidence` (nullable float), and `external_id` + `source` (NULL/empty for normal facilities; unique together for ingest idempotency). Purely additive — nothing reads the fields yet. The default-manager exclusion that hides candidates from existing surfaces ships separately in [OSDEV-3380](https://opensupplyhub.atlassian.net/browse/OSDEV-3380).
* [OSDEV-3351](https://opensupplyhub.atlassian.net/browse/OSDEV-3351) - `FacilityClaimReviewNote.note_type` records the direction of each note: `INTERNAL` (moderator to moderator), `CLAIMANT_MESSAGE` (moderator to claimant, emailed), and `CLAIMANT_UPDATE` (claimant to moderator — reserved for the OSDEV-2278 claimant-edit flow; nothing writes it yet). Legacy rows default to `INTERNAL` with no backfill — there is no reliable signal for which old notes were emailed, so direction labels are only trustworthy for notes created after this deploys (data self-corrects as claims churn).
* [OSDEV-3370](https://opensupplyhub.atlassian.net/browse/OSDEV-3370) - `FacilityClaimAttachments.claim` is now `CASCADE` (with a `post_delete` signal removing the stored file from S3), and new attachment uploads get opaque UUID object keys under `claim_attachments/` — the old key format embedded the contributor name, leaking PII into S3 access logs. The uploader's filename stays in `file_name`.
* [OSDEV-3371](https://opensupplyhub.atlassian.net/browse/OSDEV-3371) - `FacilityClaim.claimant_updated_at` records when the claimant last changed the claim (fields or documents). Stamped only by claimant edits — moderator actions bump `updated_at` but not this — so the claims queue can surface claims edited after review started.

### Code/API changes
* [OSDEV-3355](https://opensupplyhub.atlassian.net/browse/OSDEV-3355) - Scaffolding for the claims moderation dashboard v2: a new `/dashboard/claims-v2` route (dark behind the inactive `enable_claims_v2_dashboard` switch, superuser-gated like the rest of the dashboard) rendering a skeleton queue from the real claims API, plus the reusable plumbing the full Queue view (OSDEV-3356) builds on — note-timeline stage derivation (new / awaiting claimant / reply overdue, mirroring the automation pipeline's 15-business-day window), claimant-message templates, and Claims Tracker Jira deep-links. No user-visible change while the switch is off.
* [OSDEV-3356](https://opensupplyhub.atlassian.net/browse/OSDEV-3356) - The full claims moderation dashboard v2 **Queue workspace** on the OSDEV-3355 scaffold (still dark behind the inactive `enable_claims_v2_dashboard` switch, superuser-gated): a stage-grouped, collapsible queue rail with search/region filter/sort and J/K keyboard navigation; a claim workspace with profile anchor, claimant-submitted details, and a five-row verification panel showing tier-1 score chips from the automated review (advisory amber below threshold, never red) plus per-criterion document extracts with jump-to-source once [OSDEV-3458](https://opensupplyhub.atlassian.net/browse/OSDEV-3458) ships; an evidence viewer (inline images, PDFs in a new tab, English/original text tabs) beside a template-driven claimant composer with ★ suggested-draft prefill; approve/deny dialogs where the deny reason is required and clearly marked as emailed to the claimant verbatim, with an optional never-sent internal note; and a full-width activity timeline with an internal note box. The claims list endpoint (`GET /api/facility-claims/`) additionally returns `notes_meta` (note type + timestamp pairs, no note bodies) so the queue derives stages in one request — additive, existing consumers unaffected. The claims-v2 route renders full-width outside the shared dashboard column; all other dashboard pages are unchanged. Attachment URLs already resolve through the OSDEV-2278 authorization-checked download endpoint when the presigned URL field is absent, so this dashboard is compatible with that PR in either merge order.
* [OSDEV-3424](https://opensupplyhub.atlassian.net/browse/OSDEV-3424) - The moderation-event approval endpoints now report the records they created. `PATCH /api/v1/moderation-events/{id}/production-locations/{os_id}/` and `POST /api/v1/moderation-events/{id}/production-locations/` return `item_id` and `match_id` alongside the existing `os_id`. The change is additive, so existing consumers reading `os_id` are unaffected. Previously a client that needed to act on the new contribution — promoting it to the location's primary values, for example — had to call `GET /api/facilities/{os_id}/split/` afterwards and infer which match was the new one by taking its own most recent, which is an extra call reconstructing a fact the server already had and is only reliable while nothing else is writing to that location. Note that the returned `match_id` is only *promotable* from the update (`PATCH`) flow: a newly created production location is created from its own list item, and `POST /api/facilities/{os_id}/promote/` rejects that case, so a client should branch on the flow rather than promoting unconditionally. `FacilityMatch` creation in the shared approval template now returns the created record, surfaced through a `created_facility_match` property.
* [OSDEV-3435](https://opensupplyhub.atlassian.net/browse/OSDEV-3435) - `POST /api/facilities/merge/` now refuses, on the RBA private instance only, a merge that would merge *away* a production location synced from public OS Hub — returning 400 with an explanation naming the record and pointing at merging the other direction instead. The one-way nightly sync upserts by `uuid` and never deletes, so a merge that removes a publicly-synced record locally is only half-applied: that record is recreated on the next run because it still exists publicly, while the aliases and matches the merge re-pointed stay with the target, and the sync cannot repair the result. Only the merged-away record carries that risk — the target survives the merge and none of its synced fields are written — so absorbing a locally-created duplicate *into* a synced record still works, which is the ordinary cleanup case on the instance. The guard is scoped by `INSTANCE_SOURCE` (normalized, with an unrecognized value treated as public OS Hub and logged), so public OS Hub behaviour is unchanged and no new configuration is required; a record with no `origin_source` cannot be shown to be local and is refused, so the check fails closed. Enforced server-side before any writes, and the dashboard now displays the returned explanation rather than a generic failure. New shared helper `api/helpers/rba_instance.py`.
* [OSDEV-3445](https://opensupplyhub.atlassian.net/browse/OSDEV-3445) - The SLC (Single Location Contribution) duplicate-submission check ([OSDEV-2980](https://opensupplyhub.atlassian.net/browse/OSDEV-2980)) and AI data-quality check ([OSDEV-3118](https://opensupplyhub.atlassian.net/browse/OSDEV-3118)) now also run for `UPDATE` submissions (additional information for an existing location), not only new-location `CREATE` submissions. `PATCH /api/v1/production-locations/{os_id}/` accepts the same `?duplicate_override=true` and `?ignore_warnings=true` query parameters as `POST` (only the literal values `true`/`false`; anything else returns `400`), returns the same `409` responses (`duplicate_of` / `warnings`), and the SLC update form shows the same confirmation dialogs and resubmits with the accumulated overrides. The duplicate check uses the same fuzzy name/address/country match for both request types and compares them against each other: an `UPDATE` is matched against the contributor's non-rejected SLC `CREATE` and `UPDATE` events from the last 30 minutes (and a `CREATE` is now matched against recent `UPDATE`s too), rather than on the target `os_id`, because a moderator may attach an update to a different production location than the one the contributor picked, so the submitted name/address is the more reliable identity of the submission. The `duplicate_of` object gains an `os_id` field (the matched event's facility, `null` when the match is a `CREATE`). API-sourced `PATCH` requests are still never checked, and the quality check for updates sits behind the same `slc_submission_quality_check` waffle switch.
* [OSDEV-3438](https://opensupplyhub.atlassian.net/browse/OSDEV-3438) - New `reassert_rba_promotions` management command restores promotions that the one-way sync from OS Hub reverts on the RBA private instance. The sync overwrites every synced field of a shared facility, including `created_from`, so a promotion made on the private instance is silently undone whenever the public record next changes — while the contribution itself survives, because its source, list item, and match are rows created on that instance and the sync only upserts rows that exist publicly. The command therefore derives the reverted set by query rather than from a journal, reading the facility's own history: a facility is out of date when its current `created_from` is not the list item its most recent `Promoted …` history entry names. History is the right source rather than a `PROMOTE_MATCH` processing result on the item, for two reasons — the facility delete flow appends that marker to *every* other matched item, so it does not identify the promoted one; and only history orders a promotion against everything else that has happened to the facility, so a moderator who later promotes a different contribution (including a public one, which is how a promotion gets undone) is authoritative and the facility is left alone instead of being reversed on the next run. Each restore is a single promote mirroring the promote endpoint: canonical fields, `created_from`, a `PROMOTE_MATCH` processing result, and a `Promoted … over … (re-asserted after sync)` change reason that the facility history parser still recognises — and which makes the re-assertion itself the facility's latest promotion, so repeat runs make no writes. The facility and list item rows are locked and re-read inside the transaction, and the facility is saved with `update_fields`, so a concurrent write — to an unrelated facility field, or to the item’s `processing_results` — is not overwritten from a stale copy. Items with no geocoded point are skipped rather than failing on save, and an item that has become another facility's `created_from` is reported as a named conflict rather than a swallowed `IntegrityError`. Supports `--dry-run` and `--limit`, and refuses to run outside the RBA instance unless `--allow-non-rba-instance` is passed. Nothing schedules it yet — it is run manually, and the RBA instance is its intended target; `--allow-non-rba-instance` permits an explicit run elsewhere.
* [OSDEV-3440](https://opensupplyhub.atlassian.net/browse/OSDEV-3440) - Added `scripts/rba_address_batch/`, a standalone tool a private-instance administrator can run themselves to bulk-apply address corrections from a CSV and promote each one to the location's primary address. Submitting an address does not change what a location displays — a contribution has to be promoted first — which is four operations per record through the interface. The tool performs the submit, approve, discover and promote calls per row, journals each step so an interrupted run skips finished records and picks a part-finished one up where it stopped, rather than repeating submissions or promotions that already landed, and writes a verification report for a human to review before the batch is treated as done. Read-only `--dry-run` mode confirms the token is a superuser (approve and promote both require one) and that every location exists. Optional `lat`/`lng` columns skip server-side geocoding, which is the most common cause of rejected rows. It refuses to run against public OS Hub, where bulk-promoting one contributor's submissions would override other contributors' data. No platform code changes; configuration is entirely by environment variable. Requires [OSDEV-3438](https://opensupplyhub.atlassian.net/browse/OSDEV-3438), in this same release, to be deployed before a batch is run on any instance that receives the one-way sync, otherwise the promotions it applies are reverted. It already reads the created `match_id` from the approval response when present, so it needs no change once [OSDEV-3424](https://opensupplyhub.atlassian.net/browse/OSDEV-3424) ships.
* [OSDEV-3351](https://opensupplyhub.atlassian.net/browse/OSDEV-3351) - `POST /api/facility-claims/{id}/message-claimant/` now records its review note as `CLAIMANT_MESSAGE`; `POST /api/facility-claims/{id}/note/` records `INTERNAL`. Claim detail responses include `note_type` on each note, enabling the claims dashboard v2 to label the activity timeline and derive queue stages (new / awaiting claimant / reply overdue).
* [OSDEV-3411](https://opensupplyhub.atlassian.net/browse/OSDEV-3411) - `SubmissionQualityProcessor` now logs, at `INFO`, the judged SLC submission fields (`name`, `address`, `country`, as received before cleaning) plus a short SHA-256 digest of the whole request body each time the LLM quality check runs, together with the contributor ID and the warning types raised (empty when nothing was flagged), and again when a resubmission bypasses the check via `ignore_warnings=true`. Comparing the two lines for a contributor in CloudWatch shows whether the warnings led to different data being submitted; the digest reveals whether any other field changed without recording its content. Free-text fields such as `notes` and source details are never logged. No response or persistence changes.
* [OSDEV-3437](https://opensupplyhub.atlassian.net/browse/OSDEV-3437) - `GET /api/facilities-download/` gains a `data_center_information` column, always present as the last column of a full (non-embed) download. For a facility classified as a data center (a `facility_type` ExtendedField resolving to "Data Center", the same rule `is_data_center` uses), the cell is a JSON object of every contributed data-center-specific field (`ExtendedField.DATA_CENTER_FIELDS`, OSDEV-2568 — capacity, PUE, power/water usage, named entities, building/area figures, operational status, etc.), keyed by field name; a field contributed more than once (e.g. from different list items) keeps every value as a list rather than the last write silently winning. Every other facility gets an empty cell. New stateless `DataCenterDownloadHelper` (`api/serializers/facility/data_center_download_helper.py`) reads the already-loaded `extended_fields` payload on each row, so no per-row database query is added to the paginated bulk download.
* [OSDEV-3370](https://opensupplyhub.atlassian.net/browse/OSDEV-3370) - Claimant-facing pending-claim API (parent [OSDEV-2278](https://opensupplyhub.atlassian.net/browse/OSDEV-2278)): `GET/PATCH /api/facility-claims/{id}/pending/` (view/edit own PENDING claim; owning contributor only, everything else 404s so claim ids don't leak; validation shared with claim creation via `EditPendingClaimSerializer`, with `allow_null` on the clearable numeric/date fields so a partial PATCH can actually clear a value), `POST/DELETE /api/facility-claims/{id}/attachments/` (the 20-file cap now applies to the claim's lifetime, and magic-byte content validation rejects e.g. HTML posing as a PDF), and `GET /api/facility-claims/{id}/attachments/{id}/download/` (owner or superuser; 302 to a 60-second single-object presigned URL minted by a dedicated STS signing role). Raw `claim_attachment` storage URLs are removed from every API payload — the moderator dashboard uses the download endpoint too. Mutating endpoints take a `select_for_update` row lock on the claim so concurrent uploads cannot race past the attachment cap.
* [OSDEV-3371](https://opensupplyhub.atlassian.net/browse/OSDEV-3371) - `GET /api/facilities/claimed/` accepts a `statuses` parameter (validated; default stays APPROVED-only for existing consumers). Every claimant save sends a `claim_updated_by_claimant` notification to `NOTIFICATION_EMAIL_TO` (deferred with `transaction.on_commit`; lists changed field names and document add/removals by filename — never documents or URLs). The message-claimant email templates now direct claimants to update their pending claim on the platform (My Account > My Facilities) instead of replying with attachments, with replying kept as a fallback. Claim list/detail payloads and the claims-queue XLSX export include `claimant_updated_at` ("Updated by Claimant" column).
* [OSDEV-3374](https://opensupplyhub.atlassian.net/browse/OSDEV-3374) - The staff claim-details payload (`GET /api/facility-claims/{id}/`) exposes each attachment's opaque S3 `storage_key` and the claim's `claimant_updated_at`, so the automated-claims pipeline can read documents directly via IAM instead of presigned URLs and reprocess claims edited after their last run. The claimant-facing pending payload exposes neither.
* [OSDEV-3459](https://opensupplyhub.atlassian.net/browse/OSDEV-3459) - `sync_databases` now runs `reassert_rba_promotions` at the end of each successful run on the RBA instance, so promotions the one-way sync just reverted are restored in the same job rather than waiting for someone to run the command by hand. The re-assert is what has to follow the overwrite; putting it in the sync command itself avoids a second schedule guessing how long a checkpointing sync takes, and a second Batch job that would need its own Django environment. `--dry-run` is passed through. Outside the RBA instance the hook is skipped, matching the command's own guard. A re-assert failure exits non-zero without being relabelled a sync failure; because it shares the `db_sync` job, a conflict can be retried with that job's existing retry policy (the restore is idempotent; a `created_from` collision is reproduced rather than cleared).

### Architecture/Environment changes
* [OSDEV-2644](https://opensupplyhub.atlassian.net/browse/OSDEV-2644) - **Code Quality** now skips jobs whose trees did not change in the PR, via `dorny/paths-filter` and job-level `if` (not workflow `paths`, so required checks still report). Docs, `deployment/`, `src/batch`, `src/anon-tools`, `src/kafka-tools`, `src/maintenance-page`, and other unmapped paths skip the heavy suites. Matching trees still run React, Django `api`, countries, contricleaner, Dedupe Hub, ContriBot, and integration. Countries and contricleaner run only for their app plus Django image/deps (`Dockerfile`, `requirements.txt`, `docker-compose.yml`), not `oar/**` or `manage.py`. Flake8 skips `manage.py`, `settings.py`, and `api/migrations`. Changing `.github/workflows/code_quality.yml` forces every job.
* [OSDEV-3350](https://opensupplyhub.atlassian.net/browse/OSDEV-3350) - ContriBot Slack notifications from non-production environments are now prefixed with the environment name (e.g. `[TEST] New list …`), so test and production runs posting to the same Slack channels are distinguishable at a glance. Production messages are unchanged. The notify Lambda receives the new `ENVIRONMENT` Terraform variable; no tfvars changes are needed (`environment` is already set per env).
* [OSDEV-3224](https://opensupplyhub.atlassian.net/browse/OSDEV-3224) - Added CloudWatch error monitoring for AWS Lambda, resolving the Vanta SOC 2 test "Serverless function error rate monitored (AWS)", which was failing on nine ContriBot functions (`fetch_lists`, `process_list` and `notify` across Production, Staging and RBA). A new `alarm…LambdaErrors` in `deployment/terraform/alarms.tf` watches the `AWS/Lambda` `Errors` metric with **no `FunctionName` dimension**, so it covers every Lambda in the environment's region at once — the nine flagged functions plus `AlertBatchFailures`, `AlertStepFunctionsFailures`, `ContribotRetryFailedLists` and `NlbTargetsRegistrar` — and, more importantly, covers any function added later, so a new Lambda cannot silently re-fail the test the way a set of per-function alarms would. It pages when the 5-minute `Sum` exceeds the new `lambda_errors_alarm_threshold` variable (default **0**, i.e. any error), with `evaluation_periods = 1` and `treat_missing_data = notBreaching` because an idle environment publishes no datapoints at all. Notifications reuse the existing `aws_sns_topic.global` → AWS Chatbot → Slack path established by [OSDEV-2867](https://opensupplyhub.atlassian.net/browse/OSDEV-2867), so there is no new alerting wiring and no tfvars change in any environment.
* [OSDEV-3402](https://opensupplyhub.atlassian.net/browse/OSDEV-3402) - **[SOC 2]** Dependency vulnerability remediation across the Django, Dedupe Hub, and React trees:
  * **Kafka client** — `aiokafka` 0.8.0 → 0.12.0 in `src/django/requirements.txt` and `src/dedupe-hub/api/requirements.txt`, with `kafka-python` dropped from both. aiokafka has vendored kafka-python's code since 0.9.0, so the separate pin no longer served a purpose — and it was actively blocking the bump, because aiokafka 0.8.0 imports `collect_hosts` from `kafka.conn`, which kafka-python relocated to `kafka.cluster` after 2.2.0 (the Django image failed at `collectstatic` with `ImportError`). Dedupe Hub's `app/main.py` now imports `TopicPartition` from `aiokafka` rather than `kafka`; `AIOKafkaProducer`/`AIOKafkaConsumer` call sites are unchanged, as neither service passes `api_version` or uses compression codecs.
  * **Django deps** — `src/django/requirements.txt`: `djangorestframework` 3.16.1 → 3.17.2, `djangorestframework-gis` 1.2.0 → 1.2.1.
  * **Dedupe Hub deps** — `src/dedupe-hub/api/requirements.txt`: `typing-extensions` 4.7.1 → 4.16.0, required by aiokafka 0.12.0 (`>=4.10.0`). Nothing else in the file constrains it — `fastapi[all]` 0.75.0, `dedupe`, `SQLAlchemy` 1.4.49 and `geoalchemy2` declare no bound, and pydantic 1.10.x asks only for `>=4.2.0` — and the `TypedDict` / `DefaultDict` imports in the matching DTOs and `gazetteer_matcher.py` are unaffected in 4.16.
  * **Frontend** — Floated `browserslist` to 4.28.8 via `src/react/yarn.lock` only, clearing GHSA-c83g-rgw3-j3cx and GHSA-73wf-gq98-2v4g (both `<=4.28.6`). The tree carried two copies; the stale 4.24.4 one was the vulnerable resolution, and both now dedupe onto 4.28.8, which `@babel/helper-compilation-targets` (`^4.24.0`) and `core-js-compat` (`^4.28.1`) already accept. No new `resolutions` pins, and no other package resolutions changed.
* [OSDEV-3223](https://opensupplyhub.atlassian.net/browse/OSDEV-3223) - **[SOC 2]** Upgraded every Python Lambda off the deprecated 3.8/3.10 runtimes (3.10 loses AWS support October 31, 2026; 3.8 already lost support in October 2024) to Python 3.13, the latest runtime with full `pandas`/`numpy` wheel support (3.14 has none yet). `runtime` bumped in Terraform for `alert_batch_failures`, `alert_sfn_failures` (`deployment/terraform/lambda.tf`, 3.8→3.13), the four ContriBot Lambdas — `contribot_fetch_lists`, `contribot_process_list`, `contribot_notify`, `contribot_retry_failed_lists` (`deployment/terraform/contribot_lambda.tf`, 3.10→3.13) — and `nlb_targets_registrar` (`database-private-link-provider/lambda-nlb-registrar.tf`, 3.10→3.13). `contribot_process_list`'s Makefile now cross-compiles its dependency zip against `PYTHON_VERSION = 3.13` so bundled `numpy`/`pandas`/`rapidfuzz` wheels match the runtime; the ContriBot CI test job and `pyrightconfig.json` follow suit. Also fixed four regex literals in `lib/contribot.py` that raised `SyntaxWarning` under Python 3.12+ (unescaped `\s`/`\.` in ordinary strings, now raw strings) — no behavioral change.
* [OSDEV-3369](https://opensupplyhub.atlassian.net/browse/OSDEV-3369) - Added a CloudWatch metric filter and alarm on the SLC submission quality check's fail-open log line (`Submission quality check failed` in the app log group), alerting through the existing SNS → Chatbot → Slack path. The check deliberately fails open — any Bedrock error is logged and the submission proceeds without warnings — so an outage is invisible to contributors and moderators; in production the check failed silently from Aug 28–31, 2026 because the production AWS account lacked the AWS Marketplace subscription for the Bedrock model (each new model must be enabled once per AWS account before the ECS task role, which holds only `bedrock:InvokeModel`, can invoke it). The alarm fires on a single failure within an hour (organic SLC volume is low, and systemic causes fail every call) and treats missing data as OK, since zero failures is the normal state. The custom metric is namespaced per environment because Production, Staging, and RBA share an AWS account. No application behavior changes and no tfvars changes are needed.
* [OSDEV-3370](https://opensupplyhub.atlassian.net/browse/OSDEV-3370) - New `claim_attachments_signer` IAM role (assumed by the app task role, `s3:GetObject` on the files bucket) signs the 60-second attachment download URLs; the app task definition gains the `CLAIM_ATTACHMENTS_SIGNING_ROLE_ARN` env var (unset falls back to default storage URLs, so local/MinIO dev is unaffected). The files-bucket policy denies any presigned request older than 15 minutes on the `claim_attachments/` prefix (`s3:signatureAge`), capping a leaked URL's usable life at the policy layer; other presigned consumers (facility-list downloads, partner icons in CloudFront-cached responses) are deliberately untouched.
* [OSDEV-3374](https://opensupplyhub.atlassian.net/browse/OSDEV-3374) - New `claim_attachments_reader_role_arns` Terraform variable (default empty): role ARNs listed there — the automated-claims Lambda execution role — get a cross-account `s3:GetObject` bucket-policy grant scoped to `claim_attachments/*`. With the default empty list the statement is not emitted at all.
* [OSDEV-3459](https://opensupplyhub.atlassian.net/browse/OSDEV-3459) - **Batch failure alerting extended to the sync queue.** The `AlertBatchFailures` rule matched only the default job queue, so a FAILED nightly database sync — including a promotion re-assert that fails at the end of that same job — raised no alert at all. Its event pattern now also covers the sync queue on the instance that runs it. Alerts continue to go to Rollbar via the existing Lambda; no new alerting path was added. The export_csv queue is still outside the pattern and is left for separate work.
* **Local/CI MinIO image moved off Docker Hub.** `docker-compose.yml` now pulls MinIO from `quay.io/minio/minio`, pinned to `RELEASE.2025-09-07T16-13-09Z`, instead of the unpinned `minio/minio:latest`. MinIO delisted its entire `minio` Docker Hub organisation on 11 September 2026 — both `minio/minio` and `minio/mc` return `object not found` from the Hub API, and an anonymous registry pull now 401s — which broke the **Code Quality** integration job for every pull request at the *Build & Run OS Hub* step (`pull access denied for minio/minio`), before any test ran. Runners that still held a cached layer kept passing for about an hour afterwards, so the breakage first looked intermittent rather than total. `quay.io/minio/minio` is MinIO's own mirror and still serves the same releases; the pinned image behaves identically and still ships `/usr/bin/mc`, which the service's `mc ready local` healthcheck depends on. Pinning to a release tag rather than re-chasing `latest` also stops a future upstream change from altering the local stack without warning. **Deployed environments are unaffected** — MinIO is only the local/CI stand-in for S3, appears nowhere in `deployment/`, and the `AWS_S3_ENDPOINT_URL` override that points at it is gated behind `DEBUG` in `oar/settings.py`; deployed environments use AWS S3 directly and run their containers from ECR.

### Bugfix
* [OSDEV-3506](https://opensupplyhub.atlassian.net/browse/OSDEV-3506) - The Dedupe Hub gazetteer now indexes the facilities and confirmed matches created since it was built, so a new upload can match production locations added after the service last started. Previously the matching index only ever reflected the database as it stood when the running task last cold-started, so a facility became matchable only when Dedupe Hub restarted, and overlapping uploads in between silently minted duplicate OS IDs. Does not retroactively merge the duplicates already created; those still need a moderator merge.
* [OSDEV-3462](https://opensupplyhub.atlassian.net/browse/OSDEV-3462) - A facility's **Facility Type** added by editing an already-approved claim's "Facility / Processing Types" now actually surfaces in the search filter. `api_facilityindex.facility_type` (fixed correctly by OSDEV-3430) was never the problem — the Logstash filter that builds the OpenSearch `location_type` field (`src/logstash/scripts/production_locations/location_type.rb`) read only the matched-taxonomy slot of each `matched_values` entry and silently dropped it when that slot was null, with no fallback to the raw submitted value. Claim-sourced facility types always skip taxonomy matching by design, so that slot is always null for them, meaning a claim-edited facility type was silently dropped from search every time, indefinitely — not a sync delay. The sibling `processing_type.rb` already read the raw-value slot and was unaffected. Fixed by falling back to the raw value when the matched slot is null, mirroring the fallback already present in the `index_facility_type()` SQL function.
* [OSDEV-3430](https://opensupplyhub.atlassian.net/browse/OSDEV-3430) - Approving or revoking a claim now refreshes the **Facility Type** and **Processing Type** search-filter columns. `index_facility_type`/`index_processing_type` count approved-claim extended fields, but the claim indexing trigger never recomputed the two columns, so a revoked claim's types kept appearing in the filters and an approved claim's types didn't appear until an unrelated event re-indexed the facility. Follow-up to OSDEV-3428.
* [OSDEV-3428](https://opensupplyhub.atlassian.net/browse/OSDEV-3428) - Locations approved via a moderation event (the v1 `production-locations` API and the SLC form) no longer come out invisible to the **Facility Type** and **Processing Type** search filters. Since 2.29, [OSDEV-3189](https://opensupplyhub.atlassian.net/browse/OSDEV-3189) made the `api_facilityindex.facility_type`/`processing_type` columns count only extended fields backed by an active `FacilityMatch` — but the approval path computed the columns before the match existed and no trigger recomputed them afterwards, so they stayed empty (the profile page, which reads extended fields directly, looked correct). Fixed twice over: the match, source, and list-item indexing procedures now recompute both columns whenever their tables change (which also fixes the columns going stale when a match or source is later deactivated), and the approval sequence stamps extended fields after the match is created. Locations approved between the 2.29 deploy and this release are re-indexed by the backfill command in the release instructions.
* [OSDEV-3352](https://opensupplyhub.atlassian.net/browse/OSDEV-3352) - `GET /api/facility-claims/{id}/` no longer raises `AttributeError` (HTTP 500) for decided claims whose `status_change_by` is null (legacy rows); the decider now serializes as null.
* [OSDEV-3367](https://opensupplyhub.atlassian.net/browse/OSDEV-3367) - **Destroy Environment** now empties the ECR repositories reliably, so Pre-prod teardown no longer fails at its final step with `RepositoryNotEmptyException` and no longer needs the repositories cleared by hand in the AWS console. Since [OSDEV-2646](https://opensupplyhub.atlassian.net/browse/OSDEV-2646) switched image publishing to `docker buildx bake --push`, buildx attaches a provenance attestation by default, so each commit tag is pushed as an OCI image index with two untagged children (the image manifest and the attestation). ECR refuses to delete a child while its index still references it, so `deployment/delete_ecr` — which passed every digest into one `batch-delete-image` call — could only ever strip the indexes and orphan the children, and its trailing `|| true` reported success anyway. The script now deletes in passes until `list-images` comes back empty, chunks digests to respect the 100-ID limit of `batch-delete-image` (the previous single call would have failed outright on any repository holding more than 100 images), and exits non-zero if a repository is still not empty, so the failure surfaces in `clean_ecr_repositories` in seconds instead of 23 minutes into `terraform destroy`.
* [OSDEV-3216](https://opensupplyhub.atlassian.net/browse/OSDEV-3216) - ContriBot no longer mishandles three contributor file shapes that were carried into the Lambda rebuild from the Airflow implementation. **Files above the 10,000-row limit are now rejected instead of trimmed.** Previously the frame was cut to 10,000 rows and processing continued, but the report's row count and error ratio described the *truncated* frame, so it read as a complete review of the file; approving on that basis ingested every row, including those nothing had examined. `process_list` now fails such a list, so it is marked `FAILED`, routed to `notify`, and the contributor can be asked to split the file. (The limit itself stays: the duplicate scan compares every row pair, so cost grows with the square of the row count.) A file with no `address` column raised `AttributeError: no attribute 'address'` in `check_name_address_duplicates` and `check_for_country_name_in_address`, aborting the run even though the missing column had already been recorded as `T0003`; both now check the column is present. The unrecognised-column finding (`T0008`) passed `column=` where the signature takes `column_name=`, leaving the finding's column name blank — both are now passed, since the record needs one and the message template renders the other. Regression tests cover all three.
* [OSDEV-3349](https://opensupplyhub.atlassian.net/browse/OSDEV-3349) - **Deploy to AWS** now deletes the Terraform planfile from `s3://oshub-settings-<env>/terraform/` after a successful apply. The object is the handoff between `init-and-plan` and `apply`, so it cannot be removed after plan; it was previously left in the settings bucket indefinitely and can contain sensitive values from state. A failed apply still keeps the file so **Re-run failed jobs** can download it. `deploy-mode: terraform-plan` is unchanged — apply never runs, so the review copy stays in S3.
* [OSDEV-3224](https://opensupplyhub.atlassian.net/browse/OSDEV-3224) - Fixed the two alerting Lambdas, `func…AlertBatchFailures` and `func…AlertStepFunctionsFailures`, failing every invocation with `Runtime.ImportModuleError: No module named 'alert_sfn_failures'`. Three faults compounded. The committed archives were built by hand from the wrong directory in 2023, so each one held `Makefile`, `requirements.txt` and `src/<name>.py` — putting the handler module one level below the archive root, where the configured handler `<name>.handler` cannot find it — and carried no bundled dependencies at all, so `import rollbar` would have failed next. Each function's `Makefile` has always produced the correct layout (`cd src && zip -qXr ../<name>.zip .`, after pip-installing requirements into `src/`), and `deployment/infra plan` has run it on every deploy since, but **`source_code_hash` was commented out** on both `aws_lambda_function` resources: with nothing describing the archive's contents, a rebuilt zip was never a diff and `apply` never re-uploaded it, so the 2023 bytes stayed deployed for three years. `source_code_hash` is now active on both. The archives are also gitignored — a zip is a build artifact, and committing one is what let these rot — and `deployment/infra` now treats them like the ContriBot archives: `CONTRIBOT_LAMBDAS` becomes `LAMBDA_ARCHIVES` with the two alert functions added, which removes the special-cased `make` calls and gives them the same build-at-plan → S3 → byte-identical-at-apply handoff, plus the build-before-destroy that `filebase64sha256()` now requires of them. The two Lambda@Edge archives are deliberately excluded: they have no `Makefile` and stay committed. Both functions also move from the `python3.8` runtime (deprecated Oct 2024; AWS blocks function updates from Mar 3, 2027) to `python3.13`, and `rollbar` is bumped `0.16.3` → `1.4.0` to match — 0.16.3 declares support only through Python 3.8, while 1.4.0 declares `Requires-Python >=3.10` and classifiers through 3.14. No code change was needed: the three APIs these functions use (`rollbar.init`, the `@rollbar.lambda_function` decorator, `rollbar.report_message`) are unchanged in 1.4.0. `func…AlertStepFunctionsFailures` is wired into the state machine at `sfn.tf`, so it only runs when a state machine has already failed — rare enough that a broken alerter went unnoticed for three years, and precisely the class of silent failure the new `alarm…LambdaErrors` above is there to catch.

### What's new
* [OSDEV-2278](https://opensupplyhub.atlassian.net/browse/OSDEV-2278) - Claimants can now view and edit their own pending facility claims directly on OS Hub: My Account > My Facilities lists PENDING claims alongside approved ones (status chip per row), and opening a pending claim shows the full claim form for updating any detail plus a documents section for uploading new evidence or removing a document — replacing the email-based document exchange that raised the PII/SOC 2 concern. The Claims Team is notified on every claimant save.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
* After deployment, run the one-off backfill for locations approved via moderation events between the 2.29 deploy and this release (targeted: only rows with facility_type/processing_type extended fields are touched):
    * `backfill_facility_index --fields facility_type,processing_type`
* [OSDEV-3374](https://opensupplyhub.atlassian.net/browse/OSDEV-3374) - Optional per environment: set `claim_attachments_reader_role_arns` in tfvars to the automated-claims Lambda execution role ARN to enable direct S3 attachment reads (the pipeline falls back to the API download endpoint until this is set).
* The private instance needs this release's Batch image deployed before `sync_databases` will re-assert promotions (OSDEV-3459). **Deploy to AWS** with `deploy-mode` set to `terraform-plan-and-apply` is also required so the widened `AlertBatchFailures` event pattern covers the sync queue; other environments apply only that alert change.


## Release 2.29.1

## Introduction
* Product name: Open Supply Hub
* Release date: August 28, 2026

### Architecture/Environment changes
* [OSDEV-3236](https://opensupplyhub.atlassian.net/browse/OSDEV-3236) - Turned on `pgaudit` session auditing by setting `pgaudit.log` to `ddl,role`, completing the two-phase rollout started by [OSDEV-2997](https://opensupplyhub.atlassian.net/browse/OSDEV-2997) in 2.29.0 and resolving the Vanta SOC 2 test `aws-rds-pgaudit-enabled`. The only code change is the `rds_pgaudit_log` default in `deployment/terraform/variables.tf`, from `none` to `ddl,role`. Auditing now records schema changes (`CREATE`/`ALTER`/`DROP` of tables, indexes, functions) and privilege changes (`GRANT`, `REVOKE`, `CREATE`/`ALTER`/`DROP ROLE`). `read` and `write` stay excluded because logging every SELECT, or every write on the ingestion path, would multiply log volume. The split into its own release is deliberate: `CREATE EXTENSION pgaudit` installs the event triggers that supply object type and object name for DDL records, and it can only run once the library is loaded at server start, so 2.29.0 had to load the library and create the extension first. `pgaudit.log` carries `apply_method = "pending-reboot"`, so each environment needs a Terraform apply plus a reboot.

### Release instructions
* [OSDEV-3236](https://opensupplyhub.atlassian.net/browse/OSDEV-3236) - Apply the `pgaudit.log` change, per environment. **Prerequisite**: 2.29.0's pgaudit steps must be complete in that environment — `SELECT extname FROM pg_extension WHERE extname = 'pgaudit';` must return a row. Do not proceed otherwise: enabling the `ddl` class without the extension produces DDL records with no object type or object name, which is the exact failure the two-release split exists to prevent.
    1. Run **Deploy to AWS** with `deploy-mode` set to `terraform-plan-and-apply`. This applies the parameter change without rebuilding images, updating the ECS services, or running migrations. Check the plan in `s3://<settings-bucket>/terraform/` first: it should show `aws_db_parameter_group.default` changing and nothing else — in particular no `aws_ecs_task_definition` or `aws_ecs_service` changes.
    2. Reboot the instance: `aws rds reboot-db-instance --db-instance-identifier opensupplyhub-enc-<env>`. Every environment runs `rds_multi_az = false`, so this is a hard restart with roughly 30-120 seconds of database downtime rather than a failover. Schedule it for Production.
    3. Verify: `SHOW pgaudit.log;` (expect `ddl,role`). Then run a harmless DDL statement and confirm its audit record carries a populated object type and object name — that is what proves the extension was created before the class was enabled. Setting `pgaudit.log_client = on` and `pgaudit.log_level = notice` in the session shows the records directly in psql instead of the RDS log files.
    4. Re-run the Vanta test `aws-rds-pgaudit-enabled` and confirm the environment passes. Check it only at this point — between 2.29.0 and 2.29.1 the test is expected to fail, and that is not a regression.
* Run the sequence on Development and Staging before Production.


## Release 2.29.2

## Introduction
* Product name: Open Supply Hub
* Release date: August 31, 2026

### Architecture/Environment changes
* [OSDEV-3350](https://opensupplyhub.atlassian.net/browse/OSDEV-3350) - **This release activated the AWS ContriBot instance in production.** Production was the only environment missing the two non-secret ContriBot variables, so Terraform defaults applied: `contribot_last_list_id` (default `"NaN"`, which made the fetch Lambda raise `ValueError: Invalid LAST_LIST_ID` on every scheduled run before it reached the API) and `contribot_google_drive_shared_directory_id` (default empty, which would have failed report upload). Setting both is what started production list processing on the AWS instance. Configuration only - no image, service, schema or database parameter change. `contribot_last_list_id` is `9636`, so the instance starts at list 9637 and does not reprocess lists the legacy instance already handled. `contribot_monday_board_id` points at the live approval-queue board, so ContriBot items appear alongside real moderation work. The legacy EC2 instance keeps running in parallel; retiring it is gated on verified production health and tracked on [OSDEV-2545](https://opensupplyhub.atlassian.net/browse/OSDEV-2545) and [OSDEV-3454](https://opensupplyhub.atlassian.net/browse/OSDEV-3454).

### Release instructions
* Run **Deploy to AWS** with `deploy-mode` set to `terraform-plan-and-apply`. No reboot, migration or reindex is required.


## Release 2.29.0

## Introduction
* Product name: Open Supply Hub
* Release date: August 28, 2026

### Database changes

#### Migrations
* `0224_add_anonymize_slc_sources_switch.py` - Adds the `anonymize_slc_sources` waffle switch, active by default. See OSDEV-3142.
* `0225_add_is_anonymized_to_source.py` - Adds the `Source.is_anonymized` boolean column (default `False`) and replaces the facility index functions `index_contributors`, `index_created_from_info`, `index_contributors_id`, `index_item_sectors`, `index_facility_names`, `index_facility_addresses`, `index_facility_list_items`, and `index_extended_fields` so anonymized sources keep their contributed data indexed while their contributor attribution is hidden. No backfill or reindex is required: no existing source is anonymized, the recomputed attribution values are unchanged for existing rows, and serializers read the new JSON keys with safe defaults. See OSDEV-3142.
* `0226_add_slc_submission_quality_check_switch.py` - Adds the `slc_submission_quality_check` waffle switch (created active, so behavior is unchanged on deploy) that controls the LLM-backed SLC submission quality check. See OSDEV-3118.
* `0227_facilitylistitem_ai_usage_notes_and_more.py` - Adds the seven per-row provenance columns to `api_facilitylistitem` (`source_name`, `source_link`, `information_source_type`, `date_of_source`, `notes`, `data_collection_methodology`, `ai_usage_notes`), all nullable and blank-able so every existing row and every non-data-center contribution is unaffected. Also updates the `field_name` choices on `ExtendedField` and `HistoricalExtendedField` to cover the 57 data-center field names. The choices update is an `AlterField` on validation metadata only — no column type change, no backfill, and no reindex. See OSDEV-3070 / OSDEV-3071, OSDEV-3066 and OSDEV-3233.
* `0228_create_polygon.py` - Adds the `Polygon` table: a reusable, named geographic boundary (an auto-generated unique `uuid` for joining, unique variable-style `name` — letters, digits, and underscores only — an optional human-friendly `display_name`, `description`, and a `geom` `MultiPolygonField` in EPSG:4326) that is not tied to country borders. Polygons may be any shape, including multiple disjoint parts and polygons with holes. `Polygon.get_production_locations()` returns the OS Hub production locations within a given boundary via the existing `location__within` PostGIS lookup, optionally narrowed by an allowlist of core-field filters (e.g. `{'country': ['IN'], 'sector': ['Apparel']}`) applied in the same query. Boundaries are added through the Django admin by pasting or uploading GeoJSON (a bare `Polygon`/`MultiPolygon`, a `Feature`, or a `FeatureCollection`, which are parsed, merged, and validated before saving); GeoJSON that declares a non-WGS-84 coordinate system, or whose coordinates fall outside valid longitude/latitude ranges, is rejected with a clear form error. This is foundational infrastructure for future boundary-driven features (e.g. per-region partner fields) rather than a user-facing change on its own; related context in [OSDEV-3125](https://opensupplyhub.atlassian.net/browse/OSDEV-3125).
* `0229_add_partner_field_polygon_link.py` - Adds an optional `polygon` link (a ForeignKey) from `PartnerField` to `Polygon`, so a polygon-driven partner field points at its coverage boundary through the database. The link is rename-proof, and deleting a polygon a field points at is blocked.
* `0230_setup_india_labour_line_partner_field.py` - Creates the `india_labour_line_helpline` partner field, or adopts and normalizes the manually-created production row (it is not deleted, so its contributor assignment survives): protected system field mirroring `mit_living_wage`, helpline number in `display_text` (which stays admin-editable on protected fields), coverage polygon linked automatically when a polygon named `india_labour_line_helpline_areas` exists.
* `0231_index_facility_processing_raw_values.py` - Rewrites the facility and processing type index functions and adds supporting indexes so unmatched contributor-submitted raw values remain searchable. The indexes retain only profile-visible values from an approved claim or an active match with an active source, and exclude placeholder and legacy junk values. See OSDEV-3189.
* `0232_create_facility_processing_value_index.py` - Adds trigger-maintained case-insensitive facility and processing type value aggregates, including distinct-location counts and submitted-casing variants used by processing type suggestions. Runs non-atomically in two steps so the `SHARE ROW EXCLUSIVE` lock that `CREATE TRIGGER` takes on `api_facilityindex` is released before the initial count rebuild, which would otherwise block all indexing of that table for the duration of the rebuild. See OSDEV-3189.
* `0233_index_facility_processing_search.py` - Adds GIN indexes on the `facility_type` and `processing_type` arrays of `api_facilityindex`, on their lower-cased forms, and a trigram index on both columns combined, plus the immutable `immutable_unaccent`, `lower_varchar_array`, and `facility_processing_search_text` helper functions the expression indexes are built on. Also replaces the raw-value trigram index on `api_facility_processing_value` with a `btree_gin` index over `(kind, immutable_unaccent(lower(value)))`, which is the expression the typeahead actually searches. Every index is created `CONCURRENTLY` on a non-atomic migration, so contributions are not blocked while they build. See OSDEV-3189.

#### Schema changes
* [OSDEV-3142](https://opensupplyhub.atlassian.net/browse/OSDEV-3142) - Added the `is_anonymized` column to `api_source`.
* [OSDEV-3189](https://opensupplyhub.atlassian.net/browse/OSDEV-3189) - Added `api_facility_processing_value` and `api_facility_processing_value_variant` aggregate tables with triggers that keep suggestion values and distinct-location counts synchronized with `api_facilityindex`.
* [OSDEV-3189](https://opensupplyhub.atlassian.net/browse/OSDEV-3189) - Added five GIN indexes on `api_facilityindex` covering the `facility_type` and `processing_type` arrays, their lower-cased forms, and their combined trigram text. Together they add about 50 MB to a 12 GB table, most of it the trigram index.
* [OSDEV-3075](https://opensupplyhub.atlassian.net/browse/OSDEV-3075) - Added seven nullable provenance columns to `FacilityListItem`: `source_name` (500 chars), `source_link` (URL, 2000 chars), `information_source_type` (200 chars), `date_of_source` (10 chars), and the free-text `notes`, `data_collection_methodology` and `ai_usage_notes`. They sit on the row rather than on `Source` because one uploaded list can aggregate rows drawn from many different external sources, so a per-contribution field could not describe them. `information_source_type` is the data-center schema's `source_type`, renamed to avoid colliding with the unrelated `Source.source_type` (which records the ingestion channel, `LIST` or `SINGLE`).
* [OSDEV-3066](https://opensupplyhub.atlassian.net/browse/OSDEV-3066), [OSDEV-3233](https://opensupplyhub.atlassian.net/browse/OSDEV-3233) - Registered 57 data-center attribute names in `ExtendedField.FIELD_CHOICES` via a new `DATA_CENTER_FIELDS` tuple. No new table and no new column: data-center attributes are stored as ordinary community-contributed `ExtendedField` rows, so one contributor can supply power figures while another supplies building dimensions for the same location, and each value keeps its own contributor attribution and history.

### Code/API changes
* [OSDEV-3189](https://opensupplyhub.atlassian.net/browse/OSDEV-3189) - Added `GET /api/processing-type-suggestions/` and extended facility list, download, and tile filtering with ranked Facility Type / Processing Type search. Suggestions include taxonomy labels and contributor-submitted values, rank taxonomy children for selected facility types, combine case-only variants under canonical labels, and apply case-insensitive whole-value matching for selected suggestions while preserving punctuation and accent distinctions. The React extended-search sidebar now provides autocomplete results, hierarchy context, location counts, multi-value chips, keyboard navigation, and URL-persisted exact selections.
* [OSDEV-3189](https://opensupplyhub.atlassian.net/browse/OSDEV-3189) - Made every Facility Type / Processing Type filter on facility search index-assisted. `api_facilityindex` had no index on either array column, so all of these filters — including the pre-existing taxonomy ones — scanned the whole 12 GB table. Taxonomy values keep using array overlap, now served by a plain GIN index; the case-insensitive filter behind a selected suggestion overlaps the lower-cased array (`lower_varchar_array(processing_type) && …`) instead of lower-casing each element inside an `unnest`, which could not use an index; and free-text values gather candidates from the trigram index on `facility_processing_search_text(facility_type, processing_type)` before the word-prefix regex rechecks them, a substring match being a superset of a word-prefix match. The relevance score that orders free-text results now evaluates both its whole-word and word-prefix tiers in a single pass over the two arrays rather than as four separate `EXISTS`. Measured over 2.5M locations: a selected suggestion 2679 ms → 2 ms, a free-text term 3913 ms → 250 ms, a taxonomy value → under 1 ms. Results are unchanged; the LIKE pattern is normalized by the same functions the index expression uses, so accented and unaccented spellings still match the same locations.
* [OSDEV-3189](https://opensupplyhub.atlassian.net/browse/OSDEV-3189) - `index_facility_type()` and `index_processing_type()` read each location's ExtendedFields in a single pass instead of one per value branch, and pair a matched value with its raw counterpart by subscripting the raw array at the matched value's position rather than cross-joining both expansions and discarding the mismatched pairs. Both functions run on every ExtendedField insert, update and delete, so this is a write-path saving: the location with the most ExtendedFields drops from 20.2 ms to 8.4 ms and a 2,400-location batch from 1.08 s to 0.81 s. The rewritten functions intentionally change output: they include unmatched contributor-submitted raw values, retain only profile-visible values from an approved claim or an active match with an active source, and exclude placeholder and legacy junk values.
* [OSDEV-3189](https://opensupplyhub.atlassian.net/browse/OSDEV-3189) - The processing type typeahead's candidate query now matches on `immutable_unaccent(lower(value))` rather than `unaccent(value) ILIKE …`, so it can use an index; the previous predicate read every row of `api_facility_processing_value` and left the trigram index on the raw `value` column unused. A typical query drops from 3.5 ms to 0.7 ms over 12,472 values. Typed-query suggestions and ranking are unchanged; an empty query now splits result slots evenly between taxonomy and contributor values, gives taxonomy the odd slot, and backfills unused slots from either group.
* [OSDEV-3189](https://opensupplyhub.atlassian.net/browse/OSDEV-3189) - `recompute_facility_processing_values()` now unnests `api_facilityindex` once into a temporary table and derives both the submitted-variant and the lower-case identity counts from it, instead of scanning the 12 GB table twice. The counts it produces are identical; the identity counts still cannot be summed from the variant counts, because a location carrying two casings of the same value has to count once.
* Added the India Labour Line helpline as a system partner field (`india_labour_line_helpline`), mirroring the MIT Living Wage pattern but keyed on `Polygon` boundaries instead of US counties: production locations in India whose coordinates fall inside the coverage polygon their partner field links to, and that work in a covered sector (Apparel, Apparel Accessories, Footwear, Home Textiles, Leather, Textiles), get the helpline phone number (read at request time from the partner field's `display_text`, which stays editable in the Django admin even on protected system fields — no deploy needed to change the number). The partner's contributor-profile spotlight and the Spotlight Data Partners search filter both resolve via PostGIS polygon containment. The feature activates through configuration alone (the boundary polygon and the partner field assignment); missing configuration (an unlinked polygon or a blank number) disables the feature with a logged warning rather than erroring or over-matching. Requires no front-end changes.
* [OSDEV-3118](https://opensupplyhub.atlassian.net/browse/OSDEV-3118) - Added AI-powered data-quality warnings and a blocking separator check to the SLC (Single Location Contribution) create flow, building on the duplicate-check/override pattern from OSDEV-2980. A new `SubmissionQualityProcessor` in the location contribution pipeline (after `DuplicateSubmissionProcessor`, before `GeocodingProcessor`) makes a single LLM call (Claude Haiku by default) via AWS Bedrock — the first LLM integration in the Django backend, using the vendor-independent `pydantic-ai` library over Bedrock's Converse API with a pydantic output schema for validated structured output, so the model is an env-var swap and the provider is not hardcoded to one vendor's SDK — returning verdicts for four checks in one round trip: implausible facility name, implausible or under-specified address, address/country mismatch, and multiple locations bundled into one submission. If any verdict flags, `POST /api/v1/production-locations/` returns `409` with a new generic `warnings: [{type, title, message}]` array (kept separate from the existing `errors`/`duplicate_of` contract) instead of creating a moderation event; passing `?ignore_warnings=true` (only the literal values `true`/`false` are accepted; anything else returns `400`) skips the LLM call entirely and proceeds. Warnings are computed per request and returned in the response only — never stored on `ModerationEvent`. The check fails open: on Bedrock timeout (5 seconds) or any error, the failure is logged and the chain proceeds as if the check had not fired, so a slow or broken LLM never blocks a legitimate submission. Scoped to SLC-sourced `CREATE` submissions only — API contributions and `PATCH` updates are never evaluated. On the SLC form: each `productType`, `locationType`, and `processingType` value now rejects an embedded vertical bar (`|` — the backend's own multi-value join character, so a value containing it would be re-split downstream) as a hard inline validation error that disables Submit with no override (a new `no-embedded-separators` test in the SLC validation registry, run before the Latin-characters test so a `|` gets the specific "enter as separate values" message; commas, slashes, ampersands, and the word "and" are allowed, since they appear in legitimate single values); all warnings within a tier are shown together in a single dialog instead of one at a time (client-detected PO Box/short-address warnings before any request is sent, server-returned quality warnings in a second dialog), with `ContributionWarningDialog` generalized to accept a `warnings` array; and overrides accumulate across dialogs within one submission attempt, so a submission that trips both the duplicate check and the quality check resends every override already granted (`duplicate_override` and/or `ignore_warnings` together) — previously such a submission would bounce between the two dialogs indefinitely. Each successful quality-check call also logs its Bedrock token usage (`Submission quality check tokens: input=… output=…`) so real per-call consumption is visible in CloudWatch Logs. The entire check sits behind a new `slc_submission_quality_check` waffle switch — created active by migration `0226`, so deploying changes nothing — letting it be turned off in the Django admin without a deploy; if the switch row is ever missing, waffle's default (`False`) disables the check rather than blocking submissions.
* [OSDEV-3142](https://opensupplyhub.atlassian.net/browse/OSDEV-3142) - Sources created for approved SLC (Single Location Contribution) moderation events are now anonymized at creation via a new `Source.is_anonymized` flag (also editable per source in the Django admin). Unlike `is_public` — whose semantics are unchanged and which hides an anonymized source's names and addresses from the index entirely — `is_anonymized` keeps every piece of contributed data visible (names, addresses, sectors, extended fields, alternate map locations) and hides only the contributor attribution: the contributor appears in the facility's contributor list aggregated anonymously by contributor type (e.g. "A Service Provider"), field-level attribution falls back to the contributor-type phrase with no contributor id, the facility is not returned when filtering search by that contributor (`index_contributors_id`), CSV/XLSX downloads show the anonymous form, and the `is_from_claim` badge is suppressed for anonymized contributions from an approved claimant (naming the claim would undo the anonymization by inference). Applies when a moderator approves an SLC event via `POST /api/v1/moderation-events/{moderation_id}/production-locations/` (new location) or `PATCH /api/v1/moderation-events/{moderation_id}/production-locations/{os_id}` (contribution to an existing location), only to moderation events with source `SLC`; API-sourced events approved through the same endpoints are unaffected. SLC contributions from an approved claimant of the target location are exempt (checked at approval time): the claimant is already publicly named on the location, so their contributions stay attributed and keep the claim promotion. Controlled by the new `anonymize_slc_sources` waffle switch, which defaults to **on**; turning it off restores attributed SLC sources. Existing sources are not modified.
* [OSDEV-3176](https://opensupplyhub.atlassian.net/browse/OSDEV-3176) - The no-op detection added to the claimed-details update endpoint (`PUT /api/facility-claims/{id}/claimed/`) in [OSDEV-3094](https://opensupplyhub.atlassian.net/browse/OSDEV-3094) now treats a NULL column and an empty string as the same value for text fields, so submitting a blank field that was already empty no longer counts as a change. Previously the two were compared exactly: because the claim edit form converts every null in the `GET` response to `''` when loading (`fetchClaimedFacilityDetails`) and PUTs the same object back, a claimant's first save wrote `''` over every NULL — a real change, so the claim saved, `updated_at` bumped (feeding the claimed section's "last updated" date), and list contributors were emailed, with nothing visible altered. 2,999 of 3,586 approved claims hold at least one such NULL, so nearly every claimant would have seen one unexplained date bump on their first save after 2.28. The equivalence is keyed on model field type (`CharField`/`TextField` and subclasses), so it covers fields added to the tracked groups automatically; the four `*_publicly_visible` booleans are unaffected because they are NOT NULL. Clearing a field that currently holds a value still saves as before.
* [OSDEV-3170](https://opensupplyhub.atlassian.net/browse/OSDEV-3170) - Extended the "Claimed" data attribution from OSDEV-3093 to name, address, and sector. Those three are not served by the extended-field serializer — contributed names and addresses come from `FacilityIndex.facility_names`/`facility_addresses` and sectors from `item_sectors` — so an approved claimant's own SLC or list-upload submissions were still labeled "Crowdsourced" on the production location page and in `GET /api/facilities/{id}/`, directly beside the claimant's own organization as the credited source. `create_name_field_from_facility_name`, `create_address_field_from_facility_address`, and `format_sectors` now mark an entry as claim data when its contributor matches the facility's approved claim contributor (`approved_claim.contributor_id`), via the shared `is_contribution_from_claimant` helper. Masked (anonymized) contributions keep the claim attribution while the contributor's identity stays hidden — the label states where a value came from, and the existing contributor name/id masking hides who supplied it. This also changes the OSDEV-3093 behavior released in 2.28, which excluded masked contributions and so labelled one claimant's data differently depending on the channel it arrived through — claim-form fields were always marked as claim data regardless of masking, so the exclusion was never consistent. **No displayed value changes:** the name and address rows show the canonical `properties.name`/`properties.address`, which this change does not touch (marking a claimant entry does raise it within the name/address lists, which is what makes the row credit the claimant instead of another contributor of the same value); the sector list order is left exactly as it was, so entries are marked in place and the displayed sector never moves. Promoting a claimant's value above other contributors' — including a claimant sector behind a more recently contributed one — remains out of scope and is tracked under OSDEV-392. Unclaimed facilities are unchanged; no migration or reindex is required.
* [OSDEV-2587](https://opensupplyhub.atlassian.net/browse/OSDEV-2587) - Added `Data Center` to the facility-type taxonomy (`api/facility_type_processing_type.py`) with the aliases `data center`, `data centre`, `datacenter`, `datacentre` and `dc`. A location is classified as a data center purely by its `facility_type` extended field resolving to "Data Center" — there is no discriminator column — so the value rides the existing `facility_type` pipeline and surfaces as `location_type` in the v1 API and the OpenSearch index, making data centers filterable through the existing facility-type/location-type search filter with no new filter code. The lookup is resolved before the sector gate in `get_facility_and_processing_type`, because that gate returns `SKIPPED_MATCHING` for anything outside the Apparel taxonomy and would otherwise have dropped every data-center value. Existing production facilities are unaffected: `DATA_CENTER` maps to an empty processing-type set, so no existing processing type resolves to it.
* [OSDEV-3067](https://opensupplyhub.atlassian.net/browse/OSDEV-3067) - Added `is_data_center()` in the new `api/helpers/data_center.py` as the single definition of "is this location a data center", parsing the `{raw_values, matched_values}` shape of the `facility_type` extended field. `facility_type` is multi-valued, so a location counts as a data center when *any* contributed value resolves to "Data Center"; a location asserted as both a data center and a production type is treated as a data center. All callers use the helper rather than inlining the check.
* [OSDEV-3066](https://opensupplyhub.atlassian.net/browse/OSDEV-3066) - Registered the data-center attribute fields as community-contributed `ExtendedField`s, so they flow through the existing contributions pipeline for list upload, the legacy API and v1/SLC with no per-field ingestion code. The names were added to `RAW_DATA_FIELDS` and handled by a data-center branch in `create_extendedfield` that stores a generic `{raw_value}` shape, normalising the numeric fields listed in `DATA_CENTER_NUMERICAL_FIELDS` so a whole number stores as an integer and a fractional one keeps its precision. Fields that already have a home — `country`, `address`, `lat`, `lng`, `name_site`, `name_parent_company` and `number_of_workers` — reuse the existing column or extended field rather than gaining a duplicate.
* [OSDEV-3233](https://opensupplyhub.atlassian.net/browse/OSDEV-3233) - Aligned the registered extended fields with the current data-center schema. Added `wue_units` and `onsite_power_generation` to utility usage, and `non_data_area(_units)`, `number_of_floors`, `footprint(_units)`, `building_area(_units)`, `land_area(_units)` and `number_of_buildings` to building information. Removed `overall_area` and `overall_area_units`, which the schema replaced with `building_area` / `land_area` / `footprint`; `ExtendedField` rows already stored under those names are intentionally left in place (removing a name from `FIELD_CHOICES` does not delete rows) and simply stop rendering. Also added two grouping fields, `is_group` (boolean) and `data_center_group_id` (string). These are deliberately a **staging mechanism**, not the grouping model: they let collectors record which building or campus a data center belongs to ahead of [OSDEV-3083](https://opensupplyhub.atlassian.net/browse/OSDEV-3083)–[OSDEV-3087](https://opensupplyhub.atlassian.net/browse/OSDEV-3087), so a later script can create the groups and relationships from the recorded ids. Because they are extended fields they are contributor-asserted and multi-valued — two contributors can assert different group ids for the same location and nothing enforces one-group-per-location — so, like `is_data_center`, they must not be used to gate behaviour such as merge/link guards or filters.
* [OSDEV-3075](https://opensupplyhub.atlassian.net/browse/OSDEV-3075) - Per-row provenance is now captured at all three `FacilityListItem` creation sites — list upload (`processing_facility_list.py`), the legacy API (`processing_facility_api.py`) and SLC moderation-event approval (`event_approval_template`) — through a single shared `extract_provenance()` helper, so the three paths cannot drift. Values are validated centrally before persistence: non-strings are rejected, values are trimmed and dropped when they exceed their column, and `source_link` must pass Django's `URLValidator` restricted to `http`/`https` (the value is rendered as a clickable link, so other schemes are never stored). `date_of_source` accepts ISO 8601 reduced precision — `YYYY`, `YYYY-MM` or `YYYY-MM-DD` — because external sources frequently state only a year or a month. An invalid value is logged and omitted rather than failing the row, since provenance is supplementary metadata and rejecting the row would discard the location data with it. The schema's `added_on_date` maps to the existing `created_at`, and `added_by` / `added_by_type` to the source's contributor.
* [OSDEV-3068](https://opensupplyhub.atlassian.net/browse/OSDEV-3068) - Both contribution APIs now accept data-center attributes and provenance. On the legacy `POST /api/facilities/`, the fields ride the existing raw-data path and need no per-field wiring. On v1 `POST /api/v1/production-locations/` and `PATCH /api/v1/production-locations/{os_id}`, the seven provenance fields were added to the production-location schema serializer as deliberately lenient free text — recorded as provided, with `max_length` limits that only mirror the column sizes so an accepted value can always be stored. The one exception is `date_of_source`, which is validated and normalised to ISO reduced precision and returns a `422` with a format message otherwise. Provenance travels with the moderation event and lands on the `FacilityListItem` when the event is approved.
* [OSDEV-3073](https://opensupplyhub.atlassian.net/browse/OSDEV-3073) - `GET /api/facilities/{os_id}` now returns a `provenance` object on each extended-field entry, resolved from the `FacilityListItem` the value was contributed by. It is `null` when the originating row carries no provenance or the field has no list item (for example claim-born fields). Implemented in `FacilityIndexSerializer` as a single bulk lookup keyed on the `facility_list_item_id` already present in the indexed entries, so there is no `index_extended_fields()` SQL change and no reindex. It is scoped to the details endpoint by an `include_extended_field_provenance` flag that defaults to `False` on the base serializer and is switched on only by `FacilityIndexDetailsSerializer`, so list and search endpoints take no extra queries. Note that `name`, `address` and `sector` are synthesised from the index's `facility_names` / `facility_addresses` arrays, which carry no list-item id, so those three fields report no provenance. The same endpoint also returns `is_data_center`.

### Architecture/Environment changes
* [OSDEV-2413](https://opensupplyhub.atlassian.net/browse/OSDEV-2413) - **[Release] Init** and **[Release] Deploy** now authenticate with `GITHUB_TOKEN` instead of a user-owned `PAT`. Init only creates `releases/v.*` (it does not start **Deploy to AWS**; Pre-prod stays a later manual run, as in OSDEV-1925). Deploy creates the env tag and `workflow_dispatch`es **Deploy to AWS**, which `GITHUB_TOKEN` is allowed to do. Init needs `contents: write`; Deploy needs `contents: write` and `actions: write`. Removed the **Deploy to AWS** `check-base` job and `scripts/check_release_branch.sh`: that skip existed to ignore the empty `releases/*` push from Init when it used a PAT; `GITHUB_TOKEN` no longer fires that push, and the branch is never created by hand. Those two workflows now use `actions/checkout@v7` and Init uses `peterjgrainger/action-create-branch@v4.0.0` (Node 24), taking the Node 20 runner deprecation warnings from three down to one: **[Release] Deploy** still uses `mathieudutour/github-tag-action@v6.2` (no newer release exists).
* [OSDEV-3118](https://opensupplyhub.atlassian.net/browse/OSDEV-3118) - Provisioned AWS Bedrock access for the SLC submission-quality check: added `pydantic-ai-slim[bedrock]` to the Django requirements (bumping `boto3` from 1.35.37 to 1.42.63, its floor) and a new `bedrock_invoke_submission_quality_model` IAM policy in `deployment/terraform/iam.tf`, attached to the existing Django ECS task role (`app_task_role`). The policy's model grants are driven by new terraform variables (`bedrock_submission_quality_region`, `bedrock_submission_quality_inference_profiles`, `bedrock_submission_quality_foundation_models`) defaulting to the `eu.anthropic.claude-haiku-4-5-20251001-v1:0` cross-region inference profile plus its region-wildcarded foundation-model ARN (required because the profile routes across regions; Bedrock rejects the bare foundation-model ID) — so swapping or A/B-ing models is a tfvars + env-var change, not a policy rewrite. The system-level instructions for the LLM call (task framing, strictness, tone) are likewise overridable per environment via a new optional `SUBMISSION_QUALITY_INSTRUCTIONS` env var (empty/unset uses the default baked into `SubmissionQualityService`); the meaning of each individual check stays defined by the output schema in code, since it is structurally coupled to the verdict fields and warning mapping. Auth uses the task's IAM role — no API key or secret to manage. For local development, a new optional `BEDROCK_AWS_PROFILE` env var (`.env.sample`) points the Bedrock call at a developer's real named AWS profile, because the Django container hardcodes `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY` to MinIO's dummy values, which would otherwise shadow real credentials; leave unset in production.
* [OSDEV-3118](https://opensupplyhub.atlassian.net/browse/OSDEV-3118) - Added cost/volume monitoring for the SLC submission-quality check's Bedrock calls, deliberately instead of an in-app call cap: per-user volume is already bounded by the endpoint's `DataUploadThrottle` (30/minute), and the accepted-risk rationale is documented in `doc/ops/monitoring.md`. A new CloudWatch alarm `alarm…BedrockInvocations` (`AWS/Bedrock` `Invocations`, hourly `Sum` > `bedrock_invocations_alarm_hourly_threshold`, default 100 — orders of magnitude above organic volume; no `ModelId` dimension so future models/callers are covered) pages via the existing SNS → Chatbot → Slack path, with `treat_missing_data = notBreaching` because zero calls in an hour is the normal state. An account-level monthly AWS Budget on Bedrock spend (`budget…Bedrock`, `bedrock_cost_budget_monthly_limit_usd`, default $25) alerts at 80% actual and 100% forecasted spend through the same topic; budgets are account-wide, so only the account-owner environments create one (`manage_bedrock_cost_budget = true` in the Test and Production tfvars, mirroring the Chatbot channel-config ownership pattern). `aws_sns_topic.global` gains an explicit topic policy that restates the default owner-account access and adds a `budgets.amazonaws.com` publish grant, which AWS Budgets requires. Also restored the closing brace on `bedrock_submission_quality_foundation_models` in `deployment/terraform/variables.tf`, lost in a merge from `main`, which would have failed Terraform parsing.
* [OSDEV-3234](https://opensupplyhub.atlassian.net/browse/OSDEV-3234) - The ContriBot `process_list` Lambda now accepts contributor `.csv` uploads as well as `.xlsx`. After S3 download, CSV is converted to a temporary workbook (UTF-8 with optional BOM; delimiter sniffed) and both CSV and native Excel inputs are staged as `{list_id}.xlsx` so the Google Drive report is always `{list_id}.~PROCESSED.xlsx` (moderation tooling reads the facility-list id from the filename). Empty, header-only, or malformed CSVs fail the task so Step Functions can route to `notify`.
* [OSDEV-2640](https://opensupplyhub.atlassian.net/browse/OSDEV-2640) - **Code Quality** Flake8 and ESLint/Prettier jobs now run on the GitHub-hosted runner (`setup-python` 3.11 / `setup-node` 22) instead of `docker compose build` plus a container exec. Flake8 still uses the versions pinned in `src/django/requirements.txt` (`flake8`, `mccabe`, `pycodestyle`, `pyflakes`) and the same `src/django` excludes; ESLint/Prettier still lint `src/react/src/**/*.js(x)` after a Yarn install from `yarn.lock`. These two jobs no longer need the Quality Environment secret or a full app image build.
* [OSDEV-3187](https://opensupplyhub.atlassian.net/browse/OSDEV-3187) - Added a ContriBot retry path for facility lists that fail validation. `process_list` now records DynamoDB `FAILED` (and `finished_at`) on error, then re-raises so Step Functions Catch still routes to `notify`. A new `retry_failed_lists` Lambda scans for `FAILED` rows under `CONTRIBOT_MAX_ATTEMPTS` (default 3), resets them to `PENDING`, and starts the existing state machine with `{"lists": [...]}`. A Choice state at the top of the workflow skips `fetch_lists` when that payload is present, so the API cursor is never moved on retry. A second EventBridge rule invokes the retry Lambda on the same cadence as fetch. The retry Lambda uses its own IAM role (`states:StartExecution` plus DynamoDB) to avoid a Terraform cycle with the state machine. PR CI now runs ContriBot pytest under `src/contribot/*/tests`.
* [Follow-up][OSDEV-3187](https://opensupplyhub.atlassian.net/browse/OSDEV-3187) - `deployment/infra` now builds, uploads, and downloads the `contribot_retry_failed_lists` Lambda zip from the same `CONTRIBOT_LAMBDAS` list as the other ContriBot functions. Terraform plan was failing with `filebase64sha256(): no such file or directory` because that zip is gitignored and was never produced at plan time.
* [OSDEV-2646](https://opensupplyhub.atlassian.net/browse/OSDEV-2646) - **Deploy to AWS** now builds and pushes ECR service images in parallel via `docker buildx bake` (one job, shared ECR login) instead of sequential `docker/build-push-action` steps. Bake runs in two waves so Batch (which `FROM`s the Django image at the same commit tag) builds only after Django is in ECR; other images stay concurrent in wave 1. Immutable ECR tags are still checked up front and already-present SHA tags are omitted from the bake target list; production-only and test-only Dockerfiles remain env-conditional. Removed the redundant `update_services` job (`force-new-deployment`): Terraform apply already registers a new task definition revision and ECS rolls out automatically when the service's task definition changes (no deployment circuit breaker).
* [OSDEV-2645](https://opensupplyhub.atlassian.net/browse/OSDEV-2645) - **Deploy to AWS** now runs `build_and_push_react_app` and `build_and_push_docker_image` in parallel after Terraform apply (each depends only on `apply`; `create_kafka_topic` waits on both). Frontend and backend may finish slightly apart during that window.
* [OSDEV-2929](https://opensupplyhub.atlassian.net/browse/OSDEV-2929) - First stage of transitioning deployment secrets from the private `ci-deployment` tfvars repo to AWS Secrets Manager (CLI-owned `oshub/<env>/<purpose>` secrets). Public `deployment/environments/terraform-*.tfvars` hold SM secret names plus non-sensitive deployment config; **Deploy to AWS** and **Destroy Environment** no longer check out or merge `ci-deployment`. Terraform, CI/CD, ECS, and Batch read secret values from SM instead of private tfvars.
* [OSDEV-3185](https://opensupplyhub.atlassian.net/browse/OSDEV-3185) - Implemented the ContriBot `process_list` Lambda: downloads each enqueued list’s `.xlsx` from S3 using `file_name` as the object key, runs bundled `ContriBot` validation (`lib/0000.error_codes.xlsx`), uploads the `.~PROCESSED.` report to Google Drive, and returns `{list_id, report_url, num_lines, num_errors, error_ratio}` for `notify`. The process_list zip bundles `lib/` plus `requirements.txt`; Lambda memory raised to 1024 MB.
* [OSDEV-2928](https://opensupplyhub.atlassian.net/browse/OSDEV-2928) - Finished the remaining ContriBot Lambdas. `fetch_lists` resumes from a DynamoDB cursor, enqueues new facility lists, and feeds Step Functions. `notify` posts Slack (separate success and failure webhooks) and, after a successful `process_list`, creates a Monday approval-queue item. Catch/failure skips Monday; a Slack outage is logged, a Monday failure is re-raised. DynamoDB is marked `PROCESSED` or `FAILED`.
* [OSDEV-2997](https://opensupplyhub.atlassian.net/browse/OSDEV-2997) / [OSDEV-3236](https://opensupplyhub.atlassian.net/browse/OSDEV-3236) - Enabled `pgaudit` database activity auditing on the RDS for PostgreSQL instances, resolving the Vanta SOC 2 test `aws-rds-pgaudit-enabled`. `aws_db_parameter_group.default` in `deployment/terraform/database.tf` now sets `shared_preload_libraries` to `pg_stat_statements,pgaudit` and `pgaudit.log` to `ddl,role`, both `pending-reboot` because `shared_preload_libraries` is a static parameter. The values come from new `rds_shared_preload_libraries` and `rds_pgaudit_log` variables, validated at plan time so an override cannot drop either library or set an unsupported audit class. `ddl,role` audits schema changes and privilege/role grants; `read` and `write` are excluded on log-volume grounds. `pgaudit` was added to `install_db_exts`, which now exits non-zero instead of swallowing failures. All six environments run a single-instance RDS PostgreSQL 16 database with no Aurora cluster, so the Aurora acceptance criteria do not apply. **Rollout is two-phase and the order is load-bearing**: `pgaudit.log` ships as `none` (OSDEV-2997), because `CREATE EXTENSION pgaudit` installs the event triggers that supply object type and name for DDL records and cannot run until the library is loaded at server start; OSDEV-3236 then flips it to `ddl,role`. To apply that second change without redeploying the application, the **Deploy to AWS** workflow's `deploy-plan-only` boolean was replaced by a `deploy-mode` choice (`full`, `terraform-plan`, `terraform-plan-and-apply`), the last of which stops after `apply`. It pins `image_tag` to the tag the ECS service is already running, because `aws_ecs_service.task_definition` tracks `aws_ecs_task_definition.arn` and the skipped build jobs would otherwise leave the live services pointed at images that were never pushed; normal deploys are unaffected. PostgreSQL logs are still not exported to CloudWatch Logs, so audit records stay in RDS-local files under RDS's default retention. See `doc/ops/database-auditing.md`.
* [OSDEV-3218](https://opensupplyhub.atlassian.net/browse/OSDEV-3218) - Fixed `terraform destroy` failing with `filebase64sha256(): no such file or directory` for the three ContriBot Lambda archives. The `destroy` branch of `deployment/infra` now builds them with `make -sC` before `terraform init`, mirroring `plan`. Previously only `plan` built the zips (and `apply` downloaded them from S3), and because `contribot_*/*.zip` is gitignored, a destroy never had them on disk — while Terraform still evaluates the full configuration when planning a destroy.
* [OSDEV-3225](https://opensupplyhub.atlassian.net/browse/OSDEV-3225) - Floated `js-yaml` (3.15.1 / 4.3.1, GHSA-5p4m-2wfm-xmqj) and `postcss` (8.5.26, CVE-2026-69153) up within their existing ranges via `yarn.lock` only — no new `resolutions` pins, as both consumers already accepted the patched versions.
* [OSDEV-3283](https://opensupplyhub.atlassian.net/browse/OSDEV-3283) - Updated the release protocol so the Preprod anonymized-DB restore (`DB - Apply Anonymized DB`) is monitored with AWS CloudWatch alarms (RDS CPU, connections, free storage, freeable memory, disk queue) as well as BetterStack. `/health-check/` is app liveness only and does not touch Postgres, so BetterStack can stay green while RDS is under restore load. Preprod BetterStack monitors must be **recreated** (not unpaused) after deploy and before the restore: they stay paused while Preprod is down, and BetterStack does not reactivate a paused monitor after a long downtime, so an unpaused leftover would miss restore downtime. Also requires running **Destroy Environment** from the same `releases/v.X.Y` branch that deployed Preprod, not from `main`: Terraform destroy evaluates the selected branch's config (and `destroy.yml`) against Preprod's remote state, and `main` diverges after code freeze, which can fail the destroy or leave orphaned AWS resources.
* [OSDEV-2998](https://opensupplyhub.atlassian.net/browse/OSDEV-2998) - Enabled Route 53 DNS query logging on all four public hosted zones, resolving the Vanta SOC 2 test "Route53 query logging enabled (AWS)". A new `deployment/terraform/route53_query_logging.tf` creates one CloudWatch Logs log group per zone (`/aws/route53/<zone>`, retention from the new `route53_query_log_retention_days` variable, default 365 and validated against the periods CloudWatch Logs accepts) and an `aws_cloudwatch_log_resource_policy` scoped to `arn:aws:logs:us-east-1:<account>:log-group:/aws/route53/*` that lets `route53.amazonaws.com` call `logs:CreateLogStream` and `logs:PutLogEvents`, constrained by `aws:SourceAccount` to block the confused-deputy case. AWS requires both the log group and that resource policy to live in `us-east-1` whatever region the stack runs in, so `config.tf` gains a second us-east-1 provider alias, `aws.us_east_1`, kept separate from the existing ACM-specific `aws.certificates` alias. A public hosted zone can hold only one query logging configuration and several environments point at the same zone inside one AWS account (the constraint the DMARC records hit in OSDEV-2665), so exactly one environment owns each zone. Unlike the DMARC records, ownership is declared in `deployment/environments/terraform-<env>.tfvars` rather than hardcoded in the Terraform: `route53_query_logging_enabled` (default `false`) opts an environment in for the zone named by its `r53_public_hosted_zone`, and `route53_query_log_extra_zones` (default `[]`) covers zones that are not any environment's `r53_public_hosted_zone`. Current owners: `opensupplyhub.org` and `openapparel.org` on `Production`, `staging.opensupplyhub.org` on `Staging`, `os-hub.net` on `Development`; `Test`, `Preprod` and `Rba` share an owned zone and opt out. `os-hub.net` sits with `Development` rather than `Test` because `Development` is deployed automatically on every push to `main` and is not offered by **Destroy Environment**, so its configuration is not torn down and recreated the way `Preprod`'s would be. Moving a zone between environments means flipping the flag in two tfvars files, but the losing environment must be applied before the gaining one: Route 53 rejects a second query logging configuration on a zone, and the log group name would already be taken. Private hosted zones (`osh.internal`) are out of scope - Route 53 query logging supports public zones only. Query logging itself is free, but CloudWatch Logs ingestion and storage for `opensupplyhub.org` is a new recurring cost, so check the first month's bill and lower `route53_query_log_retention_days` if it is material.

### Bugfix
* [OSDEV-3118](https://opensupplyhub.atlassian.net/browse/OSDEV-3118) - Fixed rejected SLC submissions tripping the duplicate-request throttle. `DuplicateThrottle` records a hash of user + body + query params before the view runs and returns `429` ("Duplicate request submitted, please try again later.") for any identical request within 15 minutes. A submission rejected by the duplicate or quality check left that entry behind, so choosing "Go back and edit" and resubmitting the same data was blocked with a raw `429` instead of re-running the checks (the OSDEV-2980 mitigation of hashing query params only covers override resubmits, which hash differently — a plain resubmit is byte-identical). `DuplicateThrottle` gains a `clear()` method, called from `finalize_response` on the `ProductionLocations` viewset for every error response except `429` itself: a rejected request created nothing, so its throttle entry is deleted and an identical retry passes. The entry is still recorded up front, so concurrent identical requests (double-clicks) stay blocked while a request is in flight, and successful submissions keep the full 15-minute protection.
* [OSDEV-3241](https://opensupplyhub.atlassian.net/browse/OSDEV-3241) - Fixed local and CI database image builds against GDAL 3.13. PostGIS 3.4.2 raster compilation referenced GDAL's removed `MIN` macro, so the build now applies the upstream-compatible `Min` replacement before compilation. This does not change the database schema or runtime PostGIS version.
* [OSDEV-2159](https://opensupplyhub.atlassian.net/browse/OSDEV-2159) - Fixed extended fields keeping the original uploader as contributor after a list's `Source.contributor` was reassigned in Django admin. Attribution such as "*<date>* by *<contributor>*" on the production location profile, in facility search responses and in downloads continued to name the previous contributor, because only `Source.contributor` was updated while the `ExtendedField.contributor` rows it produced were left behind. `Source.save()` now detects a contributor change and, once the transaction that changed the source commits (`transaction.on_commit`), re-attributes every `ExtendedField` reached through `FacilityListItem.source` — covering `SINGLE` sources as well as `LIST` sources — via the new `SourceService.reassign_extended_fields`. The re-attribution runs in separately committed chunks of 500 rows, so no single transaction holds locks on `api_extendedfield` or the affected `FacilityIndex` rows for the whole run; each chunk locks the source row and re-reads its current contributor, so callbacks from concurrent reassignments of the same source converge on the latest committed value regardless of execution order; the source row and its extended fields are therefore deliberately not updated atomically, and an interrupted run is finished by re-saving the source or by the backfill command below, since corrected rows stop matching the pending query. The reassignment uses a queryset update on `contributor` only, so `updated_at` is unchanged (the publicly displayed contribution date is preserved) and no new history rows are written, while the existing `api_extendedfield` database trigger refreshes the affected `FacilityIndex.extended_fields` values automatically. Extended fields created from a `FacilityClaim` have no list item and are untouched, and a source whose contributor has been cleared is skipped because `ExtendedField.contributor` is NOT NULL. Saves that do not change the contributor, and saves passing an `update_fields` list without `contributor`, do no extra work.
* [OSDEV-2159](https://opensupplyhub.atlassian.net/browse/OSDEV-2159) - Added the `backfill_extended_field_contributors` management command to repair locations affected before this release. It re-attributes every `ExtendedField` whose contributor no longer matches the contributor of the source it was contributed through, using `bulk_update` on `contributor` only (no `updated_at` change and no new history rows), letting the same database trigger reindex the affected locations. The command commits one batch at a time rather than wrapping the whole run in a single transaction, so no lock is held across a run of this size; it is resumable, idempotent, skips sources with no contributor, and supports `--dry-run`, `--batch-size`, `--limit`, `--sleep` and `--start-after-id`. It is run manually rather than from `post_deployment` — see Release instructions.
* [OSDEV-3219](https://opensupplyhub.atlassian.net/browse/OSDEV-3219) - Fixed the production location detail page (`/production-locations/{os_id}`) showing an infinite loading spinner when the URL used a merged-away OS ID (a facility alias) instead of the surviving target ID. After a merge, the old OS ID remains valid as a redirect target: `GET /api/facilities/{alias}/` returns `302` to the canonical facility and axios loads the target record, but the URL still showed the alias. `ProductionLocationDetailsContainer` treated that ID mismatch as stale in-flight data and never navigated to the canonical URL (a regression from the OSDEV-2373 map work); visiting the target OS ID directly continued to work, which made the bug look limited to specific QA cases. The container now redirects to `/production-locations/{canonical_os_id}` whenever the loaded facility ID differs from the URL, matching the legacy `/facilities/` page behavior. The alias `302` from `GET /api/facilities/{pk}/` now also preserves the trailing slash and original query string (e.g. `created_at_of_data_points`, `pending_claim_info`), avoiding an extra `301` round trip.
* [OSDEV-2384](https://opensupplyhub.atlassian.net/browse/OSDEV-2384) - Fixed embedded-map CSV and XLSX downloads from `GET /api/facilities-downloads/` returning empty configured custom-field columns when list-upload headers used mixed-case names such as `program_1_Name`. Those headers now resolve by their original column position, with exact-case matching preferred before a case-insensitive fallback. Custom embed fields still respect `visible=True`; the six standard extended-field columns remain always present, scoped to the embed contributor, and join that contributor's values with `|`.
* [OSDEV-2311](https://opensupplyhub.atlassian.net/browse/OSDEV-2311) - Fixed the V1 Claim form (`/claim/{osID}/details`) showing a generic or empty error banner when `POST /api/facilities/{osID}/claim/` returned server validation errors. Nested DRF ListField errors (e.g. `facility_product_types` / `facility_production_types` over the 50-character per-item limit) and other field errors are now parsed and shown as specific messages, with the failing fields highlighted. Form-level errors such as an already-pending or already-approved claim still appear in the banner. Editing any field clears the stale server error banner. Profile-step Product Types and Processing Types include format guidance (Enter/Tab for separate values, 50-character item limit); Location Type(s) guidance matches the backend pipe-joined 300-character limit; Company Website notes the 200-character URL limit. Matching client-side Yup checks catch those cases before submit.
* [OSDEV-2697](https://opensupplyhub.atlassian.net/browse/OSDEV-2697) - Two SLC (Single Location Contribution) form fixes. The pre-submission validation warning dialog (`ContributionWarningDialog`, which shows the PO Box/short-address and server-returned quality warnings) now renders its warning messages and per-warning titles at 16px instead of the 14px Material-UI default, matching the post-submission "Thanks for adding data" dialog. Each value entered in the Product type(s), Location type(s), and Processing type(s) boxes is now validated against the same 200-character `MAX_STRING_LENGTH` limit already enforced on the Name, Address, and Parent company text fields (a new `max-char-count` test in the SLC array-field validation registry); an oversized value shows a blocking inline error under the field and disables Submit, like the existing Latin-characters and embedded-separator checks.
* [OSDEV-3089](https://opensupplyhub.atlassian.net/browse/OSDEV-3089) - Fixed `clean_match` in the dedupe-hub Gazetteer matcher (`gazetteer_item_match.py`) computing its comparison but never returning it, so the function always evaluated falsy and the exact-string auto-confirm path was dead code: an item with several gazetteer candidates and exactly one exact name/address match was sent to manual review instead of auto-confirming. Also fixed the misspelled `sting_one` parameter. Independent of data centers, but it affects every multi-candidate match.
* [OSDEV-3228](https://opensupplyhub.atlassian.net/browse/OSDEV-3228) - Fixed the sources button being hidden on the production location page for any field with exactly one contribution, which made that contribution's drawer — and therefore its provenance — unreachable. `DataPoint` gated the button on the `contributions` array, which excludes the promoted contribution, so a single-contribution field counted zero. The count now includes the promoted contribution, so such a field reads "1" and opens a drawer showing that contribution with an empty "Other Data Sources" list. Fields with several contributions are unchanged.
* [OSDEV-3189](https://opensupplyhub.atlassian.net/browse/OSDEV-3189) - Restored the default facility-search sort to `# Contributors` descending after homepage search. The taxonomy release rebuilt the `/facilities` URL from Redux and then re-hydrated filters from that URL; a missing `sort_by` fell back to `name_asc` (`A to Z`) instead of `contributors_desc`. `getAlgorithm` now uses `DEFAULT_SORT_OPTION_INDEX`, matching the Sort By dropdown and the API default when `sort_by` is omitted.
* [OSDEV-3189](https://opensupplyhub.atlassian.net/browse/OSDEV-3189) - Fixed the Country filter on facility search showing ISO codes (e.g. `US`) instead of display names (e.g. `United States`) after navigating from the homepage or any URL with `countries=` query parameters. `setFiltersFromQueryString` in the React filter actions now restores country labels from loaded country options via `updateListWithLabels`, matching the existing behavior for contributor, parent-company, and list filters.

### What's new
* [OSDEV-3074](https://opensupplyhub.atlassian.net/browse/OSDEV-3074) - Contributors who select **Data Center** as the location type in the single-location contribution (SLC) form now get a data-center-specific layout instead of the production form: the schema's fields are split into collapsible sections (Named Entities, Utility Usage, Operating Information, Building Information, Grouping and Source details), each field carries a short helper description, measures render as a value plus a units input, and yes/no fields such as "Is a group?" render as checkboxes. All fields are optional. Contributions of any other location type see the existing form unchanged.
* [OSDEV-3077](https://opensupplyhub.atlassian.net/browse/OSDEV-3077) - Data-center profiles on the production location page now present their attributes in grouped sections below the shared General Information block, each with an explanatory tooltip, rather than as one flat list. Measures are combined with their units into a single displayed value (for example "20 MW"), empty fields and empty sections are dropped, and `data_center_group_id` renders as a link to the group's profile. Sections appear only when `is_data_center` is true, so production location profiles are unchanged.
* [OSDEV-3227](https://opensupplyhub.atlassian.net/browse/OSDEV-3227) - The same grouped data-center sections now also render on the legacy facility details page (`FacilityDetailsGeneralFields`). Which details page an environment serves is controlled by the `enable_production_location_page` waffle switch, so without this a data center would show none of its data wherever that switch is off. Both pages read the same `DATA_CENTER_FIELD_GROUPS` definition, so the two layouts cannot drift. Gated on `properties.is_data_center`; provenance stays out of scope here, since it is per-row and belongs in the contributions drawer.
* [OSDEV-3073](https://opensupplyhub.atlassian.net/browse/OSDEV-3073) - The contributions drawer on the production location page now shows where a data point came from. Contributions that carry provenance gain a collapsible section listing whichever of the seven fields are present — source name, source link, information source type, date of source, notes, data collection methodology and AI usage notes — with the source link clickable. This applies to the promoted contribution and to the other contributions, including in embed mode. Contributions without provenance render exactly as before, with no extra section.
* [OSDEV-3189](https://opensupplyhub.atlassian.net/browse/OSDEV-3189) - Facility search users can now discover and select Processing Types through autocomplete across OS Hub taxonomy terms and submitted values, see the number of matching locations, and refine suggestions by Facility Type.

### What's new
* [OSDEV-2825](https://opensupplyhub.atlassian.net/browse/OSDEV-2825) - opensupplyhub.org now opens on the new Open Supply Hub homepage instead of going straight into the map. The map has moved to opensupplyhub.org/map, and every link to it inside the app now points there. Existing map links keep working: a request to `/` that carries search parameters redirects to `/map` with the parameters intact, and once inside the app `/` redirects to `/map`.

### Code/API changes
* [OSDEV-1148](https://opensupplyhub.atlassian.net/browse/OSDEV-1148) - The `GET /api/v1/production-locations/` endpoint now returns contribution-related data per the endpoint schema RFC: `contributors` (array of `{id, type}` for publicly-visible contributors), `number_of_contributors` (count of distinct public contributors), and `lists` (array of `{id, contributor_id, name}`). New query capabilities: filter by `contributor_id` and `contributor_type` (both repeatable), and `sort_by=number_of_contributors`. Only contributors from active, public, non-anonymized sources with active matches are exposed — the same visibility rules as the legacy facilities index's `should_display_associations` (anonymized SLC sources are public but identity-masked, so they are excluded here entirely). Existing documents gain the fields only after a full resync of the `production-locations` OpenSearch index (the logstash sync is incremental); until then the new filters return only recently-updated locations. Note the incremental sync keys on `facility.updated_at` only, so contribution changes that do not touch the facility row (a list upload matched to an existing location, or a source later made private/inactive) are reflected in these fields only at the next full resync — a known v1-pipeline limitation tracked in [OSDEV-3131](https://opensupplyhub.atlassian.net/browse/OSDEV-3131).

### Release instructions
* Before deploying this release to each environment, pre-populate that environment's `oshub/<env>/…` secrets in AWS Secrets Manager using the `sm-secrets-cli` repo or any other method. This cutover prep will be performed by the assignee of [OSDEV-2929](https://opensupplyhub.atlassian.net/browse/OSDEV-2929).
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `backfill_facility_index --fields facility_type,processing_type`
* [OSDEV-3189](https://opensupplyhub.atlassian.net/browse/OSDEV-3189) - The facility and processing type backfill runs after migrations to add historical unmatched contributor-submitted values to `api_facilityindex.facility_type` and `api_facilityindex.processing_type`; it does not rewrite `api_facilityindex.extended_fields`. During the Preproduction release, monitor its runtime and database load before proceeding with Production, and remove it from `post_deployment` after every environment has completed the one-time backfill.
* [OSDEV-2997](https://opensupplyhub.atlassian.net/browse/OSDEV-2997) / [OSDEV-3236](https://opensupplyhub.atlassian.net/browse/OSDEV-3236) - Enable `pgaudit`, per environment. Two Terraform applies with a database reboot after each, and the order is load-bearing: `CREATE EXTENSION pgaudit` must land before `pgaudit.log` is set, or DDL audit records — including this release's own migrations — are written without object type or object name. Every environment runs `rds_multi_az = false`, so each reboot is a hard restart with roughly 30-120 seconds of database downtime rather than a failover; both can run in one maintenance window. Full runbook and verification queries in `doc/ops/database-auditing.md`.
    1. Deploy the release normally (**Deploy to AWS**, `deploy-mode` left at `full`). This applies the OSDEV-2997 commit, where `rds_pgaudit_log` is `none`. `shared_preload_libraries` and `pgaudit.log` land on the parameter group as `pending-reboot`; nothing is audited yet.
    2. Reboot the instance: `aws rds reboot-db-instance --db-instance-identifier opensupplyhub-enc-<env>`. `shared_preload_libraries` is a static parameter and RDS does not apply it on its own, not even during the maintenance window. pgaudit is now loaded with session auditing off.
    3. Run `./deployment/run_cli_task <Environment> "install_db_exts"` to create the extension. The command now exits non-zero if any extension fails, so a green run is the completion signal. Confirm with `SELECT extname FROM pg_extension WHERE extname = 'pgaudit';` and do not continue if it fails.
    4. Run **Deploy to AWS** again with `deploy-mode` set to `terraform-plan-and-apply`, on the OSDEV-3236 commit, which sets `rds_pgaudit_log` to `ddl,role`. This applies the parameter change without rebuilding images or restarting the ECS services. Check the plan in S3 first: it should show the parameter group changing and nothing else — in particular no `aws_ecs_task_definition` or `aws_ecs_service` changes.
    5. Reboot the instance again, then verify: `SHOW shared_preload_libraries;` (expect `rdsutils,pg_stat_statements,pgaudit`), `SHOW pgaudit.log;` (expect `ddl,role`). Run a harmless DDL statement and confirm its audit record carries a populated object type and object name — that is what proves step 3 landed before step 4. Then re-run the Vanta test `aws-rds-pgaudit-enabled` and confirm the environment passes.
* Run the full pgaudit sequence on Development and Staging before Production.
* [OSDEV-1148](https://opensupplyhub.atlassian.net/browse/OSDEV-1148) - The `production-locations` index template gains new mappings (`contributors`, `number_of_contributors`, `lists`), and template changes only apply to a newly created index. When deploying, run the `[Release] Deploy` workflow with `clear-opensearch-target` set to `production-locations` so the index is dropped and rebuilt by the Logstash `sync_production_locations` pipeline, which also backfills the new fields for all existing locations (the incremental sync alone would not). If OSDEV-3115 lands in the same release, one rebuild covers both changes. **The OSDEV-2159 backfill below MUST run before this rebuild**: the incremental sync advances on `facility.updated_at`, which the backfill does not touch, so corrections applied after the rebuild would not reach the index until the next full rebuild. Order: backfill first, then `clear-opensearch-target`.
* `backfill_extended_field_contributors` is a one-time data fix (OSDEV-2159) that is deliberately **not** wired into `post_deployment`. It affects on the order of 400k `ExtendedField` rows, and every updated row fires the existing `api_extendedfield` trigger, which rebuilds the entire `FacilityIndex` summary for that row's location — so a location with 5–6 drifted fields is rebuilt 5–6 times. Run it manually, outside the deployment window, after timing it on Staging:
    * `backfill_extended_field_contributors --dry-run` first, to confirm the affected row and location counts.
    * `backfill_extended_field_contributors --limit 5000` next, to measure throughput on a real sample before committing to the full run.
    * Then the full run, with `--sleep` set to throttle if RDS CPU or connections climb.
* The command commits one batch at a time (`--batch-size`, default 500), so no lock is held across the run and the application stays available throughout. It is resumable: corrected rows stop matching the query, so a plain re-run continues where an interrupted run stopped, and `--start-after-id` skips explicitly past a known id. Because the trigger reindexes as it goes, no `reindex_database` or `backfill_facility_index` call is required afterwards.
* The data-center work does not require a reindex. The new extended-field names are validation metadata only, per-field provenance is resolved at serialization time rather than from the index, and no existing row's indexed values change.


## Release 2.28.0

## Introduction
* Product name: Open Supply Hub
* Release date: August 7, 2026

### Database changes

#### Migrations
* `0220_fix_processing_type_search_index.py` - Replaces the `index_processing_type()` SQL function so `FacilityIndex.processing_type` keeps every `matched_values` entry whose processing-type slot (index 3) is set, instead of only entries tagged `PROCESSING_TYPE`. This aligns the searchable `processing_type` column with the value shown under Processing Type on the location profile and mirrors the existing `index_facility_type()` logic (index 2). See OSDEV-1034.
* `0221_remove_closing_date_from_claim_index_functions.py` - Updates `index_claim_info()` and `index_approved_claim()` to omit `closing_date` from indexed claim JSON.
* `0222_remove_closing_date_from_facility_claim.py` - Drops `closing_date` from `api_facilityclaim` and `api_historicalfacilityclaim`.
* `0223_fix_sector_search_index.py` - Replaces the `index_sector()` SQL function so the searchable `FacilityIndex.sector` column contains only the sectors shown on the location profile: per contributor, the sectors of the single list item the profile displays (items from active sources first, then most recent `updated_at`), plus the latest approved claim's sectors per contributor. Previously the column aggregated the sectors of every list item ever matched to the facility, so superseded values stayed searchable. See OSDEV-992.

#### Schema changes
* [OSDEV-2977](https://opensupplyhub.atlassian.net/browse/OSDEV-2977) - Removed the `closing_date` column from `FacilityClaim` and its audit history table.

### Code/API changes
* [OSDEV-2980](https://opensupplyhub.atlassian.net/browse/OSDEV-2980) - Added a duplicate-submission check to the SLC (Single Location Contribution) create flow, to catch a contributor re-submitting the same location and ending up with two production locations. This can happen because the pre-submission "search first" step relies on the OpenSearch `production-locations` index, and a contributor's own just-created submission may not be visible there yet: up to 15 minutes for the (externally hosted) auto-approval automation to approve the pending moderation event, plus up to another 15 minutes for the Logstash pipeline to reindex the approved facility. A new `DuplicateSubmissionProcessor` in the location contribution pipeline queries `ModerationEvent` directly (not OpenSearch) for the same contributor's non-rejected `SLC`/`CREATE` submissions from the last 30 minutes, and flags a match when the country matches exactly, both the name and address clear a 0.9 similarity threshold, and (when present on both sides) every numeric token found anywhere in the name and in the address matches exactly — so a differing street number, suite/unit/building number, or zip code (e.g. the building next door, a different suite in the same building) or a differing unit number in the name (e.g. "Unit 1" vs "Unit 2") isn't masked by an otherwise near-identical string. Rejected submissions are excluded so that resubmitting corrected data after a rejection isn't blocked. On a match, `POST /api/v1/production-locations/` returns `409` with a `duplicate_of` object (`moderation_id`, `created_at`, `name`, `address`, `country`, `duplicate_check_window_minutes`) instead of creating a new moderation event; passing `?duplicate_override=true` as a query parameter (only the literal values `true`/`false` are accepted; anything else returns `400`) bypasses the check. The check itself is also scoped to `SLC`-sourced submissions via `event_dto.source`, so an API `CREATE` is never rejected for matching a recent SLC submission from the same contributor. The SLC form now shows a "Possible Duplicate Submission" confirmation dialog on a `409`, and resubmits with the override flag if the contributor confirms. Scoped to new-location `CREATE` submissions only, not `PATCH` updates to an existing location. Also added a 10-second timeout to `geocode_address` (`api/geocoding.py`), so a hung Google geocoding call can no longer block indefinitely while `DuplicateSubmissionProcessor` holds its per-contributor advisory lock. Since `geocode_address` is shared, this is a deliberate cross-cutting change that also now bounds previously-unbounded geocoding calls made during list upload processing (`geocode_facility_list_item`, run per-row via the `batch_process` management command) and the facility claims geocode-preview endpoint (`GET /api/facility-claims/{id}/geocode/`).
* [OSDEV-2977](https://opensupplyhub.atlassian.net/browse/OSDEV-2977) - Removed the closing date field from the Free GHG Emissions Estimates claim form and from production location profiles, API responses (`claim_info`, v1 `closed_at`), and facility CSV/XLSX downloads (`claim_closing_date`). Opening date and the separate facility closure workflow (`is_closed`) are unchanged. Stored claim closing dates are permanently deleted from the database on deploy. Existing indexed closing dates are cleared via a targeted `claim_info`/`approved_claim` backfill on deploy. Logstash and the production-locations index mapping no longer write `closed_at`; a full OpenSearch rebuild is not required for this release because the v1 API no longer reads or returns the field (any stale values left in the index are unreachable once this code deploys).
* [OSDEV-2949](https://opensupplyhub.atlassian.net/browse/OSDEV-2949) - Added the `remove_rsc_grievance_mechanism_nested_internal_ids` management command. It removes the nested `internal_ID` key from `rsc_grievance_mechanism` partner field values (`ExtendedField.value['raw_values']['internal_ID']`) so the key is no longer returned by `GET /api/facilities/` or `GET /api/v1/production-locations/`. It uses `bulk_update` on `value` only (no `updated_at` change and no new history rows), while the existing `ExtendedField` database trigger refreshes the affected `FacilityIndex.extended_fields` values automatically. The command is idempotent and supports `--dry-run` and `--batch-size`.
* [OSDEV-2924](https://opensupplyhub.atlassian.net/browse/OSDEV-2924) - Bumped `django` 5.2.14 → 5.2.16 (security patch releases on the 5.2 LTS line). 5.2.15 fixes CVE-2026-7666 — the SMTP email backend no longer reuses a partially-initialized connection after a failed STARTTLS handshake (production uses the Amazon SES backend, so no behavior change expected); 5.2.16 adds three low-severity cache-related fixes.
* [OSDEV-3093](https://opensupplyhub.atlassian.net/browse/OSDEV-3093) - The "Claimed" data attribution (`is_from_claim` on extended fields) now recognizes data the approved claimant contributed through any channel. Previously only fields created directly on the `FacilityClaim` were marked as claim data, so a claimant's SLC or list-upload contributions were labeled "Crowdsourced" on the production location page and in API responses. `FacilityIndexExtendedFieldListSerializer` now also marks a field as claim data when its contributor matches the facility's approved claim contributor (`approved_claim.contributor_id`, passed via serializer context from `get_extended_fields`). Because `is_from_claim` is also a sort key (`_sort_order`), the claimant's contributions are now promoted above other contributors' unverified values, so the top/displayed value of an extended field can change — not just its label. Masked (anonymized) contributions are never attributed to the claim in this release, since the claimant is publicly named; OSDEV-3170 revisits that in 2.29. Partner fields keep the previous behavior (their serializer context does not resolve a claimant). Unclaimed facilities and other contributors' fields are unchanged.
* [OSDEV-3092](https://opensupplyhub.atlassian.net/browse/OSDEV-3092) - Data downloads (`GET /api/facilities-downloads/`) now use the approved claim's address for the `address` column when the claimant has provided one, matching the existing claim-first behavior of the `name` column. Previously the download address ignored claim data entirely, so a claimant's corrected address never appeared in exports. Facilities without an approved claim (or whose claim has no address) are unchanged.
* [OSDEV-2825](https://opensupplyhub.atlassian.net/browse/OSDEV-2825) - Moved the React map application from `/` to `/map`. A `mapRoute` constant was added alongside `mainRoute` in `src/react/src/util/constants.jsx`; `Routes.jsx` now serves the map at `/map` and renders a client-side `<Redirect>` from `/` to `/map` that preserves the incoming location `search` and `state`, so existing map deep links and query-string searches keep working. Every internal link that pointed at `/` now points at `mapRoute`. Where the proxy is enabled, CloudFront serves the Craft homepage at `/`; where it is not (e.g. local development), the React app redirects `/` to `/map`.
* [OSDEV-3094](https://opensupplyhub.atlassian.net/browse/OSDEV-3094) - The claimed-details update endpoint (`PUT /api/facility-claims/{id}/claimed/`) now skips the save when no field value actually changed. Previously every submit re-saved all claim fields unconditionally, bumping `updated_at` (which feeds the claimed section's "last updated" date), firing the claim reindex trigger, rebuilding extended fields, and emailing list contributors — even when the claimant changed nothing. Requests that change at least one value behave exactly as before.

### Architecture/Environment changes
* [OSDEV-2867](https://opensupplyhub.atlassian.net/browse/OSDEV-2867) - Made `GET /health-check/` app liveness only (HTTP 200, body `ok`) — no django-watchman Postgres/cache checks. Removed `django-watchman`. BetterStack, ALB, and ECS continue to use `/health-check/`; DB degradation is covered by CloudWatch RDS alarms including `DatabaseConnections` via `terraform-aws-postgresql-rds` ≥ 3.3.0. Per-env `rds_database_connections_alarm_threshold` is set to ~80% of each instance’s RDS default `max_connections` (`LEAST(DBInstanceClassMemory/9531392, 5000)`): Dev 90, Staging 720, Test 2880, Preprod/Production/RBA 4000. The 80% mark pages while ~20% headroom remains, so on-call is alerted before new clients fail with “too many connections” under connection pressure. Also retuned absolute FreeableMemory / FreeStorageSpace alarms to ~5% of instance RAM and ~10% of allocated storage per env (Dev 128 MB / 13 GB; Staging 400 MB / 13 GB; Test 1.6 GB / 40 GB; Preprod/Production/RBA 3.2 GB / 25 GB), and raised the shared Memcached FreeableMemory alarm from 10 MB to 500 MB (~16% of `cache.t3.medium`). CPU, DiskQueueDepth, and CPUCreditBalance thresholds stay shared. CloudWatch alarms on `aws_sns_topic.global` (`topic…GlobalNotifications`) go to Slack via AWS Chatbot using `aws_chatbot_slack_team_id` / `aws_chatbot_slack_channel_id` in private `ci-deployment` tfvars; Chatbot uses `ReadOnlyAccess` guardrails and `CloudWatchReadOnlyAccess` on its role. When multiple envs share one AWS account and Slack channel, only one env owns the Chatbot channel config (`aws_chatbot_manage_channel_configuration`): Test owns for Dev/Test/Preprod; Production owns for Production/Staging/RBA. Siblings set it `false`, and the owner attaches their SNS ARNs via `aws_chatbot_additional_sns_topic_arns` in `ci-deployment` (optional, empty-safe for greenfield). `OriginSourceMiddleware` and `DarkVisitorsMiddleware` skip `/health-check/`. See `doc/ops/monitoring.md`.
* [OSDEV-3018](https://opensupplyhub.atlassian.net/browse/OSDEV-3018) - Increased Gunicorn worker count per environment via a new `gunicorn_workers` Terraform variable (replacing the hardcoded `1` in `container_service.tf`). Each environment now uses `(2 × vCPU) + 1` workers — Development 2, Staging/RBA 3, Test/Preprod/Production 5 — raising fleet-wide concurrent request capacity (e.g. Production 5–10 → 25–50 slots) so light requests such as BetterStack's `/health-check/` probe are no longer blocked behind heavy tile/download work. No Fargate task size or count change; workers run within existing task CPU/memory.
* [OSDEV-2417](https://opensupplyhub.atlassian.net/browse/OSDEV-2417) - Migrated the GitHub Actions jobs that ran on the self-hosted MacBook runner — **DB - Save Anonymized DB**, **DB - Apply Anonymized DB**, and the `restore_database` job of **Deploy to AWS** — to AWS CodeBuild acting as an ephemeral GitHub Actions runner. A new `codebuild_github_runner` Terraform module (enabled only in the Test environment via `codebuild_github_runner_enabled`) provisions the `osh-github-actions-runner` CodeBuild project (`BUILD_GENERAL1_LARGE`, Docker privileged mode, 300-minute build timeout) with a `WORKFLOW_JOB_QUEUED` webhook; the three workflow jobs now use `runs-on: codebuild-osh-github-actions-runner-...` labels. Each queued job gets a fresh CodeBuild container that registers as a just-in-time runner and is destroyed afterwards, so nothing runs (or bills) between jobs. The DB access pattern is unchanged (SSH tunnel through the target environment's public bastion; per-environment credentials still come from GitHub environment secrets). Requires a one-time manual CodeConnections connection to the `opensupplyhub` GitHub org in the Test AWS account, with its ARN supplied as `codebuild_github_runner_connection_arn` via the private `ci-deployment` tfvars — see `deployment/terraform/codebuild_github_runner/README.md`. Also bumped the Terraform AWS provider constraint from `~> 5.8.0` to `~> 5.91` (required for the `WORKFLOW_JOB_QUEUED` webhook filter and `CODECONNECTIONS` source credentials). After a burn-in period, the MacBook runner can be removed from the repository's runner list.
* [OSDEV-2995](https://opensupplyhub.atlassian.net/browse/OSDEV-2995) - Upgraded the react container from `node:14-slim` to `node:22-slim`:
  * `src/react/Dockerfile.local` now sets `NODE_OPTIONS=--openssl-legacy-provider` — webpack 4 (inside react-scripts 4) uses MD4 hashing, removed from OpenSSL 3; without the flag `start`/`build`/`test` fail with `ERR_OSSL_EVP_UNSUPPORTED`. Remove the flag when react-scripts 4 is retired ([OSDEV-2996](https://opensupplyhub.atlassian.net/browse/OSDEV-2996)). The `build_and_push_react_app` job in `deploy_to_aws.yml` moves to node 22 with the same flag scoped to the `yarn run build` step; `code_quality.yml` inherits the change via the docker image.
  * Bumped the vulnerability pins the node 14 engine had blocked: `tar` 6.2.1 → 7.5.19 (clears 7 advisories), `serialize-javascript` 4.0.0 → 7.0.7 (clears GHSA-5c6j-r48x-rmvq), and direct `uuid` ^9.0.1 → ^11.1.1 (clears GHSA-w5hq-g745-h8pq; uuid 11 uses node ≥15 syntax that previously broke jest/webpack on node 14).
  * Added scoped resolution `**/postcss-safe-parser/postcss: 8.5.16` — node 22 enforces package `exports` maps that node 14 ignored, and the nested `postcss` 8.2.6's legacy exports map crashed `craco start` with `ERR_PACKAGE_PATH_NOT_EXPORTED` on the `postcss/lib/tokenize` deep require. Also clears the four postcss advisories on that path; the remaining postcss 7.x findings stay with [OSDEV-2996](https://opensupplyhub.atlassian.net/browse/OSDEV-2996).
* [OSDEV-2996](https://opensupplyhub.atlassian.net/browse/OSDEV-2996) - Migrated the React app's build toolchain from `react-scripts` 4 / webpack 4 (Create React App, unmaintained) to **Vite**, keeping Jest as the test runner. This removes the last dependencies locked to the dead CRA 4 tree and clears the associated vulnerability findings that could not otherwise be patched (webpack-dev-server, webpack-dev-middleware, postcss 7.x, transitive `uuid`/`fast-xml-parser`, and the no-patch `ip` and `elliptic` — the latter two leave the dependency tree entirely under Vite rather than being suppressed). The `--openssl-legacy-provider` shim added in OSDEV-2995 is removed (no webpack 4 MD4 hashing on node 22).
  * **Build/dev server:** replaced `@craco/craco` + `react-scripts` with Vite (`vite.config.js`, `@vitejs/plugin-react`, `vite-plugin-svgr`); `yarn start`/`yarn build` now run Vite (`build/` output directory preserved so deploy tooling is unchanged). `index.html` moved to the project root (`%PUBLIC_URL%` → `/`); the dev proxy list moved from `src/setupProxy.js` to Vite `server.proxy`, and `server.allowedHosts` was added because Vite (unlike CRA's dev server) rejects requests whose `Host` header is the `react` compose service name used by the e2e suite. Deleted `craco.config.js`, `setupProxy.js`, `public/index.html`, and `registerServiceWorker.js`.
  * **Tests:** Jest now runs standalone via `jest.config.js` + `babel.config.js` (was `craco test`). Dependencies CRA had provided transitively — `jest`, `eslint-plugin-jest`, `@babel/preset-env`, `@babel/plugin-proposal-class-properties`, `identity-obj-proxy` — are now declared explicitly.
  * **Runtime dependencies replaced** because their published code cannot execute as ES modules under Vite (webpack 4 was silently polyfilling Node built-ins): `object-hash` (abandoned; needs Node `crypto`/`global`) → new dependency-free `src/util/stableHash.js`, and Node's `querystring` module (externalized by Vite) → new `URLSearchParams`-based `src/util/qs.js`. Both preserve prior behavior; the only observable effect is that tile cache keys change format once, so the Django tile cache is cold for a single cycle after deploy (tiles re-render on demand, no user impact).
  * **Build tooling:** bumped `sass` to ^1.101.0 (Vite 8 requires the modern Dart Sass compiler API) and modernized the two SCSS files to `@use 'sass:math'` / `math.div` / `math.percentage`. Aligned `react` and `react-dom` to ^16.14.0 (the release providing `react/jsx-runtime`, required by the automatic JSX transform; `react-dom` was previously pinned to 16.13.1 while `react` already floated to 16.14.0).
  * **Dependency resolutions pruned** from ~55 pins to a minimal set (`braces`, `micromatch`, `@tootallnate/once`, `@babel/runtime`, `node-fetch`, `**/node-notifier/uuid`); the rest existed only for the CRA 4 tree and were removed. The remaining pins were re-derived empirically by removing all overrides, running `yarn audit`, and re-adding only what was still flagged.
* [OSDEV-2928](https://opensupplyhub.atlassian.net/browse/OSDEV-2928) - Provisioned ContriBot AWS infrastructure in Terraform: four empty Secrets Manager stores for runtime credentials, an on-demand DynamoDB state table keyed by `list_id`, three placeholder Lambda functions (`fetch_lists`, `process_list`, `notify`), a Step Functions workflow (fetch → Map over process → notify), and an EventBridge schedule (default every 5 minutes). Handlers are stubs only; secret values must be populated manually in AWS before real processing can run. Lambda dependency bundling for production handler code is not yet wired into the deploy pipeline.
* [OSDEV-2825](https://opensupplyhub.atlassian.net/browse/OSDEV-2825) - Routed `opensupplyhub.org/` to the new Craft CMS homepage at the CloudFront layer, leaving the platform's own routes untouched. `deployment/terraform/cdn.tf` gains another origin, `originCraft` — a **custom** origin pointing at the Servd-hosted Craft site via the new `craft_cms_origin_domain` variable, plus an `ordered_cache_behavior` with `path_pattern = "/"` targeting it. Both are `dynamic` blocks gated on the new `enable_homepage_proxy` variable (default `false`, with a validation requiring `craft_cms_origin_domain` when enabled). Because `path_pattern = "/"` matches only the exact root path, `/facilities`, `/api/*`, `/contribute`, `/lists`, and every other existing cache behavior are unchanged. Supporting changes:
  * `default_root_object` is now `""` when the proxy is enabled — otherwise CloudFront rewrites `/` to `/index.html` before the ordered cache behavior can run.
  * New CloudFront Function `func{env}HomepageUriRewrite` (`deployment/terraform/cloudfront-functions/homepage_uri_rewrite.js`, viewer-request) rewrites `/` to Craft's `/home-page` entry, and instead 302s to `/map` with the query string re-serialized and preserved when `/` is requested with parameters, so pre-existing map deep links and embedded-map URLs still resolve.
  * The `redirect_to_s3_origin` Lambda@Edge now returns early when `request.uri === '/'` rather than rewriting it to `/index.html`. It is attached to the `default_cache_behavior` only, so it does not run for root requests once the ordered behavior exists; the guard is defense in depth.
  * Root responses use `min_ttl`/`default_ttl`/`max_ttl` of 0 so CMS content edits appear without a CloudFront invalidation.
* [OSDEV-3063](https://opensupplyhub.atlassian.net/browse/OSDEV-3063) - Resolved the AWS MSK advisory reporting topics whose `min.insync.replicas` equals their replication factor. `src/kafka-tools/kafka.sh` created every topic with `--replication-factor 1`, and the MSK configuration in `deployment/terraform/kafka.tf` set no `server_properties` at all, so Kafka's built-in defaults applied (`min.insync.replicas=1`) and RF equalled MinISR — any single broker restart (MSK rolling update, patching, hardware failure) takes those partitions offline and blocks producers using `acks=all`. `server_properties` now sets `default.replication.factor=2` and `min.insync.replicas=1`, and was removed from `lifecycle.ignore_changes`, which had been silently discarding every edit to it. All six environments run 2 brokers across 2 AZs (`aws_availability_zones` is `eu-west-1a`/`eu-west-1b` in every tfvars file), the target is RF=2/MinISR=1, which satisfies MinISR = RF-1 at no additional cost. Supporting changes:
  * `src/kafka-tools/kafka.sh` now creates topics at RF 2 (overridable via `REPLICATION_FACTOR`), no longer re-runs `--create` once per existing topic due to a nested-loop bug, and compares topic names with `grep -qxF` so dotted names are matched literally instead of as regexes.
  * New `src/kafka-tools/fix_replication.sh` performs the one-time remediation on existing topics: it builds a partition reassignment plan for topics below the target RF, repairs topic-level `min.insync.replicas` overrides (which the cluster default does not affect), and fails non-zero unless every topic ends at `min.insync.replicas <= replication factor - 1`. Dry run by default; `--execute` applies.
  * `deployment/terraform/task-definitions/app_kafka.json` splits `entryPoint` into `/bin/bash` with `command` `./kafka.sh`, so ECS `run-task` can override the command (ECS cannot override `entryPoint`). The existing task's behavior is unchanged.
  * New `deployment/run_kafka_cmd` runs an arbitrary command in the `AppKafka` Fargate task, following the same pattern as `run_cli_task`, printing the CloudWatch log stream and propagating the container exit code.

### Code/API changes
* [OSDEV-2652](https://opensupplyhub.atlassian.net/browse/OSDEV-2652) - Added `POST /api/facility-lists/{list_id}/deactivate/` so contributors can deactivate their own uploaded lists:
    * Requires an authenticated, confirmed contributor and is gated by list ownership (`source.contributor`); missing and non-owned lists both return the same `404` so list ownership is not leaked.
    * Reuses the platform's existing whole-list deactivation mechanic — the superuser reject path minus the rejection email — by setting `FacilityList.status = REJECTED`, which fires `manual_list_reject_revert_trigger` to set the list's `Source.is_active = False`, anonymizing every contribution from that list.
    * Setting the status (not just the source flag) makes the deactivation durable: the trigger re-syncs `Source.is_active` from the list status on every list update.
    * Only an approved (live) list can be deactivated — a list still awaiting moderator approval returns `400` (`Only an approved list can be deactivated.`), because a later `approve` would revert the `REJECTED` status and silently reactivate the source.
    * Returns `{list_id, deactivated}` on success; `404` when the list is already inactive.
    * Because deactivation reuses the `REJECTED` status, a deactivated list cannot subsequently be used as a replacement (`replaces`) target, consistent with existing rejected-list behavior.
    * The endpoint is documented in the legacy Swagger API documentation. No v1 route was added while the RESTful v1 resource design is under consideration.

### Bugfix
* [OSDEV-2724](https://opensupplyhub.atlassian.net/browse/OSDEV-2724) - Restored uploaded-file row numbering on facility list pages by fully reverting the earlier OSDEV-2724 change: the header row displays "1" again and `uploadedFileRowIndexOffset` is back to 2, so the page numbers rows exactly as the contributor's file does (header = 1, first data row = 2) and exactly as ContriBot reports and data-team feedback emails cite them. The interim state (offset 1, blank header) made every displayed row one less than the file, so moderators cross-referencing reports/emails against the page were off by one — risking removal of the wrong rows. A proper resolution of the original cosmetic complaint (renumbering the list page and ContriBot together) is deferred to future coordinated work; the constant carries a comment saying the two must change together or not at all.
* [OSDEV-2949](https://opensupplyhub.atlassian.net/browse/OSDEV-2949) - Fixed the `internal_ID` field being exposed in the API for the `rsc_grievance_mechanism` partner field. The key had been ingested from the partner's list contribution (used only to map their IDs to OS IDs) but is not part of the partner field's JSON Schema, and the partner explicitly asked us not to share it. Two parts: (1) all object-type partner field JSON Schemas were guarded in Django admin with `additionalProperties: false` placed as a sibling of `properties` (at the root and, where applicable, inside each nested object) — not just `rsc_grievance_mechanism` — so redundant keys like `internal_ID` are rejected on future contributions across every partner field; previously `additionalProperties` had been either absent or mistakenly nested *inside* `properties`, where JSON Schema treats it as a property definition rather than the keyword, so it had no effect. (2) The `remove_rsc_grievance_mechanism_nested_internal_ids` command strips `internal_ID` from the ~1.7k already-stored `rsc_grievance_mechanism` values, with the existing database trigger refreshing the affected facility index data, so the data looks as if the key was never contributed.
* Fixed the anonymized DB dump/restore workflows ("DB - Apply Anonymized DB", "DB - Save Anonymized DB", and the restore step of the deploy workflow) failing on all self-hosted runners with `Error relocating .../pyexpat...so: XML_SetAllocTrackerActivationThreshold: symbol not found`. The `postgis/postgis:16-3.4-alpine` base image ships libexpat 2.6.3, while the python3 pulled in by `apk add aws-cli` from Alpine's current package repository is built against expat >= 2.7.2, so the AWS CLI crashed at runtime and the dump/restore scripts failed. The same base image and `apk add aws-cli` pattern is used by the scheduled anonymized-dump ECS task (`deployment/terraform/anonymized_database_dump_scheduled_task/docker/Dockerfile`), which was affected as well. `src/anon-tools/Dockerfile.restore`, `src/anon-tools/Dockerfile.dump`, and that scheduled-task Dockerfile now install `--upgrade libexpat` alongside `aws-cli`. Reproduced and verified on native x86_64 (Linux) and ARM64 Macs (amd64 image under emulation); runners with a warm Docker build cache were unaffected only until the cached `apk add` layer was invalidated.
* [OSDEV-3114](https://opensupplyhub.atlassian.net/browse/OSDEV-3114) - Fixed intermittent local stack startup failures on `docker compose up -d`. Kafka in ZooKeeper mode could crash with `NodeExistsException` when the broker container was recreated before ZooKeeper cleared the stale `/brokers/ids/1` znode — migrated local Kafka to single-node KRaft in `docker-compose.yml` and removed the `zookeeper` service. The React development server could also fail when its anonymous `node_modules` volume retained stale dependencies; replaced it with named `react_node_modules` so the local dependency cache has an explicit, inspectable lifecycle and can be reset deliberately. Local dev only; AWS uses MSK and static React builds.
* [OSDEV-1034](https://opensupplyhub.atlassian.net/browse/OSDEV-1034) - Fixed search filtering by Processing Type returning no results for values that are also facility types (e.g. "Final Product Assembly"). Such a value is contributed and displayed under Processing Type on the location profile, but the taxonomy matcher tags its `matched_values` entry `FACILITY_TYPE` (facility type wins), so the old `index_processing_type()` — which kept only entries tagged `PROCESSING_TYPE` — dropped it from the searchable `FacilityIndex.processing_type` column even though filtering by Facility Type worked. The rebuilt function indexes the processing-type value whenever it is present, regardless of the field-type tag, so `GET /api/facilities/?processing_type=...` matches what the profile shows. Also registered a `processing_type` field group for the `backfill_facility_index` command so the column can be refreshed for affected facilities without a full reindex. Raw processing-type text that failed taxonomy matching entirely (no processing-type slot) is intentionally left out of scope — it has never been searchable and cannot be queried from the search page anyway — and is tracked as a follow-up under [OSDEV-3127](https://opensupplyhub.atlassian.net/browse/OSDEV-3127).
* [OSDEV-992](https://opensupplyhub.atlassian.net/browse/OSDEV-992) - Fixed the Sector search filter returning facilities that do not display the searched sector on their profile (e.g. filtering by "Toys" returned facilities whose profiles show no Toys). The profile displays one list item per contributor — the most recent, preferring active sources — plus approved claim sectors, but the old `index_sector()` aggregated the sectors of every list item ever matched to the facility, so a contributor's superseded sectors stayed searchable indefinitely. The rebuilt function mirrors the profile's per-contributor selection, so `GET /api/facilities/?sectors=...` matches what the profile shows. Also registered a `sector` field group for the `backfill_facility_index` command; its filter targets only facilities where a single contributor has more than one matched list item (the only rows whose indexed value can change). The index mirrors the profile's default ordering (`updated_at`); the profile variant requested with `created_at_of_data_points=true` can select a different item per contributor and cannot be represented in the same indexed column.
* [OSDEV-2865](https://opensupplyhub.atlassian.net/browse/OSDEV-2865) - The Delete Facility dashboard page now displays the specific API error message (e.g. "Facilities with approved claims cannot be deleted") instead of the generic "An error prevented deleting that facility".


### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `remove_rsc_grievance_mechanism_nested_internal_ids` — one-time cleanup (OSDEV-2949) that strips the nested `internal_ID` from `rsc_grievance_mechanism` values; remove from `post_deployment` after this release has been deployed everywhere.
    * `backfill_facility_index --fields claim_info,approved_claim,processing_type,sector --parallel 10 --batch-size 10000` — one-time targeted backfill that recomputes indexed claim JSON without `closing_date` (OSDEV-2977), refreshes `FacilityIndex.processing_type` after migration `0220` changes `index_processing_type()` (OSDEV-1034), and refreshes `FacilityIndex.sector` after migration `0223` changes `index_sector()` (OSDEV-992). The `processing_type` group only touches facilities that have a `processing_type` `ExtendedField`; the `sector` group only touches facilities where a single contributor has more than one matched list item. The worker count is set per environment via the temporary `BACKFILL_PARALLEL_BY_ENVIRONMENT` map in `post_deployment.py`; remove the call, the map, and the helper after this release has been deployed everywhere.
* Expect `remove_rsc_grievance_mechanism_nested_internal_ids` to update on the order of ~1.7k `ExtendedField` rows. Each update invokes the existing `ExtendedField` database trigger, which refreshes the affected `FacilityIndex.extended_fields` data without a separate full or targeted reindex. The command runs with no application downtime. Confirm timing on Staging before Production.
* The combined `backfill_facility_index` operation runs with no application downtime; monitor RDS CPU and connections on the first run after deploy and reduce `--parallel` if needed. Confirm timing on Staging before Production.
* Before applying Terraform to Test, complete the one-time CodeConnections setup described in `deployment/terraform/codebuild_github_runner/README.md` and set `codebuild_github_runner_connection_arn` in the private `ci-deployment` Test tfvars.
* After Terraform is applied in each environment, wait for the MSK cluster to report `State: ACTIVE` before running anything against it — the new configuration revision triggers a rolling broker restart, and a partition reassignment started while the cluster is still `UPDATING` will stall because the new replica cannot join the ISR while its broker is cycling. Then, from `deployment/`, run `./run_kafka_cmd <Environment> './fix_replication.sh'` to print the remediation plan, review both sections (partition reassignments and any `min.insync.replicas` repairs — the latter lower durability guarantees on those topics and should not pass unnoticed), and re-run with `'./fix_replication.sh --execute'` to apply. The script verifies its own result and exits non-zero if any topic still violates `min.insync.replicas <= replication factor - 1`, so a clean exit is the completion signal. The reassignment copies partition data between brokers, so run it inside the deployment window and confirm timing on Staging before Production; verification polls for up to 10 minutes (`VERIFY_MAX_ATTEMPTS` in the script). Terraform's new `default.replication.factor` only affects newly created topics, so this remediation is required once per environment.


## Release 2.27.0

## Introduction
* Product name: Open Supply Hub
* Release date: July 17, 2026

### Database changes

#### Migrations
* `0217_add_contribution_dates_to_index_contributors.py` - Updates the `index_contributors()` SQL function to include `list_uploaded_at` (from `FacilityList.created_at`) and `last_contributed_at` (from `FacilityListItem.updated_at`) in the indexed contributor JSON.
* `0218_add_updated_at_to_index_claim_info.py` - Updates the `index_claim_info()` SQL function to include the claim's `updated_at` timestamp in the indexed `claim_info` JSON, so the claimed section can display the latest edit date instead of the original claim date. See OSDEV-2679.
* `0219_add_contributor_anonymise_in_paid_products.py` - Adds the `anonymise_in_paid_products` boolean field (`NOT NULL`, `db_default=False`) to the `Contributor` model (and its `HistoricalContributor` mirror). The column is added in a single `ADD COLUMN ... NOT NULL DEFAULT false` statement per table (a PostgreSQL 11+ metadata-only operation), avoiding a full-table `UPDATE` backfill.

#### Schema changes
* [OSDEV-2786](https://opensupplyhub.atlassian.net/browse/OSDEV-2786) - Added `anonymise_in_paid_products` boolean column to `api_contributor` (defaults to `False`). When enabled for a contributor, that contributor is anonymised in OS Hub's paid products regardless of contributor type. No reindex is required — masking happens at response build time.

### Code/API changes
* [OSDEV-2390](https://opensupplyhub.atlassian.net/browse/OSDEV-2390) - Contribution dates for the Supply Chain Network drawer:
  * Extended `index_contributors()` and `FacilityIndexDetailsSerializer.get_contributors()` to expose `list_uploaded_at` and `last_contributed_at` on public and anonymized contributor entries in the production location API response.
  * Added the `facility_index_backfill` package and `backfill_facility_index` management command for batched, parallel refresh of selected `FacilityIndex` fields using existing `index_*()` SQL functions, as a faster alternative to full `index_facilities_new` reindexing at scale.
  * Updated `splitContributorsIntoPublicAndNonPublic` to group public contributor list names into a `lists[]` array with per-list `uploaded_at` timestamps and to merge `last_contributed_at` across duplicate contributor rows.
* [OSDEV-2820](https://opensupplyhub.atlassian.net/browse/OSDEV-2820) - Migrated django-allauth settings from deprecated `ACCOUNT_AUTHENTICATION_METHOD` / `ACCOUNT_EMAIL_REQUIRED` to `ACCOUNT_LOGIN_METHODS` and `ACCOUNT_SIGNUP_FIELDS` in `src/django/oar/settings.py`, preserving email-only login and mandatory email verification. Bumped `dj-rest-auth` from 7.0.2 to 7.1.0 so registration serializers use the new allauth settings and no longer emit deprecation warnings on Django startup.
* [OSDEV-2786](https://opensupplyhub.atlassian.net/browse/OSDEV-2786) - Contributors flagged for anonymisation are now withheld from OS Hub's paid products while staying visible on the public web app. A new `ShouldMaskContribution` service caches the set of contributors with `anonymise_in_paid_products` enabled (the flag is the sole control, applied to any contributor type), matching contributions by contributor `id`, `admin_id`, or name. When a contribution is masked it is relabeled to `Other`, its contributor id is dropped, and its list name/description and other list metadata are stripped. This covers the `contributors` array, extended fields, names, addresses, sectors, claim info, alternate locations, and the `created_from` attribution. `GET /api/facilities/` (list + detail) masks anonymised contributions for programmatic (token-authenticated) requests only, so the public web app and facility profiles still show contributor names. The `GET /api/facilities-downloads/` CSV/XLSX export always masks anonymised contributions (web client and API alike). The `GET /api/facilities/` list response now also carries an `anonymised_only` flag, computed cheaply from the denormalized `contributors_id` array (GIN-indexed) against the cached anonymised set — no reindex — indicating whether every facility in the result is attributed only to anonymised contributors. The search-page download button is disabled (with an explanatory tooltip) when `anonymised_only` is true; a search that includes any non-anonymised facility stays downloadable with the anonymised rows relabeled to `Other`.
* [OSDEV-2896](https://opensupplyhub.atlassian.net/browse/OSDEV-2896) - Added the `reindex_promoted_locations` management command (with `--dry-run` and `--batch-size`) that reindexes production locations whose `created_from` contribution was promoted, backfilling name/address attribution for facilities promoted before the OSDEV-2197 fix.
* [OSDEV-2948](https://opensupplyhub.atlassian.net/browse/OSDEV-2948) - Added application-level caching for the `GET /api/facilities/` list and `GET /api/facilities/{os_id}/` detail endpoints. A new reusable `cache_view_response` decorator (`api/view_response_cache.py`) stores the response data zlib-compressed in the memcached `view_cache`, keyed by normalized query params (order-insensitive, multi-values sorted), URL kwargs (so detail requests are cached per `os_id`), and a per-user visibility token (`anon`/contributor id + full/limited contributor-detail access), so users never share cache entries whose content differs. This replaces the previous `cache_page` on the detail endpoint, which keyed only by URL and could serve one user's contributor-detail visibility to another. Payloads whose compressed size exceeds the new `VIEW_RESPONSE_CACHE_MAX_BYTES` setting (default 4 MB, env-overridable) are served uncached instead of failing on memcached's ~5 MB item limit, and all cache errors fail open. Only 200 responses to GET requests are cached; TTL follows `MEMCACHED_VIEW_CACHE_TIMEOUT_SECONDS` (10 minutes).
* [OSDEV-2920](https://opensupplyhub.atlassian.net/browse/OSDEV-2920) - Aligned the `PATCH /v1/moderation-events/{moderation_id}/` response with the GET endpoints. `ModerationEventUpdateSerializer` now returns `os_id` coalesced to fall back to `os_id_snapshot` when the live `os` FK has been nulled by a facility delete/merge, and exposes `os_id_snapshot` as its own field (null when unset). Previously PATCH returned only the live FK and omitted the snapshot, so GET and PATCH returned different shapes for the same resource. Docs follow-up (in `open-supply-hub-api-docs`): add `os_id_snapshot` to the shared `moderation_event` schema and note the `os_id` fallback.
* [OSDEV-2952](https://opensupplyhub.atlassian.net/browse/OSDEV-2952) - Updated the legacy Swagger/OpenAPI documentation for the facility endpoints by refreshing sample responses for `GET /api/facilities/`, `GET /api/facilities/{id}/`, and `POST /api/facilities/` so they parse as valid JSON and match the current serializer and facility create response shapes. Added the OS Hub Facility Sample Response Writer agent to derive future facility response examples from serializers, view logic, and tests instead of hand-maintaining stale samples.
* [OSDEV-2948](https://opensupplyhub.atlassian.net/browse/OSDEV-2948) - Reduced repeated database work on `/facilities` by caching expensive facility search extent calculations by filter parameters and by caching stable filter option endpoints (`active_countries_count`, `parent_companies`, `product_types`, and `sectors`) in the existing view cache.
* [OSDEV-2948](https://opensupplyhub.atlassian.net/browse/OSDEV-2948) - Removed `reindex_database` from the `post_deployment` command to avoid a full Postgres `REINDEX` during deploy, which can cause prolonged RDS I/O pressure and application stuttering. Targeted `backfill_facility_index` and `reindex_promoted_locations` calls remain for the one-time 2.27.0 index updates.
* [OSDEV-1149](https://opensupplyhub.atlassian.net/browse/OSDEV-1149) - Added `is_closed` (boolean) to the `production-locations` OpenSearch index and the `GET /api/v1/production-locations/` responses, sourced from `Facility.is_closed`. Lets API consumers and the search page determine whether a location is closed directly, rather than inferring it from `opened_at`/`closed_at`. Implemented in the `sync_production_locations.sql` Logstash query, the `production_locations` index mapping, and the v1 `ProductionLocationsResponseMapping` `_source` allowlist (no Django migration). Locations whose closure status was never recorded omit the field — `Facility.is_closed` is nullable and the v1 API strips null values from responses. Docs follow-up (`open-supply-hub-api-docs`): document `is_closed` in the production-locations response schema.
* [OSDEV-2924](https://opensupplyhub.atlassian.net/browse/OSDEV-2924) - Backend follow-ups for the moderation-event rejection editor swap (Quill):
  * Expanded the django-bleach sanitization config in `oar/settings.py`: `BLEACH_ALLOWED_TAGS` gains `u`, `s` (Quill's underline/strike; the old editor's `ins`/`del` remain allowed so historical rejection reasons still render), and `span`; `BLEACH_ALLOWED_ATTRIBUTES` now allows `class` on `a`, `p`, `span`, `strong`, `em`, `u`, `s`, `sub`, and `sup` so Quill's class-based formats (fonts, RTL direction) survive `BleachField` sanitization on `ModerationEvent.action_reason_text_raw`.
  * Added a style block to `mail/slc_contribution_rejected_body.html` defining `ql-font-monospace`, `ql-font-serif`, `ql-direction-rtl`, `blockquote`, and `pre`/`ql-code-block`, so moderator formatting actually renders in the rejection email, matching the editor's appearance.
  * Added `test_moderation_event_rejected_sanitizes_raw_html` to `test_moderation_events_update.py`, locking in the allowlist: Quill tags and `class` attributes survive on every allowed tag (including `href` + `class` on links).
* [OSDEV-2928](https://opensupplyhub.atlassian.net/browse/OSDEV-2928) - Extended `GET /api/admin-facility-lists/` for superuser list-moderation workflows: optional `ordering` query param (`created_at`, `-created_at`, `id`, `-id`; default `created_at`), optional `id__gt` cursor filter for id-based pagination, and new response fields `contributor_name` and `contributor_email` (from the list's `Source` contributor and admin user). The queryset joins `source`, `contributor`, and `admin` via `select_related`. Existing clients are unchanged when the new query params are omitted.

### Architecture/Environment changes
* [OSDEV-2941](https://opensupplyhub.atlassian.net/browse/OSDEV-2941) - Added bucket policies denying non-HTTPS requests (`aws:SecureTransport: false`) to the `logs`, `files`, and `vpc_flow_logs` S3 buckets in `deployment/terraform`, to satisfy the SOC 2 / Vanta "S3 buckets allow only HTTPS traffic" test. Created a new `aws_s3_bucket_policy` for the `files` bucket, which previously had none, and extended the existing `logs` (ALB access logging) and `vpc_flow_logs` (flow log delivery) policies with a `denyInsecureTransport` deny statement, matching the pattern already in place on the frontend/CDN bucket.
* [OSDEV-2942](https://opensupplyhub.atlassian.net/browse/OSDEV-2942) - Added `aws_ebs_encryption_by_default` (enabled = true) in `deployment/terraform/config.tf` to satisfy the SOC 2 / Vanta "EBS snapshots are encrypted" test. This makes every new EBS volume, and every snapshot taken from it, encrypted by default account/region-wide, without needing per-resource encryption settings on the two EC2-backed resources that create EBS volumes today (the Rba VPN instance and the 5 AWS Batch Spot compute environments, neither of which set `encrypted` explicitly). Only affects volumes/snapshots created after this change is applied — existing volumes, snapshots, and AMIs are not retroactively encrypted.
* [OSDEV-2943](https://opensupplyhub.atlassian.net/browse/OSDEV-2943) - Changed the `ssl_policy` on the app ALB's HTTPS listener (`aws_lb_listener.app` in `deployment/terraform/container_service.tf`) from `ELBSecurityPolicy-TLS13-1-2-Res-2021-06` to `ELBSecurityPolicy-TLS13-1-2-Res-FIPS-2023-04`, to satisfy the SOC 2 / Vanta "AWS application load balancers enforce FIPS TLS 1.2+" test. The new policy uses AWS's FIPS 140-validated crypto module while keeping the same TLS 1.2/1.3 and session-resumption support as before.
* [OSDEV-2925](https://opensupplyhub.atlassian.net/browse/OSDEV-2925) - Set `image_tag_mutability = "IMMUTABLE"` on all ECS Fargate ECR repositories (app, deduplicate, batch, kafka, logstash, and the two database-anonymizer scheduled-task repos) to satisfy the SOC 2 / Vanta "Fargate deploys version-controlled images" test. The upstream `azavea/terraform-aws-ecr-repository` module does not expose tag mutability, so it was vendored locally as `deployment/terraform/modules/ecr-repository` with an added `image_tag_mutability` variable (now defaulting to `IMMUTABLE`). This also enables `scan_on_push` on all 7 repositories for the first time (the vendored module defaults it to `true`, whereas upstream never configured it, so it was implicitly `false`). Since images are now pushed with immutable, commit-SHA tags, re-running a failed deploy job on an unchanged commit would otherwise fail at `docker push` with `ImageTagAlreadyExistsException`; `deploy_to_aws.yml` now checks each ECR repo for the current commit's tag before each push step and skips the push if it already exists.
* [OSDEV-2948](https://opensupplyhub.atlassian.net/browse/OSDEV-2948) - Configured the Test RDS instance to trial `400 GiB` `gp3` storage, giving RDS PostgreSQL the higher gp3 baseline storage performance before considering the same change for production.
* [OSDEV-2924](https://opensupplyhub.atlassian.net/browse/OSDEV-2924) - Frontend dependency vulnerability remediation:
  * Added/updated the yarn `resolutions` pins in `src/react/package.json` to remediate scanner findings across the react-scripts 4 dependency tree — notably `elliptic` 6.6.1, `@babel/core`/`@babel/helpers` 7.29.7, `minimatch` 3.1.5, `form-data` 4.0.6, `node-forge` 1.4.0, `js-yaml` 3.15.0, `lodash`/`lodash-es`/`lodash.template` 4.18.1, `shell-quote` 1.9.0, `http-proxy-middleware` 2.0.10, `serialize-javascript` 4.0.0, `@tootallnate/once` 2.0.1, `qs` 6.15.3, `ws` 8.21.0, `is-svg` 4.4.0 (pulls the patched `fast-xml-parser` 4.x), and `immutable` 4.3.8 — and regenerated `yarn.lock`. Fixed a silently broken scoped resolution (`react-dev-utils/immer` → `**/react-dev-utils/immer`; yarn v1 only applies unprefixed paths to direct dependencies), which had left a vulnerable `immer` 8.0.1 in the tree.
  * Replaced `react-draft-wysiwyg` (unfixable XSS, [CVE-2025-3191](https://github.com/advisories/GHSA-fq5x-7292-2p5r)) with `react-quill-new` (quill 2) in `RejectModerationEventDialog`. This also removes `draft-js` (archived by Meta) and `draftjs-to-html`. The `updateModerationEvent(status, text, html)` contract and the 30-character minimum are unchanged; rejection reason HTML is still sanitized server-side by the `BleachField` on `ModerationEvent.action_reason_text_raw`. Quill's `getSemanticHTML()` encodes spaces as `&nbsp;`; the dialog decodes them to regular spaces at submit time so emails wrap normally.
  * Eliminated the abandoned `request` package (CVE-2023-28155, no fix exists) by pinning `jsdom` to 18.1.1 — jsdom 18 dropped it, and jest runs with `--env=node` so the jsdom environment is unused.

### Bugfix
* [OSDEV-2960](https://opensupplyhub.atlassian.net/browse/OSDEV-2960) - Fixed a 500 error (`TypeError: object of type 'NoneType' has no len()`) on `GET /api/facilities/{os_id}/` for production locations with contributors that have no contribution date. Regression from [OSDEV-2390](https://opensupplyhub.atlassian.net/browse/OSDEV-2390): `FacilityIndexSerializer._format_source` passed a `None` `last_contributed_at` straight to `format_date`, which called `dateutil.parser.isoparse(None)`. The field is now null-guarded in both the public and anonymized contributor branches (mirroring the existing `list_uploaded_at` guard), and `format_date` returns `None` for empty input as defense in depth.
* [Follow-up][OSDEV-2732](https://opensupplyhub.atlassian.net/browse/OSDEV-2732) - Removed the stale, hardcoded list of editable fields ("Only label, unit, source by, base url, display text, active, and availability settings can be edited.") from the system-defined `PartnerField` validation error message in Django admin. The list had drifted out of sync with the actual editable fields and could mislead moderators; the message now states only that the field cannot be modified for system-defined fields.
* [OSDEV-2953](https://opensupplyhub.atlassian.net/browse/OSDEV-2953) - Fixed the flaky `test_geocoding_no_results` Django test that was failing on `main` and blocking all PR checks. The test relied on the live Google Geocoding API returning `ZERO_RESULTS` for a specific address; Google now geocodes that address, so the submission proceeded to matching and ended in `ERROR_MATCHING`. The geocoder response is now mocked with the existing `geocoding_no_results` fixture, making the test deterministic and independent of external API behavior.
* [OSDEV-2907](https://opensupplyhub.atlassian.net/browse/OSDEV-2907) - Fixed the RBA `sync_databases` AWS Batch job failing on every model with `KeyError` for missing database settings (e.g. `OPTIONS`, `TIME_ZONE`). Regression from the Django 3.2→5.2 upgrade: Django 3 lazily filled defaults when a runtime database alias first connected, but Django 5 only normalizes aliases present at startup. The dynamically configured source connection now inherits the normalized `default` database config and overrides only connection credentials, so Django's PostgreSQL backend can open connections and iterate via `chunked_cursor()`.
* [OSDEV-2679](https://opensupplyhub.atlassian.net/browse/OSDEV-2679) - Fixed the claimed "Operational Details Submitted by Management" section showing the original claim date instead of the latest edit date. Two causes were addressed: (1) the indexed `claim_info` blob now includes `updated_at` — the blob was already refreshed on every claim edit by the existing `facility_claim_post_update_insert_indexing_trigger` DB trigger, but never contained the timestamp; and (2) `claimDataSelectors` now prefers `updated_at` for the displayed date. No view-side reindex call is needed — the DB trigger covers all claim-edit paths, including claim reassignment during facility merges. This surfaces one claim-level "last edited" date for the whole section (not a per-field date).
* [OSDEV-3017](https://opensupplyhub.atlassian.net/browse/OSDEV-3017) - Fixed download logging silently truncating the recorded search path at the first `&`, so only the first filter of each search was stored in `api_downloadlog.path`. `makeLogDownloadUrl` (`src/react/src/util/util.js`) now URL-encodes the browser path with `encodeURIComponent` before embedding it in the `/api/log-download/` request, so the full query string — including `combine_contributors` ("Show only shared facilities") and all other filters — is recorded. No backend change; the server already stored whatever `path` value it received. Fixes forward-going data only — existing rows remain truncated. Surfaced by [OSDEV-2891](https://opensupplyhub.atlassian.net/browse/OSDEV-2891).
* [OSDEV-3062](https://opensupplyhub.atlassian.net/browse/OSDEV-3062) - Fixed `GET /api/product-types/` raising `pylibmc.TooBig` on every request: the response payload (standard product types plus all distinct contributor-submitted values) exceeds memcached's per-item size limit, so the `cache_page` write failed and the endpoint was never cached. The endpoint was converted from a function-based `api_view` to a `ProductTypes(APIView)` class using the reusable `cache_view_response` decorator (`api/view_response_cache.py`), which zlib-compresses the response before caching and serves it uncached (fail-open) if the compressed payload still exceeds `VIEW_RESPONSE_CACHE_MAX_BYTES`. The URL name `product_types` is unchanged. Mirrors the fix applied to `/api/parent-companies/` in [OSDEV-3030](https://opensupplyhub.atlassian.net/browse/OSDEV-3030).

### What's new
* [OSDEV-2390](https://opensupplyhub.atlassian.net/browse/OSDEV-2390) - The Supply Chain Network drawer on production location pages now shows list upload dates under each uploaded list and a "Last contributed" date for API-only public contributors and anonymized contributor types.
* [OSDEV-2924](https://opensupplyhub.atlassian.net/browse/OSDEV-2924) - The Reject Moderation Event dialog has a new rich-text editor (Quill). The toolbar gains strikethrough, blockquote, code block, sub/superscript, a font selector (serif and monospace), header levels 1-6, and an RTL text-direction toggle, and the typing area now fills the dialog with internal scrolling instead of leaving dead space. Moderator formatting — including fonts, quotes, code blocks, and text direction — now renders in the rejection email the contributor receives. The rejection flow and stored data shape are unchanged.
* [OSDEV-2786](https://opensupplyhub.atlassian.net/browse/OSDEV-2786) - OS Hub admins can now toggle **Anonymise contributor name in paid products** per contributor in Django admin (`/admin/api/contributor/<id>/change/`), defaulting to off. This keeps the contributor's contributions visible on facility profiles while anonymising their identity in the API and data downloads to protect contributors and workers.
* [OSDEV-3019](https://opensupplyhub.atlassian.net/browse/OSDEV-3019) - Update "Donate" button on the footer in the landing page to point to new donations page (https://info.opensupplyhub.org/resources/donations).

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `backfill_facility_index --fields contributors,claim_info --parallel 10 --batch-size 10000`
    * `reindex_promoted_locations` — one-time backfill (OSDEV-2896) so previously promoted locations reflect the corrected name/address attribution; remove from `post_deployment` after this release.
* Expect the `contributors,claim_info` backfill to add moderate RDS load (~+30% CPU, ~+10 connections for 10 workers) for roughly 3–4 minutes with no application downtime. The two field groups run sequentially; the `claim_info` group only touches already-claimed rows (`claim_info IS NOT NULL`), so it is much shorter than the `contributors` pass. See `src/django/api/facility_index_backfill/README.md` for operational notes.
* Expect `reindex_promoted_locations` to add roughly 1–3 minutes: ~4.8k facilities in 500-row batches, single-threaded, each batch a full `index_facilities_by` rebuild (the same operation the on-save trigger runs). It uses a single connection — much lighter than the 10-worker contributors backfill — and runs after it, so the two do not overlap; the combined post-deploy backfill window is on the order of 5–7 minutes with no application downtime. Confirm timing on Staging before Production.
* [OSDEV-2679](https://opensupplyhub.atlassian.net/browse/OSDEV-2679) - The new `updated_at` in `claim_info` only appears for existing approved claims once their indexed blob is recomputed. This is a one-time targeted backfill via the `claim_info` field group added to `backfill_facility_index` above — `reindex_database` (a Postgres `REINDEX`) does **not** recompute `claim_info`. New claim edits refresh automatically via the existing `facility_claim_post_update_insert_indexing_trigger` DB trigger. Remove the `claim_info` field group from the `post_deployment` backfill after this release, per `facility_index_backfill/README.md`.
* [OSDEV-1149](https://opensupplyhub.atlassian.net/browse/OSDEV-1149) - **Release step required:** the `production-locations` OpenSearch index must be rebuilt during this release — run the `[Release] Deploy` workflow with `clear-opensearch-target` set to `production-locations` (index clear + full Logstash re-sync) — for `is_closed` to appear on existing locations — the JDBC sync tracks `updated_at`, so old rows never pick it up on their own. The full re-sync takes **~4 hours**; schedule it within the release window and verify afterwards that `is_closed` is present on a known location via `GET /api/v1/production-locations/{os_id}/`. New/updated locations pick the field up on the next incremental sync regardless.


## Release 2.26.0

## Introduction
* Product name: Open Supply Hub
* Release date: June 26, 2026

### Database changes

#### Migrations
* 0213_add_partner_field_availability_flags.py - Adds the `available_in_api` and `available_in_data_downloads` boolean fields (both defaulting to `True`) to the `PartnerField` model.
* `0214_add_os_id_snapshot_to_moderation_event.py` - Schema change. Adds `os_id_snapshot` (CharField, max 32, blank/default empty) to `ModerationEvent`.
* `0215_attribute_promoted_contribution_name_address.py` - Updates the facility name and address index functions to flag the promoted (`created_from`) contribution.
* `0216_backfill_moderation_event_os_id_snapshot.py` - Data migration. Forward-fills `os_id_snapshot = os_id` for approved `ModerationEvent` rows where the snapshot is still empty but `os_id` is present (~298k rows). Idempotent and reversible (reverse is a no-op).

#### Schema changes
* [OSDEV-2732](https://opensupplyhub.atlassian.net/browse/OSDEV-2732) - Added `available_in_api` and `available_in_data_downloads` boolean columns to `api_partnerfield`, allowing each partner field to be individually toggled on or off for API responses and data downloads.
* [OSDEV-2696](https://opensupplyhub.atlassian.net/browse/OSDEV-2696) - Added `os_id_snapshot` field to `ModerationEvent`. The existing `os_id` FK uses `on_delete=SET_NULL`, which issues a bulk `UPDATE` that bypasses Django ORM signals and OpenSearch indexing. When a facility is deleted or merged, `os_id` is silently nulled with no audit trail. `os_id_snapshot` is a plain `CharField` written once at approval time and never modified, so it survives facility deletion or merging.

### Code/API changes
* [OSDEV-2732](https://opensupplyhub.atlassian.net/browse/OSDEV-2732) - Partner fields can now be hidden from API responses and data downloads independently. `FacilityIndexDetailsSerializer.get_partner_fields` now filters out fields where `available_in_api=False` for authenticated API requests, and `FacilityDownloadSerializer` only includes fields where `available_in_data_downloads=True`. System partner fields are only fetched and serialized when their field name is among the active, available fields, avoiding unnecessary provider lookups.
* [Follow-up][OSDEV-2657](https://opensupplyhub.atlassian.net/browse/OSDEV-2657) - Made `PartnerDataFileUpload.status` read-only in Django admin so moderators cannot manually change processing state; status continues to be set automatically on create and updated by the AWS Batch worker.
* [OSDEV-2696](https://opensupplyhub.atlassian.net/browse/OSDEV-2696) - `EventApprovalTemplate.__update_event` now sets `os_id_snapshot = item.facility_id` at approval time alongside `os_id`.
* [OSDEV-2696](https://opensupplyhub.atlassian.net/browse/OSDEV-2696) - The moderation-events Logstash pipeline now indexes `os_id` as `COALESCE(NULLIF(os_id_snapshot, ''), os_id)` and exposes `os_id_snapshot` as its own keyword field on the `moderation-events` index. This makes the contribution record page fall back to the durable snapshot when the live `os_id` FK has been nulled by a facility deletion or merge.

### Architecture/Environment changes
* [OSDEV-2881](https://opensupplyhub.atlassian.net/browse/OSDEV-2881) - Deploy workflows now support selective OpenSearch clearing via **Which OpenSearch indexes and related templates to clear during deployment** (`none`, `production-locations`, `moderation-events`, or `both`) in `Deploy to AWS` and `[Release] Deploy`. This replaces the old all-or-nothing checkbox so a mapping change on one index does not force a full reindex of the other. On **Deploy to AWS**, enabling **Restore database to original state** always clears both indexes regardless of the selected target. **DB - Apply Anonymized DB** always clears both indexes after restoring the anonymized dump (unchanged behavior; no selective option).
* [Follow-up][OSDEV-2657](https://opensupplyhub.atlassian.net/browse/OSDEV-2657) - Right-sized AWS Batch resources for partner Google Sheet uploads after monitoring showed the original 2 vCPU / 4096 MB allocation was excessive for workloads up to 10k rows per sheet (~0.1 CPU and ~400 MB observed in Development). Reduced the partner data file upload job definition to 512 MB memory (from 4096 MB) and set both the job definition and compute environment to 2 vCPUs so Batch can launch a standard `.large` Spot instance while still running only one upload job at a time (`max_vcpus` and per-job `vcpus` both 2). Restored `c5`/`m5` alongside `c4`/`m4` instance families to improve Spot capacity after jobs were stuck in `RUNNABLE` with `c4`/`m4` only. Serial execution is required because all jobs share the same Google Service Account and a single job already runs close to the Sheets write quota (60 requests/min per user).
* [OSDEV-2798](https://opensupplyhub.atlassian.net/browse/OSDEV-2798) - Enabled VPC Flow Logs (`ALL` traffic) for the environment VPC, delivered to a new dedicated S3 bucket (`opensupplyhub-<env>-vpc-flow-logs-<region>`) with a 365-day retention lifecycle, to satisfy the SOC 2 / Vanta "VPC Flow Logs enabled" test.

### What's new
* [OSDEV-2732](https://opensupplyhub.atlassian.net/browse/OSDEV-2732) - Moderators can now hide individual partner fields from the API and from data downloads via the **Available in API** and **Available in downloads** toggles on each partner field in Django admin. This lets a field be exposed on the production location profile while being withheld from the API and/or CSV/Excel exports.
* [OSDEV-2880](https://opensupplyhub.atlassian.net/browse/OSDEV-2880) - The data moderation pause banner has been added to the list contribution and SLC contribution workflow pages.

### Bugfix
* [OSDEV-2197](https://opensupplyhub.atlassian.net/browse/OSDEV-2197) - Fixed promoted Single Location Contributions not being attributed as the source of a production location's name/address when the submitted value matched the existing one. The name/address index now flags the promoted (`created_from`) contribution and prioritizes it when ordering entries, so attribution follows the promoted contribution.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
    * `backfill_moderation_event_os_id_snapshot_recovery` — one-time, **best-effort** recovery of `os_id_snapshot` for events where `os_id` was already nulled, from the linked `FacilityListItem`. **Remove from `post_deployment` after this release.** Note: low yield (~16 of ~36k on the Apr 2026 prod dump) — the `FacilityListItem`↔event link was only added in 2.21.0 with no backfill, so most events have no usable link and stay unrecoverable.
* The `moderation-events` OpenSearch index template changed (new `os_id_snapshot` field + `os_id` fallback). Run `[Release] Deploy` with **Which OpenSearch indexes and related templates to clear during deployment** set to `moderation-events` so only that index is recreated — avoid `both`, which would also clear `production-locations` (~2.5M records, 6+ hours to refill). Related v1 GET endpoints return reduced data until Logstash finishes refilling the cleared index.


## Release 2.25.0

## Introduction
* Product name: Open Supply Hub
* Release date: June 12, 2026

### Database changes

#### Migrations
* 0211_create_partner_data_file_upload.py - Creates the `PartnerDataFileUpload` model for tracking Google Sheet uploads queued for partner-field moderation event ingestion.

#### Schema changes
* [OSDEV-2657](https://opensupplyhub.atlassian.net/browse/OSDEV-2657) - Added `api_partnerdatafileupload` with `uuid` (PK), `google_drive_file_link`, `contributor_id`, `created_by_id`, `status` (`PENDING`/`PROCESSING`/`PROCESSED`/`FAILED`), `batch_job_id`, `processed_at`, `processing_error`, and timestamps.

### Code/API changes
* [OSDEV-2657](https://opensupplyhub.atlassian.net/browse/OSDEV-2657) - Added partner Google Sheet upload processing for partner-field production location updates:
  * Added `api.partner_data_file_upload` with Google Sheets I/O, sheet/header/column parsing, AWS Batch submission, and row processing that creates pending `UPDATE` moderation events via the existing `LocationContribution` pipeline.
  * Added `process_partner_data_file_uploads` management command (run via AWS Batch) to validate partner field columns against contributor permissions and JSON schemas, create moderation events per row, and write per-row `error` and `moderation_id` feedback back to the sheet.
  * Registered `PartnerDataFileUpload` in Django admin; saving a new upload submits an AWS Batch job, sets status to `PROCESSING`, and stores the returned job ID.

### Architecture/Environment changes
* [OSDEV-2665](https://opensupplyhub.atlassian.net/browse/OSDEV-2665) - Added DMARC `_dmarc` TXT records in Route 53 to enable external compliance monitoring via `inbound.axl.net`: `opensupplyhub.org` (`p=reject`, replaces the previous `aws-accounting@opensupplyhub.org` `rua` address), `openapparel.org` (`p=none`, adds `rua` reporting address), and `os-hub.net` (`p=none`). Each record is owned by a single Terraform environment to avoid duplicate Route 53 entries when multiple envs share the same hosted zone: `opensupplyhub.org` and `openapparel.org` are provisioned on `Production` deploy only; `os-hub.net` is provisioned on `Test` deploy only. All other environments (`Development`, `Preprod`, `Staging`, `Rba`) skip these resources via `count = 0`.
* [OSDEV-2783](https://opensupplyhub.atlassian.net/browse/OSDEV-2783) - Increased CloudWatch Log Group retention to 365 days (1 year) for all Terraform-managed log groups (`app`, `cli`, `dd`, `kafka`, `app_logstash`, `opensearch`, `redirect_to_s3_origin`, `add_security_headers`, `nlb_targets_registrar`, `anonymized_database_dump`, `database_anonymizer`).
* [OSDEV-2782](https://opensupplyhub.atlassian.net/browse/OSDEV-2782) - Added an `aws_s3_bucket_public_access_block` resource for the React frontend S3 bucket in `deployment/terraform/cdn.tf` to enable all four Block Public Access flags (`BlockPublicAcls`, `IgnorePublicAcls`, `BlockPublicPolicy`, `RestrictPublicBuckets`). No functional impact: the bucket is fronted by CloudFront via an Origin Access Identity, so BPA does not affect the read path.
* [OSDEV-2662](https://opensupplyhub.atlassian.net/browse/OSDEV-2662) - Added a dedicated CloudFront distribution with a CloudFront Function to permanently redirect `info.openapparel.org` to `https://info.opensupplyhub.org`, resolving a subdomain takeover risk flagged in the SOC 2 external vulnerability scan (the subdomain previously pointed to a decommissioned Servd host returning 404). Includes a new ACM certificate for `info.openapparel.org` and Route 53 A/AAAA alias records in the `openapparel.org` hosted zone.
* [OSDEV-2663](https://opensupplyhub.atlassian.net/browse/OSDEV-2663) - Updated TLS security policy on all endpoints to disallow TLSv1.0 and TLSv1.1, flagged in the April SOC 2 vulnerability scan. ALB HTTPS listeners now enforce `ELBSecurityPolicy-TLS13-1-2-Res-2021-06` (TLS 1.2 minimum, TLS 1.3 supported) via `ssl_policy` on `aws_lb_listener.app` in `container_service.tf`. CloudFront distributions now use `TLSv1.2_2021` as the minimum viewer protocol version (up from `TLSv1.2_2018`) and restrict the CloudFront-to-ALB origin connection to `TLSv1.2` only.
* [OSDEV-2726](https://opensupplyhub.atlassian.net/browse/OSDEV-2726) - Patched the SOC 2 / Dependabot batch of low-severity vulnerabilities across the repo. Changes by area:
  * **Docker base images** — Bumped `src/dedupe-hub/api/Dockerfile` from `python:3.7` to `python:3.10` (and added a `cython<3` pip constraint so `dedupe`'s legacy build still compiles), bumped `src/tests/Dockerfile` from `python:3.7` to `python:3.11-slim-bookworm`, and bumped `src/e2e/Dockerfile` from `mcr.microsoft.com/playwright:v1.48.1` to `v1.60.0` to keep the bundled browser binaries in sync with the upgraded Playwright JS library.
  * **Backend Python deps** — `src/django/requirements.txt`: `django` 5.2.10 → 5.2.14, `django-allauth` 64.0.0 → 65.14.1, `requests` 2.32.3 → 2.33.0. `src/dedupe-hub/api/requirements.txt`: `numpy` 1.21.6 → 1.22.4. `src/tests/requirements.txt`: `requests` 2.31.0 → 2.33.0. `deployment/terraform/database_anonymizer_scheduled_task/docker/requirements.txt`: `pg8000` 1.31.2 → 1.31.5.
  * **Frontend direct deps** (`src/react/package.json`) — `axios` 0.28.0 → 1.16.1, `lodash` 4.17.21 → 4.17.23, `validator` 13.7.0 → 13.15.22, `xlsx` 0.18.5 → SheetJS CDN tarball 0.20.3 (npm registry no longer ships patched releases), `http-proxy-middleware` 0.19.1 → ^2.0.7.
  * **Frontend Yarn `resolutions` block** (`src/react/package.json`) — Added a `resolutions` block to pin vulnerable transitive deps that cannot be reached via direct `dependencies` bumps because they're pulled in deep by `react-scripts`/CRA. Covers: `qs` 6.14.2, `on-headers` 1.1.0, `brace-expansion` 1.1.12, `node-forge` 1.3.1, `express` 4.21.2, `serve-static` 1.16.2, `send` 0.19.0, `cookie` 0.7.2, `pbkdf2` 3.1.3, `shell-quote` 1.8.1, `cipher-base` 1.0.6, `sha.js` 2.4.12, `form-data` 4.0.4, `loader-utils` 2.0.4, `ejs` 3.1.10, `json-schema` 0.4.0, `react-dev-utils/immer` 9.0.21, `tmp` 0.2.5, `yaml` 1.10.3, `bn.js` 5.2.3, `ajv` 6.14.0, `@babel/helpers` 7.26.10, `@babel/runtime` 7.26.10, `@babel/runtime-corejs3` 7.26.10, `tar` 6.2.1, `browserslist` 4.24.4, `tough-cookie` 4.1.4, `nanoid` 3.3.8, `micromatch` 4.0.8, `picomatch` 2.3.2, `follow-redirects` 1.16.0, `protocol-buffers-schema` 3.6.1, `minimatch` 3.1.3, scoped `express/path-to-regexp` 0.1.13 and `react-router/path-to-regexp` 1.9.0 (two coexisting major lines), `flatted` 3.4.2, `immutable` 3.8.3, `rollup` 2.80.0, `ansi-html` 0.0.8, `semver` 7.5.2, `node-fetch` 2.6.7, `is-svg` 4.3.0, `nth-check` 2.0.1, `ws` 8.17.1, `braces` 3.0.3, `cross-spawn` 7.0.5, `body-parser` 1.20.3, `@babel/plugin-transform-modules-systemjs` 7.29.4, `http-proxy-middleware` 2.0.7, and `node-releases` 2.0.14 (held at the last Node 14-compatible release so the existing `node:14-slim` dev image keeps working).
  * **Frontend code change** — `src/react/src/setupProxy.js` migrated from the legacy default-export `http-proxy-middleware` 0.x API (`proxy(path, options)`) to the v2.x named-export API (`createProxyMiddleware(options)` passed to `app.use(path, …)`), so the upgraded library functions without behavior change.
  * **E2E tests** — `src/e2e/package.json` bumps `@playwright/test` from `^1.48.1` to `^1.55.1` (resolves to 1.60.0) to patch CVE-2025-59288; `src/e2e/package-lock.json` regenerated to match so `npm ci` succeeds in the e2e Dockerfile build.
* [OSDEV-2657](https://opensupplyhub.atlassian.net/browse/OSDEV-2657) - Added dedicated AWS Batch infrastructure for partner Google Sheet uploads:
  * Provisioned a dedicated compute environment, job queue (`queue*PartnerDataFileUpload`), and job definition (`job*PartnerDataFileUpload`) for partner sheet processing, replacing the unused direct data load batch job definition.
  * Added `BATCH_PARTNER_DATA_FILE_UPLOAD_JOB_QUEUE_NAME` and `BATCH_PARTNER_DATA_FILE_UPLOAD_JOB_DEF_NAME` to the ECS app task definition so admin Batch submission uses the partner job definition (`queueentryuuid`) instead of the default facility-list job definition (`listid`/`action`).
  * Trimmed the partner Batch worker job definition to essential environment variables and skipped Batch submit-setting validation in Django when `BATCH_MODE=True`.

### Bugfix
* [OSDEV-2862](https://opensupplyhub.atlassian.net/browse/OSDEV-2862) - Fixed the password reset link failing to open the reset form when the token contained a hyphen. The `authResetPasswordFormRoute` pattern (`/accounts/password/reset/key/:uid-:token/`) matched `:uid` greedily, so tokens containing `-` were split incorrectly and the route did not resolve. The route now uses explicit regex constraints (`:uid([^-]+)-:token([^/]+)`) to capture the uid up to the first hyphen and the full token up to the trailing slash.
* [OSDEV-2805](https://opensupplyhub.atlassian.net/browse/OSDEV-2805) - Fixed dedupe-hub service crashing on startup with `Initial Gazetteer Build Error: module 'time' has no attribute 'clock'`. `dedupe==1.9.4` calls `time.clock()` internally, which was removed in Python 3.8. Added a compatibility shim in `src/dedupe-hub/api/app/main.py` that assigns `time.perf_counter` as a drop-in replacement before any dedupe imports run.
* [OSDEV-2804](https://opensupplyhub.atlassian.net/browse/OSDEV-2804) - Fixed the Deploy to AWS pipeline failing during `terraform init` with a 504 Gateway Timeout from GitHub when installing the unused `zywillc/kafka` provider (v1.0.1). Removed the provider declaration from `deployment/terraform/versions.tf` — all `kafka_topic` resources and the `provider "kafka"` block in `kafka.tf` were already commented out, making the declaration dead code.
* [OSDEV-555](https://opensupplyhub.atlassian.net/browse/OSDEV-555) - Fixed several bugs in the list replacement workflow:
  * The Admin Dashboard Pending filter no longer shows lists that are in a REPLACED state (have an active replacement link) or are inactive (`is_active=False`).
  * The Admin Dashboard Approved filter no longer shows lists that have been replaced; a replaced list must only appear in the Replaced filter.
  * The "Select a list to replace" dropdown on the Upload screen now only shows eligible lists (status `PENDING`, or `APPROVED` with an active source). Replaced, Rejected, and inactive lists are hidden. A matching backend guard was added to enforce this via the API.
  * The Admin Dashboard Pending and Approved filters now correctly isolate lists by their actual status; previously, active non-replaced lists of any status could appear in either filter.
* [OSDEV-2779](https://opensupplyhub.atlassian.net/browse/OSDEV-2779) - Fixed embedded map location profiles showing only Name and Sector after opening a facility from the map. `getFilteredSearchForEmbed()` (introduced in OSDEV-2352) preserved only the `contributor` query parameter when building embed detail URLs, but embed list URLs use `contributors`. Clicking a facility dropped the contributor ID from the URL, so embed config was not loaded and the facility API was not called with embed contributor context. The helper now preserves `contributors` so configured embed fields render on the profile again.

### What's new
* [OSDEV-2657](https://opensupplyhub.atlassian.net/browse/OSDEV-2657) - Moderators can submit partner Google Sheets through Django admin (**Partner Data File Uploads**) to apply partner-field production location updates without using the API. Each row with a valid `os_id` creates a pending moderation event; row-level outcomes appear in `error` and `moderation_id` columns added to the sheet.
* [OSDEV-2788](https://opensupplyhub.atlassian.net/browse/OSDEV-2788) - A banner has been added to the "Add data" and "Claim a Production Location" pages notifying contributors about the upcoming data moderation pause, hidden behind the enable_moderation_pause_info waffle switch.
* [OSDEV-2861](https://opensupplyhub.atlassian.net/browse/OSDEV-2861) - Renamed the platform search filter label from **Spotlight Data Partners** to **Spotlight Partners** on the homepage and facilities search sidebars, aligning with product terminology introduced in [OSDEV-2542](https://opensupplyhub.atlassian.net/browse/OSDEV-2542).
* [OSDEV-2768](https://opensupplyhub.atlassian.net/browse/OSDEV-2768) - Added a guidance banner to the post-registration success screen. If users do not receive their confirmation email within 24 hours, the banner instructs them to check their spam folder, allowlist `@opensupplyhub.org`, or contact their IT department — reducing support requests from users who miss the verification email.
* [OSDEV-2789](https://opensupplyhub.atlassian.net/browse/OSDEV-2789) - Updated data submission confirmation emails for claims, SLCs, and list uploads to reflect the new data moderation pause SLAs.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 2.24.0

## Introduction
* Product name: Open Supply Hub
* Release date: May 29, 2026

### Code/API changes
* [OSDEV-2542](https://opensupplyhub.atlassian.net/browse/OSDEV-2542) - Added Spotlight partner-contributor filtering support to platform search and facilities APIs. Introduced `partner_contributor` filtering on `GET /api/facilities/` and added a new `GET /api/partner-group-contributors/` endpoint to provide grouped filter options for the UI. Also made partner-contributor filtering logic reusable across both facility managers.

### Architecture/Environment changes
* [OSDEV-2664](https://opensupplyhub.atlassian.net/browse/OSDEV-2664) - Updated `bastion_ami` across all environments (Staging, Production, Pre-prod, Test, Development, RBA) from Amazon Linux 2 (`ami-0bb3fad3c0286ebd5`, OpenSSH 7.4p1) to Amazon Linux 2023 (`ami-03a25ed280b358f5b`) to patch CVE-2023-48795 (Terrapin SSH). RBA `vpn_ec2_ami` remains `ami-0940c95b23a1f7cac`; the existing VPN instance already runs OpenSSH 8.7 with Terrapin mitigations (verified with Terrapin-Scanner).
* [OSDEV-2664](https://opensupplyhub.atlassian.net/browse/OSDEV-2664) - Standardized SSH key secret usage in restore workflows by replacing `secrets.KEY_FILE` with `secrets.SSH_PRIVATE_KEY` in `.github/workflows/deploy_to_aws.yml` and `.github/workflows/db_apply_anonimized.yml`, removing duplicated secret management for the same bastion access key.
* [OSDEV-2542](https://opensupplyhub.atlassian.net/browse/OSDEV-2542) - Added a dedicated CloudFront cache behavior for `api/partner-group-contributors*` with configurable default/max TTL Terraform variables to reduce repeated origin traffic for the Spotlight Data Partners options endpoint.

### Bugfix
* [OSDEV-1521](https://opensupplyhub.atlassian.net/browse/OSDEV-1521) - Fixed the email verification page showing a generic "Not found" error when a user clicks an already-used confirmation link. The backend now detects that the email address is already verified and returns an `already_confirmed` code (HTTP 400), and the frontend renders a clear "Your account is already active. Please log in with your username and password." message with a link to the login page.
* [OSDEV-2416](https://opensupplyhub.atlassian.net/browse/OSDEV-2416) - Fixed percent-formatted columns in XLSX uploads being stored as raw decimals (e.g. `0.5`) when the column's second row was blank. The parser now checks the percent format on every cell individually, so values like `0.5` and `0.75` are correctly saved as `50%` and `75%`, and blank cells stay empty.
* [OSDEV-2334](https://opensupplyhub.atlassian.net/browse/OSDEV-2334) - Fixed a `NotFoundError` on `insertBefore` that blocked facility claims when browser auto-translation (e.g. Google Translate) was active, by marking the root of the claim flow components (`ClaimFacility`, `ClaimIntro`, `ClaimForm`) with `translate="no"` / `notranslate` so the browser skips them for auto-traslation.
* [OSDEV-1940](https://opensupplyhub.atlassian.net/browse/OSDEV-1940) - Fixed embedded map field-visibility being ignored: `EmbedConfigSerializer.get_extended_fields` previously returned every distinct `ExtendedField.field_name` for the contributor regardless of the user's checkbox selections, so columns like Facility Type and Processing Type kept rendering in the embedded map after being unchecked. The serializer now intersects those field names with `EmbedField` rows for the current embed config where `visible=True`, so hidden fields are properly excluded from the serialized output.
* [OSDEV-2724](https://opensupplyhub.atlassian.net/browse/OSDEV-2724) - Fixed facility list table header displaying "1" as a row number instead of being blank. Data rows are now numbered sequentially starting from 1. The total row count was always correct and remains unaffected.
* [OSDEV-2528](https://opensupplyhub.atlassian.net/browse/OSDEV-2528) - Updated activation email copy to be clearer and more action-oriented, and replaced the plain text URL with a styled button.
* [Follow-up][OSDEV-814](https://opensupplyhub.atlassian.net/browse/OSDEV-814) - Fixed `sync_databases` management command crashing with `AttributeError: module 'django.utils.timezone' has no attribute 'utc'` when no last-run timestamp file exists for a model. Replaced the invalid `django.utils.timezone.utc` reference with the stdlib `datetime.timezone.utc` for the default epoch fallback date.

* [OSDEV-2528](https://opensupplyhub.atlassian.net/browse/OSDEV-2528) - Added a banner to the post-registration screen with guidance on what to do if the activation email is not received within 24 hours.

### What's new
* [OSDEV-2542](https://opensupplyhub.atlassian.net/browse/OSDEV-2542) - Added a new two-level **Spotlight Data Partners** search filter to the platform homepage and facilities page so users can find production locations by Spotlight contributors. The filter lazy-loads grouped contributors (for example, by partner field group) and keeps selections in the URL query string, including map/tile result consistency when filters are applied. The filter is hidden when the `private_instance` feature flag is active (for example, private instances such as RBA).
* [OSDEV-2694](https://opensupplyhub.atlassian.net/browse/OSDEV-2694) - Removed the sentence "This site was designed for low energy usage and is hosted on data centers using 100% renewable energy." from the platform footer. This copy applies to the info site only and was inadvertently included in the product footer.
* [OSDEV-2695](https://opensupplyhub.atlassian.net/browse/OSDEV-2695) - Updated in-platform links previously pointing to `info.opensupplyhub.org/data-integrations` to point to `info.opensupplyhub.org/spotlight`, reflecting the superseded info site page.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 2.23.1

## Introduction
* Product name: Open Supply Hub
* Release date: May 15, 2026

### Bugfix
* [OSDEV-2717](https://opensupplyhub.atlassian.net/browse/OSDEV-2717) - Fixed HTTP 500 (`pylibmc.TooBig`) on `GET /api/facilities/` by removing the `cache_page` decorator from `FacilitiesViewSet.list`. When `detail=true` is passed, the response includes four additional fields per facility (`contributors`, `extended_fields`, `contributor_fields`, `sector`), causing the serialized page to exceed Memcached's 1 MB item size limit. Removing caching from this endpoint resolves the crash for all requests to the facilities list.

### Release instructions
* Ensure that no commands are included in the `post_deployment` command.


## Release 2.23.0

## Introduction
* Product name: Open Supply Hub
* Release date: May 15, 2026

### Database changes

#### Migrations
* `0208_deactivate_replaced_list_sources.py` - Data migration that retroactively deactivates the `Source.is_active` flag for all facility lists that were already replaced by an approved list, fixing pre-existing stale active sources.
* `0209_clear_replaces_on_rejected_lists.py` - Data migration that clears the `replaces` FK on all facility lists whose replacement was already rejected, restoring the original list to a non-replaced state.
* `0210_deactivate_rejected_list_sources.py` - Data migration that sets `Source.is_active = False` for any rejected facility list whose source was never deactivated, fixing a small number of pre-existing anomalies where rejected lists remained active.

### Bugfix
* [OSDEV-463](https://opensupplyhub.atlassian.net/browse/OSDEV-463) - Fixed two bugs in replaced list handling: (1) approving a replacement list now sets `Source.is_active = False` on the original (replaced) list so it no longer appears active; (2) rejecting a replacement list now clears the `replaces` FK so the original list is no longer marked as replaced and can be replaced again.
* [OSDEV-2704](https://opensupplyhub.atlassian.net/browse/OSDEV-2704) - Fixed `check_api_limits` management command crashing with `AttributeError: module 'django.utils.timezone' has no attribute 'utc'` since the Django 3.2→5.2 upgrade. Replaced the removed `django.utils.timezone.utc` with the stdlib `datetime.timezone.utc`. Added a regression test that invokes the command via `call_command()` to cover the entry point.

### Code/API changes
* Added configurable view-level caching (`MEMCACHED_VIEW_CACHE_TIMEOUT_SECONDS`, defaults to 600s) to contributor and facility endpoints (`all_contributors`, `ContributorFacilityListSortedViewSet`, `ContributorFacilityListViewSet`, `FacilitiesViewSet.list`, `FacilitiesViewSet.retrieve`, `UserProfileFacilities`, `UserProfileFacilityLists`) to reduce database load.
* [OSDEV-2659](https://opensupplyhub.atlassian.net/browse/OSDEV-2659) - Updated download limits logic: exempt API-token requests from data download limits, add idempotent duplicate webhook handling, and use `get_or_create` for `FacilityDownloadLimit` in the checkout webhook.
* [OSDEV-2589](https://opensupplyhub.atlassian.net/browse/OSDEV-2589) - Added `apply_schema_defaults` to populate missing partner field values from JSON Schema defaults in both the Production Locations API response and the CSV download serializer. Refactored `ProductionLocations` view to use `get_cached_all_partner_fields()` instead of the removed `PARTNER_FIELD_NAMES_KEY` cache, and deep-copy raw values before applying defaults to avoid mutating stored data.
* [OSDEV-2654](https://opensupplyhub.atlassian.net/browse/OSDEV-2654) - Added 'Existing OSID' section to the SLC moderation dashboard for all UPDATE SLC submissions.

### What's new
* [OSDEV-1227](https://opensupplyhub.atlassian.net/browse/OSDEV-1227) - Replaced "Rejected" with "Feedback Phase" on user-facing list status pages (My Lists table, list detail page, and status summary message) to use more welcoming language.
* [OSDEV-2121](https://opensupplyhub.atlassian.net/browse/OSDEV-2121) - Updated the data download limits lead-in copy to not display when a user performs an unfiltered search without any search criteria or filters selected.
* [OSDEV-2547](https://opensupplyhub.atlassian.net/browse/OSDEV-2547) - Refactored field tests and added warning pop-ups for the SLC submission form.
* [OSDEV-2360](https://opensupplyhub.atlassian.net/browse/OSDEV-2360) - Updated how we write os_id for moderation events so we are not dependent on Logstash to write the os_id.
* [OSDEV-2591](https://opensupplyhub.atlassian.net/browse/OSDEV-2591) - Fixed missing `processing_type_facility_type_raw`, `facility_type`, `processing_type`, and `product_type` values in data downloads for claimed facilities. The old `get_extended_fields_raw` filtering excluded extended fields from non-claimant contributors, causing these columns to appear blank in exports despite being visible on the location profile page.

### Architecture/Environment changes
* Increased the RDS `work_mem` parameter from 20000 KB to 65536 KB (64 MB) in Terraform configuration to improve query performance for memory-intensive operations.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
    * `backfill_moderation_event_os_id`


## Release 2.22.2

## Introduction
* Product name: Open Supply Hub
* Release date: April 29, 2026

### Bugfix
* [OSDEV-2563](https://opensupplyhub.atlassian.net/browse/OSDEV-2563) - Fix partner fields in facility download to use unfiltered extended fields, and add 10-minute cache to the all_contributors endpoint.

### What's new
* [OSDEV-2557](https://opensupplyhub.atlassian.net/browse/OSDEV-2557) - Hyphenate Spotlight Partners description text in the **Understanding Data Sources** section.
* [OSDEV-2564](https://opensupplyhub.atlassian.net/browse/OSDEV-2564) - Renamed navbar labels ('Premium Features' → 'Featured Solutions', 'Data Cleaning Service' → 'Embedded Map', 'Pricing' → 'Solutions') and updated corresponding InfoPaths to align with new feature naming.

### Release instructions
* Ensure that no commands are included in the `post_deployment` command.


## Release 2.22.1

## Introduction
* Product name: Open Supply Hub
* Release date: April 28, 2026

### What's new
* [OSDEV-2557](https://opensupplyhub.atlassian.net/browse/OSDEV-2557) - Updated Production Location page copy in the Spotlight section and in **Understanding Data Sources** so language stays inclusive as Spotlight expands beyond strictly social or environmental data:
    * **Spotlight (data present)** — The section subheading no longer limits partner-hosted data to “social or environmental”; it now describes additional data about the location, its context, and/or operations in general terms.
    * **Spotlight (no partner data)** — The empty state text no longer describes partner data as “social and environmental”; it now uses the same broader “additional data” wording, with the “no partner data” callout unchanged.
    * **Understanding Data Sources → Spotlight Partners** — The short description for Spotlight Partners now reads: *Additional information about facility operations or context shared by third party platforms* (replacing the prior “social or environmental” framing). These are text-only changes intended for a midweek hotfix.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
    * `reindex_locations_with_approved_claim`


## Release 2.22.0

## Introduction
* Product name: Open Supply Hub
* Release date: April 25, 2026

### Database changes

#### Migrations
* 0207_add_energy_and_throughput_to_index_approved_claim.py — Updates the `index_approved_claim` SQL function to include `point_of_contact_email`, `opening_date`, `closing_date`, `estimated_annual_throughput`, and all energy consumption fields in the approved claim JSON, enabling their exposure as dedicated download columns. Also fixes `parent_company_name` to be resolved via a live JOIN against `api_contributor` when a FK is set, preventing stale values in the download when the parent company is updated.

### What's new
* [OSDEV-2425](https://opensupplyhub.atlassian.net/browse/OSDEV-2425) - Added claim data columns to CSV and XLSX facility downloads. When a production location has an approved claim, the following columns are appended to the download.
  * `claim_created_at` — date the claim was created (auto-calculated, not entered by the claimant).
  * **Claim step 2 - Contact Information**
    * `claim_point_of_contact` — **Contact Name** field under "Production Location Contact Person"; only included when the **Point of contact publicly visible** flag is enabled in Django Admin.
    * `claim_point_of_contact_email` — **Contact Email** field under "Production Location Contact Person"; only included when the **Point of contact publicly visible** flag is enabled in Django Admin.
  * **Claim step 4 - Profile information**
    * `claim_name_in_native_language` — **Production Location Name in Native Language** field.
    * `claim_company_phone` — **Company Phone** field; only included when the **Facility phone number publicly visible** flag is enabled in Django Admin.
    * `claim_company_website` — **Company Website** field; only included when the **Facility website publicly visible** flag is enabled in Django Admin.
    * `claim_description` — **Production Location Description** field.
    * `claim_parent_company` — **Parent Company Name / Supplier Group** field.
    * `claim_office_name` — **Office Name** field; only included when the **Office info publicly visible** flag is enabled in Django Admin.
    * `claim_office_address` — **Office Address** field; only included when the **Office info publicly visible** flag is enabled in Django Admin.
    * `claim_office_country_code` — **Office Country** field (country code); only included when the **Office info publicly visible** flag is enabled in Django Admin.
    * `claim_office_phone_number` — office phone number; only included when the **Office info publicly visible** flag is enabled in Django Admin. Not collected via the current claim form; settable in Django Admin only.
    * `claim_industry_sectors` — **Industry / Sectors** field.
    * `claim_location_types` — **Location Type(s)** field.
    * `claim_other_location_type` — free-text other location type when a non-standard value is entered in the **Location Type(s)** field.
    * `claim_product_types` — **Product Types** field.
    * `claim_processing_types` — **Processing Type(s)** field.
    * `claim_number_of_workers` — **Number of Workers** field.
    * `claim_female_workers_percentage` — **Percentage of Female Workers** field.
    * `claim_minimum_order_quantity` — **Minimum Order Quantity** field.
    * `claim_average_lead_time` — **Average Lead Time** field.
    * `claim_affiliations` — **Affiliations** field.
    * `claim_certifications_standards_regulations` — **Certifications / Standards / Regulations** field.
  * **Actual Annual Energy Consumption (Django Admin only)**
    * `claim_opening_date` — facility opening date.
    * `claim_closing_date` — facility closing date.
    * `claim_estimated_annual_throughput_kg_year` — estimated annual throughput (unit: kg/year).
    * `claim_energy_coal_j` — annual coal energy consumption (unit: Joules).
    * `claim_energy_natural_gas_j` — annual natural gas energy consumption (unit: Joules).
    * `claim_energy_diesel_j` — annual diesel energy consumption (unit: Joules).
    * `claim_energy_kerosene_j` — annual kerosene energy consumption (unit: Joules).
    * `claim_energy_biomass_j` — annual biomass energy consumption (unit: Joules).
    * `claim_energy_charcoal_j` — annual charcoal energy consumption (unit: Joules).
    * `claim_energy_animal_waste_j` — annual animal waste energy consumption (unit: Joules).
    * `claim_energy_electricity_mwh` — annual electricity consumption (unit: MWh).
    * `claim_energy_other_j` — annual other energy source consumption (unit: Joules).
* [OSDEV-2340](https://opensupplyhub.atlassian.net/browse/OSDEV-2340) - Added Google Analytics 4 (gtag) custom events for Spotlight partner and contributor link engagement, only after the user accepts analytics cookies:
    * **`LOCATION_PARTNER_PROFILE_LINK_CLICK`** — partner profile links from the Spotlight contribution line or the related contributions drawer (More).
    * **`LOCATION_PARTNER_EXTERNAL_LINK_CLICK`** — partner external links in Spotlight (including URL/URI field formats and delegated clicks on Source-by HTML).
    * **`CONTRIBUTOR_EXTERNAL_WEBSITE_LINK_CLICK`** — website link on the contributor profile.
    * Events send the agreed parameters (e.g. `contributor_name`, `partner_group`, `link_placement`, `destination_url`, `destination_domain`, `os_id`, `partner_field_name`, `contributor_user_id`, `viewer_user_id` where applicable). The user id is sent as `contributor_user_id` (not `user_id`) so it does not collide with GA4’s reserved User-ID field; `page_location` is not sent as a custom parameter. Analytics helpers live under `src/react/src/util/analytics/` (consent gating, shared event names, `window.gtag` setup on accept).
* [OSDEV-2396](https://opensupplyhub.atlassian.net/browse/OSDEV-2396) - The Spotlight (partner data) section on the Production Location page always displays, showing info about OS Hub's third-party data partnerships and a link to learn more when no partner data is available.
* [OSDEV-2525](https://opensupplyhub.atlassian.net/browse/OSDEV-2525) - Added a "Spotlight Locations" section to user profiles that displays production locations associated with the contributor, with support for pagination and spotlight filtering based on partner fields.
* [OSDEV-2423](https://opensupplyhub.atlassian.net/browse/OSDEV-2423) - Updated Swagger/OpenAPI documentation for `GET api/facilities/{os_id}/` to describe the `partner_fields` response property. Added `PartnerFieldEntrySerializer` for the schema, annotated the serializer method with `@swagger_serializer_method`, declared an explicit `200` response type, and included a `partner_fields` sample in the docstring.
* [OSDEV-2273](https://opensupplyhub.atlassian.net/browse/OSDEV-2273) - Updated copy on the Claims Intro screen (eligibility requirements, step headings) and the Free Emissions Estimate section (title, description with Climate TRACE hyperlinks). Fixed backward quotation mark in Contact Info toggle text.
* [OSDEV-2424](https://opensupplyhub.atlassian.net/browse/OSDEV-2424) - Added partner-field columns to CSV and XLSX facility downloads. Every `PartnerField` with `active=True` and `system_field=False` is appended after the `is_closed` column, followed by download-only columns for the two system partner fields (MIT Living Wage and WageIndicator).
    * **Object-typed fields** (with a JSON Schema) flatten into one column per leaf using `.`-joined paths (e.g. `bsci_audit.submission_date`); nested schemas are walked in declaration order for deterministic column order.
    * **Primitive fields** become a single column named after the field.
    * **Multiple contributions** for the same field on one location are joined with `|`, matching existing `number_of_workers` / `product_type` behavior.
    * **MIT Living Wage (download-only, 2 columns)** — `mit_living_wage.county_link` (`base_url` + FIPS county code, e.g. `https://livingwage.mit.edu/counties/25017`) and `mit_living_wage.county_link_text` (`display_text`) are synthesized at export time from `MITLivingWageProvider` output and the shared partner-field cache.
    * **WageIndicator (download-only, 6 columns)** — For each link type on `WageIndicatorCountryData.LinkType` (`living_wage_link_national`, `minimum_wage_link_english`, `minimum_wage_link_national`) one URL column (`wage_indicator.<link_type>`) and one display-text column (`wage_indicator.<link_type>_text`) are projected from `WageIndicatorProvider.raw_values`.
    * Both system-field blocks are synthesized via dedicated download-only helpers (`mit_living_wage_download_helper`, `wage_indicator_download_helper`) wired through `FacilityDownloadSerializerBase.get_mit_living_wage_*` / `get_wage_indicator_*`.
    * **Download fast path** — System-field helpers call a new `SystemPartnerFieldProvider.fetch_only_raw_values()` method that skips the per-row `PartnerField` + `Contributor` lookups `fetch_data` does for the details endpoint (the download never renders provenance, so those queries are pure waste). As a consequence, the download no longer gates system-field cells on contributor assignment: if the underlying raw data exists (county match for MIT, `WageIndicatorCountryData` row for WI), the cells are populated.
    * **Per-request dedup (WageIndicator only)** — The WageIndicator helper memoizes `fetch_only_raw_values` on the serializer instance, keyed by `country_code`, so a paginated download issues at most one `WageIndicatorCountryData` lookup per distinct country (typically 1–30) rather than one per row; both hits and misses are cached.
    * **Caching** — `FacilitiesDownloadService.get_active_partner_fields()` and `FacilityIndexDetailsSerializer` share a `get_cached_all_partner_fields()` helper that caches the full `PartnerField` superset under `PARTNER_FIELD_LIST_KEY` (TTL: `PARTNER_FIELD_LIST_CACHE_TTL_SECONDS`) and filters in memory, so cache contents are consistent regardless of which caller warms it.
* [OSDEV-2426](https://opensupplyhub.atlassian.net/browse/OSDEV-2426) - Added a site-wide maintenance banner that is displayed automatically when the `disable_list_uploading` waffle switch is active in Django Admin. The banner informs users that planned maintenance is in progress, that data uploads are temporarily unavailable, and that full service will resume shortly. Feature flags are now silently re-fetched on every React Router navigation, so the banner appears and disappears dynamically as the switch is toggled — without requiring a page refresh.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
    * `reindex_locations_with_approved_claim`


## Release 2.21.0

## Introduction
* Product name: Open Supply Hub
* Release date: April 4, 2026

### Database changes

#### Migrations
* 0204_add_backfilled_fields_to_moderation_event.py - Adds the `backfilled_fields` column (PostgreSQL array of text) to `api_moderationevent` to store which fields (name, address, country) were backfilled from existing production location data when an API user submits a PATCH api/v1/production-locations/{os_id}/ without them.
* 0205_add_facilitylistitem_moderation_event.py - Adds nullable `moderation_event_id` on `api_facilitylistitem` as a one-to-one toward `api_moderationevent` (unique when set), so at most one list item can reference a given moderation event.
* 0206_backfill_claim_types_from_extended_fields.py - Backfills `FacilityClaim.facility_type` and `FacilityClaim.facility_production_types` from related `ExtendedField` matched values (`facility_type` and `processing_type`) so values displayed in the General Information and Operation Details Submitted by Management sections match; updates only changed claim rows using batched updates for better migration performance.

### Code/API changes
* [OSDEV-2401](https://opensupplyhub.atlassian.net/browse/OSDEV-2401) - Added backfilled-field tracking on production location moderation and linked approval-created `FacilityListItem` rows to their moderation event.
    * **Backfilled fields on PATCH** — For `PATCH api/v1/production-locations/{os_id}/`, when an API user omits name, address, and country, the system backfills them from the existing production location and records which fields were backfilled. Those names are stored on the moderation event and returned by `GET api/v1/moderation-events/{moderation_id}/` and `GET api/v1/moderation-events/`, so moderators can distinguish backfilled values from values supplied by the API user.
    * **`FacilityListItem` ↔ moderation event** — When approval creates a `FacilityListItem`, it is linked to the moderation event (`FacilityListItem.moderation_event`). That linkage is necessary so we can tell which data contributions shown on the location profile were backfilled (via the list item, moderation event, and recorded backfilled fields).
* [OSDEV-2430](https://opensupplyhub.atlassian.net/browse/OSDEV-2430) - Fixed mobile responsiveness issues on the Production Location page:
    * **Layout reorder** — On small screens the main content now appears above the sidebar (`column-reverse`), the `BackToSearch` link and `NavBar` are hidden, and a purple top border separates the sidebar from the content area.
    * **OsIdBadge** — Reduced padding and font size on narrow viewports (<450 px); OS ID value uses `word-break: break-all`; action buttons stack full-width below the ID.
    * **LocationTitle** — Scaled down font size and line height on small screens for better readability.
    * **Section titles** — `Understanding Data Sources` and `Operational Details Submitted by Management` display shortened versions ("Data Sources" / "Operational Details") on mobile.
    * **DataPoint** — Label width adapts to content on extra-small screens; tooltip icons are always visible (opacity 1) instead of hover-only.
    * **Map & info grid** — Adjusted divider spacing and section padding so the map area uses full width on mobile.
    * **IconComponent** — Increased tooltip icon font size on extra-small screens.

### Bugfix
* [OSDEV-2415](https://opensupplyhub.atlassian.net/browse/OSDEV-2415) - Fixed contributor attribution logic for address and coordinates fields on the Production Location page:
    * **Address** provenance uses `properties.extended_fields.address` (via formatted extended-field rows) against the displayed core address (`properties.address`).
    * **Coordinates** provenance does not use extended fields: entries in `properties.other_locations` are matched to the map feature’s point in `geometry.coordinates` (lat/lng compared with a small tolerance), so the canonical contributor reflects the coordinate pair actually rendered on the map. This yields accurate provenance when multiple address submissions or alternate `other_locations` exist.
* [OSDEV-2420](https://opensupplyhub.atlassian.net/browse/OSDEV-2420) - Made sure that all fields that can be updated through the post-claim form, as well as those that can be updated through the initial claim form - excluding the ones that cannot be updated through the post-claim form - are displayed in the **Operational Details Submitted by Management** section. This fix includes:
    * updated the claim extended-field sync logic so that approving or updating claim extended fields keeps normalized `facility_type` and `facility_production_types` on `FacilityClaim` in sync
    * fixed the Claimed Facility Details form value mapping for **Facility / Processing Types** so that saved labels correctly resolve to selectable option values and render properly in the multiselect input
    * fixed the ordering and display in **Operational Details Submitted by Management** to include **Name in Native Language** and to parse pipe-delimited claim `facility_type` values into clean list items for **Location Type(s)**
    * backfilled existing `FacilityClaim.facility_type` and `FacilityClaim.facility_production_types` from claim-related `ExtendedField` matched values, so the values shown in the **General Information** and **Operational Details Submitted by Management** sections are aligned
* [Follow-up] [OSDEV-2373](https://opensupplyhub.atlassian.net/browse/OSDEV-2373) - Geographic Information section: show `Crowdsourced` badge, date of contribution and contributor name near the `Address` field if `extended_fields` contains only empty records.
* [OSDEV-2418](https://opensupplyhub.atlassian.net/browse/OSDEV-2418) - Aligned Production Location page copy with "production location" wording: closure banners (pending, moved, closed), the report closure/reopen dialog, the map control’s accessible label for centering on the location, and operational-details labels for location type fields in the claim section.
* [OSDEV-2422](https://opensupplyhub.atlassian.net/browse/OSDEV-2422) - Geographic Information section: added error text labels for invalid coordinates contributions; introduced additional user id fallback based on `contributors` list and `created_from` properties from GET `api/facilities/{os_id}/` response. This is needed to create a link to the user profile page when we take values from `created_from`.
* [Hotfix][OSDEV-2529](https://opensupplyhub.atlassian.net/browse/OSDEV-2529) - Fixed duplicate throttle logic for production location creation and updates:
    * Added `pk` to the duplicate throttle cache key to prevent collisions when the same user makes multiple requests for the same production location.

### What's new
* [OSDEV-2399](https://opensupplyhub.atlassian.net/browse/OSDEV-2399) - Increased font size to 1rem for `IconComponent` tooltips and Data Sources subsection text (now using theme primary color) on the Production Location page.
* [OSDEV-2412](https://opensupplyhub.atlassian.net/browse/OSDEV-2412) - Render `ContributionsDrawer` inside the legacy `FacilityDetailsItem` component for Partner fields on the new Production Location page when additional contributions are present.
* [OSDEV-2399](https://opensupplyhub.atlassian.net/browse/OSDEV-2399) - Production Location UI polish:
    * Switches → chevrons with `aria-expanded` (Understanding Data Sources, Partner Data).
    * Purple top border and spacing between Partner Data groups.
    * Dropped external-link icons on contributor links (contributions drawer, Supply Chain drawer).
    * Changed data sources info and partner data section titles to use the theme primary color.
    * Added new `ExpandToggleChevron` component and updated the `DataSourcesInfo` and `PartnerSectionItem` components to use it.
    * Removed the unnecessary spacing for the empty Partner Data groups.
* [OSDEV-2451](https://opensupplyhub.atlassian.net/browse/OSDEV-2451) - Updated `Partner Data` under `Understanding data sources` to `Spotlight Partners`; updated the title of the `Partner Data` section to `Spotlight`.
* [OSDEV-2316](https://opensupplyhub.atlassian.net/browse/OSDEV-2316) - Added a registered trademark notice for Open Supply Hub (OS Hub)® to the site footer.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
* Run `[Release] Deploy` for the target environment with the flag `Clear the custom OpenSearch indexes and templates` set to true - to apply the updated mapping for the `moderation-events` index after adding `backfilled_fields` to the index.


## Release 2.20.0

## Introduction
* Product name: Open Supply Hub
* Release date: March 21, 2026

### Database changes

#### Migrations
* 0199_add_production_location_page_switch.py - Adds `enable_production_location_page` feature flag to redirect FE route of `facilities/:osID` to the `production-locations/:osID`.
* 0200_introduce_indexing_of_the_creation_date_of_the_claim_request.py - Updated the `index_claim_info` function to include the claim request creation date in the `api_facilityindex.claim_info` column.
* 0202_add_alter_partnerfield_to_use_json.py - Alters `PartnerField.json_schema` from `jsonb` to PostgreSQL `json` type (via the new `JSONTextField`) to preserve the key order defined in partner field schemas, ensuring consistent field rendering on the frontend.
* 0203_add_user_id_to_index_claim_info.py - Updates the `index_claim_info` function to include `user_id` (contributor admin id) in the contributor object of the `claim_info` JSON in `api_facilityindex`, enabling the contributor name to be rendered as a profile link in the Operational Details Submitted by Management section.

### Code/API changes
* [OSDEV-2355](https://opensupplyhub.atlassian.net/browse/OSDEV-2355) - The following changes have been made:
    * Updated the GET `api/facilities/` and `api/facilities/{os_id}/` endpoints to include `contributor_type` (the raw type from the database) for both public and anonymous sources. Each contributor entry now also includes a `count` field (1 for public contributors and an aggregated count for anonymous entries of the same type), allowing the front end to display and sum counts by type (e.g., “18 Brands”, “9 Suppliers”).
    * Additionally, updated GET `api/facilities/{os_id}/` to return the claim request creation date. All of this information is required for the redesigned Production Location page - specifically for the claim banner - as well as for the supply chain network.
* [OSDEV-2369](https://opensupplyhub.atlassian.net/browse/OSDEV-2369) - Moved single-facility data loading and redirect logic into the Production Location details container so the sidebar (including the "Contribute to this profile" section) and main content render with consistent facility data.
* [OSDEV-2370](https://opensupplyhub.atlassian.net/browse/OSDEV-2370) - Created reusable data point and drawer components for the Production Location page redesign:
    * Introduced shared `IconComponent` (interactive tooltip with icon) and `LearnMoreLink`; refactored OS ID badge, Data Sources, and Claim status to use them.
    * Added `DataPoint` component (label, value, status, contributor link, date, and optional "data sources" drawer trigger) and `ContributionsDrawer` with promoted source and list of contribution cards linking to contributor profiles.
    * Claim form profile step and related tooltips now use `IconComponent`.
* [OSDEV-2368](https://opensupplyhub.atlassian.net/browse/OSDEV-2368) - Introduced a custom `JSONTextField` (`api/fields.py`) that uses PostgreSQL `json` type instead of `jsonb` to preserve the key ordering defined in partner field schemas, ensuring fields render in the intended order on the frontend.
* [OSDEV-2399](https://opensupplyhub.atlassian.net/browse/OSDEV-2399) - Extracted section navigation state (`scrollTargetId`, `openSectionIds`) from `PartnerFieldGroupsReducer` into a dedicated `SectionNavigationReducer`. Added memoized claim data selectors (`claimDataSelectors.js`) so both `ClaimDataContainer` and `NavBar` derive claimed status from the store.

### Architecture/Environment changes
* Increased the CPU and memory allocation for the DedupeHub container to `8 CPU` and `40 GB` in the Terraform deployment configuration to address memory overload issues during production location reindexing for the `Test` environment.

### Bugfix
* [OSDEV-2381](https://opensupplyhub.atlassian.net/browse/OSDEV-2381) - Updated the `Kafka 3.8.0` download URL to use the Apache archive repository instead of the primary distribution server.

### What's new
* [OSDEV-2352](https://opensupplyhub.atlassian.net/browse/OSDEV-2352) - Added feature flag named `enable_production_location_page` to enable production location pages with the new design. When the feature flag is enabled in the Django admin panel:
    * Clicking on facility list items or map markers redirects to `/production-locations/:osID` instead of `/facilities/:osID`.
    * If `embed=1` is present, redirect to the `/facilities/:osID?sort_by=contributors_desc&embed=1` (with preserving other URL parameters) regardless of active `enable_production_location_page` flag.
    * Previously opened facility pages at `/facilities/:osID` will redirect to `/production-locations/:osID` after page refresh.
    * When the feature flag is disabled, accessing `/production-locations/:osID` routes will result in a "Not found" page with no automatic redirection to the legacy `/facilities/:osID` route.
* [OSDEV-2353](https://opensupplyhub.atlassian.net/browse/OSDEV-2353) - Created basic layout components for new Production Location page redesign.
* [OSDEV-2374](https://opensupplyhub.atlassian.net/browse/OSDEV-2374) - Created UI for Claim and Closure status banners.
* [OSDEV-2356](https://opensupplyhub.atlassian.net/browse/OSDEV-2356) - Added `GET api/partner-field-groups/` endpoint to retrieve partner field groups with pagination support and CDN caching for the endpoint (and additional endpoints for partner fields and contributors).
* [OSDEV-2369](https://opensupplyhub.atlassian.net/browse/OSDEV-2369) - As part of the Production Location page redesign, implemented the "Contribute to this profile" section in the sidebar. The section includes: Suggest Correction (link to the contribute flow), Report Duplicate and Dispute Claim (mailto links; Dispute Claim is shown only when the facility is claimed by someone else), and Report Closed / Report Reopened. Report Closed/Reopened opens a dialog where logged-in users can submit a reason; anonymous users see a prompt to log in.
* [OSDEV-2375](https://opensupplyhub.atlassian.net/browse/OSDEV-2375) - Created UI for the location name, OS ID, and "Understanding Data Sources" sections. Introduced `doc/frontend.md` with UI development considerations.
* [OSDEV-2366](https://opensupplyhub.atlassian.net/browse/OSDEV-2366) - Added "Jump to" section to the sidebar with links to the different sections of the Production Location page.
* [OSDEV-2373](https://opensupplyhub.atlassian.net/browse/OSDEV-2373) - Implemented the Geographical Information section on the Production Location page, displaying an interactive satellite map with zoom controls, location centering, and "Open in Google Maps" link. Added Address and Coordinates data points below the map, each with contributor metadata and a drawer showing all contributions for that field.
* [OSDEV-2368](https://opensupplyhub.atlassian.net/browse/OSDEV-2368) - Integrated the Partner Data section into the Production Location page:
    * Added `PartnerDataContainer` that fetches partner field groups from the API and renders them when partner data is available for a production location.
    * Each partner group is displayed as a collapsible `PartnerSectionItem` with a toggle switch, partner icon, helper text tooltip, and a two-column layout of partner fields.
    * Sidebar "Jump to" navigation links to individual partner groups; clicking a link opens the corresponding section and smoothly scrolls it into view.
    * Added `UrlProperty` format component and `url` format type support for partner field JSON schemas, enabling clickable links with customizable link text.
    * Includes loading state with a spinner while partner field groups are being fetched.
    * Makes the partner field contributor link clickable and opens the contributor profile in a new tab.
* [OSDEV-2372](https://opensupplyhub.atlassian.net/browse/OSDEV-2372) - Implemented the Operational Details section on the Production Location page:
    * Added `ClaimDataContainer` component that displays operational details submitted by management through the claim process for claimed production locations.
    * The section includes a "Claimed Profile" badge, informational tooltip with a "Learn More" link, and renders claim data fields (e.g., facility description, parent company, website, contact information) as data points with contributor metadata and timestamps.
    * Each data point shows the claim status, contributor name, and claim approval/creation date, maintaining consistency with other sections on the page.
        * The contributor name is a link to the contributor’s profile when a user ID is available.
    * The section only appears when the production location has a non-pending claim (i.e., `claim_info` is present and its status is not `PENDING`) and contains displayable claim data.
* [OSDEV-2371](https://opensupplyhub.atlassian.net/browse/OSDEV-2371) - Implemented the General Information section on the new Production Location page:
    * Displays core identifying fields (name, sector, parent company, processing type, facility type (shown as location type on this page), product type, number of workers, optional identifiers, ISIC 4, closure status) as data points with status, contributor, and date.
    * Each field can open a "Data sources" drawer showing the promoted contribution and all other contributions for that field.
    * Section includes an informational tooltip with a "Learn more about each data point" link. Additional identifiers (DUNS, LEI, RBA ID) are shown when the feature flag is enabled.
* [OSDEV-2368](https://opensupplyhub.atlassian.net/browse/OSDEV-2368) - Enhanced partner field property components:
    * Extracted a reusable `PartnerFieldLabel` component with bold, dark-slate-grey styling, replacing inline title rendering across all property components (`DateProperty`, `DateTimeProperty`, `UriProperty`, `UrlProperty`, `DefaultProperty`, `IntegerProperty`).
    * Added schema `default` value fallback: property components now display the schema-defined default when the value object does not contain the property key.
    * Added external link icon (`OpenInNewIcon`) to `UriProperty`, `UrlProperty`, and `UriReferenceProperty` link components with inline-flex styling.
    * Updated `getLinkTextFromSchema` to support a `text` field on schema properties as custom link text, with a `defaultValue` fallback parameter.
* [OSDEV-2367](https://opensupplyhub.atlassian.net/browse/OSDEV-2367) - Implemented the Supply Chain Network section on the new Production Location page sidebar:
    * Displays a breakdown of contributing organizations by type with counts (e.g. "3 Brands", "1 Auditor") and pluralized type labels; public contributors are listed as named links sorted by type.
    * "View all N data sources" button opens a slide-out drawer ("All Data Sources") with total count, an info box about the open data model and a "Learn more" link, type summary chips, and public contributor cards with profile links and uploaded list names.
        * An "Anonymized Data Sources" section groups non-public contributors by type and count; the section is hidden when no contributors exist.
* [OSDEV-2399](https://opensupplyhub.atlassian.net/browse/OSDEV-2399) - The sidebar "Jump to" navigation on the Production Location page now conditionally shows the "Operational Details" link only when displayable claim data exists. Clicking collapsible sections automatically expands and scrolls to them.
* [OSDEV-2399](https://opensupplyhub.atlassian.net/browse/OSDEV-2399) - Updated section icon colors, improved responsive layout and breakpoints across General Information, Geographical Information, Partner Data, and DataPoint components, updated the Partner Data tooltip with a data-integrations "Learn More" link, and capped the Supply Chain sidebar to 7 visible contributors.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
    * `reindex_locations_with_approved_claim`


## Release 2.19.0

## Introduction
* Product name: Open Supply Hub
* Release date: February 14, 2026

### Database changes

#### Migrations
* 0196_switch_partner_field_source_by_editor.py - Migrates `PartnerField.source_by` to CKEditor5 so the rich-text content works after replacing `django-ckeditor` with `django-ckeditor-5` (required for Django 5); keeps existing source descriptions editable with formatting and links.
* 0197_add_event_index.py - Adds an explicit index on `Event(content_type, object_id)` to replace the legacy `index_together` removed in Django 5, keeping the existing schema intact without editing old migrations.
* 0198_add_rainforest_alliance_certification.py - This migration introduces new certification named `Rainforest Alliance` for `facility_certifications` field in `facilityclaim` and `historicalfacilityclaim`.

### Code/API changes
* [OSDEV-2329](https://opensupplyhub.atlassian.net/browse/OSDEV-2329) - Pass `wage_indicator` and `mit_living_wage` fields to `GET api/v1/production-locations/?os_id` endpoint.
* [OSDEV-2357](https://opensupplyhub.atlassian.net/browse/OSDEV-2357) - Add `GET api/partner-fields/` endpoint to retrieve partner active fields with pagination support.

### Bugfix
* [OSDEV-2334](https://opensupplyhub.atlassian.net/browse/OSDEV-2334) - Fixed a JavaScript error in the claim attachments uploader by changing the hidden space element from a `div` to the `li` element. This prevents `insertBefore` errors that occurred when the DOM structure was inconsistent with the parent `ul` element's expected children.

### What's new
* [OSDEV-814](https://opensupplyhub.atlassian.net/browse/OSDEV-814) - Major upgrade of Django application backend services:
    * Upgraded Python from `3.8` to `3.11`.
    * Upgraded Django from `3.2.17` to `5.2.10`.
    * Upgraded Python and Django packages to maintain compatibility.
* [OSDEV-2359](https://opensupplyhub.atlassian.net/browse/OSDEV-2359) - Refactored password reset functionality to use `dj_rest_auth` with `allauth.account.forms.ResetPasswordForm`, aligning with Django's base36-encoded reset tokens and keeping compatibility with the updated authentication flow.
* [OSDEV-2349](https://opensupplyhub.atlassian.net/browse/OSDEV-2349) - Added additional `Rainforest Alliance` certification to `Certifications/Standards/Regulations` on `Claim Profile`.
* [OSDEV-2331](https://opensupplyhub.atlassian.net/browse/OSDEV-2331) - The following changes have been made:
    * Added support for displaying nested objects, integer, date, and date-time properties in partner fields with JSON schema. Updated system partner field constraints to allow modifications to inactive partner fields through the Django admin panel, enabling safe updates while maintaining data integrity for active fields.
    * Improved CKEditor integration by automatically cleaning empty placeholder content (`<p>&nbsp;</p>`) from rich text fields on save, preventing meaningless HTML from being stored in the database.
    * Fixed styling for nested HTML elements in partner field source descriptions to ensure consistent margins and padding across all nested tags.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `delete_emailaddress_for_deleted_users`
    * `migrate`
    * `reindex_database`


## Release 2.18.1

## Introduction
* Product name: Open Supply Hub
* Release date: January 22, 2026

### Bugfix
[Hotfix][OSDEV-2328](https://opensupplyhub.atlassian.net/browse/OSDEV-2328) - Hotfix: Add `Host` header to fix infinite production locations scroll on the main search page.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 2.18.0

## Introduction
* Product name: Open Supply Hub
* Release date: January 17, 2026

### Database changes

#### Migrations
* 0190_add_active_system_field_to_partnerfield.py - This migration adds two boolean fields to the `PartnerField` model: `active` (default True) to control whether a partner field is available for contributions and appears in listings, and `system_field` (default False) to mark system-managed fields that cannot be deleted and have restricted editing permissions. Along with the migration, a custom `PartnerFieldManager` class is introduced, which automatically filters queries to return only active partner fields by default, with an `all_including_inactive()` method to access all fields when needed.
* 0191_create_wage_indicator_partner_field.py - This data migration creates the `wage_indicator` system partner field with type `object` and a comprehensive JSON schema defining six properties for wage indicator reference links. The field is marked as `system_field=True` and `active=True`, and includes source attribution.
* 0192_create_wage_indicator_models.py - This migration creates two new models: `WageIndicatorCountryData` to store wage indicator URLs (living wage and minimum wage links in national and English languages) for each country indexed by ISO 3166-1 alpha-2 country code, and `WageIndicatorLinkTextConfig` to store customizable display text for each link type. The models support system-generated partner field data that will be automatically displayed on production location profiles based on the location's country.
* 0193_populate_wage_indicator_data.py - This data migration populates the `WageIndicatorCountryData` table with wage indicator reference links for 171 countries. Each country entry includes URLs for living wage benchmarks and minimum wage information in both national languages and English where available. The migration also populates the `WageIndicatorLinkTextConfig` table with default display text for all three link types.
* 0194_create_and_populate_us_county_tigerline.py - This migration creates the `USCountyTigerline` model to store US county boundary data with geometry in EPSG:5070 (Albers Equal Area projection). The model includes fields for geoid (primary key), county name, and MultiPolygon geometry. The migration attempts to populate the table with data from a CSV file stored in S3 (or MinIO for local development). If the CSV file is not available, the migration completes successfully with an empty table, allowing data to be populated later. The migration supports downloading the CSV file from S3 buckets with MinIO endpoint configuration for local development environments.
* 0195_add_mit_livingwage_partner_field.py - This data migration creates the `mit_living_wage` system partner field with type `object` and a JSON schema defining a single property for county ID with uri-reference format. The field is marked as `system_field=True` and `active=True`, and includes a base URL pointing to the MIT Living Wage website and display text for the link. This partner field enables automatic display of MIT Living Wage data links on US production location profiles based on the facility's geographic location.

#### Schema changes
* [OSDEV-2305](https://opensupplyhub.atlassian.net/browse/OSDEV-2305) - Added wage indicator system partner field infrastructure: The `PartnerField` model has been updated with two new boolean fields (`active` and `system_field`) to support system-managed partner fields. Two new models were introduced: `WageIndicatorCountryData` (stores wage indicator URLs for 171 countries) and `WageIndicatorLinkTextConfig` (stores customizable display text for wage indicator links). A new `wage_indicator` system partner field was created to display country-specific living wage and minimum wage reference links on production location profiles. The implementation includes a custom manager for filtering active partner fields, a provider registry pattern for system-generated fields, and admin panel protections to prevent deletion or unauthorized modification of system fields.
* [OSDEV-2304](https://opensupplyhub.atlassian.net/browse/OSDEV-2304) - Added infrastructure for MIT Living Wage data: The `USCountyTigerline` model was added to store US county boundary geometries for geographic lookups, and a `mit_living_wage` system partner field was created to display MIT Living Wage data links for US production locations based on their county location. The migration supports downloading CSV files from S3 buckets (with MinIO support for local development) and gracefully handles missing files by skipping data population without failing the migration.

### Code/API changes
* [Follow-up][OSDEV-2114](https://opensupplyhub.atlassian.net/browse/OSDEV-2114) - Removed the `reindex_locations_with_environmental_data` Django management command from the parent `post_deployment` command so it no longer runs, as it was only needed for the `2.17.0` release.
* [OSDEV-2305](https://opensupplyhub.atlassian.net/browse/OSDEV-2305) - Enhanced the `GET /api/facilities/{os_id}` endpoint to support system-generated partner fields. The `partner_fields` object in the response now includes the `wage_indicator` field when a contributor is assigned to it, automatically providing country-specific wage indicator reference links (living wage and minimum wage URLs in both national language and English) based on the production location's country code. System partner fields are populated dynamically through a provider registry pattern and follow the same structure as user-contributed partner fields, appearing alongside them in the API response.
* [OSDEV-2304](https://opensupplyhub.atlassian.net/browse/OSDEV-2304) - Enhanced the `GET /api/facilities/{os_id}` endpoint to support MIT Living Wage system-generated partner fields. For US production locations, the `mit_living_wage` field is included when a contributor is assigned, automatically providing links to MIT Living Wage data based on the facility's geographic location (county). The field is populated dynamically through a provider registry pattern and follows the same structure as user-contributed partner fields.
* Removed unused `ExtendedFieldListSerializer` and related code to clean up the codebase and eliminate obsolete serializer components.
* [OSDEV-2330](https://opensupplyhub.atlassian.net/browse/OSDEV-2330) - Replaced US County Tigerline data from 2025 to 2021 version to align with MIT Living Wage Calculator data requirements. The migration now uses 2021 Tigerline CSV data which contains geometries in WGS84 (EPSG:4326) format that are automatically transformed to EPSG:5070 (Albers Equal Area) during import.
* Created a new Django management command `populate_tigerline_data` to populate Tigerline data from S3 CSV files after migration if the data was not available during migration. The command supports configurable source SRID and can optionally clear existing data before populating.

### Architecture/Environment changes
* [OSDEV-2047](https://opensupplyhub.atlassian.net/browse/OSDEV-2047) - Removed all Terraform configurations and ECS service definitions related to the deprecated standalone ContriCleaner service. Cleaned up the repository by deleting unused code and references, as ContriCleaner now operates exclusively as an internal Django library.
* [OSDEV-2318](https://opensupplyhub.atlassian.net/browse/OSDEV-2318) - Updated Terraform version from `1.5` to `1.13.3`. Upgraded Kafka from the `3.4.0` to `3.9.0` to align with the current AWS MSK supported version.
* [OSDEV-2328](https://opensupplyhub.atlassian.net/browse/OSDEV-2328) - Added CloudFront caching for the facilities and production-location OS ID endpoints, refactored the Terraform config to use endpoint-specific TTL variables, and set per-environment durations (30 minutes for Prod/RBA/Preprod/Staging, 1 minute for Dev/Test). CloudFront still caches only GET/HEAD/OPTIONS while allowing all HTTP methods to reach the origin.

### Bugfix
* [OSDEV-2047](https://opensupplyhub.atlassian.net/browse/OSDEV-2047) - Previously, there were two security groups with the same tags: one for the Django app and another for ContriCleaner. After removing the ContriCleaner service infrastructure, a bug was eliminated in which the Django CLI task in the Development environment selected the wrong security group - the one without database access, belonging to ContriCleaner - which prevented Django management commands from running against the database in the Development environment.

### What's new
* [OSDEV-2305](https://opensupplyhub.atlassian.net/browse/OSDEV-2305) - Introduced automatic wage indicator reference links on production location profiles for 171 countries. Each production location now displays country-specific links to authoritative living wage and minimum wage information and its regional partner sites. The wage indicator data is presented in both the national language and English, providing users with easy access to benchmarking information for fair wage assessments. The links appear automatically based on the production location's country and are managed as a system-generated partner field that cannot be manually edited or deleted, ensuring data consistency and reliability across the platform.
* [OSDEV-2304](https://opensupplyhub.atlassian.net/browse/OSDEV-2304) - Introduced automatic MIT Living Wage data links on US production location profiles. Each US production location now displays county-specific links to MIT Living Wage Calculator data based on the facility's geographic location. The links provide access to county-specific living wage calculations and data, helping users assess fair wage benchmarks for US locations. The links appear automatically based on the facility's county location and are managed as a system-generated partner field that cannot be manually edited or deleted.
* [OSDEV-2221](https://opensupplyhub.atlassian.net/browse/OSDEV-2221) - Updated post claim page `claimed/{claim-id}/`. This update includes:
    * Added emission data input fields with checkboxes. UI is consitent with other input fields in the `ClaimedFacilitiesDetails` component.
    * Applied Yup validation schema for `facility_website`, `point_of_contact_email`, `facility_workers_count`.
    * Used FE mocked sectors for the Sector input field.
    * Removed the FE request to `GET /api/parent-companies/`.
    * Refactored `Parent Company / Supplier Group` to act as a regular text input field (not a dropdown). Prepopulate only value that has been assisgned to a particular claim.
* [OSDEV-2295](https://opensupplyhub.atlassian.net/browse/OSDEV-2295) - UI: added divider between each record of the `isic-4` field from the same contribution.
* [OSDEV-2332](https://opensupplyhub.atlassian.net/browse/OSDEV-2332) - Partner fields are now displayed in a dedicated "New Pilot Data Integrations" section on the production location page, visually separated with borders and including a "Learn More" link. This section only appears on the main location details page and is excluded from embedded map views.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 2.17.1

## Introduction
* Product name: Open Supply Hub
* Release date: December 15, 2025

### Bugfix
* [OSDEV-2315](https://opensupplyhub.atlassian.net/browse/OSDEV-2315) - Hotfix: Refactor extended field values check.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
    * `reindex_locations_with_environmental_data`


## Release 2.17.0

## Introduction
* Product name: Open Supply Hub
* Release date: December 13, 2025

### Database changes

#### Migrations
* 0187_remove_null_from_contributor_partner_fields.py - This migration removes the unnecessary `null=True` parameter from the `partner_fields` ManyToManyField on the Contributor model.
* 0188_introduce_indexing_for_new_operational_and_environmental_data.py - Updated the `index_claim_info` function to collect new environmental data (opening_date, closing_date, estimated_annual_throughput, actual_annual_energy_consumption) for the `api_facilityindex.claim_info` column.

### Code/API changes
* [OSDEV-2280](https://opensupplyhub.atlassian.net/browse/OSDEV-2280) - Introduced a new reusable `ImportantNote` component in the new claim flow to replace custom implementations of important notes across multiple components (`BusinessStep`, `ContactInfoStep`, and `ClaimInfoSection`), improving code maintainability and consistency.
* [Follow-up][OSDEV-2066](https://opensupplyhub.atlassian.net/browse/OSDEV-2066) - Removed the `null=True` parameter from the `Contributor.partner_fields` ManyToManyField definition in the model class to resolve Django system check warning W340. The parameter had no effect on the field behavior as ManyToManyFields store relationships in an intermediary table rather than as a database column that could contain NULL values.
* [OSDEV-2114](https://opensupplyhub.atlassian.net/browse/OSDEV-2114) - Added the `reindex_locations_with_environmental_data` management command to perform a one-time reindexing of locations that have approved claims containing the new environmental data fields (opening/closing dates, throughput, energy consumption). This ensures that the already contributed environmental data will be displayed on the location profile once the environmental data display feature is released in version `2.17.0`. The command also includes a `--dry-run` flag to preview the affected location IDs before execution.
* [OSDEV-2225](https://opensupplyhub.atlassian.net/browse/OSDEV-2225) - Apart from implementing the clear button for the opening and closing dates in the environmental data section within the claim form, the `ShowOnly` React component was also rewritten and made fully functional.
* [OSDEV-2292](https://opensupplyhub.atlassian.net/browse/OSDEV-2292) - Enhanced ISIC-4 validation in `ISIC4EntrySerializer` and `ProductionLocationSchemaSerializer` for `POST /v1/production-locations/` and `PATCH /v1/production-locations/{os_id}` requests to reject empty ISIC-4 objects (at least one field from section, division, group, or class must be provided), enforce strict type checking to ensure all ISIC-4 field values are strings, reject unrecognized fields that are not one of the four valid ISIC-4 field names, and reject duplicate ISIC-4 objects within the same array (duplicates are detected regardless of field order).

### Bugfix
* [OSDEV-2277](https://opensupplyhub.atlassian.net/browse/OSDEV-2277) - Introduced a reusable `FormFieldHint` component to display helper text below form field titles. Applied to `Affiliations` and `Certifications` fields to improve user guidance.
* [OSDEV-2293](https://opensupplyhub.atlassian.net/browse/OSDEV-2293) - Fixed the `ISIC-4` section displaying on production location profiles when submitted objects contained no valid `ISIC-4` fields (section, division, group, class). Enhanced filtering logic to only render the `ISIC-4` section when at least one valid field contains data.

### What's new
* [OSDEV-2280](https://opensupplyhub.atlassian.net/browse/OSDEV-2280) - Added prominent PII (Personally Identifiable Information) warning notes at file upload stages throughout the new claim flow to inform users that they should NOT submit documents containing personal information, home addresses, personal utility bills, or personal phone numbers, enhancing data security and user privacy protection.
* [OSDEV-2114](https://opensupplyhub.atlassian.net/browse/OSDEV-2114) - Extended the `GET api/facilities/{os_id}/` endpoint with additional claim environmental data including opening date, closing date, estimated annual throughput, and actual annual energy consumption. The production location profile page now displays these new environmental data points as part of the claim information.
* [OSDEV-2269](https://opensupplyhub.atlassian.net/browse/OSDEV-2269) - Added URI format support for partner fields with JSON schema. Properties defined with `"format": "uri"` are rendered as clickable links on production location profile pages.
* [OSDEV-2225](https://opensupplyhub.atlassian.net/browse/OSDEV-2225) - Added a clear button to the opening and closing date inputs in the environmental data section within the claim form to allow users to remove selected opening and closing dates.
* [OSDEV-2268](https://opensupplyhub.atlassian.net/browse/OSDEV-2268) - Added URI-Reference format support for partner fields with JSON schema. Properties defined with `"format": "uri-reference"` are rendered on production location profile pages as clickable links wrapped by the text from admin `Partner field` configuration page.
* [OSDEV-2292](https://opensupplyhub.atlassian.net/browse/OSDEV-2292) - Improved ISIC-4 validation for `POST /v1/production-locations/` and `PATCH /v1/production-locations/{os_id}` endpoints to provide clearer error messages when invalid data is submitted, including rejection of empty ISIC-4 objects, non-string values, unrecognized fields, and duplicate entries. API consumers will now receive specific validation errors for previously accepted but invalid ISIC-4 taxonomy data, ensuring only properly formatted ISIC-4 classification objects (with string values for section, division, group, or class fields) are stored in the system.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
    * `reindex_locations_with_environmental_data`


## Release 2.16.0

## Introduction
* Product name: Open Supply Hub
* Release date: November 29, 2025

### Database changes

#### Migrations
* 0186_add_json_schema_to_partner_field.py - This migration adds a `json_schema` JSONField to the `PartnerField` model, allowing administrators to define JSON schemas for validating object type partner fields. The field is optional and is used to validate the structure and content of contributed data when the partner field type is `object`.

#### Schema changes
* [OSDEV-2266](https://opensupplyhub.atlassian.net/browse/OSDEV-2266) - The `PartnerField` model has been updated. Field `json_schema` added with a type JSONField.

### Architecture/Environment changes
* [OSDEV-2244](https://opensupplyhub.atlassian.net/browse/OSDEV-2244) - Added `backfill_isic_4_extended_fields.py` to insert `isic_4` to `api_extendedfield` table of RBA instance. Show `isic_4` field in `GET api/facilities` response.
* [OSDEV-2281](https://opensupplyhub.atlassian.net/browse/OSDEV-2281) - Increased the CPU and memory allocation for the DedupeHub container to `8 CPU` and `40 GB` in the Terraform deployment configuration to address memory overload issues during production location reindexing for the `Production`, `Pre-prod`, and `RBA` environments.

### Bugfix
* [OSDEV-2284](https://opensupplyhub.atlassian.net/browse/OSDEV-2284) - Temporarily increase heap size for logstash plugin installation.

### What's new
* [OSDEV-2112](https://opensupplyhub.atlassian.net/browse/OSDEV-2112) - Moved "Recruitment Agency" (previously classified as a location type) under the "Office / HQ" location type as a processing type. Also introduced a new processing type, "Union Headquarters/Office", under the "Office / HQ" location type. This update affects both search and newly contributed data: from now on, "Union Headquarters/Office" and "Recruitment Agency" will appear under the "Office / HQ" location type when displayed in search dropdowns or shown on location profiles for **newly** added locations.
* [OSDEV-2244](https://opensupplyhub.atlassian.net/browse/OSDEV-2244) - Implemented frontend formatting for the ISIC 4 extended field to display Section, Division, Group, and Class as separate labeled entries, building the full ISIC 4 hierarchy on production location profile pages.
* [OSDEV-2266](https://opensupplyhub.atlassian.net/browse/OSDEV-2266) - Added JSON schema validation support for object type partner fields. Partner fields with object type can now have an associated JSON schema that validates the structure and content of contributed data, providing detailed error messages for validation failures.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
* Connect to the RBA Django container using `django-ecsmanage` to run backfill script for RBA environment. Follow these steps:
    1. Run dry-run `isic_4` backfilling using this command for single field: `backfill_isic_4_extended_fields --singleisic --dry-run`.
    2. Make sure no errors appear.
    3. Run real `isic_4` backfilling using this command for the single field: `backfill_isic_4_extended_fields --singleisic`.
    4. You'll get an updated production location os id in logs. Verify that it contains `isic_4` field(s).
    5. Run dry-run `isic_4` backfilling using this command for all fields: `backfill_isic_4_extended_fields --dry-run`.
    6. Make sure no errors appear.
    7. Finally, run real `isic_4` backfilling using this command for all fields: `backfill_isic_4_extended_fields`.
    8. Make sure no errors appear.


## Release 2.15.2

## Introduction
* Product name: Open Supply Hub
* Release date: November 21, 2025

### Bugfix
* [OSDEV-2240](https://opensupplyhub.atlassian.net/browse/OSDEV-2240) - Implemented form state reset in the new claim flow when the OS ID changes or after a successful submission, ensuring that users do not see previously entered data when they start a new form for another OS ID or begin a new claim flow for location A in the same browser tab session - even if they were previously completing the form for location B and exited mid-form. However, if the user exits mid-form for location A without refreshing the page and then returns to the claim form for the same location A in the same tab session, the previously entered data will still be present.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 2.15.1

## Introduction
* Product name: Open Supply Hub
* Release date: November 14, 2025

### Database changes

#### Migrations
* 0185_add_source_by_to_partner_field.py - This migration adds a `source_by` RichTextField to the `PartnerField` model, allowing administrators to document the data source for each partner field using rich text formatting (bold, italic, links, lists). The field is optional and uses CKEditor for content editing.

### What's new
* [OSDEV-2185](https://opensupplyhub.atlassian.net/browse/OSDEV-2185) - Enhanced partner field display on production location profiles by adding a `source_by` field to the `PartnerField` model. This allows administrators to provide rich text descriptions of data sources. The source information is displayed on the facility details page below each partner field value, supporting HTML formatting for links, emphasis, and lists. Updated the facility index serializer to include `source_by` in the partner fields response only when the field contains content.
* [OSDEV-2199](https://opensupplyhub.atlassian.net/browse/OSDEV-2199) - Added `unit` and `label` metadata from `PartnerField` to the serialized partner fields payload. Production Location detail pages now render the `unit` inline with field values and display custom partner field `label`.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 2.15.0

## Introduction
* Product name: Open Supply Hub
* Release date: November 8, 2025

### Database changes

#### Migrations
* 0184_remove_facilityclaim_facility_type_choices.py - This migration removed the `choices` constraint from the `facility_type` field of the FacilityClaim model to allow the display of location types that may differ from the predefined taxonomy options in the Django admin panel.

### Code/API changes
* [OSDEV-2213](https://opensupplyhub.atlassian.net/browse/OSDEV-2213) - Removed the usage of the claim flow link in the `FacilityDetailsContent.jsx` React component, as the claim link was unused and only silently passed to its child component.

### Architecture/Environment changes
* [Follow-up][OSDEV-2073](https://opensupplyhub.atlassian.net/browse/OSDEV-2073) - Disabled the `debug_logging` setting for the RDS proxy connected to the Production Postgres database. This feature was generating detailed SQL statement logs that were not being utilized or monitored. Disabling this unnecessary logging will reduce CloudWatch log volume and associated costs without impacting proxy functionality. Reduced the AWS Batch job resources for the RBA database sync script from 8GB memory and 4 vCPUs to 2GB memory and 1 vCPU. Monitoring data showed that the task was only reserving about 25% of allocated resources, making this a 75% reduction in compute costs with no performance impact.

### Bugfix
* [OSDEV-2259](https://opensupplyhub.atlassian.net/browse/OSDEV-2259) - Fixed an issue where the Company Phone field was being saved to the incorrect `office_phone_number` column instead of the `facility_phone_number` when submitting a claim. The Company Phone field now properly stores the value in the correct `facility_phone_number` column in `api_facilityclaim` table.
* [OSDEV-2262](https://opensupplyhub.atlassian.net/browse/OSDEV-2262) - Prevented unintended submission of the last-step claim form when pressing Enter in an input while the Submit button is not focused. Updated `src/react/src/components/InitialClaimFlow/ClaimForm/ClaimForm.jsx` to remove implicit form submission and trigger Formik submission explicitly via the Submit button, aligning with Material UI semantics.
* [OSDEV-2231](https://opensupplyhub.atlassian.net/browse/OSDEV-2231) - Fixed Django admin panel not displaying location type values for claims when they didn't match the predefined taxonomy. Removed the restrictive `choices` constraint to allow all location types to be visible.
* [OSDEV-2260](https://opensupplyhub.atlassian.net/browse/OSDEV-2260) - Removed the unnecessary `facility_type` checks in the `facilities_view_set.py` to support proper saving of the data. The function assumed that the value is an array and that caused errors in the creation of extended fields. On front-end data format has been changed to send array values as a pipe-separated (`|`) string instead of a comma-separated one. The `extended_fields.py` file has been updated to correctly parse this new pipe-delimited format, ensuring data is handled correctly.
* [OSDEV-2264](https://opensupplyhub.atlassian.net/browse/OSDEV-2264) - Fixed an issue where the processing type field was being saved to the database (`api_extendedfield` table) as an empty list. Now it's not saved if the list is empty.

### What's new
* [OSDEV-2200](https://opensupplyhub.atlassian.net/browse/OSDEV-2200) - Implements a new claim introduction page for the new facility claiming process, accessible via `/claim/:osId`, which can be enabled or activated through a feature flag.
* [OSDEV-2206](https://opensupplyhub.atlassian.net/browse/OSDEV-2206) - Enhanced the POST `/api/facilities/{os_id}/claim/` endpoint to accept additional facility type and processing type data, also added additional fields from `FacilityClaim` model to the endpoint. Updated the `FacilityClaim` model to include the new fields such as `claimant_employment_verification_method`, `claimant_linkedin_profile_url` and `claimant_location_relationship`.
* [OSDEV-2203](https://opensupplyhub.atlassian.net/browse/OSDEV-2203) - Implemented new multi-step claim flow for production locations with routing skeleton and shared layout. Introduced claim form page (`/claim/:osID/details/`) featuring a four-step stepper (Eligibility Check, Contact Information, Business Details, Production Location Details). Added step-isolated form validation with optimistic button states that enable on initial render and disable after user interaction with errors. Integrated session-based URL access protection and data prefetching for countries, facility processing types, parent companies, and production location data using the existing Redux infrastructure for the claim form steps where this data should be prepopulated.
* [OSDEV-2201](https://opensupplyhub.atlassian.net/browse/OSDEV-2201) - Claim Flow: Eligibility Step
  - Added a dedicated Eligibility step UI showing account email and organization name, plus a required relationship selector with the following options: owner, manager, parent company representative, worker, partner, and other.
  - Implemented an ineligibility dialog for the "partner" and "other" selections that blocks progression but preserves any previously valid selection when the dialog is closed.
* [OSDEV-2205](https://opensupplyhub.atlassian.net/browse/OSDEV-2205) - Claim Flow: Business Information Step
  - Implemented Business step UI displaying read-only production location details including OS ID (with clickable link to facility profile), company name, and address.
  - Added Company Address Verification section with seven verification method options: company website URL, LinkedIn page URL, utility bill upload, business registration document upload, tax document/license upload, property lease/ownership document upload, and other official documents upload.
  - Implemented dynamic form fields that conditionally display URL input (for website/LinkedIn verification) or document uploader (for document-based verification methods) based on selected verification method.
  - Added comprehensive form validation with real-time error messaging for verification method selection, URL format validation, and required document uploads.
* [OSDEV-2204](https://opensupplyhub.atlassian.net/browse/OSDEV-2204) - Claim Flow: Contact Info Step. Added a dedicated Contact Info step UI showing:
  - non-editable prefilled account email
  - claimant name field
  - claimant job title field
  - employment verification select field with one of these options:
      - for file(s) upload:
          - Employment letter or contract showing your name, title, and company
          - Signed and/or stamped letter on company letterhead that confirmis your name, your title with the company, and your email address
          - Company ID badge or access card (photo showing name and title)
          - Official organizational chart showing your position
          - Business card showing your name, title and company
          - An official company document showing your name and title
          - Audit reports showing your name and role at the facility
      - for url input fields
          - Company website showing your name and title (e.g., About Us, Team page)
            - If chosen, renders company website input field
          - Your LinkedIn page showing your name, title and company
            - If chosen, renders claimant LinkedIn input field
  - 'Do you want this location's contact info to be public?' toogle button. If switch to 'Yes', renders:
      - contact name field (required if open). Prepopulates by claimant name if it was set before.
      - contact email field (required if open). Prepopulates by claimant email, but the field is editable.
* [OSDEV-2212](https://opensupplyhub.atlassian.net/browse/OSDEV-2212) - Claim Flow: Profile Step
  - Implemented comprehensive Profile step with four expandable sections: Production Location Overview, Company Information, Operations & Capabilities, and Compliance & Partnerships.
  - Added dynamic sector-based taxonomy for facility types and processing types that filters options when "Apparel" sector is selected, with fallback to creatable fields for other sectors.
  - Integrated emissions estimation fields allowing claimants to provide energy consumption data by source type, facility opening/closing dates, and estimated annual throughput.
  - Added Beta labels with tooltips to premium fields (Company Phone, Production Location Description, Minimum Order Quantity, Average Lead Time, Affiliations, and Certifications) to indicate future Premium offering features.
  - Implemented form submission functionality with success dialog popup showing "View My Approved Claims" and "Search OS Hub" action buttons upon successful claim submission.
* [OSDEV-2213](https://opensupplyhub.atlassian.net/browse/OSDEV-2213) - Implemented dynamic claim flow link switching based on the `enable_v1_claims_flow` feature flag. When enabled by an admin, all claim-related links and CTAs throughout the platform and in emails automatically redirect to the new claim flow intro page (`/claim/{os_id}/`) instead of the old claim flow.
* [OSDEV-2251](https://opensupplyhub.atlassian.net/browse/OSDEV-2251) - Added the `EmailAddress` model to the Django admin panel, allowing administrators to manage user email records directly. This ensures consistency between the `User` and `EmailAddress` tables when updating user email addresses.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 2.14.0

## Introduction
* Product name: Open Supply Hub
* Release date: October 18, 2025

### Database changes

#### Migrations
* 0182_introduce_free_emissions_estimate_fields.py - This migration introduces new fields for emissions estimation including energy consumption by source (electricity, natural gas, diesel, coal, biomass, etc.), opening/closing dates, and estimated annual throughput to the `facilityclaim` and `historicalfacilityclaim` tables.

### Code/API changes
* [OSDEV-2067](https://opensupplyhub.atlassian.net/browse/OSDEV-2067) - Enhanced the POST `/api/facilities/{os_id}/claim/` endpoint to accept additional emissions estimation data, including energy consumption by source type (coal, natural gas, diesel, kerosene, biomass, charcoal, animal waste, electricity, and other), facility opening/closing dates, and estimated annual throughput.
* [OSDEV-2064](https://opensupplyhub.atlassian.net/browse/OSDEV-2064) - Added `opened_at`, `closed_at`, `estimated_annual_throughput` and `actual_annual_energy_consumption` response fields to GET `/api/v1/production-locations/{os_id}/` endpoint. Implemented DB lookup to retrieve partner fields (if present) and append them to the GET `/api/v1/production-locations/{os_id}/` response.
* [OSDEV-2198](https://opensupplyhub.atlassian.net/browse/OSDEV-2198) - Pass authenticated user information to the `Dromo Uploader` initialization, for auditing and customer support purposes only.

### Architecture/Environment changes
* [Follow-up][OSDEV-2029](https://opensupplyhub.atlassian.net/browse/OSDEV-2029) - Fixed database connection timeout in the Django `sync_databases` command by implementing global session time tracking. Previously, session time was reset when switching between models, causing the connection to exceed the 24-hour RDS Proxy timeout. Now session time persists across all models and only resets after actual connection refreshes.
* [Follow-up][OSDEV-2077](https://opensupplyhub.atlassian.net/browse/OSDEV-2077) - Enabled the daily RBA synchronization trigger following the successful completion of the initial full sync run.

### What's new
* [OSDEV-2177](https://opensupplyhub.atlassian.net/browse/OSDEV-2177) - Updated button text from `View My Claims` to `View My Approved Claims` in post-claims submission pop-up.
* [OSDEV-2067](https://opensupplyhub.atlassian.net/browse/OSDEV-2067) - Added optional emissions estimation fields to the facility claim form, allowing claimants to provide energy consumption data by source type (electricity, natural gas, diesel, coal, biomass, etc.), facility opening/closing dates, and estimated annual throughput for free emissions calculations.
* [OSDEV-2180](https://opensupplyhub.atlassian.net/browse/OSDEV-2180) - Introduced logic to return `partner_fields` for both `GET /facilities/{os_id}` and `GET /facilities/` endpoints. Also implemented dynamic rendering of any `partner_fields` returned by the API, ensuring that new fields are displayed automatically without additional actions in `Production Location Profile` page.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
* Run `[Release] Deploy` for the target environment with the flag `Clear the custom OpenSearch indexes and templates` set to true - to apply the updated mapping for the `production-locations` index after adding `opened_at`, `closed_at`, `estimated_annual_throughput` and `actual_annual_energy_consumption`.


## Release 2.13.0

## Introduction
* Product name: Open Supply Hub
* Release date: October 4, 2025

### Database changes

#### Migrations
* 0179_introduce_enable_v1_claims_flow.py - This migration introduces a new `enable_v1_claims_flow` feature flag that allows switching to the v1 claims flow.
* 0180_add_unit_to_partner_field.py - This migration added new field `unit` to `PartnerField` model.

### Code/API changes
* [OSDEV-2179](https://opensupplyhub.atlassian.net/browse/OSDEV-2179) - Add `select_related()` to default `FacilityClaimViewSet` queryset to optimize foreign key lookups. Add `select_related()` to list method queryset to prevent separate queries for facility, contributor, and admin data.

### Architecture/Environment changes
* [OSDEV-2054](https://opensupplyhub.atlassian.net/browse/OSDEV-2054) - Increased the memory allocation for the `DedupeHub` container from `16GB` to `30GB` in terraform deployment configuration to address memory overload issues during facility reindexing for `Production` & `Pre-Production` environments.
* [Follow-up][OSDEV-2029](https://opensupplyhub.atlassian.net/browse/OSDEV-2029) - Enhanced `sync_databases.py` script (which synchronizes RBA and Production(OS Hub) databases) with improved resilience: implemented checkpoint-based progress saving after each chunk (default 1000 records) instead of only at the end of processing; added configurable connection refresh mechanism (default 15 hours) to prevent RDS Proxy 24-hour timeout during long-running syncs; implemented session-based processing with break-and-resume approach to safely refresh database connections without closing active cursors.

### What's new
* [OSDEV-2176](https://opensupplyhub.atlassian.net/browse/OSDEV-2176) - Added feature flag for v1 claims flow.
* [OSDEV-2065](https://opensupplyhub.atlassian.net/browse/OSDEV-2065) - Updated v1 production locations `POST/PATCH` endpoints to include partner fields:
    * Added `unit` field to `PartnerField` model
    * Added type validation for submitted partner fields
    * Added `create_partner_extendedfields_for_single_item()` function for bulk partner field processing
    * Enhanced `all_values_empty()` function to handle dictionaries and improve list processing
    * Integrated partner field creation into the moderation event approval workflow
    * Added `label` field to `PartnerField` model
    * Added functionality to display `estimated_emissions_activity` & `estimated_annual_energy_consumption` in Production Location Profile page

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 2.12.0

## Introduction
* Product name: Open Supply Hub
* Release date: September 20, 2025

### Database changes

#### Migrations
* 0177_add_new_certifications.py - This migration introduces new certifications for `facility_certifications` field in `facilityclaim` and `historicalfacilityclaim`.
* 0178_add_partner_fields_to_contributor.py - This migration introduces a new table called `Partner Field`, enhanced `Contributor` model with `partner_fields` relationship `ManyToMany`.

### Code/API changes
* [OSDEV-2137](https://opensupplyhub.atlassian.net/browse/OSDEV-2137) - Switched to a custom, page-compatible keyset for the `/facilities-downloads` endpoint, enabling more efficient, cursor-based pagination and improved download performance and compatibility.
* [OSDEV-2089](https://opensupplyhub.atlassian.net/browse/OSDEV-2089) - Added `geocoded_location_type` and `geocoded_address` fields to GET `/api/v1/production-locations/` and GET `/api/v1/production-locations/{os_id}/` endpoints.
* [OSDEV-2068](https://opensupplyhub.atlassian.net/browse/OSDEV-2068) - Enabled users to download their own data without impacting free & purchased data-download allowances. Introduced `is_same_contributor` field in the GET `/api/facilities-downloads` response.
* [OSDEV-2122](https://opensupplyhub.atlassian.net/browse/OSDEV-2122) - Enhanced PATCH `/api/v1/production-locations/{os_id}/` endpoint validation to enforce required field constraints when coordinates are provided. Implemented automatic backfill of missing required fields (name, address, country) from existing facility data when no required fields are provided in PATCH requests.

### Architecture/Environment changes
* [Follow-up][OSDEV-2077](https://opensupplyhub.atlassian.net/browse/OSDEV-2077) - Disabled the RBA synchronization script trigger via the `db_sync_enabled` Terraform variable due to the temporary unnecessity of synchronization.

### What's new
* [OSDEV-2164](https://opensupplyhub.atlassian.net/browse/OSDEV-2164) - Added search functionality for user email and contributor name in the Facility Download Limits admin page.
* [OSDEV-2044](https://opensupplyhub.atlassian.net/browse/OSDEV-2044) - Added additional certifications to `Certifications/Standards/Regulations` on `Claim Profile`.
* [OSDEV-2066](https://opensupplyhub.atlassian.net/browse/OSDEV-2066) - Added permission system to control which partner data fields contributors can submit for `POST v1/production-locations/` & `PATCH v1/production-locations/{os_id}` endpoints. Created new `PartnerField` model for categorizing partner-specific fields. Enhanced `Contributor` model with `partner_fields` relationship.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
* Run `[Release] Deploy` for the target environment with the flag `Clear the custom OpenSearch indexes and templates` set to true - to apply the updated mapping for the `production-locations` index after adding `geocoded_location_type` and `geocoded_address`.


## Release 2.11.0

## Introduction
* Product name: Open Supply Hub
* Release date: September 6, 2025

### Architecture/Environment changes
* [OSDEV-2029](https://opensupplyhub.atlassian.net/browse/OSDEV-2029) - Introduced automated database synchronization script (`sync_databases.py`) for private instance deployment. The script enables efficient, incremental data transfer from OS Hub to private instance databases using Django ORM. Key features include:
    * **Incremental Synchronization**: Only processes records modified since last run using `updated_at` timestamps, reducing sync time from hours to minutes on subsequent runs.
    * **Chunking table records with Django iterator()**: Maintains linear task memory usage and prevents out-of-memory issues for large tables.
    * **Smart Dependency Management**: Automatic model dependency ordering (User → Contributor → FacilityList → etc.) with two-phase sync approach.
    * **Data Privacy**: Automatic email anonymization using MD5 hashing for GDPR compliance.
    * **Circular Reference Handling**: Automatic resolution of circular dependencies between models.
    * **Progress Tracking**: Maintains separate timestamp files for each model to enable resumable operations.
    * **Dry Run Mode**: Preview synchronization changes without making database modifications.
    * **Comprehensive Logging**: Detailed logging for monitoring and debugging.
* [OSDEV-2073](https://opensupplyhub.atlassian.net/browse/OSDEV-2073) - Set up `AWS Batch` infrastructure for database synchronization, including compute environment, job queue, job definition, and `EFS` integration for persistent storage. Added required variables and RBA environment configuration to support secure database connectivity and reliable sync execution. Added a filter in the `DB - Apply Anonymized DB` and `Deploy to AWS` GitHub workflows - for the logic that retrieves EFS storage during OpenSearch cleanup, ensuring it points to the correct storage since we now have at least two in RBA. Introduced the ability to access the DB sync EFS storage from the bastion EC2 instance for management purposes.
* [OSDEV-2078](https://opensupplyhub.atlassian.net/browse/OSDEV-2078) - Setup AWS EventBridge to trigger database sync every day at 7:00 AM UTC.
* [OSDEV-2160](https://opensupplyhub.atlassian.net/browse/OSDEV-2160) - Migrate to the `bitnamilegacy/kafka` image instead of `bitnami/kafka` and migrate to the `bitnamilegacy/zookeeper` image instead of `bitnami/zookeeper`, as Bitnami is deprecating support for non-hardened, Debian-based images in its free tier and will gradually remove these tags from the public catalog.
* [OSDEV-2077](https://opensupplyhub.atlassian.net/browse/OSDEV-2077) - Implemented Database Private Link infrastructure to enable secure cross-VPC database access from AWS Batch jobs in the RBA environment to the main OS Hub database. The solution includes:
    * **Provider Module**: RDS Proxy, Network Load Balancer (NLB), VPC Endpoint Service, and Lambda function for automatic target registration
    * **Consumer Module**: VPC Endpoint in the consumer VPC with proper security group rules
    * **Security**: All components deployed in private subnets with encrypted communication and security group rules
    * **Environment Configuration**: Production configured as provider, RBA as consumer, with conditional deployment via Terraform variables

### Bugfix
* Enhanced the `./src/anon-tools/do_restore.sh` script to use more precise filtering when looking up the bastion host, improving reliability and reducing potential for incorrect host selection. The *bastion* filter now ensures that only an instance tagged with both the correct environment and the specific "Bastion" name is selected.
* [OSDEV-2133](https://opensupplyhub.atlassian.net/browse/OSDEV-2133) - Implemented a fix to wrap values in double quotes to ensure correct CSV formatting for Dromo results.

### What's new
* [OSDEV-2156](https://opensupplyhub.atlassian.net/browse/OSDEV-2156) - Updated the copy for Premium Data Downloads email templates to include information about all other available options to obtain data (link to bulk download inquiry form and link to Free Premium Feature access policy for Civil Society Organizations).

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
* To properly deploy the Database Private Link infrastructure([OSDEV-2077](https://opensupplyhub.atlassian.net/browse/OSDEV-2077)):
    1. **First**: Deploy to Production environment to provision the provider infrastructure (RDS Proxy, NLB, VPC Endpoint Service)
    2. **Second**: Manually retrieve the VPC Endpoint Service name from AWS Console (VPC → Endpoint Services)
    3. **Third**: Update the `database_private_link_vpc_endpoint_service_name` variable in the secrets repository and merge the changes
    4. **Fourth**: Deploy to RBA environment to provision the consumer infrastructure (VPC Endpoint)

    *Note: The RBA environment deployment will fail if the VPC Endpoint Service name is not properly configured in the secrets repository.*


## Release 2.10.0

## Introduction
* Product name: Open Supply Hub
* Release date: August 9, 2025

### Database changes

#### Migrations
* 0176_introduce_enable_dromo_uploading_switch.py - This migration introduces a new feature flag called `enable_dromo_uploading`, which controls the visibility of the "Beta Self Service Upload" button on the Upload Multiple Locations page.

### Code/API changes
* [OSDEV-2062](https://opensupplyhub.atlassian.net/browse/OSDEV-2062) - Updated GET `v1/production-locations` API endpoint to query production locations by claim status. Introduced `claimed_at` response field which is taken from `updated_at` column in the `api_facilityclaim` table. Added these query parameters:
    * `claim_status` - filter by the claim status (`claimed`, `unclaimed`, `pending`).
    * `claimed_at_gt` - starting date to filter by production location claim timestamp.
    * `claimed_at_lt` - ending date to filter by production location claim timestamp.

### Architecture/Environment changes
* [OSDEV-2083](https://opensupplyhub.atlassian.net/browse/OSDEV-2083) - The following updates were made:
    * Updated Python version from `3.7` to `3.8` to support higher OpenSearch client version with necessary features.
    * Added system dependencies: `libmemcached-dev`, `zlib1g-dev` to support building C-based packages like `pylibmc`.
    * Package `pytz` upgraded from `2018.7` → `2023.3` to include up-to-date and stable timezone data.
    * Package `requests` upgraded from `2.31.0` → `2.32.4` for improved security and compatibility.
    * Package `opensearch-py` upgraded from `2.5.0` → `2.8.0` to enable hybrid search.

### What's new
* [OSDEV-2084](https://opensupplyhub.atlassian.net/browse/OSDEV-2084) - Implemented front-end logic to display the "Beta Self Service Upload" button on the Upload Multiple Locations page when the `enable_dromo_uploading` feature flag is returned as true from the backend.
* [OSDEV-2082](https://opensupplyhub.atlassian.net/browse/OSDEV-2082) - Replaced `Resources` with `Pricing` in the platform header globally. Moved the `Resources` content under the `How it works` category for better organization.
* [OSDEV-2125](https://opensupplyhub.atlassian.net/browse/OSDEV-2125) - Changed the copy on the Dromo Self Service button. Included lead-in copy above the Dromo Self Service button stating.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
* Run `[Release] Deploy` pipeline for the target environment with the flag `Clear the custom OpenSearch indexes and templates` set to true - to update the index mapping for the `production-locations` index after adding the new field `claimed_at`.


## Release 2.9.1

## Introduction
* Product name: Open Supply Hub
* Release date: July 30, 2025

### Bugfix
* [OSDEV-2126](https://opensupplyhub.atlassian.net/browse/OSDEV-2126) - Updated Stripe webhook to handle checkouts for all products without returning errors to Stripe.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 2.9.0

## Introduction
* Product name: Open Supply Hub
* Release date: July 26, 2025

### Code/API changes
* [Follow-up][OSDEV-2079](https://opensupplyhub.atlassian.net/browse/OSDEV-2079) - Created comprehensive test coverage for the logic that controls the display of download limit lead-in copy on the main location search page (/facilities). The implementation includes:
    * Tests that verify the `DownloadLimitInfo` component is only shown to logged-in users when search results exceed their download limit.
    * Tests that ensure the component is properly hidden for anonymous users, in embed mode, when the `private_instance` flag is active, or when facilities count is within the user's allowed download limit.
    * Tests for the `DownloadLimitInfo` component to ensure it renders correct text content and link attributes for informing users about download limits and purchasing additional downloads.
    * Refactored the filter sidebar header into a separate `FilterSidebarHeader` component to improve code organization and maintainability.
* [OSDEV-2036](https://opensupplyhub.atlassian.net/browse/OSDEV-2036) - Connected DarkVisitors trackers to the Open Supply Hub site. Both "client analytics" (for JavaScript-capable sessions, including browser-based AI agents) and "server analytics" (for bots that don’t execute JavaScript) were enabled.

### Architecture/Environment changes
* [OSDEV-2123](https://opensupplyhub.atlassian.net/browse/OSDEV-2123) - Updated VPN EC2 instance configuration to use a specific Amazon Linux 2023 AMI (`ami-0940c95b23a1f7cac`) instead of dynamically selecting the most recent AMI. This change ensures consistent AMI usage across deployments and prevents unnecessary reboots of the VPN server that could result in loss of VPN access through WireGuard.

### What's new
* [OSDEV-1881](https://opensupplyhub.atlassian.net/browse/OSDEV-1881) - Implemented automated email notifications for registered users in three scenarios: when nearing the 5,000-record annual download limit, upon reaching that limit, and after exhausting all purchased downloads.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 2.8.0

## Introduction
* Product name: Open Supply Hub
* Release date: July 12, 2025

### Database changes

#### Migrations
* 0172_add_facility_download_limit - This migration introduces the `api_facilitydownloadlimit` table for the `FacilityDownloadLimit` model to collect facility downloads data for a user.
* 0173_create_download_location_success_payment_table - This migration introduces a new `DownloadLocationPayment` model in the `api` app. This model stores information about successful payments made for purchasing of additional records for downloading production locations data.
* 0174_create_private_instance_switch - This migration introduces a new `PRIVATE_INSTANCE` feature flag that allowed to downloads unlimited amount of records but only 10,000 records or less per action.
* 0175_increase_path_max_length.py - The migration increases `max_length` for the `path` field in the `DownloadLog` model.

#### Schema changes
* [OSDEV-1865](https://opensupplyhub.atlassian.net/browse/OSDEV-1865) - The `FacilityDownloadLimit` model has been created. This model includes such fields: id, user_id, updated_at, free_download_records, paid_download_records, purchase_date.
* [OSDEV-1919](https://opensupplyhub.atlassian.net/browse/OSDEV-1919) - Added a new `api_downloadlocationpayment` table with the following fields:
    * `id`: Auto-incrementing primary key
    * `stripe_session_id`: `CharField`, unique - stores Stripe checkout session ID
    * `payment_id`: `CharField`, unique - stores Stripe payment identifier
    * `amount_subtotal`: `IntegerField` - stores subtotal amount in cents
    * `amount_total`: `IntegerField` - stores total amount in cents
    * `discounts`: `JSONField` - optional, stores list of discount objects (with `coupon` and `promotion_code`)
    * `created_at`: `DateTimeField` - indexed timestamp of when the record was created
    * `user`: `ForeignKey` to `User` model - references the user who made the payment

### Code/API changes
* [OSDEV-1919](https://opensupplyhub.atlassian.net/browse/OSDEV-1919) - Added the following endpoints to support Stripe payments for downloading additional production location records:
    * `POST api/v1/download-locations-checkout-session/` - Creates a Stripe Checkout session for purchasing additional download records.
    * `POST api/v1/download-locations-checkout-webhook/`- Handles Stripe webhook events for successful payments.

### Bugfix
* Removed the unnecessary duplicate assignment of the `origin_source` field for `Contributor`, `ExtendedField`, `Facility`, `FacilityActivityReport`, `FacilityAlias`, `FacilityClaim`, `FacilityList`, `FacilityListItem`, `FacilityMatch`, `Source`, `FacilityLocation`, and `User` via the custom `default_origin_source` Django management command — and removed the command itself. The `origin_source` field will be set by Django fixtures when deploying the local environment via the `start_local_dev` script and during test runs, which include executing the `start_code_quality_dev` bash script. For models like `FacilityListItem`, `ExtendedField`, and others, it will also be set during list processing triggered by the `reset_database` custom Django management command in the `start_local_dev` and `start_code_quality_dev` bash scripts.
* [OSDEV-2032](https://opensupplyhub.atlassian.net/browse/OSDEV-2032) - The following bugs have been fixed as part of this ticket:
    * Fixed the incorrect indexing of the location type in the production locations OpenSearch index. Previously, it was incorrectly taking the processing type value as the location type — using the fourth item in the `matched_values` array instead of the third, which contains the location type. Also, updated the Logstash filters for both processing type and location type to return only unique values and write them to the production locations OpenSearch index.
    * Adjusted the post-submit popup. Instead of displaying the cleaned and transformed data from ContriCleaner, we now show only the raw input submitted by the user.
* [OSDEV-1913](https://opensupplyhub.atlassian.net/browse/OSDEV-1913) - The `max_length` for the `path` field in the `DownloadLog` model has been increased from 2083 to 4096 to fix the too long value error.
* [OSDEV-2107](https://opensupplyhub.atlassian.net/browse/OSDEV-2107) - Fixed an issue where navigating back from the Stripe Checkout page using the browser’s back button caused the search button to repeatedly redirect to Stripe Checkout.

### What's new
* [OSDEV-2023](https://opensupplyhub.atlassian.net/browse/OSDEV-2023) - The `Recruitment Agency` has been added to facility type and processing type. So a user can filter production locations on the `/facilities` page, can add this type on the `/contribute/single-location/info/` and `/claimed/:id/` pages.
* [OSDEV-1865](https://opensupplyhub.atlassian.net/browse/OSDEV-1865) - 5000 facility records for download annually have been added for a registered free user.
* [OSDEV-1879](https://opensupplyhub.atlassian.net/browse/OSDEV-1879) - Added Stripe-powered upgrade workflow allowing registered users to purchase additional 10,000 record download packages.
* [OSDEV-1868](https://opensupplyhub.atlassian.net/browse/OSDEV-1868) - The tooltip for the limit data download buttons has been updated regarding scenarios: a user has available downloads, out of downloads or within limit, but search results exceed available downloads.
* [OSDEV-2055](https://opensupplyhub.atlassian.net/browse/OSDEV-2055) - Added the following:
    * Updated implementation for private_instance flag to allow 10k records instead of 5k records per download.
    * Added logic to skip download limit check for Embeded Map requests.
    * Updated the UI part of Embeded Map to properly allow and show 10k records limitation per download.
    * Update button text from Upgrade to Download to Purchase More Downloads.
    * Redirected the user back to the last OS Hub url after completing Stripe Checkout.
* [OSDEV-2079](https://opensupplyhub.atlassian.net/browse/OSDEV-2079) - Introduced lead-in copy to notify only logged-in users about how the download limit works on the main location search page (/facilities) for non-private instances and in non-embedded mode of the platform.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
* Run `[Release] Deploy` pipeline for the target environment with the flag `Clear the custom OpenSearch indexes and templates` set to true - to update the index mapping for the `production-locations` index after changing the Logstash filters for the `location_type` and `processing_type` fields.


## Release 2.7.0

## Introduction
* Product name: Open Supply Hub
* Release date: June 28, 2025

### Database changes

#### Migrations
* 0170_add_uuid_to_relevant_tables.py - A new `uuid` field was added to the following tables:
    * `api_contributor`
    * `api_extendedfield`
    * `api_facility`
    * `api_facilityactivityreport`
    * `api_facilityalias`
    * `api_facilityclaim`
    * `api_facilityindex`
    * `api_facilitylist`
    * `api_facilitylistitem`
    * `api_facilitylocation`
    * `api_facilitymatch`
    * `api_source`
    * `api_user`

    The field was automatically populated for existing records with default UUIDs.
    UUID defaults were defined at both the Django level (via default=uuid4) and at the database level to ensure consistency between ORM and direct DB operations.

* 0171_added_origin_source_field.py - A new `origin_source` field was added to the following tables:
    * `api_contributor`
    * `api_extendedfield`
    * `api_facility`
    * `api_facilityactivityreport`
    * `api_facilityalias`
    * `api_facilityclaim`
    * `api_facilityindex`
    * `api_facilitylist`
    * `api_facilitylistitem`
    * `api_facilitylocation`
    * `api_facilitymatch`
    * `api_source`
    * `api_user`

    Existing records were automatically populated with the default value `os_hub`.
    New records will have the origin_source field set via the `INSTANCE_SOURCE` environment variable using triggers.

#### Schema changes
* [OSDEV-2018](https://opensupplyhub.atlassian.net/browse/OSDEV-2018) - A new `uuid` column (type UUID) was added to the following tables:
    * `api_contributor`
    * `api_extendedfield`
    * `api_facility`
    * `api_facilityactivityreport`
    * `api_facilityalias`
    * `api_facilityclaim`
    * `api_facilityindex`
    * `api_facilitylist`
    * `api_facilitylistitem`
    * `api_facilitylocation`
    * `api_facilitymatch`
    * `api_source`
    * `api_user`

    The `uuid` column was set as non-nullable and populated with default UUID values using both Django model defaults and database-level defaults.

* [OSDEV-2019](https://opensupplyhub.atlassian.net/browse/OSDEV-2019) - A new `origin_source` column was added to the following tables:
    * `api_contributor`
    * `api_extendedfield`
    * `api_facility`
    * `api_facilityactivityreport`
    * `api_facilityalias`
    * `api_facilityclaim`
    * `api_facilityindex`
    * `api_facilitylist`
    * `api_facilitylistitem`
    * `api_facilitylocation`
    * `api_facilitymatch`
    * `api_source`
    * `api_user`

    The `origin_source` column was made nullable and populated with string values using both Django and SQLAlchemy models, as well as at the database level.
    SQL `BEFORE INSERT` triggers were introduced for the relevant tables.
    A new SQL function, `set_origin_source`, was added to support the triggers and handle updates to the `origin_source` column.

### Architecture/Environment changes
* [OSDEV-1951](https://opensupplyhub.atlassian.net/browse/OSDEV-1951) - Added support for specifying a contributor email in the `direct_data_load` command. This allows users to provide an email address for the contributor when loading data, and automatically creates the contributor if it does not exist. The separate compute environment for this command has been removed, it now needs to run in the default environment.
* The RDS instance type for the Test environment has been upgraded to `db.t3.2xlarge` to handle search requests across over 1.2 million production locations now present in the database.
* Updated the `RELEASE-PROTOCOL.md` file to include information about deployment to external environments such as RBA. Also consolidated environment naming to use capitalized format, and corrected spelling mistakes and formatting issues.
* Updated the `ENVIRONMENTS.md` file to bring it up to date with the latest state of the core environments.

### Bugfix
* [OSDEV-2033](https://opensupplyhub.atlassian.net/browse/OSDEV-2033) - Added support for the `slop` parameter in `multi_match` queries when using strings longer than 50 symbols or 12 tokens in GET `v1/production-locations?query=` endpoint.
* [OSDEV-1951](https://opensupplyhub.atlassian.net/browse/OSDEV-1951) - Fixed an issue where the `direct_data_load` command was not able to reach the OpenSearch cluster.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 2.6.0

## Introduction
* Product name: Open Supply Hub
* Release date: June 14, 2025

### Architecture/Environment changes
* [OSDEV-1925](https://opensupplyhub.atlassian.net/browse/OSDEV-1925) - This PR disables the automatic execution of the `Deploy to AWS` pipeline on `releases/*` branch creation via the `[Release] Init` pipeline, while retaining automatic execution on push events to the same branch.
* [OSDEV-2035](https://opensupplyhub.atlassian.net/browse/OSDEV-2035) - Added IPv6 rules for ip whitelist and denylist.
* [OSDEV-1951](https://opensupplyhub.atlassian.net/browse/OSDEV-1951) - Added a new `direct_data_load` command and related infrastructure to support loading data directly from a Google Sheet into the platform.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 2.5.0

## Introduction
* Product name: Open Supply Hub
* Release date: May 31, 2025

### Code/API changes
* [OSDEV-2017](https://opensupplyhub.atlassian.net/browse/OSDEV-2017) - CSRF (Cross-Site Request Forgery) protection has been disabled across the application. CSRF middleware has been removed from the request pipeline. All affected endpoints are now accessible without requiring CSRF tokens.

### Architecture/Environment changes
* [OSDEV-1992](https://opensupplyhub.atlassian.net/browse/OSDEV-1992) - Provisioned a dedicated EC2 instance to host WireGuard VPN service, enabling authorized users to bypass AWS WAF when accessing the RBA instance.

### Bugfix
* [OSDEV-1882](https://opensupplyhub.atlassian.net/browse/OSDEV-1882) - Fixed an issue where the scroll position was not resetting to the top when navigating to the `Upload` page related to the list upload functionality.
* Updated the `Deploy to AWS` GitHub workflow to rely on the required `deploy-env` input instead of inferring the `environment` from the tag name. Previously, this approach was necessary because the `[Release] Deploy` workflow did not trigger `Deploy to AWS` via the API with the specified `environment` - it only created a tag that triggered the workflow automatically. With the latest changes, the `environment` is now explicitly passed in the `[Release] Deploy` workflow. It has also been confirmed that no branch or input combination can result in an undefined `environment`. As a result, the fallback to `None` for the `environment` value was removed from the `Deploy to AWS` workflow.
* [OSDEV-1981](https://opensupplyhub.atlassian.net/browse/OSDEV-1981) - Fixed an issue where the `updated_at` field in the `api_facility` table was not modified when related dependency data changed, resulting in outdated or invalid data being stored in `OpenSearch`.
* [OSDEV-1939](https://opensupplyhub.atlassian.net/browse/OSDEV-1939) - Disable the submit button during SLC contribution submission or update to prevent duplicate requests. Implemented a basic throttle class `DuplicateThrottle` to prevent duplicate data for `POST` and `PATCH` requests on the `production-location` endpoints.

### What's new
* [OSDEV-1998](https://opensupplyhub.atlassian.net/browse/OSDEV-1998) - The following changes were made:
    * Added an additional "Data Cleaning Service" subheader to the "How It Works" > "Premium Features" section.
    * Updated the list of supported languages/countries under the "globe" icon (added support for Chinese and changed the order).
    * Removed the Twitter icon from the social media icons/links in the footer.
* [OSDEV-1122](https://opensupplyhub.atlassian.net/browse/OSDEV-1122) - The following changes were made:
    * Updated the behavior of the `Suggest an Edit` button on production location profile pages. The button now opens the Production Location Information page of the SLC workflow in a new tab, allowing users to suggest edits without having to re-search for the facility.
    * Fixed redirection for unauthenticated users. If a user is not logged in and clicks `Suggest an Edit` button they are now redirected to the correct workflow step after logging in, instead of being taken to the home page. This fix applies to all steps within the Contribute workflow.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 2.4.0

## Introduction
* Product name: Open Supply Hub
* Release date: May 17, 2025

### Code/API changes
* [OSDEV-1952](https://opensupplyhub.atlassian.net/browse/OSDEV-1952) - Added support for including `parent_company_os_id` when creating or updating a production location. This field can now be submitted via the API (`POST /api/facilities/`, `POST /api/v1/production-locations/`, `PATCH /api/v1/production-locations/{os_id}/`) or through list uploads. The `parent_company_os_id` values are stored as standalone fields in the `api_extendedfields` table.

### Architecture/Environment changes
* [OSDEV-1960](https://opensupplyhub.atlassian.net/browse/OSDEV-1960) - Disabled deletion protection and final snapshot creation for the RDS instance when it is deleted in the pre-prod environment.
* [OSDEV-1949](https://opensupplyhub.atlassian.net/browse/OSDEV-1949) - Attached whitelist rules and deny rules and infrastructure changes:
    - Bump Terraform version from 1.4.0 to 1.5.0
    - Made `waf_enabled` terraform flag variable.
    - Enabled AWS WAF for all environments, including RBA.
    - Created a separate job `detach-waf-if-needed` in Deploy to AWS action. This is needed to prevent Terraform race condition when it tries to delete the AWS WAF before AWS has fully detached it from the CloudFront distribution, even though `web_acl_id` is set to`null`.
    - Applied validation in the `init-and-plan` action if `ip_denylist` and `ip_whitelist` are present. Only whitelist or denylist should be defined per environment.
* [OSDEV-1746](https://opensupplyhub.atlassian.net/browse/OSDEV-1746) - Implemented auto-scaling to dynamically adjust the Django instance count based on load metrics for cost-efficient resource utilization and high availability.
* The subdomain `a.os-hub.net` was removed from the CORS_ALLOWED_ORIGIN_REGEXES list in the Django application. This change was made because the subdomain was deleted from AWS Route 53 and is no longer in use.
* [OSDEV-1947](https://opensupplyhub.atlassian.net/browse/OSDEV-1947) - The following changes have been made:
    * Introduced infrastructure changes to support deployment of the RBA environment. Included it in the CD pipelines in the same way as Production and Staging, which means the RBA environment can now be deployed via Git tags just like Production and Staging.
    * Created the `export_csv_enabled` infrastructure switch to disable the Amazon EventBridge scheduler for the CSV export job in the RBA environment, as exporting the database to CSV is not needed in that environment.

### Bugfix
* [OSDEV-1947](https://opensupplyhub.atlassian.net/browse/OSDEV-1947) - Fixed a bug related to an incorrect environment check in the FE app, which attempted to identify the local environment by comparing it with `development`. However, the environment had been renamed to `local` some time ago and was no longer passed as `development` from the BE during local development.

### What's new
* [OSDEV-1953](https://opensupplyhub.atlassian.net/browse/OSDEV-1953) - Implemented UI logic to display parent company OS ID fields as links on the production location profile page, directing to the corresponding production location pages in a new tab.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 2.3.0

## Introduction
* Product name: Open Supply Hub
* Release date: May 3, 2025

### Database changes

#### Migrations
* 0169_introduce_show_additional_identifiers_switch.py - This migration introduces a new switch called `show_additional_identifiers`, which will be used on the production location profile page to show or hide additional identifiers of the production location.

### Code/API changes
* [OSDEV-1926](https://opensupplyhub.atlassian.net/browse/OSDEV-1926) - Introduced support for submitting additional identifiers when uploading a new production location or modifying an existing one. Additional identifiers can now be added via the API (POST `api/facilities/`, POST `api/v1/production-locations/`, PATCH `api/v1/production-locations/{os_id}/`) or through list uploads. The system currently supports three types of identifiers: DUNS (Data Universal Numbering System), LEI (Legal Entity Identifier), and RBA Online ID. The provided identifiers are stored as standalone fields in the `api_extendedfields` table.
* [OSDEV-1927](https://opensupplyhub.atlassian.net/browse/OSDEV-1927) - Added additional identifiers (DUNS , RBA Online ID and LEI) to the GET `/v1/production-locations/` and GET `/v1/production-locations/{os_id}/` endpoints.
* [OSDEV-1892](https://opensupplyhub.atlassian.net/browse/OSDEV-1892) - Implemented access restrictions for the `GET /v1/moderation-events/` and `GET /v1/moderation-events/{moderation_id}` endpoints so that only the contribution owner or a moderator can access them. Updated the `Logstash` configuration for the `moderation-events` index to include the `contributor_email` field when sending data to `OpenSearch`.

### Architecture/Environment changes
* [OSDEV-1935](https://opensupplyhub.atlassian.net/browse/OSDEV-1935) - Added terraform module for creating IAM roles in production and test AWS accounts to enable integration with Vanta auditor.
* [OSDEV-1895](https://opensupplyhub.atlassian.net/browse/OSDEV-1895) - Updated the rules to send the `csrftoken` cookie with the `HttpOnly` flag to the user. Implemented logic to retrieve the `csrftoken` upon user login and save it to `localStorage`. Added functionality to set the `csrftoken` from `localStorage` in Axios headers.

### Bugfix
* [OSDEV-1943](https://opensupplyhub.atlassian.net/browse/OSDEV-1943) - Fixed flickering behavior when opening the SLC form to contribute to an existing production location by marking fields as touched if they match the fetched data, ensuring smoother UI during re-renders.
* [OSDEV-1930](https://opensupplyhub.atlassian.net/browse/OSDEV-1930) - Updated the styles of primary and secondary text in the data points UI and the location details contributor drawer on the location profile page, as well as the hash in the React error boundary component, to prevent overflow on the page or within its field location. Replaced the deprecated `word-wrap` CSS property with the supported `overflow-wrap` CSS property.
* [OSDEV-1914](https://opensupplyhub.atlassian.net/browse/OSDEV-1914) - The following changes have been made:
    * Fixed an issue with fuzzy search on fields containing long text. Replaced the `match` query with `match_phrase` (with a configurable `slop` parameter) for such cases to improve accuracy for the GET `/api/v1/production-locations/` endpoint.
    * Replaced regular text with a toast component to display server errors when fetching potential matches on the Contribution Record page of the Moderation queue dashboard.
* [OSDEV-1886](https://opensupplyhub.atlassian.net/browse/OSDEV-1886)
    * Fixed the script to run within the Destroy Environment GitHub workflow to delete the Lambda@Edge functions before destroying the infrastructure.
    * Implemented prevention of forced script termination during the deletion of Lambda@Edge functions. The exit code is now managed internally, ensuring proper handling without abrupt script termination.

### What's new
* [OSDEV-1930](https://opensupplyhub.atlassian.net/browse/OSDEV-1930) - Implemented front-end logic to display additional identifiers such as RBA, LEI, and DUNS IDs as data points on the production location profile page, once the `show_additional_identifiers` feature flag is returned with a true value from the backend.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
* Run `[Release] Deploy` pipeline for the target environment with the flag `Clear the custom OpenSearch indexes and templates` set to true - to update the index mapping for the `production-locations` index after adding the new fields `rba_id`, `duns_id`, `lei_id` and for the `moderation-events` index after adding the new field `contributor_email`.


## Release 2.2.1

## Introduction
* Product name: Open Supply Hub
* Release date: April 25, 2025

### Database changes

#### Migrations
* 0168_introduce_a_switch_to_block_location_downloads.py - This migration introduces a new switch called `block_location_downloads`, which will be used to block the usage of the `api/facilities-downloads/` GET endpoint when necessary.

### Code/API changes
* [OSDEV-1961](https://opensupplyhub.atlassian.net/browse/OSDEV-1961) - Implemented logic to utilize the `block_location_downloads` switch. When enabled, it restricts access to the `api/facilities-downloads/` GET endpoint to prevent bulk downloads.

### Architecture/Environment changes
* [OSDEV-1961](https://opensupplyhub.atlassian.net/browse/OSDEV-1961) - Enabled IP address logging for the Django ECS task.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 2.2.0

## Introduction
* Product name: Open Supply Hub
* Release date: April 19, 2025

### Code/API changes
* [OSDEV-1894](https://opensupplyhub.atlassian.net/browse/OSDEV-1894) - Enabled `Secure` attribute of csrf token and session id.
* [OSDEV-1201](https://opensupplyhub.atlassian.net/browse/OSDEV-1201) - Added support of `geo_polygon` parameter for GET `v1/production-locations` endpoint.

### Architecture/Environment changes
* [OSDEV-1896](https://opensupplyhub.atlassian.net/browse/OSDEV-1896) - The session cookie is limited to 24 hours. After this period, the user session expires, and the user needs to log in again.
* [OSDEV-1897](https://opensupplyhub.atlassian.net/browse/OSDEV-1897) - A Lambda@Edge function was added to dynamically set the following response headers on the CloudFront side, depending on whether embed mode is active:
    * `X-Frame-Options: DENY`
    * `Content-Security-Policy: frame-ancestors 'none'`

### Bugfix
* [OSDEV-1893](https://opensupplyhub.atlassian.net/browse/OSDEV-1893) - Prevented sending a claim request to `/api/facilities/{os_id}/claim/` for facilities that are pending or approved. Added BE validators to handle incoming claim data.
* [OSDEV-1933](https://opensupplyhub.atlassian.net/browse/OSDEV-1933) - Fixed typo errors in the resource names of the OpenSupplyHubTest-AnonymizedDatabaseDump cluster.

### What's new
* [OSDEV-1706](https://opensupplyhub.atlassian.net/browse/OSDEV-1706) - Implemented backend error handling for SLC form submission and created the UI to display post-submit errors in a user-friendly way. Aligned SLC form validation with backend rules to ensure maximum consistency.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 2.1.0

## Introduction
* Product name: Open Supply Hub
* Release date: April 5, 2025

### Architecture/Environment changes
* [OSDEV-1899](https://opensupplyhub.atlassian.net/browse/OSDEV-1899) - Switched from using the `latest` tags to static versions for both `bitnami/kafka` and `bitnami/zookeeper`, which resolved compatibility issues during local & CI setup. Using pinned versions ensures stability and prevents unexpected behavior from upstream image changes.

### Bugfix
* [OSDEV-1747](https://opensupplyhub.atlassian.net/browse/OSDEV-1747) - The pages `My Claimed Facilities`, `Claimed Facility Details`, `My Lists`, and `My Lists/id` are now accessible only to authorized users. Additionally, styles have been refactored, an `InputSelect` component has been moved to the separate file, and input styling on the `Claimed Facility Details` page has been fixed.
* [OSDEV-1886](https://opensupplyhub.atlassian.net/browse/OSDEV-1886) - Created the script to run within the Destroy Environment GitHub workflow to delete the Lambda@Edge function before destroying the infrastructure. This ensures that Terraform can remove the infrastructure without encountering errors related to deleting a replicated function.
* [OSDEV-1830](https://opensupplyhub.atlassian.net/browse/OSDEV-1830) - Updated implementation for `Production Location Info` page to input any values for `Location Type` and `Processing Type`, except when the sector is `Apparel` — in that case, enforce taxonomy filters.
* [OSDEV-1861](https://opensupplyhub.atlassian.net/browse/OSDEV-1861) - On the `My Claimed Facilities` page, the help text font size was increased to `21px`, and the margin for the `FIND MY PRODUCTION LOCATION` button was increased to `16px` to improve readability.
* [OSDEV-1904](https://opensupplyhub.atlassian.net/browse/OSDEV-1904) - The `step-by step` instructions link on the List upload page has been updated to `/resources/preparing-data`.

### What's new
* [OSDEV-1842](https://opensupplyhub.atlassian.net/browse/OSDEV-1842) - Removed the pre-filled information in the `Additional Information` section of the SLC `ProductionLocationInfo` page.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 2.0.0

## Introduction
* Product name: Open Supply Hub
* Release date: March 22, 2025

### Database changes

#### Migrations
* 0167_add_moderationevent_action_reason_text_fields.py - This migration adds new fields `action_reason_text_cleaned` and  `action_reason_text_raw` to the existing table `api_moderationevent`.

#### Schema changes
* [OSDEV-1782](https://opensupplyhub.atlassian.net/browse/OSDEV-1782) - Added new fields `action_reason_text_cleaned` and `action_reason_text_raw` to the `api_moderationevent` table to store text messages received when a moderator takes an action on a moderation event.

### Code/API changes
* [OSDEV-1782](https://opensupplyhub.atlassian.net/browse/OSDEV-1782) - Added additional validation for the fields `action_reason_text_cleaned` and `action_reason_text_raw` when using the `PATCH api/v1/moderation-events/{moderation_id}` endpoint. These fields are required in the request body when the status field is set to 'REJECTED'. The minimum length for the values of these fields is 30 characters.
Also was added sanitization on the server side by using the `Django-Bleach` library for the HTML content that is stored in the `action_reason_text_raw` field. The bleach filter was applied to the `action_reason_text_raw` value in the `slc_contribution_rejected_body.html` template.

### Architecture/Environment changes
* [OSDEV-1832](https://opensupplyhub.atlassian.net/browse/OSDEV-1832) - Increased the memory allocation for the `DedupeHub` container from `12GB` to `16GB` in terraform deployment configuration to address memory overload issues during facility reindexing for `Production` & `Pre-Production` environments.
* [OSDEV-899](https://opensupplyhub.atlassian.net/browse/OSDEV-899) - Splitted the Django container into two components: FE (React) and BE (Django). Requests to the frontend (React) will be processed by the CDN (CloudFront), while requests to the API will be redirected to the Django container. This approach will allow for more efficient use of ECS cluster computing resources and improve frontend performance.

  The following endpoints will be redirected to the Django container:
  * tile/*
  * api/*
  * /api-auth/*
  * /api-token-auth/*
  * /api-feature-flags/*
  * /web/environment.js
  * /admin/*
  * /health-check/*
  * /rest-auth/*
  * /user-login/*
  * /user-logout/*
  * /user-signup/*
  * /user-profile/*
  * /user-api-info/*
  * /admin
  * /static/admin/*
  * /static/django_extensions/*
  * /static/drf-yasg/*
  * /static/gis/*
  * /static/rest_framework/*
  * /static/static/*
  * /static/staticfiles.json

  All other traffic will be redirected to the React application.

### Bugfix
* [OSDEV-1806](https://opensupplyhub.atlassian.net/browse/OSDEV-1806) - Refactored the Parent Company field validation. The field is now validated as a regular character field.
* [OSDEV-1787](https://opensupplyhub.atlassian.net/browse/OSDEV-1787) - The tooltip messages for the Claim button have been removed for all statuses of moderation events on the `Contribution Record` page and changed according to the design on `Thanks for adding data for this production location` pop-up. Changed tooltip text for pending badge if existing production location has pending claim status or has been claimed already.
* [OSDEV-1789](https://opensupplyhub.atlassian.net/browse/OSDEV-1789) - Fixed an issue where the scroll position was not resetting to the top when navigating through SLC workflow pages.
* [OSDEV-1795](https://opensupplyhub.atlassian.net/browse/OSDEV-1795) - Resolved database connection issue after PostgreSQL 16.3 upgrade by upgrading pg8000 module version.
* [OSDEV-1803](https://opensupplyhub.atlassian.net/browse/OSDEV-1803) - Updated text from `Facility Type` to `Location Type` and `Facility Name` to `Location Name` on the SLC `Thank You for Your Submission` page.
* [OSDEV-1769](https://opensupplyhub.atlassian.net/browse/OSDEV-1769) - Fixed the response for potential matches for POST `api/facilities/?create=true`: applied an array of potential matches instead of returning a single potential match.
* [OSDEV-1838](https://opensupplyhub.atlassian.net/browse/OSDEV-1838) - Fixed an issue where the router redirected to an unsupported page when the OS ID contained a forward slash. The fix was implemented by encoding the OS ID value using the `encodeURIComponent()` function before passing it as a URL parameter.
* [OSDEV-1840](https://opensupplyhub.atlassian.net/browse/OSDEV-1840) - Fixed the snapshot status checking procedure. This will prevent a crash when trying to restore a database from an inaccessible snapshot.
* [OSDEV-1831](https://opensupplyhub.atlassian.net/browse/OSDEV-1831) - Updated copies of tooltips on the “Thank you for adding data” pop-up. The texts vary depending on the claim status for a particular location.
* [OSDEV-1827](https://opensupplyhub.atlassian.net/browse/OSDEV-1827) - Fixed the condition logic for the email template when approving a contribution to an existing production location that has either been claimed or has a pending claim request.
* [OSDEV-1781](https://opensupplyhub.atlassian.net/browse/OSDEV-1781) - A clear error messages for the number of workers field have been added to the SLC form and Claimed Facility Details page.
* [OSDEV-1747](https://opensupplyhub.atlassian.net/browse/OSDEV-1747) - All SLC pages have been made accessible only to authorized users.

### What's new
* [OSDEV-1814](https://opensupplyhub.atlassian.net/browse/OSDEV-1814) - Added toggle switch button for production location info page to render additional data if necessary. If toggle switch button is inactive (default behavior), additional data won't be send to the server along with name, address and country.
* [OSDEV-1782](https://opensupplyhub.atlassian.net/browse/OSDEV-1782) - Added a confirmation dialog window that appears when a user tries to reject a moderation event. The dialog includes a WYSIWYG text editor where entering a message of at least 30 characters is required to confirm the rejection. If a user does not enter the required number of characters, the 'Reject' button is disabled, and a tooltip with a clear message appears when the mouse hovers over it.
* [OSDEV-1786](https://opensupplyhub.atlassian.net/browse/OSDEV-1786) - Linked "My Claimed Facilities" page to SLC if no claimed production locations found, changed search button text.
* [OSDEV-1607](https://opensupplyhub.atlassian.net/browse/OSDEV-1607) - Enabled SLC flow.
* [OSDEV-1864](https://opensupplyhub.atlassian.net/browse/OSDEV-1864) - Disabled the 'Submit/Update' button on the SLC Production Location Information page when the `disable_list_uploading` feature flag is active.
* [OSDEV-1867](https://opensupplyhub.atlassian.net/browse/OSDEV-1867) - Updated the 'Messy Data' link on the `Contribute` page and `List Upload` page to direct users to the `Data Cleaning Service splash` page instead of the old `Preparing Data` page.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 1.31.0

## Introduction
* Product name: Open Supply Hub
* Release date: March 8, 2025

### Bugfix
* [OSDEV-1777](https://opensupplyhub.atlassian.net/browse/OSDEV-1777) - A consistent URL style was established across all pages of the SLC workflow. After the changes, the URL begins from `/contribute/single-location/`.
* [OSDEV-1678](https://opensupplyhub.atlassian.net/browse/OSDEV-1678) - Added asterisks next to each required form field (Name, Address, and Country) on the "Production Location Information" page. Highlighted an empty field and displayed an error message if it loses focus.
* [OSDEV-1778](https://opensupplyhub.atlassian.net/browse/OSDEV-1778) - Fixed the validation for number of workers field in POST, PATCH production locations API. The min field must be less than or equal to the max field.

### What's new
* [OSDEV-1764](https://opensupplyhub.atlassian.net/browse/OSDEV-1764) - Added a new claiming email for the Moderation queue/SLC workflow, which is sent once a data moderator creates a new location based on the moderation event the customer submitted through the SLC workflow.
* [OSDEV-1721](https://opensupplyhub.atlassian.net/browse/OSDEV-1721) - Added new email templates for Moderation/SLC workflow:
    * Email #1 SLC additional contribution to existing production location - Pending moderation.
    * Email #2 SLC contribution - Moderation complete. APPROVED.
    * Email #3 SLC contribution - Moderation complete. REJECTED.
    * Email #4 SLC new production location contribution - Pending moderation.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 1.30.0

## Introduction
* Product name: Open Supply Hub
* Release date: March 01, 2025

### Database changes
* [OSDEV-1662](https://opensupplyhub.atlassian.net/browse/OSDEV-1662) - Added a new field, `action_perform_by`, to the `api_moderationevent` table so we can handle and store moderation actions user data.

#### Migrations
* 0166_add_moderationevent_action_perform_by.py - This migration added a new field, `action_perform_by`, to the existing table `api_moderationevent`.

### Code/API changes
* [OSDEV-1577](https://opensupplyhub.atlassian.net/browse/OSDEV-1577) - Added geo-bounding box query support to the GET `/api/v1/production-locations/` endpoint. To filter production locations whose geopoints fall within the bounding box, it is necessary to specify valid values for the parameters `geo_bounding_box[top]`, `geo_bounding_box[left]`, `geo_bounding_box[bottom]`, and `geo_bounding_box[right]`.

    The validation rules are as follows:
    * All coordinates of the geo-boundary box (top, left, bottom, right) must be provided.
    * All values must be integers.
    * The top and bottom coordinates must be between -90 and 90.
    * The left and right coordinates must be between -180 and 180.
    * The top must be greater than the bottom.
    * The right must be greater than the left.
* [OSDEV-1662](https://opensupplyhub.atlassian.net/browse/OSDEV-1662) - Updated Logstash mapping configuration to handle the new `action_perform_by` field for OpenSearch.
* [OSDEV-1748](https://opensupplyhub.atlassian.net/browse/OSDEV-1748) - Aligned SLC with current v1/production-locations validation. Removed validation for `number_of_workers` min >= max.

### Architecture/Environment changes
* [OSDEV-1515](https://opensupplyhub.atlassian.net/browse/OSDEV-1515) - Removed `rds_allow_major_version_upgrade` and `rds_apply_immediately` from the environment tfvars files (e.g., terraform-production.tfvars) to set them to `false` again, as the default values in `/deployment/terraform/variables.tf` are `false`. This is necessary to prevent unintended PostgreSQL major version upgrades since the target PostgreSQL 16.3 version has been reached.
* [OSDEV-1692](https://opensupplyhub.atlassian.net/browse/OSDEV-1692) - Update cache dependencies due to Ubuntu 20 image runner deprecation. See [link](https://github.blog/changelog/2024-12-05-notice-of-upcoming-releases-and-breaking-changes-for-github-actions/#actions-cache-v1-v2-and-actions-toolkit-cache-package-closing-down).
* [OSDEV-1580](https://opensupplyhub.atlassian.net/browse/OSDEV-1580) - The new architecture diagram of the OS Hub platform has been created in response to the penetration testing that will be conducted in February 2025. The diagram has been placed in the root of the `./doc/system_design/` folder, replacing the old diagrams that have been moved to the `./doc/system_design/archived/` folder as they are no longer valid. A new `./doc/system_design/README.md` file has also been created, with a reference to the new architecture/network diagram.
* [OSDEV-1785](https://opensupplyhub.atlassian.net/browse/OSDEV-1785) - Forked the aiokafka repository to the Open Supply Hub GitHub account, reverted to v0.8.0, and created a kafka-python-2.0.3 [branch](https://github.com/opensupplyhub/aiokafka/tree/kafka-python-2.0.3). Pinned kafka-python to v2.0.3 ([released](https://pypi.org/project/kafka-python/#history) on Feb 13, 2025) in the Dockerfile to install aiokafka from the forked repository and verified the local installation.

### Bugfix
* [OSDEV-1698](https://opensupplyhub.atlassian.net/browse/OSDEV-1698) - SLC: Refactored the "Submit Another Location" button link to direct users to the search-by-name-and-address form at /contribute/single-location?tab=name-address.
* [OSDEV-1700](https://opensupplyhub.atlassian.net/browse/OSDEV-1700) - SLC: Keep only one previous OS ID in the search result if it matches the search query.
* [OSDEV-1697](https://opensupplyhub.atlassian.net/browse/OSDEV-1697) - Added a redirect to the main page upon closing the SLC modal window to prevent the creation of multiple moderation events.
* [OSDEV-1695](https://opensupplyhub.atlassian.net/browse/OSDEV-1695) - [SLC] Enabled the claim button for updated production locations when a moderation event has a pending status. Disabled claim button explicitly if production location has pending claim status.
* [OSDEV-1701](https://opensupplyhub.atlassian.net/browse/OSDEV-1701) - Refactored "Go Back" button in production location info page.
* [OSDEV-1672](https://opensupplyhub.atlassian.net/browse/OSDEV-1672) - SLC. Implement collecting contribution data page (FE) - All Multi-Selects on the page have been fixed. They resize based on the number of items selected.
* [OSDEV-1549](https://opensupplyhub.atlassian.net/browse/OSDEV-1549) - Added Django serialization check for all fields from the request body based on [the API specification](https://opensupplyhub.github.io/open-supply-hub-api-docs/) for POST and PATCH v1/production-locations endpoint, and appropriate errors return according to the request body schema in the API spec.
* [OSDEV-1696](https://opensupplyhub.atlassian.net/browse/OSDEV-1696) - Added loader on single production location fetch; added error handling; added cleanup hook to clear production location data on component unmount.
* [OSDEV-1653](https://opensupplyhub.atlassian.net/browse/OSDEV-1653) - Added asterisks next to each required form field (Name, Address, and Country) on the "Search by Name and Address" tab. Highlighted an empty field and displayed an error message if it loses focus. Added proper styles for the error messages.
* [OSDEV-1699](https://opensupplyhub.atlassian.net/browse/OSDEV-1699) - The scroll position has been fixed from the bottom to the top after navigating from the bottom of the `Search results` page (press the `Select` button) to `Product Location Information`.
* [OSDEV-1589](https://opensupplyhub.atlassian.net/browse/OSDEV-1589) - Fixed layout issue on new `contribute` page.
* [OSDEV-1739](https://opensupplyhub.atlassian.net/browse/OSDEV-1739) - Applied state cleanup on modal unmount to prevent the same dialog from appearing when clicking on a different production location.
* [OSDEV-1744](https://opensupplyhub.atlassian.net/browse/OSDEV-1744) - Fixed the issue where the text `by user ID:` appeared even when `user_id` was `null` in Contribution Record page.
* [OSDEV-1779](https://opensupplyhub.atlassian.net/browse/OSDEV-1779) - SLC. Made Parent Company field as regular text field and apply snake_case keys to standard keys (e.g. `location_type`, `number_of_workers`, `parent_company`, `processing_type` and `product_type`) in request payload from production location info page to conform API specs.
* [OSDEV-1745](https://opensupplyhub.atlassian.net/browse/OSDEV-1745) - The `Search by Name and Address` tab was defined as default on the Production Location Search page.

### What's new
* [OSDEV-1662](https://opensupplyhub.atlassian.net/browse/OSDEV-1662) - Added a new field, `action_perform_by`, to the moderation event. This data appears on the Contribution Record page when a moderator perform any actions like `APPROVED` or `REJECTED`.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
* Run `[Release] Deploy` pipeline for the target environment with the flag `Clear the custom OpenSearch indexes and templates` set to true - to update the index mapping for the `moderation-events` index after adding the new field `action_perform_by`. The `production-locations` will also be affected since it will clean all of our custom indexes and templates within the OpenSearch cluster.


## Release 1.29.0

## Introduction
* Product name: Open Supply Hub
* Release date: February 8, 2025

### Database changes
* [OSDEV-1515](https://opensupplyhub.atlassian.net/browse/OSDEV-1515) - Upgraded the PostgreSQL version from 13 to 16 for the database used in local development, DB anonymization, DB restore setup, and environments in the AWS cloud. Additionally, the pg_trgm extension has been upgraded to version 1.6 based on the available extension version for PostgreSQL 16.3 in AWS RDS. For more information, see [Extensions supported for RDS for PostgreSQL 16](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-extensions.html#postgresql-extensions-16x).
* [OSDEV-1558](https://opensupplyhub.atlassian.net/browse/OSDEV-1558) - Added a new field, `action_type`, to the `api_moderationevent` table so we can handle and store moderation actions.

#### Migrations
* 0163_refresh_pg_statistic_and_upgrade_postgres_extensions.py - Updated the SQL script within the migration that upgrades the DB extension versions to handle previously failure cases when a higher version is available for upgrade or when the extension is not installed. This is primarily useful for local development or DB resets in the Development environment, where migrations are applied from scratch, one by one. This fix will not negatively affect other environments, as the migration has already been applied and will not be reapplied. Additionally, the changes are backward compatible.
* 0164_refresh_pg_statistic_and_upgrade_postgres_extensions_after_db_upgrade_to_postgres_16.py - This migration refreshes the `pg_statistic` table after the upgrade to PostgreSQL 16 and upgrades the pg_trgm extension to version 1.6. The SQL script within the migration that upgrades the DB extension versions handles previously failure cases where a higher version is available for upgrade or where the extension is not installed.
* 0165_add_moderationevent_action_type.py - This migration added a new field, `action_type`, to the existing table `api_moderationevent`.

### Code/API changes
* [OSDEV-1581](https://opensupplyhub.atlassian.net/browse/OSDEV-1581) - Added support for Geohex grid aggregation to the GET `/api/v1/production-locations/` endpoint. To receive the Geohex grid aggregation list in the response, it is necessary to pass the `aggregation` parameter with a value of `geohex_grid` and optionally specify `geohex_grid_precision` with an integer between 0 and 15. If `geohex_grid_precision` is not defined, the default value of 5 will be used.
* [OSDEV-1558](https://opensupplyhub.atlassian.net/browse/OSDEV-1558) - Updated Logstash mapping configuration to handle the new `action_type` field for OpenSearch.

### Bugfix
* Some of the resources related to the Development AWS environment still have the `stg` prefix, which can be confusing since we also have a Staging environment with the same prefix. To clarify the resource names, including the database instance, the prefix has been updated from `stg` to `dev` for the development environment.

### What's new
* [OSDEV-1374](https://opensupplyhub.atlassian.net/browse/OSDEV-1374) - Implemented integration for the `Search results` page to show results of searching by name and address (`/contribute/production-location/search`):
    - Connected GET `v1/production-locations`.
    - Routing between pages `Production Location Search`,`Search returned no results`, `Production Location Information`, `Search results`, and `I don't see my Location` pop-up is configured.
    - Max result limit set to 100.
* [OSDEV-1365](https://opensupplyhub.atlassian.net/browse/OSDEV-1365) - SLC: Integrate collecting contribution data page.
* [OSDEV-1370](https://opensupplyhub.atlassian.net/browse/OSDEV-1370) - SLC: Connect Backend API submission with "Thank for Submitting" screen
    - Integrated `POST /v1/production-locations/` in `/contribute/production-location/info/` page.
    - Integrated `PATCH /v1/production-locations/` in `/contribute/production-location/{os_id}/info/` page.
    - Production location info page is now rendered using two routes: /contribute/production-location/info/ and /contribute/production-location/{os_id}/info/. First route for creating new production location, second is for updating existing one.
    - Implemented error popup on error response for `PATCH | POST /v1/production-locations/`.
    - Implemented error popup on error response for `GET /v1/moderation-events/{moderation_id}`.
    - Integrated "Thank for Submitting" modal dialog. When popup is appeared, path parameter `{moderation-id}` will be attached to `/contribute/production-location/{os_id}/info/` or `/contribute/production-location/info/`.
    - Implemented temporary saving of moderation events in local storage for a seamless user experience.
    - Created separate mobile and desktop layouts for "Thank for Submitting" modal dialog.
    - Created link to claim from "Thank for Submitting" modal dialog only if production location is available for claim and moderation event is not pending.
    - Implemented serializing and validation production location fields before passing to the "Thank for Submitting" modal dialog.
    - Refactored routing between search results page and production location info page. Search parameters are now stored in the Redux state, so the 'Go Back' button in production location info page will lead to the previous search.
* [OSDEV-1558](https://opensupplyhub.atlassian.net/browse/OSDEV-1558) - Added a new field, `action_type`, to the moderation event. This data appears on the Contribution Record page when a moderator creates a new location or matches it to an existing one.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
* Run `[Release] Deploy` pipeline for the target environment with the flag `Clear the custom OpenSearch indexes and templates` set to true - to update the index mapping for the `moderation-events` index after adding the new field `action_type`. The `production-locations` will also be affected since it will clean all of our custom indexes and templates within the OpenSearch cluster.
* This release will upgrade PostgreSQL from version 13 to version 16.
    * The upgrade will be performed automatically by Terrafrom and AWS, but some steps need to be completed **before** and **after** the upgrade. Please refer to [the Confluence article](https://opensupplyhub.atlassian.net/wiki/spaces/SD/pages/640155649/PostgreSQL+database+upgrade+from+version+13+to+version+16) for detailed instructions.
    * Steps to be completed before the upgrade are marked with the statement: "**This should be done before deploying the upgraded database.**". Post-upgrade tasks can be found under the [After the PostgreSQL major version upgrade](https://opensupplyhub.atlassian.net/wiki/spaces/SD/pages/640155649/PostgreSQL+database+upgrade+from+version+13+to+version+16#After-the-PostgreSQL-major-version-upgrade) section.
    * In case of an unsuccessful release along with the database upgrade, follow the instructions under the [Guide for rolling back the PostgreSQL major version upgrade](https://opensupplyhub.atlassian.net/wiki/spaces/SD/pages/640155649/PostgreSQL+database+upgrade+from+version+13+to+version+16#Guide-for-rolling-back-the-PostgreSQL-major-version-upgrade) section.


## Release 1.28.1

## Introduction
* Product name: Open Supply Hub
* Release date: January 31, 2025

### Bugfix
* [OSDEV-1626](https://opensupplyhub.atlassian.net/browse/OSDEV-1626) - Temporarily hid the new contribution page `Add Location Data` and re-enabled the old navigation to the `List Upload` page via the `/contribute` path.


## Release 1.28.0

## Introduction
* Product name: Open Supply Hub
* Release date: January 25, 2025

### Database changes
* [OSDEV-1514](https://opensupplyhub.atlassian.net/browse/OSDEV-1514) - Upgraded the PostgreSQL version from 12 to 13 for the database used in local development, DB anonymization, DB restore setup, and environments in the AWS cloud. Additionally, the postgis and pg_trgm extensions have been upgraded to versions 3.4.2 and 1.5, respectively, based on the available extension versions for PostgreSQL 13.15 in AWS RDS. For more information, see [Extensions supported for RDS for PostgreSQL 13](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-extensions.html#postgresql-extensions-13x). Allowed major version upgrades and activated the `apply immediately` flag to perform the PostgreSQL major version upgrade in AWS.

#### Migrations
* 0163_refresh_pg_statistic_and_upgrade_postgres_extensions.py - This migration refreshes the `pg_statistic` table after the upgrade to PostgreSQL 13 and upgrades the postgis and pg_trgm extensions to versions 3.4.2 and 1.5, respectively.

### Code/API changes
* [OSDEV-1514](https://opensupplyhub.atlassian.net/browse/OSDEV-1514) - Corrected spelling mistakes in the `src/anon-tools/do_dump.sh` file and in the name of the folder `database_anonymizer_sheduled_task`. Removed the unused `src/anon-tools/anon.sql` file and the redundant `src/anon-tools/initdb.sql` file. Removed commented-out code in the `src/anon-tools/Dockerfile.dump` and `deployment/terraform/database_anonymizer_scheduled_task/docker/database_anonymizer.py` files.
* [OSDEV-1523](https://opensupplyhub.atlassian.net/browse/OSDEV-1523) - Updated `export_csv.py` to enable uploading to Google Drive and implemented cursor-based pagination for the export.

### Architecture/Environment changes
* [OSDEV-1514](https://opensupplyhub.atlassian.net/browse/OSDEV-1514) - Introduced `rds_allow_major_version_upgrade` and `rds_apply_immediately` Terraform variables to enable or disable major version upgrades and the `apply immediately` flag, depending on the environment.
* [OSDEV-1523](https://opensupplyhub.atlassian.net/browse/OSDEV-1523) - Added a new batch job that triggers the export_csv.py command on the first day of each month to upload bulk data of production locations to Google Drive.

### What's new
* [OSDEV-40](https://opensupplyhub.atlassian.net/browse/OSDEV-40) - Created new page for `/contribute` to choose between multiple & single location upload. Replaced current multiple list upload to `/contribute/multiple-locations`. Changed `Upload Data` to `Add Data` text.
* [OSDEV-1117](https://opensupplyhub.atlassian.net/browse/OSDEV-1117) - Implemented integration of Contribution Record Page (`/dashboard/moderation-queue/contribution-record/{moderation_id}`):
    - Connected GET `api/v1/moderation-events/{moderation_id}/`.
    - Connected GET `api/v1/production-locations?name={productionLocationName}&country={countryCode}&address={address}` to get potential matches using OpenSearch engine.
    - Connected PATCH `/v1/moderation-events/{moderation_id}/` (for Reject button).
    - Connected POST `/v1/moderation-events/{moderation_id}/production-locations/` (for Create New Location button).
    - Connected PATCH `/v1/moderation-events/{moderation_id}/production-locations/{os_id}/` (for Confirm potential match button).
    - UI improvements:
        - Added a toast component to display notifications during moderation event updates.
        - Introduced a backdrop to prevent accidental clicks on other buttons during the update process.
    - Applied Django Signal for moderation-events OpenSearch index.
* [OSDEV-1524](https://opensupplyhub.atlassian.net/browse/OSDEV-1524) - Updated salutations in automated emails to ensure a consistent and professional experience of communication from OS Hub.
* [OSDEV-1129](https://opensupplyhub.atlassian.net/browse/OSDEV-1129) - The UI for the results page for name and address search was implemented. It includes the following screens:
    * Successful Search: If the search is successful, the results screen displays a list of production locations. Each item includes the following information about the production location: name, OS ID, address, and country name. Users can either select a specific production location or press the "I don’t see my Location" button, which triggers a confirmation dialog window.
    * Confirmation Dialog Window: In this window, users can confirm that no correct location was found using the provided search parameters. They can either proceed to create a new production location or return to the search.
    * Unsuccessful Search: If the search is unsuccessful, an explanation is provided along with two options: return to the search or add a new production location.
* [OSDEV-1579](https://opensupplyhub.atlassian.net/browse/OSDEV-1579) - Updated the API limit automated email to remove an outdated link referring to OAR and improve the languate for clarity. With this update the contributor will be informed of the correct process to follow if they have reached their API calls limit.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
* This release will upgrade PostgreSQL from version 12 to version 13.
    * The upgrade will be performed automatically by Terrafrom and AWS, but some steps need to be completed **before** and **after** the upgrade. Please refer to [the Confluence article](https://opensupplyhub.atlassian.net/wiki/spaces/SD/pages/620134402/PostgreSQL+database+upgrade+from+version+12+to+version+13) for detailed instructions.
    * Steps to be completed before the upgrade are marked with the statement: "**This should be done before deploying the upgraded database.**". Post-upgrade tasks can be found under the [After the PostgreSQL major version upgrade](https://opensupplyhub.atlassian.net/wiki/spaces/SD/pages/620134402/PostgreSQL+database+upgrade+from+version+12+to+version+13#After-the-PostgreSQL-major-version-upgrade) section.
    * In case of an unsuccessful release along with the database upgrade, follow the instructions under the [Guide for rolling back the PostgreSQL major version upgrade](https://opensupplyhub.atlassian.net/wiki/spaces/SD/pages/620134402/PostgreSQL+database+upgrade+from+version+12+to+version+13#Guide-for-rolling-back-the-PostgreSQL-major-version-upgrade) section.


## Release 1.27.0

## Introduction
* Product name: Open Supply Hub
* Release date: January 11, 2025

### Code/API changes
* [OSDEV-1409](https://opensupplyhub.atlassian.net/browse/OSDEV-1409) - Introduced a new PATCH `/api/v1/moderation-events/{moderation_id}/production-locations/{os_id}/` endpoint. This endpoint allows the creation of a new contribution for an existing production location based on the provided moderation event.
* [OSDEV-1336](https://opensupplyhub.atlassian.net/browse/OSDEV-1336) - Introduced a new PATCH `/api/v1/production-locations/{os_id}/` endpoint based on the API v1 specification. This endpoint allows the creation of a new moderation event for updating the production location with the given details. Basically, the endpoint can be used to contribute to an existing location.
* [OSDEV-1336](https://opensupplyhub.atlassian.net/browse/OSDEV-1336) - Dynamic mapping for the new fields in the `moderation-events` index has been disabled for those that don't have an explicit mapping defined. This change helps avoid indexing conflicts, such as when a field is initially indexed with one data type (e.g., long), but later an entry with a different data type for the same field is indexed, causing the entire entry to fail indexing. After this change, fields with an explicit mapping will be indexed, while other fields will not be indexed or searchable, but will still be displayed in the document.

### Architecture/Environment changes

### Bugfix
* [OSDEV-1492](https://opensupplyhub.atlassian.net/browse/OSDEV-1492) - Fixed an issue where invalid manually entered dates were not validated on the UI, resulting in API errors with message “The request query is invalid.” on `Moderation Queue` page. Invalid dates are now trimmed and properly handled.
* [OSDEV-1493](https://opensupplyhub.atlassian.net/browse/OSDEV-1493) - Fixed an issue where the backend sorts countries not by `name` but by their `alpha-2 codes` in `GET /api/v1/moderation-events/` endpoint.
* [OSDEV-1532](https://opensupplyhub.atlassian.net/browse/OSDEV-1532) - Fixed the date range picker on the `Moderation Queue` page. A Data Moderator can change the Before date even if an Error message is displayed.
* [OSDEV-1533](https://opensupplyhub.atlassian.net/browse/OSDEV-1533) - The presentation of the `Moderation Decision Date` in the `Moderation Queue` table has been corrected. If the "status_change_date" is missing in the object, it now displays as "N/A".
* [OSDEV-1196](https://opensupplyhub.atlassian.net/browse/OSDEV-1196) - The `?sort_by=contributors_desc` query parameter is only appended to URLs on the `/facilities` page and is excluded from all other pages. The error caused by the property type that occurred during local test execution has been resolved.
* [OSDEV-1397](https://opensupplyhub.atlassian.net/browse/OSDEV-1397) - GET `/api/parent-companies/` request has been removed from the Open Supply Hub page and ClaimFacility component. Parent Company Select is a regular input field that allows the creation of multiple parent company names for filter on this page.
* [OSDEV-1556](https://opensupplyhub.atlassian.net/browse/OSDEV-1556) - Fixed validation of `os_id` for PATCH `/api/v1/moderation-events/{moderation_id}/production-locations/{os_id}/` endpoint.
* [OSDEV-1563](https://opensupplyhub.atlassian.net/browse/OSDEV-1563) - Fixed updating of the moderation decision date after moderation event approval.

### What's new
* [OSDEV-1376](https://opensupplyhub.atlassian.net/browse/OSDEV-1376) - Updated automated emails for closure reports (report_result) to remove the term "Rejected" for an improved user experience. Added link to Closure Policy and instructions for submitting a Reopening Report to make the process easier to understand for users.
* [OSDEV-1383](https://opensupplyhub.atlassian.net/browse/OSDEV-1383) - Edited text of the automated email that notifies a contributor when one of their facilities has been claimed. The new text provides more information to the contributor to understand the claim process and how they can encourage more of their facilities to claim their profile.
* [OSDEV-1474](https://opensupplyhub.atlassian.net/browse/OSDEV-1474) - Added contributor type value to response of `/api/contributors/` endpoint.
* [OSDEV-1130](https://opensupplyhub.atlassian.net/browse/OSDEV-1130) A new page, `Production Location Information`, has been implemented. It includes the following inputs:
    * Required and pre-fillable fields:
        - Name
        - Address
        - Country
    * Additional information section: Fields for optional contributions from the owner or manager of the production location, including sector(s), product type(s), location type(s), processing type(s), number of workers, and parent company.
The page also features `Go Back` and `Submit` buttons for navigation and form submission.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
* Run `[Release] Deploy` pipeline for the target environment with the flag `Clear the custom OpenSearch indexes and templates` set to true - to refresh the index mappings for the `moderation-events` index after disabling dynamic mapping for the new fields that don't have an explicit mapping defined. The `production-locations` will also be affected since it will clean all of our custom indexes and templates within the OpenSearch cluster


## Release 1.26.0

## Introduction
* Product name: Open Supply Hub
* Release date: December 14, 2024

### Database changes

#### Migrations
* 0162_update_moderationevent_table_fields.py - This migration updates the ModerationEvent table and its constraints.

#### Schema changes
* [OSDEV-1158](https://opensupplyhub.atlassian.net/browse/OSDEV-1158) - The following updates to the ModerationEvent table have been made:
    1. Set `uuid` as the primary key.
    2. Make `geocode_result` field optional. It can be blank if lat and lng
    have been provided by user.
    3. Remove redundant `blank=False` and `null=False` constraints, as these are
    the default values for model fields in Django and do not need to be
    explicitly set.
    4. Make `contributor` field non-nullable, as the field should not be left
    empty. It is required to have information about the contributor.
    5. Allow `claim` field to be blank. This change reflects the fact that
    a moderation event may not always be related to a claim, so the field can
    be left empty.

### Code/API changes
* [OSDEV-1453](https://opensupplyhub.atlassian.net/browse/OSDEV-1453) - The `detail` keyword instead of `message` has been applied in error response objects for V1 endpoints.
* [OSDEV-1346](https://opensupplyhub.atlassian.net/browse/OSDEV-1346) - Disabled null values from the response of the OpenSearch. Disabled possible null `os_id`, `claim_id` and `source` from `PATCH /api/v1/moderation-events/{moderation_id}/` response.
* [OSDEV-1410](https://opensupplyhub.atlassian.net/browse/OSDEV-1410) - Introduced a new POST `/api/v1/moderation-events/{moderation_id}/production-locations/` endpoint
* [OSDEV-1449](https://opensupplyhub.atlassian.net/browse/OSDEV-1449) - **Breaking changes** to the following endpoints:
  - GET `v1/moderation-events/`
  - GET `v1/production-locations/`

  **Changes include:**
  - Refactored `sort_by` parameter to improve sorting functionality.
  - Split `search_after` parameter into `search_after_value` and `search_after_id` for better pagination control.

* [OSDEV-1158](https://opensupplyhub.atlassian.net/browse/OSDEV-1158) - The following features and improvements have been made:
    1. Introduced a new POST `/api/v1/production-locations/` endpoint based on the API v1 specification. This endpoint allows the creation of a new moderation event for the production location creation with the given details.
    2. Removed redundant redefinition of paths via the `as_view` method for all the v1 API endpoints since they are already defined via `DefaultRouter`.
* [OSDEV-1468](https://opensupplyhub.atlassian.net/browse/OSDEV-1468) - Limit the `page` parameter to `100` for the GET `/api/facilities/` endpoint. This will help prevent system downtimes, as larger pages (OFFSET) make it harder for the database to retrieve data, especially considering the large amount of data we have.

### Architecture/Environment changes
* [OSDEV-1170](https://opensupplyhub.atlassian.net/browse/OSDEV-1170) - Added the ability to automatically create a dump from the latest shared snapshot of the anonymized database from Production environment for use in the Test and Pre-Prod environments.
* In light of recent instances(on 12/03/2024 UTC and 12/04/2024 UTC) where the current RDS disk storage space limit was reached in Production, the RDS storage size has been increased to `256 GB` in the Production, Test, and Pre-prod environments to accommodate the processing of larger volumes of data. The configurations for the Test and Pre-prod environments have also been updated to maintain parity with the Production environment.
* Right-sized the resources for Django containers across all environments and the RDS instance in the Production and Preprod environments. This will result in a savings of approximately $2,481. The following changes have been made:
    - Production:
        - RDS instance type was changed from `db.m6in.8xlarge` to `db.m6in.4xlarge`.
        - ECS tasks for Django containers: the number was reduced from `12` to `10`, and memory was reduced from `8GB` to `4GB`.
    - Preprod:
        - RDS instance type was changed from `db.m6in.8xlarge` to `db.m6in.4xlarge`.
        - ECS tasks for Django containers: the number was reduced from `12` to `10`, and memory was reduced from `8GB` to `4GB`.
        - These changes were made to maintain parity with the Production environment, as it is a copy of that environment.
    - Staging:
        - ECS tasks for Django containers: memory was reduced from `8GB` to `2GB`.
    - Test:
        - ECS tasks for Django containers: memory was reduced from `8GB` to `4GB`.
    - Development:
        - ECS tasks for Django containers: memory was reduced from `8GB` to `1GB`, and CPU was reduced from `1 vCPU` to `0.5 vCPU`.

### Bugfix
* [OSDEV-1388](https://opensupplyhub.atlassian.net/browse/OSDEV-1388) - The waiter from boto3 cannot wait more than half an hour so we replaced it with our own.
* It was found that clearing OpenSearch indexes didn’t work properly because the templates weren’t cleared. After updating the index mappings within the index template files, the index template remained unchanged because only the indexes were deleted during deployment, not both the indexes and their templates. This caused conflicts and prevented developers' updates from being applied to the OpenSearch indexes.
This issue has been fixed by adding additional requests to delete the appropriate index templates to the `clear_opensearch.sh.tpl` script, which is triggered when clearing OpenSearch during deployment to any environment.
* [OSDEV-1482](https://opensupplyhub.atlassian.net/browse/OSDEV-1482) - The `GET api/v1/moderation-events/{moderation_id}` endpoint returns a single response instead of an array containing one item.
* [OSDEV-1511](https://opensupplyhub.atlassian.net/browse/OSDEV-1511) - Updated google maps api version to 3.57 for ReactLeafletGoogleLayer component (3.51 not supported).

### What's new
* [OSDEV-1132](https://opensupplyhub.atlassian.net/browse/OSDEV-1132) - Added FE for the "thanks for submitting" screen when user submits production location's data.
* [OSDEV-1373](https://opensupplyhub.atlassian.net/browse/OSDEV-1373) - The tab `Search by Name and Address.` on the Production Location Search screen has been implemented. There are three required properties (name, address, country). The "Search" button becomes clickable after filling out inputs, creates a link with parameters, and allows users to proceed to the results screen.
* [OSDEV-1175](https://opensupplyhub.atlassian.net/browse/OSDEV-1175) - New Moderation Queue Page was integrated with `GET api/v1/moderation-events/` endpoint that include pagination, sorting and filtering.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`
* Run `[Release] Deploy` pipeline for the target environment with the flag `Clear the custom OpenSearch indexes and templates` set to true - to refresh the index mappings for the `production-locations` and `moderation-events` indexes after fixing the process of clearing the custom OpenSearch indexes. It will clean all of our custom indexes and templates within the OpenSearch cluster.


## Release 1.25.0

## Introduction
* Product name: Open Supply Hub
* Release date: November 30, 2024

### Database changes

#### Migrations
* 0159_alter_status_of_moderation_events_table.py - This migration alters status of api_moderationevent table.
* 0160_allow_null_parsing_errors_in_facilitylist.py - This migration allows empty parsing_errors in api_facilitylist.
* 0161_create_disable_list_uploading_switch.py - This migration creates disable_list_uploading switch in the Django admin panel and record in the waffle_switch table.

#### Schema changes
* [OSDEV-1346](https://opensupplyhub.atlassian.net/browse/OSDEV-1346) - Alter status options for api_moderationevent table.
* [OSDEV-1411](https://opensupplyhub.atlassian.net/browse/OSDEV-1411) - Allows empty parsing_errors in api_facilitylist.

### Code/API changes
* [OSDEV-1346](https://opensupplyhub.atlassian.net/browse/OSDEV-1346) - Create GET request for `v1/moderation-events` endpoint.
* [OSDEV-1429](https://opensupplyhub.atlassian.net/browse/OSDEV-1429) - The list upload switcher has been created to disable the `Submit` button on the List Contribute page through the Switch page in the Django admin panel during the release process. Implemented a check on the list upload endpoint.
* [OSDEV-1332](https://opensupplyhub.atlassian.net/browse/OSDEV-1332) - Introduced new `PATCH api/v1/moderation-events/{moderation_id}` endpoint
to modify moderation event `status`.
* [OSDEV-1347](https://opensupplyhub.atlassian.net/browse/OSDEV-1347) - Create GET request for `v1/moderation-events/{moderation_id}` endpoint.
* Update `/v1/production-locations/{os_id}` endpoint to return a single object instead of multiple objects. Also, add unit tests for the `ProductionLocationsViewSet`.
* The RDS instance has been upgraded as follows: for `production` and `preprod`, it is now `db.m6in.8xlarge`, and for `test`, it has been upgraded to `db.t3.xlarge`.
* [OSDEV-1467](https://opensupplyhub.atlassian.net/browse/OSDEV-1467) - Implemented disabling endpoint `POST /api/facilities/` during the release process. It is raising an error message with status code 503.

### Architecture/Environment changes
* Increased the memory for the Dedupe Hub instance from 8GB to 12GB in the `production` and `pre-prod` environments to reduce the risk of container overload and minimize the need for reindexing in the future.

### Bugfix
* [OSDEV-1448](https://opensupplyhub.atlassian.net/browse/OSDEV-1448) - The map on the production location’s profile and the production location marker have been fixed. Improved the handling of SQL query parameters for better execution accuracy.
* [OSDEV-1411](https://opensupplyhub.atlassian.net/browse/OSDEV-1411) - Django Admin: Fixed an issue when updating the facility list with an empty array in the `parsing errors` field.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `reindex_database`


## Release 1.24.0

## Introduction
* Product name: Open Supply Hub
* Release date: November 16, 2024

### Code/API changes
* [OSDEV-1335](https://opensupplyhub.atlassian.net/browse/OSDEV-1335) - Explicitly set the number of shards and the number of replicas for the "production locations" and "moderation events" OpenSearch indexes. Based on the OpenSearch documentation, a storage size of 10–30 GB is preferred for workloads that prioritize low search latency. Additionally, having too many small shards can unnecessarily exhaust memory by storing excessive metadata. Currently, the "production locations" index utilizes 651.9 MB, including replicas, while the "moderation events" index is empty. This indicates that one shard and one replica should be sufficient for the "production locations" and "moderation events" indexes.
* Moved all the files related to the OpenSearch service to the existing `src/django/api/services/opensearch` folder within the `api` app of the Django application. This should make it easier to navigate through the files and clarify the location of all OpenSearch service-related files in one place within the `api` app in Django.

### Architecture/Environment changes
* The OpenSearch version has been increased to 2.15.
* [OSDEV-1335](https://opensupplyhub.atlassian.net/browse/OSDEV-1335) - The new "moderation events" Logstash pipeline has been configured and implemented to collect moderation event data from the current PostgreSQL database and save it to OpenSearch. This setup allows for fast searches on the moderation events data.
* [OSDEV-1387](https://opensupplyhub.atlassian.net/browse/OSDEV-1387) - The SQL query for generating tiles from PostgreSQL+PostGIS has been reimplemented to avoid using the JOIN + GROUP BY clause. This change reduces the number of subqueries and their asymptotic complexity. Additionally, an option to set an upper limit on facility counts in the 'count' clause has been introduced, capped at 100, which doubles the query's performance. Throttling has been removed for tile generation endpoints.
* [OSDEV-1171](https://opensupplyhub.atlassian.net/browse/OSDEV-1171) - RDS instances for `staging` and `test` have beed decreased to `db.t3.large`
* Playwright has been introduced as the main framework for end-to-end testing:
    * Added a new Playwright testing service to the Docker configuration
    * Implemented initial test cases to verify core functionality
    * Integrated Playwright tests into the CI pipeline via GitHub Actions
    * Added necessary configuration files and dependencies for the e2e testing project
* The RDS instance for `production` has been upgraded to `db.m6in.4xlarge` and configured to operate in a single Availability Zone.

### Bugfix
* [OSDEV-1335](https://opensupplyhub.atlassian.net/browse/OSDEV-1335) - Fixed the assertion in the test for the `country.rb` filter of the "production locations" Logstash pipeline. The main issue was with the evaluation of statements in the Ruby block. Since only the last statement is evaluated in a Ruby block, all the checks were grouped into one chain of logical statements and returned as a `result` variable at the end.

### What's new
* [OSDEV-1116](https://opensupplyhub.atlassian.net/browse/OSDEV-1116) - A new Contribution Record Page has been developed to enable quick identification and moderation of contributions. This page includes two main sections: Moderation Event Data and Potential Matches, along with a set of buttons designed to facilitate the moderation process.
* [OSDEV-1120](https://opensupplyhub.atlassian.net/browse/OSDEV-1120) - A new Moderation Queue Dashboard page has been introduced, featuring three essential components:
    * Moderation Events Table: Allows users to view and manage moderation events more effectively.
    * Filtering Options: Multiple filter fields enable users to customize the displayed events based on different criteria, making it easier to find specific events.
    * Download Excel Button: Provides the ability to export the list of displayed moderation events as an XLSX file for offline analysis and record-keeping.

### Release instructions
* The following steps should be completed while deploying to Staging or Production:
    1. Run the `[Release] Deploy` pipeline for these environments with the flag 'Clear OpenSearch indexes' set to true. This will allow Logstash to refill OpenSearch since the OpenSearch instance will be recreated due to the version increase. It is also necessary due to changes in the OpenSearch index settings.
    2. Open the triggered `Deploy to AWS` workflow and ensure that the `apply` job is completed. **Right after** finishing the `apply` job, follow these instructions, which should be the last steps in setting up the recreated OpenSearch instance:
        - Copy the ARN of the `terraform_ci` user from the AWS IAM console.
            - Navigate to the AWS console's search input, type "IAM", and open the IAM console.
            - In the IAM console, find and click on the "Users" tab.
            - In the list of available users, locate the `terraform_ci` user, click on it, and on that page, you will find its ARN.
        - After copying this value, go to the AWS OpenSearch console in the same way you accessed the IAM console.
        - Open the available domains and locate the domain for the corresponding environment. Open it, then navigate to the security configuration and click "Edit".
        - Find the section titled "Fine-grained access control", and under this section, you will find an "IAM ARN" input field. Paste the copied ARN into this field and save the changes. It may take several minutes to apply. Make sure that the "Configuration change status" field has green status.
    3. Then, return to the running `Deploy to AWS` workflow and ensure that the logs for `clear_opensearch` job do not contain errors related to access for deleting the OpenSearch index or lock files in EFS storage. In case of **an access error**, simply rerun the `Deploy to AWS` workflow manually from the appropriate release Git tag.


## Release 1.23.0

## Introduction
* Product name: Open Supply Hub
* Release date: November 02, 2024

### Database changes

#### Migrations
* 0158_create_moderation_events_table.py - This migration creates api_moderationevent table for Moderation Queue.

#### Schema changes
* [OSDEV-1229](https://opensupplyhub.atlassian.net/browse/OSDEV-1229) - Created Moderation Events Postgres table to track moderation events in the database.

### Code/API changes
* Throttling has been introduced for tiles/* endpoints, limiting requests to 300 per minute.
* [OSDEV-1328](https://opensupplyhub.atlassian.net/browse/OSDEV-1328) The OpenSearch tokenizer has been changed to `lowercase` to get better search results when querying the GET /v1/production-locations/ endpoint.

### Architecture/Environment changes
* Resource allocation has been optimized for the staging environment. The number of ECS tasks for the Django app has been reduced from 6 to 4, while maintaining system stability.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
* Run `[Release] Deploy` pipeline for an existing environment with the flag 'Clear OpenSearch indexes' set to true - to let the tokenizer parse full text into words with new configurations.


## Release 1.22.0

## Introduction
* Product name: Open Supply Hub
* Release date: October 19, 2024

### Database changes

#### Migrations
* 0156_introduce_list_level_parsing_errors.py - This migration introduces the parsing_errors field for the FacilityList model to collect list-level and internal errors logged during the background parsing of the list.
* 0157_delete_endpoint_switcher_for_list_uploads.py - This migration deletes the `use_old_upload_list_endpoint` switcher that was necessary to toggle between the old and new list upload endpoints.

#### Schema changes
* [OSDEV-1039](https://opensupplyhub.atlassian.net/browse/OSDEV-1039) - Since the `use_old_upload_list_endpoint` switcher is no longer necessary for the list upload, it has been deleted from the DB. Additionally, the `parsing_errors` field has been added to the FacilityList model.

### Code/API changes
* [OSDEV-1102](https://opensupplyhub.atlassian.net/browse/OSDEV-1102) - API. Propagate production location updates to OpenSearch data source via refreshing `updated_at` field in `api_facility` table. Triggered updated_at field in such actions: transfer to alternate facility, claim facility, approve, reject and deny claim, claim details, merge facilities, match facility (promote, split).
* [OSDEV-1039](https://opensupplyhub.atlassian.net/browse/OSDEV-1039) - Deleted the `facility_list_items.json` fixture from the Django app since it is no longer needed, having been replaced with real CSV files. Additionally, other important changes have been implemented in the Django app and deployment:
    * Adjusted all code that used the `facility_list_items.json` fixture and removed the unused matching logic from the Django app, as it is no longer necessary and was connected to that fixture.
    * Updated the reset database step in the `restore_database` job of the Deploy to AWS GitHub workflow to upload CSV location list files to S3 for parsing during the DB reset.

### Architecture/Environment changes
* [OSDEV-1325](https://opensupplyhub.atlassian.net/browse/OSDEV-1325)
  * __Deploy to AWS__ pipeline will init from __[Release] Deploy__ pipeline and get deployment parameters, such as cleaning OpenSearch indexes, by trigger.
* [OSDEV-1372](https://opensupplyhub.atlassian.net/browse/OSDEV-1372)
  * Changed the base image in the Django app Dockerfile to use a Debian 11 instead of Debian 10 as the PostgreSQL 13 repository support for Debian 10 has been ended.
  * Always build a docker image for the amd64 platform so that the image in the local environment fully corresponds to the one in production.
* [OSDEV-1172](https://opensupplyhub.atlassian.net/browse/OSDEV-1172)
  * Added the ability to restore a database from a snapshot.
* [OSDEV-1388](https://opensupplyhub.atlassian.net/browse/OSDEV-1388)
  * Increased timeout to wait for copying anonymized shared snapshot.

### Bugfix
* Fixed a bug related to environment variable management:
    * Removed the `py_environment` Terraform variable, as it appeared to be a duplicate of the `environment` variable.
    * Passed the correct environment values to the ECS task definition for the Django containers in all environments, especially in the Preprod and Development environments, to avoid misunderstandings and incorrect interpretations of the values previously passed via `py_environment`.
    * Introduced a *Local* environment specifically for local development to avoid duplicating variable values with the AWS-hosted *Development* environment.
* [OSDEV-1039](https://opensupplyhub.atlassian.net/browse/OSDEV-1039) - Made the list parsing asynchronous and increased the list upload limit to 10,000 facilities per list to reduce manual work for moderators when they split large lists into smaller ones. The following architectural and code changes have been made:
    1. Renamed the previously copied `api/facility-lists/createlist` POST endpoint to the `api/facility-lists` POST endpoint. Deleted the old implementation of the `api/facility-lists` POST endpoint along with the `use_old_upload_list_endpoint` switcher that was necessary to toggle between the old and new list upload endpoints.
    2. Removed the triggering of ContriCleaner from the `api/facility-lists` POST endpoint and moved it to the async parse AWS batch job to reduce the load on the endpoint. Introduced a `parsing_errors` field for the FacilityList model to collect list-level and internal errors logged during the background parsing of the list.
    3. Established a connection between the EC2 instance within the AWS batch job and the S3 bucket where all the uploaded list files are saved. This is necessary because the parse job retrieves a particular list from the S3 bucket via Django.
    4. Deleted redundant code from the previous implementation of the list item parsing.
    5. Adjusted Django, ContriCleaner, and integration tests. Regarding integration tests, the `facility_list_items.json` fixture was converted to concrete CSV lists, which were connected to the `facility_lists.json` fixture to upload them to the DB while creating the test DB for the integration tests. This is necessary because the parsing function that triggers ContriCleaner can only work with real files, not facility list items as it did previously.
    6. Refactored the ContributeForm component in the front-end app.
    7. The list page has been adjusted to work with asynchronous parsing, and a new dialog window has been added to notify users about the list parsing process, indicating that they need to wait.
    8. Introduced a UI to display list parsing errors on the list page after the page refresh.

### What's new
* [OSDEV-1127](https://opensupplyhub.atlassian.net/browse/OSDEV-1127) - It was implemented the Production Location Search screen that has two tabs: "Search by OS ID" and "Search by Name and Address." Each tab adds a query parameter (`?tab=os-id` and `?tab=name-address`) to the URL when active, allowing for redirection to the selected tab. On the "Search by OS ID" tab, users see an input field where they can enter an OS ID. After entering the full OS ID (15 characters), the "Search By ID" button becomes clickable, allowing users to proceed to the results screen. There are two possible outcomes:
    * Successful Search: If the search is successful, the results screen displays information about the production location, including its name, OS ID, previous OS ID (If they exist), address, and country name. Users can then choose to either return to the search by name and address or add data and claim the location.
    * Unsuccessful Search: If the search is unsuccessful, an explanation is provided, along with two options: return to the search by name and address or search for another OS ID.

    Each results screen also includes a "Back to ID search" button at the top.

### Release instructions
* Before deploying to an existing environment, clear OpenSearch to ensure it can receive any missed changes and properly start the update process.
* Ensure that the `migrate` command is included in the `post_deployment` command.


## Release 1.21.0

## Introduction
* Product name: Open Supply Hub
* Release date: September 21, 2024

### Code/API changes
* [OSDEV-1126](https://opensupplyhub.atlassian.net/browse/OSDEV-1126) - Added the `historical_os_id` field to the response from the `v1/production-locations` endpoint if the searched production location contains this data. Modified the search query for `os_id` so that the search is conducted in both the `os_id` and `historical_os_id` fields in the OpenSearch production-locations index.
To make this possible, the `sync_production_locations.sql` script, which generates data for the production-locations index, was modified to include the selection of `historical_os_id_value` from the `api_facilityalias` table.
Additionally, a `historical_os_id` filter was added to the `sync_production_locations.conf`, ensuring that the `historical_os_id` is included in the index document only when the `historical_os_id_value` is not empty.

### Architecture/Environment changes
* [OSDEV-1177](https://opensupplyhub.atlassian.net/browse/OSDEV-1177)
  * Improved OpenSearch indexes cleanup step in the `Deploy to AWS` and `DB - Apply Anonymized DB` pipelines to use script templates so that changes can be made in one place rather than in each pipeline separately
  * Stop/start Logstash and clearing OpenSearch indexes moved to separate jobs of `Deploy to AWS` and `DB - Apply Anonymized DB` pipelines.
  * Stop/start Logstash and clearing OpenSearch indexes now runs on ubuntu-latest runner.
  * The automated deployment to AWS after creating tags for `sandbox` and `production` was temporarily prevented (until the implementation of [OSDEV-1325](https://opensupplyhub.atlassian.net/browse/OSDEV-1325)).

### Bugfix
* [OSDEV-1177](https://opensupplyhub.atlassian.net/browse/OSDEV-1177) - The following changes have been made:
    * Removed the if clause in the DB. Apply the Anonymized DB workflow to activate stopping Logstash.
    * Corrected grammar mistakes in the description of the job steps for stopping Logstash and clearing OpenSearch for the `DB - Apply Anonymized DB` and `Deploy to AWS` GitHub workflows.

### What's new
* [OSDEV-1225](https://opensupplyhub.atlassian.net/browse/OSDEV-1225) - The auto email responses for `Approved` and `Rejected` statuses have been updated to improve user experience. A user receives an email updating them on the status of their list and the next steps they need to take.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
* After running the `Release [Deploy]` workflow for both the `sandbox` and `production` environments, the responsible person must manually run the `Deploy to AWS` workflow, ensuring that the `Clear OpenSearch indexes` option is checked for each environment.
Note: This instruction updates item 3 of the ['Release to Production and Sandbox'](https://github.com/opensupplyhub/open-supply-hub/blob/main/doc/release/RELEASE-PROTOCOL.md#release-to-production-and-sandbox) section of the RELEASE-PROTOCOL.


## Release 1.20.0

## Introduction
* Product name: Open Supply Hub
* Release date: September 7, 2024

### Database changes

#### Migrations
* 0155_remove_verification_method_column_from_facility_claim.py - This migration replaces the old `index_approved_claim` function with a new one that does not index the `verification_method` and `phone_number` fields. Additionally, it removes the `verification_method` and `phone_number` fields from the FacilityClaim model and the respective history table.

#### Schema changes
* [OSDEV-1092](https://opensupplyhub.atlassian.net/browse/OSDEV-1092) - Since the `verification_method` and `phone_number` fields are no longer necessary for the claim form and aren't used anywhere in the codebase, they have been deleted from the FacilityClaim model and the respective history table.

### Code/API changes
* [OSDEV-1045](https://opensupplyhub.atlassian.net/browse/OSDEV-1045) - Added flag `highlightBackground` to the DashboardFacilityCard component to highlight background for claimed facilities only on the Merge moderation screen. Added the `get_is_claimed` method to the `FacilityIndexDetailsSerializer` that returns a boolean value depending on whether the facility has an approved claim or not.
* [OSDEV-1167](https://opensupplyhub.atlassian.net/browse/OSDEV-1167) - Search. Update field names in Open Search. The following parameter/field names in the API schema for GET api/v1/production-locations has been changed:
    - `name_local` -> `local_name`
    - `url` -> `business_url`
    - `lon` -> `lng`
* [OSDEV-1025](https://opensupplyhub.atlassian.net/browse/OSDEV-1025) - Added the `get_is_claimed` method to the `FacilityMatchSerializer` that returns a boolean value depending on whether the matched facility has an approved claim or not.
* [OSDEV-1092](https://opensupplyhub.atlassian.net/browse/OSDEV-1092) - Modified the serialized output of the `FacilityClaimDetailsSerializer`:
    * Removed the `verification_method` and `phone_number` fields.
    * Added `facility_website`, `sector`, `facility_workers_count`, and `facility_name_native_language`.
* [OSDEV-1101](https://opensupplyhub.atlassian.net/browse/OSDEV-1101) - API v1/production-locations. Extend the country object to include alpha-3 code, numeric code, and country name.

### Architecture/Environment changes
* [OSDEV-1153](https://opensupplyhub.atlassian.net/browse/OSDEV-1153) - Created integration tests for the OpenSearch and for new `/api/v1/production-locations/` API endpoint.
* [OSDEV-1177](https://opensupplyhub.atlassian.net/browse/OSDEV-1177) - Implemented clearing OpenSearch and stopping Logstash during Postgres DB restore/reset in pre-prod/test/dev environments to freshly populate OpenSearch with data from the restored or reset Postgres DB.

### What's new
* [OSDEV-1045](https://opensupplyhub.atlassian.net/browse/OSDEV-1045) - The color of the facility panel for claimed facilities in the Merge moderation screen has been changed to green.
* [OSDEV-1025](https://opensupplyhub.atlassian.net/browse/OSDEV-1025) - Added the claim badge to the facility details on the C/R moderation screen when the facility has an approved claim.
* [OSDEV-1092](https://opensupplyhub.atlassian.net/browse/OSDEV-1092) - On the Facility Claims Details page, fields have been updated to show only those that could be uploaded as part of the claim form:
    * Removed deprecated fields: Phone Number, Company Name, Facility Parent Company / Supplier Group, Facility Description, and Verification Method.
    * Added new fields: Sector(s), Production Location's Website, Number of Workers, and Local Language Name.
    * Renamed fields:
        * 'Facility' to 'Location Name',
        * 'Claim Contributor' to 'Claimant Account',
        * 'Job Title' to 'Claimant Title',
        * 'Email' to 'Account Email',
        * 'Website' to 'Claimant's Website',
        * 'LinkedIn Profile' to 'Production Location's LinkedIn'.

### Release instructions
* Before deploying to an existing environment, manually delete the related EFS storage, OpenSearch domain, and stop all tasks of the Logstash service in the appropriate ECS cluster. This is necessary to apply the new mapping for the production-locations OpenSearch index.

* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `index_facilities_new`


## Release 1.19.0

## Introduction
* Product name: Open Supply Hub
* Release date: August 24, 2024

### Code/API changes
* [OSDEV-1006](https://opensupplyhub.atlassian.net/browse/OSDEV-1006) - Create new "api/v1/production-locations" endpoint.
* [OSDEV-633](https://opensupplyhub.atlassian.net/browse/OSDEV-633) - Modified the `sectors` endpoint to return either a list of sectors or sectors grouped by their sector groups, depending on the query parameters passed to the request. Possible parameters include:
    * `embed` (optional): If present, returns a flat list of sectors submitted by a specific contributor.
    * `contributor` (optional): If embed is provided, this parameter must be included to filter sectors submitted by a specific contributor.
    * `grouped` (optional): If present, returns sectors grouped by their sector groups.
* [OSDEV-1184](https://opensupplyhub.atlassian.net/browse/OSDEV-1184) - Handle validation errors for size, sort_by and order_by parameters of "api/v1/production-locations" endpoint.
* [OSDEV-982](https://opensupplyhub.atlassian.net/browse/OSDEV-982) - Search, API. Add OS ID query parameter to v1/production-locations. Implement "api/v1/production-locations/{os_id}" endpoint.
* [OSDEV-1103](https://opensupplyhub.atlassian.net/browse/OSDEV-1103) - Enabled accent-insensitive search for `name` and `address` fields of production location by designing the index mapping to do ASCII folding for search tokens. Additionally, there were changed query_type for the `name` and `name_local` fields from `terms` to `match`.

### Architecture/Environment changes
* [OSDEV-1165](https://opensupplyhub.atlassian.net/browse/OSDEV-1165) - Updated the release protocol to include information about quick fixes and how to perform them. Additionally, updated the GitFlow diagram to visually depict this process.
* Updated the `RELEASE-PROTOCOL.md` file to include information about OpenSearch and Logstash, stating that their functionality should also be checked after deployment.
* [OSDEV-1169](https://opensupplyhub.atlassian.net/browse/OSDEV-1169) - Activated deployment database-anonymizer to production.
* [OSDEV-1197](https://opensupplyhub.atlassian.net/browse/OSDEV-1197) - Upgrade Kafka tools to version 3.8.0

### Bugfix
* [OSDEV-1048](https://opensupplyhub.atlassian.net/browse/OSDEV-1048) - Fixed error "User Cannot read properties of undefined (reading 'length')".
* [OSDEV-1180](https://opensupplyhub.atlassian.net/browse/OSDEV-1180) - Introduced a 10,000-download limit check on the api/facilities-downloads API endpoint to prevent non-API users from downloading more than 10,000 production locations.
* [OSDEV-1178](https://opensupplyhub.atlassian.net/browse/OSDEV-1178) - Added null check for claimStatuses array that fixes JS error on Dashboard/Facility Claims page.

### What's new
* [OSDEV-633](https://opensupplyhub.atlassian.net/browse/OSDEV-633) - Added a nested select to the Sectors filter. The main selection is the group name of related sectors. By pressing the header, a user can select all related sectors from this group. To view the list of related sectors, it's necessary to press the "carrot" icon next to the group heading. This action allows a user to choose a single sector from the grouped list. Additionally, entering text into the search filter displays only the filtered sectors within the opened groups.

### Release instructions
* Before deploying to an existing environment, manually delete the related EFS storage, OpenSearch domain, and stop all tasks of the Logstash service in the appropriate ECS cluster. This is necessary to apply the new mapping for the production-locations OpenSearch index.


## Release 1.18.0

## Introduction
* Product name: Open Supply Hub
* Release date: August 10, 2024

### Database changes

#### Migrations
* 0152_delete_tilecache_and_dynamicsetting.py - removed unused `api_tilecache` and `api_dynamicsetting` tables.
* 0153_add_sector_group_table.py - creates the `SectorGroup` model and populates it with the sector groups names.
* 0154_associate_sectors_with_groups.py - associates sectors with sector groups.

#### Schema changes
* [OSDEV-1142](https://opensupplyhub.atlassian.net/browse/OSDEV-1142) - Technical Debt. Remove unused `api_tilecache` and `api_dynamicsetting` tables. Migration has been created, removed related data in the code base.
* [OSDEV-360](https://opensupplyhub.atlassian.net/browse/OSDEV-360) - The following changes have been implemented:
    * A new table, `api_sectorgroup`, has been introduced and populated with sector group names.
    * A new field named `groups` has been added to the `Sector` model to establish a many-to-many relationship between the `api_sector` and the `api_sectorgroup` tables.

### Code/API changes
* [OSDEV-1005](https://opensupplyhub.atlassian.net/browse/OSDEV-1005) - Disconnect location deletion propagation to the OpenSearch cluster while the Django tests are running, as it is outside the scope of Django unit testing.

### Architecture/Environment changes
* [OSDEV-1005](https://opensupplyhub.atlassian.net/browse/OSDEV-1005) - Enable deployment of the Logstash and OpenSearch infra to AWS environments.
* [OSDEV-1156](https://opensupplyhub.atlassian.net/browse/OSDEV-1156) - The following changes have been made:
    * Defined memory and CPU configurations for Logstash and instance types for OpenSearch in each AWS environment. The memory and CPU configurations for Logstash have been set uniformly across all environments. After an investigation, it was found that the minimally sufficient requirements are 0.25 CPU and 2 GB of memory for proper Logstash operation, even with the production database. [This documentation](https://www.elastic.co/guide/en/logstash/current/jvm-settings.html) about JVM settings in the Logstash app was used to determine the appropriate resource settings. Regarding OpenSearch, the least powerful instance type was used for the Dev, Staging, and Test environments since high OpenSearch performance is not required there. For the Prod and Pre-prod environments, the minimally recommended general-purpose instance type, `m6g.large.search`, was selected. Research showed that it can process document deletions in 0.04 seconds, which is relatively fast compared to the 0.1-0.2 seconds on the `t3.small.search` instance type used for Dev, Staging, and Test. This decision was based on [this AWS Blog article](https://aws.amazon.com/blogs/aws-cloud-financial-management/better-together-graviton-2-and-gp3-with-amazon-opensearch-service/).
    * The OpenSearch instance type was parameterized.
    * The JVM direct memory consumption in the Logstash app was decreased to 512 MB to fit into two gigabytes of memory, which is the maximum available for 0.25 CPU. Total memory usage was calculated based on the formula in [this section](https://www.elastic.co/guide/en/logstash/current/jvm-settings.html#memory-size-calculation) of the Logstash JVM settings documentation.
* Updated the OpenSearch domain name to the environment-dependent Terraform (TF) local variable in the resources of the OpenSearch access policy. Utilized the `aws_opensearch_domain_policy` resource since the `access_policies` parameter on `aws_opensearch_domain` does not validate the policy correctly after its updates. See [the discussion on GitHub](https://github.com/hashicorp/terraform-provider-aws/issues/26433).

### Bugfix
* Ensure that the OpenSearch domain name is unique for each environment to avoid conflicts when provisioning domains across different environments.
* [OSDEV-1176](https://opensupplyhub.atlassian.net/browse/OSDEV-1176) - Fixed a spelling mistake in the label for the password field on the LogIn page. After the fix, the label reads "Password".
* [OSDEV-1178](https://opensupplyhub.atlassian.net/browse/OSDEV-1178) - Fixed error "Something went wrong" error after clicking on Dashboard -> View Facility Claims.

### What's new
* [OSDEV-1144](https://opensupplyhub.atlassian.net/browse/OSDEV-1144) - Claims emails. Updated text for approval, revocation, and denial emails.
* [OSDEV-360](https://opensupplyhub.atlassian.net/browse/OSDEV-360) - On the admin dashboard, functionality has been added to allow Admins to add, remove, or modify sector groups. In the `Sectors` tab, Admins can now adjust the related sector groups for each sector. Each sector must be associated with at least one group.
* [OSDEV-1005](https://opensupplyhub.atlassian.net/browse/OSDEV-1005) - Implement the propagation of production location deletions from the PostgreSQL database to the OpenSearch cluster. After this fix, the locations that were deleted will be excluded from the response of the `v1/production-location` GET API endpoint.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`


## Release 1.17.0

## Introduction
* Product name: Open Supply Hub
* Release date: July 27, 2024

### Database changes

#### Migrations
* 0151_replace_index_number_of_workers.py - replace function `index_number_of_workers` to use one source of truth for both`number_of_workers` & `extended_fields`.

### Bugfix
* [OSDEV-1145](https://opensupplyhub.atlassian.net/browse/OSDEV-1145) - Error message appearing as red dot with no context. Error display has been fixed. Simplified displaying logic of errors. Changed error property type.
* [OSDEV-576](https://opensupplyhub.atlassian.net/browse/OSDEV-576) - Implemented one source of truth to Search query source & Production Location Details page source for field `number_of_workers`.
* [OSDEV-1146](https://opensupplyhub.atlassian.net/browse/OSDEV-1146) - Fixed issue with missed header & data for Claim Decision column while downloaded Facility Claims data in xlsx format.

### What's new
* [OSDEV-1090](https://opensupplyhub.atlassian.net/browse/OSDEV-1090) - Claims. Remove extra product type field on Claimed Facility Details page.
* [OSDEV-273](https://opensupplyhub.atlassian.net/browse/OSDEV-273) - Facility Claims. Implement filtering by Country and Status. Set 'pending' claim status as a default filter.
* [OSDEV-1083](https://opensupplyhub.atlassian.net/browse/OSDEV-1083) - Implemented a 'toggle password visibility' feature in the login, registration, reset password and user profile forms.
* The legacy `_template` API endpoint was disabled via the configuration file in favor of the new `_index_template` API endpoint, since the composable index template is used for OpenSearch. The `legacy_template` was set to `false` to start using the defined composable index template in the `production_locations.json` file. This change is necessary to avoid omitting the `production_locations.json` index template for the `production-locations` index defined in the Logstash app and to enforce the OpenSearch cluster to use the explicit mapping for the `production-locations` index.

### Release instructions
* Ensure that the following commands are included in the `post_deployment` command:
    * `migrate`
    * `index_facilities_new`


## Release 1.16.0

## Introduction
* Product name: Open Supply Hub
* Release date: July 13, 2024

### Code/API changes
* [OSDEV-1100](https://opensupplyhub.atlassian.net/browse/OSDEV-1100) - Replaced all mentions of "facility" and "facilities" with the new production location naming in the Logstash app. Renamed `location` field in the production locations index to `coordinates`.
* [OSDEV-705](https://opensupplyhub.atlassian.net/browse/OSDEV-705) - Created an additional `RowCoordinatesSerializer` in the ContriCleaner to handle coordinate values ("lat" and "lng"). Moved the conversion of "lat" and "lng" into float point numbers from `FacilityListViewSet` to this serializer.
* Introduced a general format for all Python logs by updating the Django `LOGGING` constant. Disabled propagation for the `django` logger to the `root` logger to avoid log duplication. Removed unnecessary calls to the `basicConfig` method since only the configuration defined in the `LOGGING` constant in the settings.py file is considered valid by the current Django app.

### Bugfix
* [OSDEV-705](https://opensupplyhub.atlassian.net/browse/OSDEV-705) - Fixed the error “could not convert string to float” that occurred when a list contained columns for “lat” and “lng” and only some of the rows in these columns had data. As a result, rows are processed regardless of whether the values for “lat” and “lng” are present and valid, invalid, or empty.

### What's new
* [OSDEV-981](https://opensupplyhub.atlassian.net/browse/OSDEV-981) Reporting. History of contributor uploads. Created a new report with details about the contributor:
    * including name, ID, contributor type;
    * first upload, including date of the first upload and time since the first upload in days;
    * most recent (or “last”) upload, including date of the last upload and time since the last upload in days;
    * total (or “lifetime”) uploads and a calculation for uploads per year (= lifetime uploads = total uploads / (current year - first upload year); if “first upload year” = “current year”, then use 1 in denominator). This data is ordered based on the “date of last upload” column so that contributors who have recently contributed data are at the top of the report.
* [OSDEV-1105](https://opensupplyhub.atlassian.net/browse/OSDEV-1105) - Contribution. Allow commas in list name and update error message.
* [OSDEV-272](https://opensupplyhub.atlassian.net/browse/OSDEV-272) - Facility Claims Page. Implement ascending/descending and alphabetic sort on FE. Applied proper sorting for lower case/upper case/accented strings.
* [OSDEV-1036](https://opensupplyhub.atlassian.net/browse/OSDEV-1036) - Claims. Add a sortable "claim decision" column to claims admin page.
* [OSDEV-1053](https://opensupplyhub.atlassian.net/browse/OSDEV-1053) - Updated email notification about the claim submission.


## Release 1.15.0

## Introduction
* Product name: Open Supply Hub
* Release date: June 29, 2024

### Database changes

#### Migrations
* 0150_introduce_function_formatting_number_to_percent.py - adds add_percent_to_number to DB and drop
drop_calc_column_func.

### Code/API changes
* [OSDEV-1004](https://opensupplyhub.atlassian.net/browse/OSDEV-1004) - The following changes have been made to the Logstash and OpenSearch services:
    * Prepared the SQL script to collect all the necessary data for the `v1/facilities` API endpoint according to the new API specification. Agreed upon and established a prioritization scale for gathering data related to the name, address, sector, parent_company, product_type, facility_type, processing_type, number_of_workers and location fields as follows:
        * Data from the approved claim.
        * Promoted matches (considered as promoted facility list items).
        * The most recently contributed data.
    * For the country field, the same prioritization scale has been utilized except for 'Data from the approved claims' because the claimant cannot update the country in any way.
    * Introduced a new set of Ruby scripts to filter and reorganize the incoming data at the Logstash app level, avoiding complex database queries that could lead to high database load.
    * Updated the `facilities` index template for OpenSearch to define how new fields within the facility documents are stored and indexed by OpenSearch.
    * Set up the main Logstash pipeline to run every 15 minutes.
    * Introduced ingress and egress rules for the Opensearch and Logstash.
    * Parameterized database credentials for the logstash configs input.
    * Parameterized OpenSearch domain for the logstash configs output.
    * Specified the ARN of an IAM role to be used as the master user for the OpenSearch domain.
    * Set EFS access point permissions for logstash:root user.
    * Utilized environment variables to disable authentication for OpenSearch during local development, as the authentication isn't necessary.

    All changes have been made to meet the API specification requirements for `v1/facilities` API endpoint as closely as possible.

### Architecture/Environment changes
* For the job `clean_ecr_repositories` of Destroy Environment action, it was added a new line to the script responsible for deleting ECR repositories, specifically targeting the `opensupplyhub-logstash` repository.
* The `reindex_database` and `index_facilities_new` commands have been removed from the `post_deployment` command.

### Bugfix
* [OSDEV-1098](https://opensupplyhub.atlassian.net/browse/OSDEV-1098) Reporting. A columns values in the report "Contributor type by %" are not cumulative. The SQL for the report has been rewritten in such a way that first calculates the monthly counts, then computes the cumulative counts for each month, and finally applies the add_percent_to_number function to get the desired percentages. This gives us the accumulated values for each month.

### What's new
* [OSDEV-1071](https://opensupplyhub.atlassian.net/browse/OSDEV-1071)  Replaced the term "facility" with "production location" in the claims banners
* [OSDEV-933](https://opensupplyhub.atlassian.net/browse/OSDEV-933) Facility Claims. Add "what is claims" screen. `What is claims` page with radio buttons has been added that explains more about the claim. Updated title and link text for not logged in user who wants to claim a production location.
* [OSDEV-1088](https://opensupplyhub.atlassian.net/browse/OSDEV-1088) - Collecting users' public IP addresses in the Rollbar error tracker has been disabled to meet GDPR compliance.

### Release instructions
* Update code.


## Release 1.14.0

## Introduction
* Product name: Open Supply Hub
* Release date: June 15, 2024

### Database changes

#### Migrations
* 0146_add_facility_workers_count_new_field_to_facilityclaim.py - adds the facility_workers_count_new field to the FacilityClaim model.
* 0147_copy_facility_workers_count_to_facility_workers_count_new.py - copies the data from the facility_workers_count field to the facility_workers_count_new field.
* 0148_remove_facility_workers_count_field_from_facilityclaim.py - removes the facility_workers_count field from the FacilityClaim model.
* 0149_rename_facility_workers_count_new_to_facility_workers_count.py - renames the facility_workers_count_new field to facility_workers_count.

#### Schema changes
* [OSDEV-1084](https://opensupplyhub.atlassian.net/browse/OSDEV-1084) - To enable adding a range for the number of workers during the claiming process, the type of the `facility_workers_count` field in the `FacilityClaim` table was changed from `IntegerField` to `CharField`.

### Architecture/Environment changes
* [OSDEV-1069](https://opensupplyhub.atlassian.net/browse/OSDEV-1069) - The following changes have been made:
    * Changed the Postgres Docker image for the database to use the official one and make the local database setup platform-agnostic, so it doesn't depend on the processor architecture.
    * Built the PostGIS program from source and installed it to avoid LLVM-related errors inside the database Docker container during local development.
* [OSDEV-1072](https://opensupplyhub.atlassian.net/browse/OSDEV-1072) - The following changes have been made:
    * Added building database-anonymizer container to the pipeline.
    * Pushing the database-anonymizer container to the repo is turned off until the database anonymizing scheduled task will be deployed to the production.
* [OSDEV-1089](https://opensupplyhub.atlassian.net/browse/OSDEV-1089) Change format gunicurn logs not pass IP address to AWS CloudWatch.
* Added command `reindex_database`
* [OSDEV-1075](https://opensupplyhub.atlassian.net/browse/OSDEV-1075) - The following changes have been made:
    * All resources created via batch job will be tagged
* [OSDEV-1089](https://opensupplyhub.atlassian.net/browse/OSDEV-1089) Change format gunicurn logs not pass IP address to AWS CloudWatch.
* Make tile generation endpoint transaction-less and remove `CREATE TEMP TABLE` statement.
* Added command `reindex_database`.
* [OSDEV-1089](https://opensupplyhub.atlassian.net/browse/OSDEV-1089) Change format gunicurn logs not pass IP address to AWS CloudWatch.
* Removed calling command `clean_facilitylistitems` from the `post_deployment` command.
* Added calling command `reindex_database` from the `post_deployment` command.
* Added calling command `index_facilities_new` from the `post_deployment` command.
* An additional loop was added to the `run_cli_task` script that repeatedly checks the status of an AWS ECS task, waiting for it to stop.

### Bugfix
* [OSDEV-1019](https://opensupplyhub.atlassian.net/browse/OSDEV-1019) - Fixed an error message to 'Your account is not verified. Check your email for a confirmation link.' when a user tries to log in with an uppercase letter in the email address and their account has not been activated through the confirmation link.
* Added the `--if-exists` flag to all calls of the `pg_restore` command to eliminate spam errors when it tries to delete resources that don't exist just because the DB can be empty. Improved the section of the README about applying the database dump locally. Specifically, SQL queries have been added to delete all the tables and recreate an empty database schema to avoid conflicts during the database dump restore.

### What's new
* [OSDEV-1030](https://opensupplyhub.atlassian.net/browse/OSDEV-1030) - The following changes have been made:
    * Replaced the "Donate" button with a "Blog" button in the header
    * Added links to the "Blog" and "Careers" pages in the footer
* [OSDEV-939](https://opensupplyhub.atlassian.net/browse/OSDEV-939) - The following changes have been made:
    * Created new steps `Supporting Documentation` & `Additional Data` for `Facility Claim Request` page.
    * Added popup for successfully submitted claim.
* [OSDEV-1084](https://opensupplyhub.atlassian.net/browse/OSDEV-1084) - Enable adding a range for the number of workers during the claiming process, either after pressing the “I want to claim this production location” link or on the Claimed Facility Details page.

### Release instructions
* Update code.


## Release 1.13.0

## Introduction
* Product name: Open Supply Hub
* Release date: June 01, 2024

### Database changes

#### Migrations
* 0145_new_functions_for_clean_facilitylistitems_command.py - introduced new sql functions for `clean_facilitylistitems` command:
    - drop_table_triggers
    - remove_items_where_facility_id_is_null
    - remove_old_pending_matches
    - remove_items_without_matches_and_related_facilities

### Code/API changes
* [OSDEV-994](https://opensupplyhub.atlassian.net/browse/OSDEV-994) API. Update to pass all merge events to user based on contrib id. A non-admin API user makes:
- a GET call to /moderation-events/merge/
and receives information about merges that have occurred for all contributors.
- a GET call to /moderation-events/merge/?contributors=<id_number_x>&contributors=<id_number_y>&contributors=<id_number_z>
and receives information about merges that have occurred for the contributors with the specified IDs.

### Architecture/Environment changes
* [OSDEV-1003](https://opensupplyhub.atlassian.net/browse/OSDEV-1003) - Added automatic building for the Logstash Docker image in the `Deploy to AWS` workflow. Refactored the `Deploy to AWS` workflow to remove redundant setting values for `build-args` of the `docker/build-push-action` action in cases where the values are not used.
* [OSDEV-1004](https://opensupplyhub.atlassian.net/browse/OSDEV-1004) - Prepared the local environment setup for the Logstash and OpenSearch services to enable local development. Created a script to start the project from scratch with a database populated with sample data.
* [OSDEV-1054](https://opensupplyhub.atlassian.net/browse/OSDEV-1054) - Added a Django command `clean_facilitylistitems` that make next steps:
    - drop table triggers;
    - remove facilitylistitems where facility_id is null;
    - remove facilitylistitems with potential match status more than thirty days;
    - remove facilitylistitems without matches and related facilities;
    - create table triggers;
    - run indexing facilities
* [OSDEV-878](https://opensupplyhub.atlassian.net/browse/OSDEV-878) - Added a Django command `post_deployment` that runs Django migrations during the deployment process. This command can be expanded to include other post-deployment tasks. Used the `post_deployment` command in the `post_deploy` job of the Deploy to AWS workflow.

### Bugfix
* [OSDEV-1056](https://opensupplyhub.atlassian.net/browse/OSDEV-1056) - Refactor OS Hub member's email anonymization.
* [OSDEV-1022](https://opensupplyhub.atlassian.net/browse/OSDEV-1022) - Fix updating facility claim for user. Bring the format of extended field values to the same format as for List / API upload during processing. This has been done because extending fields processing is happening both for List / API uploading and claim update.
* [OSDEV-788](https://opensupplyhub.atlassian.net/browse/OSDEV-788) - Re-written logic for New_Facility/Automatic_Match/Potential_Match when we collect & save data for FacilityListItemTemp/FacilityMatchTemp. That fixed issue with option `create` equal `False` for API requests.
* [OSDEV-1027](https://opensupplyhub.atlassian.net/browse/OSDEV-1027) - Fix rendering of the Average Lead Time section

### What's new
* [OSDEV-1049](https://opensupplyhub.atlassian.net/browse/OSDEV-1049) Update Release protocol.
* [OSDEV-922](https://opensupplyhub.atlassian.net/browse/OSDEV-922) Consent Message. Update wording of consent opt in message on Open Supply Hub. A user who verifies Open Supply Hub for the first time can see the updated message.
* [OSDEV-1068](https://opensupplyhub.atlassian.net/browse/OSDEV-1068) - Created report that shows the number of records from the api_facilitymatch table for contributors: 2060, 1045, 685, 3356

### Release instructions
* Update code.
* Apply DB migrations up to the latest one.


## Release 1.12.0

## Introduction
* Product name: Open Supply Hub
* Release date: May 18, 2024

### Database changes

#### Migrations
* 0143_create_facility_claim_attachment_table.py - create api_facilityclaimattachments table to store claimant attachments per facility claim
* 0144_remove_unnecessary_columns_from_facility_claim.py - This migration replaces the old `index_approved_claim` function with a similar one that does not index the `preferred_contact_method` field. Additionally, the migration removes `email` and `preferred_contact_method` from the `FacilityClaim` model and the respective history table.

#### Schema changes
* [OSDEV-931](https://opensupplyhub.atlassian.net/browse/OSDEV-931) - Since `email` and `preferred_contact_method` are no longer necessary for the claim form, they have been removed from the `FacilityClaim` model and the respective history table. Additionally, the old `index_approved_claim` function has been replaced with a similar one that does not index the `preferred_contact_method` field.

### Code/API changes
* [OSDEV-1021](https://opensupplyhub.atlassian.net/browse/OSDEV-1021) Update the release protocol. The release protocol has been updated with the recent changes. Has been added the section about reloading DedupeHub and QA notification.
* [OSDEV-997](https://opensupplyhub.atlassian.net/browse/OSDEV-997) - A new method, `message_claimant`, was added to the `FacilityClaimViewSet` for handling a POST request on the url-path `message-claimant` for messages to the claimant.
Mail templates for the message to the claimant and the claims team signature were also added.

### Architecture/Environment changes
* [OSDEV-897](https://opensupplyhub.atlassian.net/browse/OSDEV-897) FE(React) app. An appropriate local Docker environment is configured for the application. A local Docker environment has been created for the React application. Renamed the `app` folder to `react` to be clearer in the project. Replaced name in the code base. Removed unnecessary commands.
* [OSDEV-862](https://opensupplyhub.atlassian.net/browse/OSDEV-862) Fix `DB - Save Anonymized DB` / `DB - Apply Anonymized DB` workflows:
  - run actions on self-hosted runners to eliminate `lack of storage` issue that happens on github's runners.
  - use the `Test` environment for  `DB - Save Anonymized DB` action
* [OSDEV-989](https://opensupplyhub.atlassian.net/browse/OSDEV-989) - The Strategy pattern was utilized to consolidate the processing of new facilities received from both API requests and list uploads. The code responsible for executing this processing was refactored, and new classes were implemented:
    * ProcessingFacility - abstract class for facility processing
    * ProcessingFacilityList - class to process a facility list
    * ProcessingFacilityAPI - class to process a facility from an API request
    * ProcessingFacilityExecutor - class defines which interface to execute for the processing of a facility
* Resource allocation has been optimized for the Test environment. The number of ECS tasks in the Test environment has been reduced from 4 to 2, while maintaining system stability.
* [OSDEV-870](https://opensupplyhub.atlassian.net/browse/OSDEV-870) - In `docker-compose` for the `api-app`  added dependency that helps to fix connection with the database during tests pipelines for Dedupe-Hub:
* [OSDEV-1001](https://opensupplyhub.atlassian.net/browse/OSDEV-1001) - Deploy OpenSearch service to OS Hub infrastructure.
```
database:
    condition: service_healthy
```
* [OSDEV-1024](https://opensupplyhub.atlassian.net/browse/OSDEV-1024) - Dedupe Hub. Revise service configurations and refine gazetteer retraining. Remove option `--reload` & decrease number of workers in Dedupe Hub service configuration. Refactor initial rebuilding of gazetteer.
* [OSDEV-885](https://opensupplyhub.atlassian.net/browse/OSDEV-885) - Implement option to reset database for `Dev`, `Test` and `Pre-prod` environmet to `Deploy to AWS` pipleine
* [OSDEV-1002](https://opensupplyhub.atlassian.net/browse/OSDEV-1002) - The following changes have been done:
    * Prepared initial AWS infrastructure via Terraform for the Logstash service, including configuring AWS EFS storage to save the pointer of the last run for the jdbc plugin. Essentially, after deploying updated Terraform code to an environment, ECS task definition, ECR repository, ECS service, along with EFS storage, will be set up for Logstash to function.
    * Moved the PoC solution of the Logstash + Elasticsearch setup to the repository to avoid losing it. Further work is needed as the solution requires development and is not functioning smoothly.
* In response to recent stability observations of the staging environment, resource allocation has been optimized by reducing the number of ECS tasks from 8 to 6 for the Django app instances, thus maintaining system stability.

### Bugfix
* [OSDEV-870](https://opensupplyhub.atlassian.net/browse/OSDEV-870) - The returning confirm/reject URLs were fixed when a facility has been matched. Changes were made to the Dedupe-Hub to prevent adding rows with empty fields to the `api_facilitymatch` and `api_facilitymatchtemp` tables when the count of matches is more than one.
* [OSDEV-744](https://opensupplyhub.atlassian.net/browse/OSDEV-744) - API. When user want to confirm/reject potential_match it didn't found a match through `id`, was fixed by provided valid `id` from `api_facilitymatch` table.
* [OSDEV-1052](https://opensupplyhub.atlassian.net/browse/OSDEV-1052) - Replace data@opensupplyhub by claims@opensupplyhub in the Frontend

### What's new
* [OSDEV-975](https://opensupplyhub.atlassian.net/browse/OSDEV-975) Reporting. Number of facilities with at least one extended field.`Facilities with Extended Field Data` report has been rewritten from Django ORM to SQL to optimize and speed up time of the report generation. Added two columns `With At Least 1 Extended Field` and `Sector`.
* [OSDEV-945](https://opensupplyhub.atlassian.net/browse/OSDEV-945) - Facility Claim. Update text of claim link on profile to "I want to claim this production location".
* [OSDEV-745](https://opensupplyhub.atlassian.net/browse/OSDEV-745) - New "Portuguese" translated resources option added to international menu.
* [OSDEV-944](https://opensupplyhub.atlassian.net/browse/OSDEV-944) - Facility claims. Short-term new screen for claim documentation.
* [OSDEV-931](https://opensupplyhub.atlassian.net/browse/OSDEV-931) - The following features have been implemented:
    * Made the Email field in the claim form uneditable, setting the claimer's email as the default value for this field.
    * Removed the _Preferred method of contact_ field from both the claim form and the claim details page in the admin dashboard.
    * Implemented redirecting a user to the claim page after navigating to the login page via the CTA link on the claim page for unauthorized users and successful login.
* [OSDEV-997](https://opensupplyhub.atlassian.net/browse/OSDEV-997) - Facility Claims. A new button, 'Message Claimant' has been added to the update status controls on the Facility Claim Details page. After successfully sending a message, the message text is recorded in the Claim Review Notes.

### Release instructions
* Update code.
* Apply DB migrations up to the latest one.
* Run the index_facilities_new management command.


## Release 1.11.0

## Introduction
* Product name: Open Supply Hub
* Release date: April 20, 2024

### Code/API changes
* [OSDEV-923](https://opensupplyhub.atlassian.net/browse/OSDEV-923) [Uptime] Added more logs around API/List uploads & Dedupe Hub match processing
* [OSDEV-606](https://opensupplyhub.atlassian.net/browse/OSDEV-606) Contributor Sort: Allow for ascending sort of contributors on the Map page. The sort_by parameter submits type of sorting order for facilities. Default sorting will be primary by public contributors count descending and secondary by name ascending/descending and contributors count ascending.

### Architecture/Environment changes
* [OSDEV-990](https://opensupplyhub.atlassian.net/browse/OSDEV-990) - Implement a ContriCleaner facade class to simplify interaction with client code. With this change, the client code only needs to instantiate the ContriCleaner class, pass the input data, and then call the `process_data` method without the need to define strategies or other details. This abstraction helps streamline the process and encapsulate complexity.
* [OSDEV-991](https://opensupplyhub.atlassian.net/browse/OSDEV-991) - Implement a chain of pre-validation and serialization handlers in the ContriCleaner to streamline data processing. Additionally, refactor the CompositeRowSerializer to set up leaf serializers using a specialized method, ensuring loose coupling between the CompositeRowSerializer and leaf serializers. Lastly, separate serialization and validation tasks from parsing in the ContriCleaner library for improved modularity and maintainability.
* [OSDEV-1000](https://opensupplyhub.atlassian.net/browse/OSDEV-1000) - A new class `ProcessingFacility` was created that will be responsible for managing the processing of new facilities from both API requests and list uploads. The functionality of processing a new facility received from an API request, which was previously in `facilities_view_set.py`, has been moved to `processing_facility.py`.
* [OSDEV-1007](https://opensupplyhub.atlassian.net/browse/OSDEV-1007) - The functionality of processing a new facility received from list uploads, which was previously in `facility_list_view_set.py`, has been moved to `create_facility.py`.
* [OSDEV-927](https://opensupplyhub.atlassian.net/browse/OSDEV-927) - Reduce resources allocated for bastions to t3.nano.
* [OSDEV-805](https://opensupplyhub.atlassian.net/browse/OSDEV-805) - Make Environment and project tag to be applied to all resources by defaul.
* [OSDEV-862](https://opensupplyhub.atlassian.net/browse/OSDEV-862) - Add `Save Anonymized DB` and `Apply Anonymized DB` actions that provde possibility to save anonymized dump to S3 bucket and then resotre Test or Pre-Prod environment from dump stored on S3.
* [OSDEV-859](https://opensupplyhub.atlassian.net/browse/OSDEV-859) - Creates task-definitation for scheduled task that
  * creates temporary postgresdb instance from latest production snaphsot in the `test` AWS account
  * run anonymization query
  * saves anonymized snapshot and removes the instance
* In response to recent stability observations, resource allocation has been optimized, reducing the number of ECS tasks in both production and pre-production environments from 16 to 12, maintaining system stability.

### Bugfix
* [OSDEV-996](https://opensupplyhub.atlassian.net/browse/OSDEV-996) The default sorting order for embedded maps was broken (changed to Descending by # Contributors). The default sorting order for embedded maps has been fixed (changed it back to Ascending by Name).
* [OSDEV-857](https://opensupplyhub.atlassian.net/browse/OSDEV-857) [Bug] Pre-prod isn't deleted by the 'terraform destroy' script. Command for destroying repositories on AWS pre-prod has been added.
* [OSDEV-888](https://opensupplyhub.atlassian.net/browse/OSDEV-888) - Facility Profile. An error occurs when trying to open a facility from the Status Reports page. The error occurred due to activity reports with the status `pending` containing fields with `null` values and these values pass to the `format_date` function as an argument. Modified the `get_activity_reports` method in the `FacilityIndexDetailsSerializer` to prevent passing a falsy `date` argument into the `format_date` function.
* [OSDEV-984](https://opensupplyhub.atlassian.net/browse/OSDEV-984) - Facility list upload. Header validation is failing, even though all the required columns and data are filled. Prepared basic implementation for ContriCleaner to validate headers (required fields) on early stage.
* [OSDEV-660](https://opensupplyhub.atlassian.net/browse/OSDEV-660) - Remove punctuation issues with duplicated commas and double quotes while facility list uploading.
* [OSDEV-986](https://opensupplyhub.atlassian.net/browse/OSDEV-986) - Fix the population of the custom data points uploaded via lists. Ensure that the full list header is saved in the database, and that the raw data for each facility list item is saved as a string of strings, with each value separated by a comma. This way, it helps maintain backward compatibility with the functionality responsible for displaying custom data points on the embedded maps. Also, revert to the previous default logic, which saves the sector as `Unspecified` when sector, sector_product_type, or product_type have empty values.
* [OSDEV-966](https://opensupplyhub.atlassian.net/browse/OSDEV-966) - Character limit validation has been implemented in the ContriCleaner library for name, address, and sector values. It enforces a maximum length of 200 characters for both the name and address values, and restricts sector values to 50 characters each. This fix addresses the issue where user uploads containing such invalid data caused requests to fail with unexpected errors.

### What's new
* [OSDEV-974](https://opensupplyhub.atlassian.net/browse/OSDEV-974) Reporting. Contributor type by %. Admin sees in the report data for the percent of data contributors on the platform by type (this should be in percent format with two decimal places shown), only accounts that have contributed data, the data should be ordered by most recent to oldest month and display mid-month values.
* [OSDEV-912](https://opensupplyhub.atlassian.net/browse/OSDEV-912) Facility Claim. Disable editing of name and address. The Facility name (English language) & Address fields of the claim details page have been removed and cannot be edited by the claimant.
* [OSDEV-571](https://opensupplyhub.atlassian.net/browse/OSDEV-571) Claimed Facility Details. Make the "Sector" field a dropdown instead of free text field. The `Sector` field became a dropdown that is pre-populated with the platform’s sector list from Django.
* [OSDEV-962](https://opensupplyhub.atlassian.net/browse/OSDEV-962) Update Release protocol. The Release protocol has been updated after the automatization of manual processes such as creating a release branch, restoring DB, deploy to AWS.
* [OSDEV-972](https://opensupplyhub.atlassian.net/browse/OSDEV-972) Reporting. Updating "Facility Uploads" report. Joined one table from two reports and added columns.New table with such columns:
`month`, `Total # of list uploads` in a given month (these are uploads that come from external contributors, NOT OS Hub team members), `# of public list uploads` in a given month (these are uploads that come from OS Hub team members AND have “[Public List]” in the contributor name), `Total facility listItems` uploaded in a given month, `# of Facilities` from Public Lists, `Total Facilities w/ status = new facility`, `# Public List Facilities w/ status = new facility`. Data is ordered from most recent to oldest
* [OSDEV-913](https://opensupplyhub.atlassian.net/browse/OSDEV-913) Claim. Updated the submitted claim auto-reply message for email template.
* [OSDEV-914](https://opensupplyhub.atlassian.net/browse/OSDEV-914) Claim. Updated the approved claim auto-reply message for email template

### Release instructions
* Update code.


## Release 1.10.0

## Introduction
* Product name: Open Supply Hub
* Release date: March 23, 2024

### Database changes

#### Migrations
* 0141_delete_contributor_webhooks.py - deletes `ContributorWebhook` model
* 0142_introduce_temporary_endpoint_switcher_for_list_uploads.py - This migration introduces a temporary API endpoint switcher for list uploads.

#### Schema changes
* [OSDEV-893](https://opensupplyhub.atlassian.net/browse/OSDEV-893) - Introduce a temporary API endpoint switcher for list uploads to enable switching to the old list upload API endpoint if the new endpoint affects production uptime.

### Code/API changes
* [OSDEV-832](https://opensupplyhub.atlassian.net/browse/OSDEV-832) API. Provide admins with a way to retrieve a user's call count in real time. Admin can see the report `API requests by user` with the number of successful and unsuccessful requests a user has made up to the current date.
* [OSDEV-831](https://opensupplyhub.atlassian.net/browse/OSDEV-831) - API. Handle Geocode errors w/ system error code when upload facility using endpoint.

### Architecture/Environment changes
* [OSDEV-693](https://opensupplyhub.atlassian.net/browse/OSDEV-693) Implement a GitHub action that applies migrations on given environment. Run migrations for `Test` environment via CLI command.
* [OSDEV-910](https://opensupplyhub.atlassian.net/browse/OSDEV-910) Add separated code quality pipelines for contricleaner, countries, django-api and frontend. After checking, it creates a code coverage report showing each particular app's code coverage. Add separated code quality jobs for code formatters.
* [OSDEV-702](https://opensupplyhub.atlassian.net/browse/OSDEV-702) Integrate a new module named `contricleaner` separately, designed to parse and validate data from various sources such as json, csv, and xls.
Move `countries` to a separate module so that it becomes possible to use both `django` and `contricleaner`.
* [OSDEV-893](https://opensupplyhub.atlassian.net/browse/OSDEV-893) - Implement CSV and XLSX file parser strategies in the ContriCleaner library, and incorporate preliminary cleanup during parsing.
* [OSDEV-915](https://opensupplyhub.atlassian.net/browse/OSDEV-915) Upgrade Kafka tools to version 3.5.2
* [OSDEV-877](https://opensupplyhub.atlassian.net/browse/OSDEV-877) Make migration run as part of "Deploy to AWS" workflow
* [OSDEV-851](https://opensupplyhub.atlassian.net/browse/OSDEV-851) Place 'terraform.tfvar' files to repository and move sensitive info to private repository opensupplyhub/ci-deployment/
* [OSDEV-938](https://opensupplyhub.atlassian.net/browse/OSDEV-938) Move cleanup helper functions to the serializer
* [OSDEV-851](https://opensupplyhub.atlassian.net/browse/OSDEV-851) Place 'terraform.tfvar' files to repository and move sensitive info to private repository opensupplyhub/ci-deployment
* [OSDEV-894](https://opensupplyhub.atlassian.net/browse/OSDEV-894) Implement Contricleaner library into create facility API endpoint (`facilities_view_set.py`)
* [OSDEV-536](https://opensupplyhub.atlassian.net/browse/OSDEV-536) In the Contricleaner library, implement parsing of fields `sector_product_type`, `sector`, and `product_type` based on commas and vertical bars.
* [OSDEV-760](https://opensupplyhub.atlassian.net/browse/OSDEV-760) In the Contricleaner library, implement parsing of fields `facility_type_processing_type`, `facility_type`, and `processing_type` based on commas and vertical bars.
* [OSDEV-893](https://opensupplyhub.atlassian.net/browse/OSDEV-893) - Implement the ContriCleaner parser for parsing facility lists immediately after list upload.

### Bugfix
* [OSDEV-549](https://opensupplyhub.atlassian.net/browse/OSDEV-549) Facility Search. Search button overlaps dropdown items. Dropdown items in search were made not to overlapping with button and containers in `Potential matches table` and `Find facility` search. The `isSideBarSearch` flag has been added to all search components to render properly regarding the place where the select is rendering.
* [OSDEV-943](https://opensupplyhub.atlassian.net/browse/OSDEV-943) Verified badges. The claim/verified icon on profiles is cut off at the bottom. The icons have been fixed and show properly.
* [OSDEV-716](https://opensupplyhub.atlassian.net/browse/OSDEV-716) Search. Lost refresh icon. The refresh icon has been made visible.
* [OSDEV-918](https://opensupplyhub.atlassian.net/browse/OSDEV-918) - ContriBot. New lists are not populating in Monday board and are not sent to slack. Added validation to throw an error for users who upload a facility list with `|` in the description field.
* [OSDEV-644](https://opensupplyhub.atlassian.net/browse/OSDEV-644) Error when trying to delete a facility with only one contributor in case that logic to clear FacilityClaimReviewNote table records missed.

### What's new
*  [OSDEV-861](https://opensupplyhub.atlassian.net/browse/OSDEV-861) API. The `API Notifications` tab has been removed so that users do not get confused about what it is, since the functionality does not exist for them. `Token:` as a header has been added above the API key on the `API` tab.
* [OSDEV-917](https://opensupplyhub.atlassian.net/browse/OSDEV-917) My Account Menu. Update order of the settings tabs. `NON-admin` user sees: My Facility / My Lists / Settings / Logout and `Admin` user sees: Dashboard / My Facility / My Lists / Settings / Logout
* [OSDEV-728](https://opensupplyhub.atlassian.net/browse/OSDEV-728) - Include `sector` data in the response of the `api/facilities/` API endpoint for the GET request, similar to what is provided in the `api/facilities/{id}` API endpoint.
* [OSDEV-802](https://opensupplyhub.atlassian.net/browse/OSDEV-802) - Distinguish API user and contributor id in the error message that pass to the Rollbar.

### Release instructions
* Update code.
* Apply DB migrations up to the latest one.


## Release 1.9.0

## Introduction
* Product name: Open Supply Hub
* Release date: February 24, 2024

### Database changes

#### Migrations
* 0135_disable_duplicates_and_lowercase_all_emails.py - implementing all emails to lowercase and disables duplicates
* 0136_remove_indexing_unnecessary_emails.py - This migration replaces the old `index_activity_reports_info` and `index_approved_claim` functions with similar ones that do not index emails.
* 0137_add_renewal_period_field.py - add new field to api_apilimit table & rename existing one.
Updated existing users api_apilimit records renewal_period value.
* 0138_remove_ppe_fields.py - This migration removes the PPE fields from the Facility, FacilityIndex, FacilityListItem, FacilityListItemTemp, HistoricalFacility models.
* 0139_remove_ppe_switch.py - This migration removes the ppe switch.
* 0140_remove_indexing_ppe_fields.py - This migration updates indexing functions to not index PPE fields.

#### Schema changes
* [OSDEV-835](https://opensupplyhub.atlassian.net/browse/OSDEV-835) - Since the FacilityIndex model is primarily used to store cached facility data and display it publicly via the `/facilities/{id}` API endpoint, only public data can be shown. Therefore, caching emails to the FacilityIndex model was removed from the PostgreSQL indexing functions. All instances where emails are publicly displayed have been removed. The only remaining field is `ppe_contact_email`, but all functionality and code related to PPE will be deleted in this [OSDEV-562](https://opensupplyhub.atlassian.net/browse/OSDEV-562) ticket.
* [OSDEV-562](https://opensupplyhub.atlassian.net/browse/OSDEV-562) - Remove PPE fields (ppe_product_types, ppe_contact_email, ppe_contact_phone, ppe_website, ppe) from the `api_facility`, `api_facilityindex`, `api_facilitylistitem`, `api_facilitylistitemtemp`, `api_historicalfacility`. Remove this fields from indexing processes.

### Code/API changes
* [OSDEV-562](https://opensupplyhub.atlassian.net/browse/OSDEV-562) - Remove code related to PPE (ppe_product_types, ppe_contact_email, ppe_contact_phone, ppe_website, ppe) field from `/src/app`
* [OSDEV-562](https://opensupplyhub.atlassian.net/browse/OSDEV-562) - Remove code related to PPE (ppe_product_types, ppe_contact_email, ppe_contact_phone, ppe_website, ppe) field from `/src/dedupe-hub`
* [OSDEV 562](https://opensupplyhub.atlassian.net/browse/OSDEV-562) Remove code related to PPE (ppe_product_types, ppe_contact_email, ppe_contact_phone, ppe_website, ppe) from `/src/django`

### Architecture/Environment changes
* [OSDEV-829](https://opensupplyhub.atlassian.net/browse/OSDEV-673) Makes `minimum-ratio: 1` It allows to push code with less than 1% diff from main.

### Bugfix
* [OSDEV-848](https://opensupplyhub.atlassian.net/browse/OSDEV-848) When a user tries to create an account with an email that exists in the DB but with a different case of letters, the system returns "An error prevented signing up". Has been fixed to "A user with that email already exists."
* [OSDEV-673](https://opensupplyhub.atlassian.net/browse/OSDEV-673) When a user calls the endpoint `facility/id/history`, instead of a response, receives the error "TypeError: the JSON object must be str, bytes or bytearray, not list", in particular, this happened with the PK20190913BBJ2Y facility. A list with one element (a dictionary) was passed to the function, so an error occurred when trying to index the list with a string. Fixed.

### What's new
* API. Include token and call info on API settings tab.[OSDEV-752](https://opensupplyhub.atlassian.net/browse/OSDEV-752). Users can access a tab called `API` in account settings.From this tab, they can generate/retrieve their token and see their `API call allowance`, `current call count` and their `renewal period`.
* Make login non-case sensitive. [OSDEV-628](https://opensupplyhub.atlassian.net/browse/OSDEV-628). When the user creates an account email saving in lowercase. User  could login with any variations of casing as long as the characters are the same.
* API. Enable token generation based on API permissions in Django. [OSDEV-729](https://opensupplyhub.atlassian.net/browse/OSDEV-729). Updated Settings page to show/hide token tab by user groups. Forbid access to generate token for API if user didn't have permission groups.
* [OSDEV-219](https://opensupplyhub.atlassian.net/browse/OSDEV-219). Data moderator can merge potential match facilities from Confirm / Reject screen.
* [OSDEV-835](https://opensupplyhub.atlassian.net/browse/OSDEV-835) - Remove the display of emails in the `activity_reports` section of the `facilities/{id}` API endpoint, as email information is private.
* [OSDEV-525](https://opensupplyhub.atlassian.net/browse/OSDEV-525). Add Latitude and Longitude labels on facility page.
* API. Add a flag on API Limit page to indicate if package renews monthly or yearly. [OSDEV-781](https://opensupplyhub.atlassian.net/browse/OSDEV-781) Updated logic to support montly & yearly limitation count reset for API calls.

### Release instructions
* Update code.
* Apply DB migrations up to the latest one.
* Run the index_facilities_new management command.


## Release 1.8.0

## Introduction
* Product name: Open Supply Hub
* Release date: January 27, 2024

### Code/API changes
* [OSDEV-690](https://opensupplyhub.atlassian.net/browse/OSDEV-690) - Correct all existing lint errors to ensure that code quality checks pass successfully via GitHub Actions and can detect new linting errors but not the old ones.
* [OSDEV-719](https://opensupplyhub.atlassian.net/browse/OSDEV-719) Introduce FacilityDownloadSerializerEmbedMode FacilityDownloadSerializer, replace FacilityIndexDownloadSerializer with combination of FacilityDownloadSerializerEmbedMode and FacilityDownloadSerializer
* [OSDEV-732](https://opensupplyhub.atlassian.net/browse/OSDEV-732) Fix issue with circular dependencies between `util.js` and `constants.jsx` modules in React app

### Architecture/Environment changes
* [OSDEV-690](https://opensupplyhub.atlassian.net/browse/OSDEV-690) - Configure running the code quality workflow as part of the continuous integration (CI) for each commit to a pull request. Both frontend (FE) and backend (BE) tests are executed, along with their respective linters. Additionally, `shellcheck` is applied to scripts within the scripts folder.
* [OSDEV-691](https://opensupplyhub.atlassian.net/browse/OSDEV-691) - Implement parallel job running for BE, FE, and bash script code quality checks. Three new scripts were created and can be used to run the same checks during local development to verify BE, FE, and bash scripts in the ./scripts folder.
* [OSDEV-692](https://opensupplyhub.atlassian.net/browse/OSDEV-691) - Implement code coverage checks for the React and Django apps using `barecheck/code-coverage-action` and generated code coverage `lcov` files. For the React app, code coverage is based on Jest tests, and for the Django app, it is based on unittest tests. If code coverage decreases, the job fails, preventing the PR from merging.
* [OSDEV-740](https://opensupplyhub.atlassian.net/browse/OSDEV-740) - Setup module for mocking Redux store (`redux-mock-store"`)
* [OSDEV-733](https://opensupplyhub.atlassian.net/browse/OSDEV-733) - Setup React test library module (`@testing-library`)

### Bugfix
* [OSDEV-718](https://opensupplyhub.atlassian.net/browse/OSDEV-718) - Fixed issue with user profile populating to other components.
* [OSDEV-727](https://opensupplyhub.atlassian.net/browse/OSDEV-720) - Downloading facilities with for Bangladesh is working again [https://opensupplyhub.org/facilities?countries=BD&sectors=Apparel](https://opensupplyhub.org/facilities?countries=BD&sectors=Apparel)

### What's new
* [OSDEV-241](https://opensupplyhub.atlassian.net/browse/OSDEV-241) - Searches with accented characters return results for accented and non accented characters.
### Database changes

#### Migrations
* 0134_remove_sources_without_contributor.py -  Remove records from the Source table where the contributor is null and remove all data related to these records

### Release instructions
* Update code
* Run migration up to 0134


## Release 1.7.3

## Introduction
* Product name: Open Supply Hub
* Release date: January 12, 2024

### Bugfix
* [OSDEV-736](https://opensupplyhub.atlassian.net/browse/OSDEV-736) Removed logic to handle text only match response data as it already removed from matching functionality in Dedupe Hub. Previously it bring an error on response for user when potential match happened.

## Release 1.7.2

## Introduction
* Product name: Open Supply Hub
* Release date: January 09, 2024

### Bugfix
* [OSDEV-721](https://opensupplyhub.atlassian.net/browse/OSDEV-721) Fixed issue with potential match logic when get facility data of match, previously it take facility id from Facility List Item, but it's wrong for Potential Match status as there is always NULL, facility id should be taken from Facility Match record in this case of Potential Match status.

## Release 1.7.1

## Introduction
* Product name: Open Supply Hub
* Release date: December 21, 2023

### Bugfix
* Fixed issue with Facility Upload API error by covered a case when facility object didn't exist (create=false) & updated timeout value while waiting to produce kafka topic message [OSDEV-713](https://opensupplyhub.atlassian.net/browse/OSDEV-713)
* [OSDEV-714](https://opensupplyhub.atlassian.net/browse/OSDEV-714) - Users can now use the map on the search page simultaneously without missing any tiles. Before fixing this issue, if the map requested tiles that weren't cached, one user might not receive all the tiles. With the bug fixed, the tile generation logic can handle multiple requests at the same time, ensuring all users get the tiles they need for the map based on their search requests.

### Code/API changes
* [OSDEV-714](https://opensupplyhub.atlassian.net/browse/OSDEV-714) - `select_for_update` and `get_or_create` have been implemented in the `retrieve_cached_tile` function to ensure that if another thread attempts to `select_for_update()`, it will block at the `get_or_create()` until the first thread's transaction commits. The `get_tile` function, which serves as an API endpoint handler for tile generation, was implemented as an atomic transaction to facilitate the use of `select_for_update()` and maintain the lock until the end of the transaction. This approach helps to prevent crashes from parallel requests attempting to create a cache record with the same primary key, corresponding to the full URL path.
* [OSDEV-711](https://opensupplyhub.atlassian.net/browse/OSDEV-711) - Make JS code related to load testing for tile generation more universal so that they can work with the HAR file provided by the developer. For that, the `ZOOM_HAR_PATH` environment variable was introduced. More test cases for tile generation were added to test the environment close to production, focusing on densely saturated regions with facilities, such as China and India. The README.md file for the load tests was updated to reflect the changes made.


## Release 1.7.0

## Introduction
* Product name: Open Supply Hub
* Release date: December 19, 2023

### Database changes

#### Migrations
* 0130_introduce_separate_data_gathering_functions_for_the_index_table_columns.py - This migration:
    - rename `api_facilityindexnew` -> `api_facilityindex`
    - introduces separate data-gathering functions for the `api_facilityindexnew` table columns and makes the `index_facilities` and `index_facilities_by` procedures use them.
    This migration is irreversible.
* 0131_introduce_sql_triggers_instead_of_django_signals.py - This migration introduces SQL triggers instead of Django signals. The migration is revertable.
* 0132_add_moderation_mode_field.py - This migration adds the field `is_moderation_mode` to table `api_user`.
* 0133_introduce_tile_caching.py - This migration creates the TileCache table and the DynamicSetting table. This migration is reversible.

#### Schema changes
* [OSDEV-622](https://opensupplyhub.atlassian.net/browse/OSDEV-622) - Separate data-gathering functions were created for the `api_facilityindexnew` table columns to collect data independently of the main procedure. The `index_facilities` and `index_facilities_by` procedures were updated to use new separate functions for collecting data for the `api_facilityindexnew` table columns that require long SQL queries.
* [OSDEV-595](https://opensupplyhub.atlassian.net/browse/OSDEV-595) - Rename FacilityIndexNew to FacilityIndex
* [OSDEV-623](https://opensupplyhub.atlassian.net/browse/OSDEV-623), [OSDEV-624](https://opensupplyhub.atlassian.net/browse/OSDEV-624), [OSDEV-638](https://opensupplyhub.atlassian.net/browse/OSDEV-638) - New SQL triggers have been introduced to handle changes in the `api_contributor`, `api_extendedfield`, `api_facility`, `api_facilityclaim`, `api_facilitylistitem`, `api_facilitymatch`, `api_source`, and `api_facilitylist` tables at the database level. This change is essential for the future functionality of DedupeHub, which will communicate directly with the database. All the Django signals have been removed. Additionally, reindexing of the necessary columns of the index table has been transferred to these triggers, eliminating the need for the large SQL procedure previously used in conjunction with Django signals.
* [OSDEV-637](https://opensupplyhub.atlassian.net/browse/OSDEV-637) - Add field `is_moderation_mode` to table `api_user`.
* [OSDEV-687](https://opensupplyhub.atlassian.net/browse/OSDEV-687) - The TileCache table was created to store cached tiles, and the DynamicSetting table was established to dynamically control app settings, specifically the expiration time of cached tiles.

### Code/API changes
* Update copy for "example" entries for List & Description fields & Contributor list page:
    - Update copy of Facility List example to: example: **Your Organization’s Name** Facility List June 2023
    - Update copy of Facility Description example to: example: This is the **Your Organization’s Name** list of suppliers for their retail products valid from Jan 2023 to June 2023
    - Update copy of rejected message to: "This list was rejected and will not be processed."
[OSDEV-640](https://opensupplyhub.atlassian.net/browse/OSDEV-640)
* In the Facility Claim Request form the field 'Preferred method of contact' has been done not mandatory. - [OSDEV-560](https://opensupplyhub.atlassian.net/browse/OSDEV-560)
* The new parameter `is_moderation_mode` has been added to GET and POST requests of the `/user-profile/{ID}/` API endpoint. - [OSDEV-637](https://opensupplyhub.atlassian.net/browse/OSDEV-637)
* [OSDEV-687](https://opensupplyhub.atlassian.net/browse/OSDEV-687) - Implement cache logic for the get_tile view to either use a cached tile or generate a new tile for caching. When a user interacts with the map and makes a new request for a tile, the system checks if the requested tile, identified by its path, is already cached in the database. If the tile is already cached in the TileCache table, the cached tile binary data is retrieved and returned, avoiding the need to regenerate the tile for improved performance. Each cached tile has a default expiration period of 604,800 seconds (7 days). However, the admin can reconfigure this duration in the Django admin panel.
* Delete all Jenkins-related files since Jenkins is no longer in use.
* Move the maintenance page to the project repository, specifically to `src/maintenance`, to track the history of its changes.

### Architecture/Environment changes
* Remove FacilityDownloadSerializer and replace it with FacilityIndexDownloadSerializer
* Add a special Django management command, `install_db_exts`, that will install all the necessary PostgreSQL extensions for the database based on the required DB extensions for the 1.7.0 release.
* Create the `reset_database` Django management command that resets the database and repopulates it with fixture data, including facilities and matches. Update the `scripts/reset_database` shell script to include the call to this command, making it available for local development when it needs to be run inside the failed Django container for the first time. Also, rename shell scripts and affected management commands to enhance readability.

### Bugfix
* Increase amount of facilities downloaded to 100 per red and reduce time per request in 4-5 times
Fix issue with exceeding API requests. [OSDEV-557](https://opensupplyhub.atlassian.net/browse/OSDEV-442)

### What's new
* Updated copy for "example" entries for List & Description fields & Contributor list page
[OSDEV-640](https://opensupplyhub.atlassian.net/browse/OSDEV-640)
* The field 'Preferred method of contact' has been done not mandatory in the Facility Claim Request form. When the user fills this form he/she can skip this field. - [OSDEV-560](https://opensupplyhub.atlassian.net/browse/OSDEV-560)
* Data Moderator Profile. Implement the ability to activate the Merge function on the Facility Search page. - [OSDEV-637](https://opensupplyhub.atlassian.net/browse/OSDEV-637)
* [OSDEV-302](https://opensupplyhub.atlassian.net/browse/OSDEV-302), [OSDEV-667](https://opensupplyhub.atlassian.net/browse/OSDEV-667) - Enable data moderators to trigger merges from the search results screen. Checkboxes were added to the search page right before each item in the search results to allow users to select facilities for merging. A "Merge" button was also implemented to open the Merge modal window, where all the data about the selected facilities is downloaded.
* [OSDEV-684](https://opensupplyhub.atlassian.net/browse/OSDEV-684) Removed Google Translate Plug-In in the system & UI Element

### Release instructions
* apply migrations up to 0133_introduce_tile_caching.py
* apply command index_facilities_new


## Release 1.6.1

## Introduction
* Product name: Open Supply Hub
* Release date: November 8, 2023

### Database changes

#### Migrations
- 0130_facility_index_gin_index.py - implement indexes for fields on "api_facilityindexnew" table related to tile generation

#### Schema changes
* indexing fields in api_facilityindexnew
    * contrib_types
    * contributors_id
    * lists

### Architecture/Environment changes
* Reconfigure CPU resources so that every worker uses 2 cores - [OSDEV-657](https://opensupplyhub.atlassian.net/browse/OSDEV-657)
* Add Code Quality pipelines

### Bugfix
* Implement indexing of fields related to tile generation in api_facilityindexnew table [OSDEV-654](https://opensupplyhub.atlassian.net/browse/OSDEV-654)

### Release instructions
- apply migrations up to 0130_facility_index_gin_index.py


## Release 1.6.0

## Introduction
* Product name: Open Supply Hub
* Release date: November 4, 2023

### Database changes

#### Migrations
- 0126_add_tables_a_b_test.py - add tables api_facilitylistitemtemp & api_facilitymatchtemp for A/B Test purpose
- 0127_search_by_private_contributor_types.py - add contributor types from non-public lists to api_facilityindexnew table
- 0128_custom_text_implementation.py - creates custom_text SQL functions and updated index_facilities and index_facilities_by to use it
- 0129_delete_facility_index.py - removes api_facilityindex table

#### Schema changes
* introduce fields to api_facility_list_items
    * raw_json:JSON
    * raw_header:Text
* introduce table api_facilitylistitemfield - key-value storage for both mandatory and custom facility list item fields.
* introduce procedure custom_text - evaluates array required for advanced search by custom fields
* update index_facilities and index_facilities_by procedures to evaluate custom_text add custom_text_serach using custom_text from above
* introduce tables api_facilitylistitemtemp & api_facilitymatchtemp as a copy of api_facilitylistitem & api_facilitymatch for A/B Test to store match results
* remove api_facilityindex table

### Code/API changes
* Endpoint /contributor-lists/ has been deprecated
* The new endpoint /contributor-lists-sorted/ has been created: View Facility Lists that are both active and approved filtered by Contributor sorted by creation date and changed response type to list of objects.
- [OSDEV-218](https://opensupplyhub.atlassian.net/browse/OSDEV-218)
* Connect new tables (api_facilitylistitemtemp & api_facilitymatchtemp) to existing parsing & geocoding result storing
* Trigger matching process on Dedupe Hub through Kafka Producer on Django side
- [OSDEV-507](https://opensupplyhub.atlassian.net/browse/OSDEV-507)

### Architecture/Environment changes
* Update rollbar token - [OSDEV-581](https://opensupplyhub.atlassian.net/browse/OSHUB-581)
* Deployed Dedupe Hub standalone service & Kafka event streaming service for A/B Test purpose - [OSDEV-507](https://opensupplyhub.atlassian.net/browse/OSDEV-507)
* Kafka added to infrastructure (AWS MSK) - [OSDEV-428](https://opensupplyhub.atlassian.net/browse/OSDEV-428)
* Dedupe Hub service added to ECS Cluster - [OSDEV-430](https://opensupplyhub.atlassian.net/browse/OSDEV-430)
* Infrastructure environments not depended on python (django app environment) - [OSDEV-424](https://opensupplyhub.atlassian.net/browse/OSDEV-424)
* Reworked algorithm to manage DNS records - [OSDEV-414](https://opensupplyhub.atlassian.net/browse/OSDEV-414)
* Update AWS Terraform provider, move from Azavea repo & upgrade few modules for Terraform - [OSDEV-405](https://opensupplyhub.atlassian.net/browse/OSDEV-405)
* Replaced usage of FacilityIndex model by FacilityIndexNew.
* Removed FacilityIndex model
* Removed function get_custom_text
* Removed function index_custom_text from transactions
* Removed function index_extended_fields from transactions
* Removed function index_facilities from transactions
* Removed function index_sectors from transactions
* Removed get_sector_dict from transactions

### Bugfix
* Make search by non-public contributor types available [OSDEV-307](https://opensupplyhub.atlassian.net/browse/OSDEV-307)
* Make possibility to create embed map configuration for constributors with more than 2500 facilities [OSDEV-585](https://opensupplyhub.atlassian.net/browse/OSDEV-585)
* Make possibility to save data facilities even if they have no stored location [OSDEV-596](https://opensupplyhub.atlassian.net/browse/OSDEV-596)

### What's new
* Update README.md with the most recent information - [OSDEV-580](https://opensupplyhub.atlassian.net/browse/OSHUB-580)
* Update Rollbar's post_server_item tokens - [OSDEV-581](https://opensupplyhub.atlassian.net/browse/OSHUB-581)
* Contributor Lists. Order lists from a contributor by newest to oldest list - [OSDEV-218](https://opensupplyhub.atlassian.net/browse/OSDEV-218)

### Release instructions
- apply migrations up to 0124_itroduce_raw_json.py
- execute command fill_raw_json
- apply migrations up to 0129_delete_facility_index.py
- apply command index_facilities_new
