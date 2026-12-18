# Software Development Life Cycle (SDLC) for the opensupplyhub monorepo

## Overview

This document outlines the SDLC pillars of the opensupplyhub monorepo, as well as the steps and procedures to follow when preparing and releasing a new version of the system.

- [Schedule](#release-schedule)
- [General Information](#general-information)
  - [Requirements and key results](#requirements-and-key-results)
  - [Environments](#environments)
    - [Core environments](#core-environments)
    - [External collaboration environments](#external-collaboration-environments)
  - [Versioning](#versioning)
  - [Git branches and tags](#git-branches-and-tags)
    - [Feature branches](#feature-branches)
    - [Release branches and tags](#release-branches-and-tags)
    - [Hotfix branches](#hotfix-branches)
    - [Quick-fix branches](#quick-fix-branches)
- [Development and release of the new release version](#development-and-release-of-the-new-release-version)
  - [Duration of the development of the new release version](#duration-of-the-development-of-the-new-release-version)
  - [Introductory actions after starting the development cycle of the new release version](#introductory-actions-after-starting-the-development-cycle-of-the-new-release-version)
  - [Code freeze](#code-freeze)
  - [QA process](#qa-process)
    - [Preparation for release testing](#preparation-for-release-testing)
    - [Smoke testing on release day](#smoke-testing-on-release-day)
  - [Release to Production and Sandbox](#release-to-production-and-sandbox)
  - [Deployment to external collaboration environments](#deployment-to-external-collaboration-environments)
  - [Hotfixes](#hotfixes)
  - [Shut down the Pre-prod environment](#shut-down-the-pre-prod-environment)
  - [Post Release Notes](#post-release-notes)
  - [Reloading the DedupeHub](#reloading-the-dedupehub)
  - [Block loading of new production locations](#block-loading-of-new-production-locations)


## Release Schedule

| Version | Code Freeze Date | Release date | Responsible |
| --- | --- | --- | --- |
| v1.8.0 | January 22, 2024 | January 27, 2024 | @Vlad Shapik |
| v1.9.0 | February 19, 2024 | February 24, 2024 | @Vlad Shapik |
| v1.10.0 | March 18, 2024 | March 23, 2024 | @Nessa Drew |
| v1.11.0 | April 15, 2024 | April 20, 2024 | @Nessa Drew |
| v1.12.0 | May 14, 2024 | May 18, 2024 | @Vadim Kovalenko |
| v1.13.0 | May 29, 2024 | June 01, 2024 | @Vadim Kovalenko |
| v1.14.0 | June 12, 2024 | June 15, 2024 | @Oleksandr Mazur |
| v1.15.0 | June 26, 2024 | June 29, 2024 | @Oleksandr Mazur |
| v1.16.0 | July 10, 2024 | July 13, 2024 | @Roman Stolar |
| v1.17.0 | July 23, 2024 | July 27, 2024 | @Roman Stolar |
| v1.18.0 | August 6, 2024 | August 10, 2024 | @Vlad Shapik |
| v1.19.0 | August 20, 2024 | August 24, 2024 | @Vlad Shapik |
| v1.20.0 | September 03, 2024 | September 07, 2024 | @Anhelina Bohdanova |
| v1.21.0 | September 17, 2024 | September 21, 2024 | @Anhelina Bohdanova |
| v1.22.0 | October 15, 2024 | October 19, 2024 | @Vadim Kovalenko |
| v1.23.0 | October 29, 2024 | November 02, 2024 | @Vadim Kovalenko |
| v1.24.0 | November 12, 2024 | November 16, 2024 | @Oleksandr Mazur |
| v1.25.0 | November 26, 2024 | November 30, 2024 | @Oleksandr Mazur |
| v1.26.0 | December 10, 2024 | December 14, 2024 | @Nessa Drew |
| v1.27.0 | January 7, 2025 | January 11, 2025 | @Nessa Drew |
| v1.28.0 | January 21, 2025 | January 25, 2025 | @Vlad Shapik |
| v1.29.0 | February 4, 2025 | February 8, 2025 | @Vlad Shapik |
| v1.30.0 | February 25, 2025 | March 1, 2025 | @Vadim Kovalenko |
| v1.31.0 | March 4, 2025 | March 8, 2025 | @Roman Stolar |
| v2.0.0 | March 18, 2025 | March 22, 2025 | @Roman Stolar |
| v2.1.0 | April 1, 2025 | April 5, 2025 | @Nessa Drew |
| v2.2.0 | April 15, 2025 | April 19, 2025 | @Nessa Drew |
| v2.3.0 | April 25, 2025 | May 3, 2025 | @Oleksandr Mazur |
| v2.4.0 | May 9, 2025 | May 17, 2025 | @Oleksandr Mazur |
| v2.5.0 | May 23, 2025 | May 31, 2025 | @Vadim Kovalenko |
| v2.6.0 | June 6, 2025 | June 14, 2025 | @Vadim Kovalenko |
| v2.7.0 | June 20, 2025 | June 28, 2025 | @Roman Stolar |
| v2.8.0 | July 4, 2025 | July 12, 2025 | @Roman Stolar |
| v2.9.0 | July 18, 2025 | July 26, 2025 | @Vlad Shapik |
| v2.10.0 | August 1, 2025 | August 9, 2025 | @Vlad Shapik |
| v2.11.0 | August 29, 2025 | September 6, 2025 | @Vlad Shapik |
| v2.12.0 | September 12, 2025 | September 20, 2025 | @Vadim Kovalenko |
| v2.13.0 | September 26, 2025 | October 4, 2025 | @Vadim Kovalenko |
| v2.14.0 | October 10, 2025 | October 18, 2025 | @Vlad Shapik |
| v2.15.0 | November 6, 2025 | November 8, 2025 | @Vadim Kovalenko |
| v2.16.0 | November 25, 2025 | November 29, 2025 | @Roman Stolar |
| v2.17.0 | December 9, 2025 | December 13, 2025 | @Vadim Kovalenko |
| v2.18.0 | January 13, 2026 | January 17, 2026 | @Vlad Shapik |
| v2.19.0 | February 10, 2026 | February 14, 2026 | @Vlad Shapik |
| v2.20.0 | March 18, 2026 | March 21, 2026 | @Vadim Kovalenko |
| v2.21.0 | March 31, 2026 | April 4, 2026 | @Vadim Kovalenko |
| v2.22.0 | April 21, 2026 | April 25, 2026 | @Vlad Shapik |
| v2.23.0 | May 12, 2026 | May 15, 2026 | @Vlad Shapik |
| v2.24.0 | May 26, 2026 | May 29, 2026 | @Vadim Kovalenko |
| v2.25.0 | June 09, 2026 | June 12, 2026 | @Vadim Kovalenko |
| v2.26.0 | June 23, 2026 | June 26, 2026 | @Vlad Shapik |
| v2.27.0 | July 14, 2026 | July 17, 2026 | @Vlad Shapik |
| v2.28.0 | August 4, 2026 | August 7, 2026 | @Max Valencia |
| v2.29.0 | August 25, 2026 | August 28, 2026 | @Max Valencia |
| v2.30.0 | September 15, 2026 | September 18, 2026 | @Max Valencia |
| v2.31.0 | October 5, 2026 | October 9, 2026 | @Max Valencia |
| v2.32.0 | October 26, 2026 | November 2, 2026 | @James Jhonson |
| v2.33.0 | November 16, 2026 | November 23, 2026 | @Emily Tanabe |
| v2.34.0 | December 7, 2026 | December 14, 2026 | @Emily Oxford |

## General Information

### Requirements and key results

The Software Development Life Cycle (SDLC) aims to enhance the development and release process. Here are the key aspects:
- SDLC should streamline and optimize the development process for faster delivery.
- SDLC should prevent bugs from appearing in Production and Sandbox environments by executing all possible checks in the CI pipeline.
- SDLC should facilitate testing of features on real datasets no later than 2 days after implementation.
- SDLC should allow for an environment with real datasets, frozen code, and resources close to Production for the regression testing cycle before deploying to Production and Sandbox.
- SDLC should promote collaboration and communication among team members involved in the development and testing processes.

Key Results:
- Achieve zero regressions in the software.
- Maintain zero hotfixes between releases.
- Ensure 99.95% uptime for the deployed software.
- Complete the regression testing cycle within a specified timeframe.
- Validate the stability of features on real datasets immediately after implementation.
- Ensure testing on real dataset is conducted within the 2-day timeframe.
- Establish a robust environment for regression testing before deploying to Production.


### Environments

#### Core environments

The following list of environments could support [Requirements and key results](#requirements-and-key-results):

1. Feature Environment:
    - The virtual environment that runs code quality checks with the help of GitHub runners on each change in the GitHub pull request. It doesn't utilize any AWS resources.
2. [Development Environment](http://dev.os-hub.net):
    - The environment intended for quick and preliminary tests of new features and fixed bugs on seeded data by software developers immediately after merging into the `main` branch. This environment uses minimal AWS resources.
3. [Test Environment](http://test.os-hub.net):
    - The environment designed for testing new features and fixed bugs by QA and software engineers on real datasets. This environment utilizes average AWS resources and is manually deployed by QA Engineer as needed.
4. [Pre-Prod Environment](https://preprod.os-hub.net/):
    - The environment intended for use during the preparation for deploying to Production and Sandbox. All features and bug fixes should be verified here, as well as regression testing. It is supposed to be run only during the release process, five working days before the release. This environment uses maximum AWS resources to mirror the Production environment.

Read more about the existing environments in the [ENVIRONMENTS.md](./ENVIRONMENTS.md) file.

#### External collaboration environments

Environments deployed specifically for partners or third-party collaborators. These environments mirror the Production setup and are used to support integration or joint initiatives without affecting the core OS Hub platform.

1. RBA

Read more about the deployment process to these environments in the [Deployment to external collaboration environments](#deployment-to-external-collaboration-environments) section.


### Versioning

We follow semantic versioning (SemVer) for our releases. The version number is structured as MAJOR.MINOR.PATCH.

- MAJOR version is increased for incompatible API changes.
- MINOR version is increased for backward-compatible features.
- PATCH version is increased for backward-compatible bug fixes.


### Git branches and tags

#### Git flow of the opensupplyhub monorepo
![Git flow of the opensupplyhub monorepo](./diagrams/gitflow.drawio.svg)

#### Feature branches

Each new feature should reside in its own branch, which can be pushed to the central repository for backup and collaboration. Feature branches should use `main` as their parent branch. When a feature is complete, it gets merged back into `main`. Features should never interact directly with release branches or release tags.

#### Release branches and tags

Once `main` has acquired enough features for a release (or a predetermined release date is approaching), you run the `[Release] Init` GitHub workflow that creates a new release branch with a version number for the release. The release version number for release branches includes only the major and minor versions.

When the release branch is ready for release, run the `[Release] Deploy` workflow for each target environment (e.g., Sandbox, Production). This workflow automatically creates a Git tag that includes an environment-specific prefix along with the appropriate version number.
This workflow will also initiate the Deploy to AWS workflow and pass it the necessary parameters. If OpenSearch indexes and templates must be cleared, set **Which OpenSearch indexes and related templates to clear during deployment** to `production-locations`, `moderation-events`, or `both` (default: `none`).

#### Hotfix branches

Hotfix branches are utilized to quickly patch Production and Sandbox releases. They resemble release branches and feature branches, except they are based on a release branch instead of `main`. This is the branch that should fork directly from a release branch. As soon as the fix is complete, it should be merged into the release branch and, if the fix isn't dirty, into `main` as well. After manually running the `[Release] Deploy` workflow, two new tags with increased patch versions will be created, and the new version will be shipped to Sandbox and Production environments.
This workflow will also initiate the Deploy to AWS workflow and pass it the necessary parameters. If OpenSearch indexes and templates must be cleared, set **Which OpenSearch indexes and related templates to clear during deployment** to `production-locations`, `moderation-events`, or `both` (default: `none`).

#### Quick-fix branches

Quick-fix branches are utilized to quickly patch the release candidate that is being tested, avoiding the need for future hotfixes. They resemble hotfix branches, except they shouldn’t be released as tags with increased patch versions. This branch should fork directly from a release branch. Once the quick fix is complete, it should be merged into the release branch and, if the quick fix is clean, into the `main` branch as well. Quick fixes will be released along with other features in the release tags for Sandbox and Production.

## Development and release of the new release version

### Duration of the development of the new release version

The development of the new release version takes two weeks before it is released.


### Introductory actions after starting the development cycle of the new release version

Make sure that:
1. The version planned for release in two weeks is created in Jira and is indicated in all Jira tickets related to the upcoming release.
2. The start and release dates are set on the page of the release in Jira.
3. The draft with changes for the upcoming release is added to the RELEASE-NOTES.md file. Ensure the version of the release and its date are set for the change draft.
4. Verify that the release schedule in the RELEASE-PROTOCOL.md file is correctly filled.


### Code freeze

1. The default day for the code freeze is Friday, the last working day of the two-week development. However, the actual date of the code freeze is flexible and may be set earlier. The main objective is to prevent untested changes from being included in the release. To enhance communication within the team, all stakeholders must be notified about the code freeze in the `#data_x_product` Slack channel at least one working day in advance by the person responsible for the release.
2. Before initiating the code freeze process, the responsible person must ensure that all commands required for deployment (e.g., `migrate`, `reindex_database`, `index_facilities_new`) are included in the `post_deployment` command, and that the `RELEASE-NOTES.md` file does not contain any sections with template text.
3. On the day of the code freeze, the responsible person must run the `[Release] Init` workflow from the `main` branch, specifying the major and minor versions of the release. This action creates the `releases/v.X.Y` branch. This operation does not trigger an automatic deployment to the Pre-prod environment.
4. On Tuesday, following the code freeze, the responsible person must run the `Deploy to AWS` workflow for the Pre-prod environment from the release branch. Keep the default `full` deploy mode: it builds the `database-restore` image and creates the database restore task that `DB - Apply Anonymized DB` runs in step 7. The `terraform-plan-and-apply` mode does not build images, so the restore would fail.
5. After a successful deployment, the responsible person must copy the ARN of the `terraform` user from the AWS IAM console. To do this, navigate to the AWS console's search input, type "IAM", and open the IAM console. In the IAM console, access the "Users" tab, locate the `terraform` user, click on it, and copy the ARN provided on that page. Then, navigate to the AWS OpenSearch console using the same method. Open the list of available domains, locate the domain for the Pre-prod environment, and open it. Navigate to the security configuration section and click "Edit". Find the section titled "Fine-grained access control", locate the "IAM ARN" input field, paste the copied ARN into the field, and save the changes. It may take several minutes for the changes to apply. The responsible person must ensure that the "Configuration change status" field displays a green status after the update.
6. Recreate the BetterStack monitor(s) for Preprod (`https://preprod.os-hub.net/health-check/`) after Preprod is up and **before** running `DB - Apply Anonymized DB`. Preprod monitors are paused while the environment is shut down. Unpausing is not enough: BetterStack does not reactivate a paused monitor after a long downtime, so a paused monitor will stay silent and will not record downtime during the dump restore. Recreate the monitors instead of unpausing them.
7. Next, the responsible person must run the `DB - Save Anonymized DB` workflow with selected `Production` environment (if it has not already run on the same day or the previous day). It saves the anonymized dump to `s3://oshub-dumps-anonymized/osh_prod_large_anon.dump`. Once the anonymized database is successfully saved, the `DB - Apply Anonymized DB` workflow must be executed to ensure that testing is conducted with up-to-date data. Before running this workflow, the responsible person must select the `Pre-prod` environment and the `releases/v.X.Y` branch.

    The restore (`apply-anonymized-db` job) runs as a one-off Fargate task inside the Pre-prod VPC, next to RDS (`OpenSupplyHubPreprodDatabaseRestore` in the `ecsOpenSupplyHubPreprodCluster` cluster, defined in `deployment/terraform/database_restore.tf`). It does not go through the bastion. The job only starts the task and prints its log; the same log is in the `logOpenSupplyHubPreprodDatabaseRestore` CloudWatch log group. A successful restore ends with `pg_restore finished with exit code 0`.
    - The task reads the dump from `s3://oshub-dumps-anonymized/osh_prod_large_anon.dump`. If it fails with `Could not download`, check that `DB - Save Anonymized DB` finished successfully and that the file exists.
    - If you cancel the workflow, its `Stop the restore task` step stops the Fargate task. Confirm in the ECS console that no `OpenSupplyHubPreprodDatabaseRestore` task is still running before starting another restore.
    - The restore runs 8 parallel `pg_restore` jobs, so Pre-prod RDS CPU and connections rise more than with the previous single-connection restore.

    During the dump restore (`apply-anonymized-db`) and the following `post_deploy` job, the responsible person must watch both:
    - The appropriate BetterStack monitor for Preprod (app liveness via `GET /health-check/`).
    - AWS CloudWatch alarms for Preprod — especially RDS CPU, connections, free storage, freeable memory, and disk queue — in the CloudWatch console and in the Slack channel that receives AWS Chatbot alarm notifications. See [monitoring.md](../ops/monitoring.md).

    BetterStack staying green is not enough: `/health-check/` does not touch Postgres or Memcached, so the restore can stress RDS while BetterStack remains healthy. If BetterStack reports downtime or any relevant CloudWatch alarm enters `ALARM` state, the responsible person must notify the stakeholders in the `#data_x_product` Slack channel about the potential downtime in the Production environment during the release.
8. In case there is a need to run a command in the terminal of the Django container, follow [this instruction](https://opensupplyhub.atlassian.net/wiki/spaces/SD/pages/140443651/DevOps+Guidelines+for+Django+container+Database+Snapshots+and+ECS+Management#All-the-steps-described-in-this-Document-should-be-run-by-DevOps-or-Tech-Lead-Engineers-only-------How-can-we-manually-execute-commands-within-the-Django-container-for-our-environments%3F--Even-if-it-will-be-done-in-the-OSDEV-564-JIRA-ticket%2C-we-need-to-have-instructions-for-the-current-state-of-the-infrastructure.).
9. After the release branch is created, the responsible person must share a summary of what this release will deploy with the stakeholders in the `#data_x_product` Slack channel. To prepare it:
    1. Use the [`release-notes`](../../.agent/skills/release-notes/SKILL.md) skill to bring the `## Release X.Y.Z` entry in [RELEASE-NOTES.md](./RELEASE-NOTES.md) up to date with every change in the release branch. Compare the release branch with the previous production release (`production-<previous X.Y.Z>..origin/releases/v.X.Y`).
    2. Use the [`confluence-release-notes`](../../.agent/skills/confluence-release-notes/SKILL.md) skill to draft the Slack post from that entry. The skill also drafts the Confluence release notes page and files it after your approval; it does not post to Slack. Review the draft and check that it covers the main new features and bug fixes, the database migrations, and any post-deployment commands or expected downtime, then post it in the channel.

### QA process

The Test environment can be updated manually by running the `Deploy to AWS` workflow from the `main` branch at any convenient time. Ensure you select `Test` in the `Environment to deploy` field. This allows QA engineers to test the latest changes on a copy of the live database.

To identify the tasks that need testing, QA engineers should refer to the Jira release page for the developing version, which lists all feature and bug-fix tickets intended for the release.

#### Preparation for release testing
1. Creating a Test Run Cycle:
    - A Day before the Code Freeze, the QA engineer creates a new test run cycle in QAlity.
    [See Instructions how to create Test Cycles in QAlity](https://opensupplyhub.atlassian.net/wiki/spaces/SD/pages/657358851/QAlity+instruction+how+to+create+Regression+and+Smoke+test+Cycles)
    - Above the regular set of test cases, the QA team adds tickets implemented in the current release to the test run cycle as well. For this in the QAlity should be created new folder "Release {#release-version}" in the Functional Testing Folder. [See Instructions here](https://opensupplyhub.atlassian.net/wiki/spaces/SD/pages/665255957/QAlity+Instruction+how+to+add+tests+regarding+change+list+for+release)
2. Executing the Test Run:
    - The QA engineer tests all items in the test run.
    - If a regression bug is found, it must be immediately documented as a Jira bug ticket and rated according to severity (P1, P2, or P3):
        * `P1 bugs:` Notify the entire team immediately. Assign the bug ticket to the software development team for prompt resolution.
    - After the bug is fixed and the fix is deployed to the Pre-prod environment:
        * `Re-create the Test Run Cycle` and verify all test items from the beginning before the release.

#### Smoke testing on release day

Smoke testing is the responsibility of the person performing the release. On release day, the release performer runs the automated smoke tests from the [e2e repository](https://github.com/opensupplyhub/open-supply-hub-e2e-tests) against both the Sandbox and Production environments.

See the [e2e repository README](https://github.com/opensupplyhub/open-supply-hub-e2e-tests/blob/main/README.md) for instructions on how to set up and run the smoke tests.

Once the smoke tests finish, if any of them report errors, retest the affected cases manually. If the manual tests pass, the release is considered successful. In this case, ping the engineering team after the release so they can check the failing e2e tests, since the failures are in the tests themselves rather than in the release.

### Release to Production and Sandbox

1. To enhance communication within the team, the responsible person for the release must notify all stakeholders about the release two working days before its scheduled date and in 1-2 hours to prevent any actions on the environment on which the deployment is carried out.
2. On the designated time and day, before triggering the workflow on the Production environment, the responsible person must manually activate the `disable_list_uploading` switch, as mentioned in [Block loading of new production locations](#block-loading-of-new-production-locations).
3. The responsible person have to take db snapshot manually via Amazon RDS in the `Snapshots` tab with name `env-db-MM-DD-YYYY` (examples: `stg-db-05-18-2025` and `prd-db-05-18-2025`).
4. Before running `[Release] Deploy` for each environment, the responsible person must check that no stuck transaction is holding or waiting for a lock on the tables that this release's migrations change. Some migrations need an exclusive lock to modify a table. If an old or abandoned transaction still holds a lock on that table, the migration waits for it, and every query queued behind the migration waits too, so the site can stall during the deployment.

    1. Find the tables this release changes. List the migrations added since the previous production release looking at the release notes in the `Migrations` section.

        Open each migration. For operations with `model_name='<model>'`, the table is `api_<model>` (unless the model sets `db_table`). For `RunSQL` operations, the table name is in the SQL. If the release adds no migrations, skip the rest of this step.
    2. Open an SSM tunnel to the database of the environment you are about to deploy (`Staging` for Sandbox, `Production` for Production) and connect with `DBeaver`, using the RDS master credentials from AWS Secrets Manager (for example, `oshub/production/rds-master` for Production). Your IAM user needs the `bastion<Project><Env>SsmUserAccess` policy to open the tunnel.

    3. Run the following query, replacing the array with the tables from sub-step 1:

        ```sql
        SELECT a.pid,
               now() - a.xact_start AS xact_age,
               a.state,
               a.application_name,
               l.relation::regclass AS tbl,
               l.mode,
               l.granted,
               pg_blocking_pids(a.pid) AS blocked_by,
               left(a.query, 120) AS query
        FROM pg_locks l
        JOIN pg_stat_activity a USING (pid)
        WHERE l.relation = ANY (ARRAY['api_table_one', 'api_table_two']::regclass[])
          AND a.pid <> pg_backend_pid()
        ORDER BY a.xact_start;
        ```

    4. Read the result:
        - Short transactions from the application with `AccessShareLock`, `granted = t` and an `xact_age` of a few seconds are normal traffic. Run the query again after a minute: if those rows are gone, the tables are clear.
        - A row needs action if its `state` is `idle in transaction`, its `xact_age` is longer than 5 minutes, or `granted` is `f`. `granted = f` means the session is already waiting for a lock, and `blocked_by` lists the PIDs blocking it.
    5. For each row that needs action, use `application_name` and `query` to identify the session:
        - If it is a legitimate job that is still working (for example, a running management command or list processing), wait for it to finish, or postpone the deployment and notify the stakeholders in the `#data_x_product` Slack channel.
        - If it is stuck or abandoned, cancel it with `SELECT pg_cancel_backend(<pid>);`. If it is still there after about 30 seconds, terminate it with `SELECT pg_terminate_backend(<pid>);`.
    6. Run the query again until no row needs action. Then close the tunnel and continue with the deployment.
5. Then the responsible person runs the `[Release] Deploy` workflow for the Sandbox and Production environments from the release branch. They need to fill in the full release tag version (`X.Y.Z`) and choose the environment. If OpenSearch indexes and templates must be cleared, set **Which OpenSearch indexes and related templates to clear during deployment** to the affected index (`production-locations`, `moderation-events`, or `both`).
ℹ️ Note, that `Deploy to AWS` workflow will be triggered <strong>automatically</strong> for the Sandbox and Production environments respectively.
6. After completing the triggered workflows, the responsible person must open the AWS console and verify that all tasks of the `OpenSupplyHubStagingAppDD`, `OpenSupplyHubStagingApp`, `OpenSupplyHubStagingAppLogstash`, `OpenSupplyHubProductionAppDD`, `OpenSupplyHubProductionApp` and `OpenSupplyHubProductionAppLogstash` services in the `ecsOpenSupplyHubStagingCluster` and `ecsOpenSupplyHubProductionCluster` Amazon ECS clusters, respectively, have been restarted.
7. Additionally, it is necessary to check the OpenSearch domains and their statuses, such as Domain Processing Status, Configuration Change Status, and Cluster Health, to ensure they are green (which indicates that everything is fine). Use the Amazon OpenSearch Service console to check this.
8. The responsible person also needs to check that DedupeHub is up and running. To do this, they should open CloudWatch via the AWS console, navigate to the Log groups section in the menu, open logOpenSupplyHubProductionAppDD and logOpenSupplyHubStagingAppDD, then open the latest log stream of each log group. Ensure that there is a recent message: `INFO: Application startup complete.`
If there is no such message and DedupeHub hangs, you need to reload it (perhaps several times), as mentioned in [Reloading the DedupeHub](#reloading-the-dedupehub).
9. Once the aforementioned steps are successfully completed, the person responsible for the release should also verify that all actions included in the post_deployment command have been successfully executed. Here is the [instructions](https://opensupplyhub.atlassian.net/wiki/spaces/SD/pages/280788993/Checking+successful+application+of+post-deployment+actions+in+the+test+environment).
In case there is a need to run additional command in the terminal of the Django container, follow [this instruction](https://opensupplyhub.atlassian.net/wiki/spaces/SD/pages/140443651/DevOps+Guidelines+for+Django+container+Database+Snapshots+and+ECS+Management#All-the-steps-described-in-this-Document-should-be-run-by-DevOps-or-Tech-Lead-Engineers-only-------How-can-we-manually-execute-commands-within-the-Django-container-for-our-environments%3F--Even-if-it-will-be-done-in-the-OSDEV-564-JIRA-ticket%2C-we-need-to-have-instructions-for-the-current-state-of-the-infrastructure.).
10. Make inactive the `disable_list_uploading` switch (in the Production environment).
11. Once the new version has been released, the responsible person must run the smoke tests from the [e2e repository](https://github.com/opensupplyhub/open-supply-hub-e2e-tests) against the Sandbox and Production environments, as described in the [Smoke testing on release day](#smoke-testing-on-release-day) section.
12. If any smoke tests fail, retest the affected cases manually. If the manual tests pass, smoke testing is considered completed successfully.
13. Upon completing the release, the responsible person must notify stakeholders in the `#data_x_product` Slack channel that the releases to Sandbox and Production have concluded and that smoke testing has been completed successfully. Updating the *Unreleased* version's status in Jira should be completed by the Project Manager (PM).
14. After the release, the responsible person must make sure that every quick fix and hotfix merged into the release branch also reaches `main`. For each pull request whose changes are not in `main` yet, ask its author to open a backmerge pull request into `main`. See [Quick-fix branches](#quick-fix-branches) and [Hotfix branches](#hotfix-branches).

### Deployment to external collaboration environments

In addition to the Production environment, there may be external collaboration environments such as the RBA environment, which is a replica of Production and used in partnership with third-party organizations. These environments follow the same release cycle and tag-based deployment process as the Production environment.

General guidelines for deploying to external collaboration environments:
1. Git Tagging Strategy: Use the same Git tagging strategy as for Production. The only difference is that each tag should include a prefix specific to the external environment. See the [Git branches and tags](#git-branches-and-tags) section for more details.
2. Release Process: The release process should follow the same steps as outlined for Production in the [Release to Production and Sandbox](#release-to-production-and-sandbox) section. The release day follows the defined [Release Schedule](#release-schedule).
3. Hotfixes: Hotfixes should be deployed to external environments using the same process as for the Production environment. See the [Hotfixes](#hotfixes) section for more information.
4. Smoke Testing: Smoke testing should be conducted in the same manner as on the Production environment to ensure stability and feature integrity. Refer to the [Smoke testing on release day](#smoke-testing-on-release-day) section for details. For third-party environments such as RBA, you must have the VPN activated to reach the environment before running the smoke tests. See Confluence for the documentation on how to set up the VPN: [Setup WireGuard VPN to access RBA environment](https://opensupplyhub.atlassian.net/wiki/spaces/SD/pages/778403842/Setup+WireGuard+VPN+to+access+RBA+environment).
5. Reloading DedupeHub: Reloading DedupeHub in external environments can be performed by following the same steps described in the [Reloading the DedupeHub](#reloading-the-dedupehub) section, using the appropriate infrastructure resources of the respective external environment.

Notes:
- Similar environments for future collaborations can be integrated using the same Git tagging strategy and release process as existing external environments.

### Hotfixes

- To deploy a hotfix to Pre-prod, you should fork from the latest release branch, and after preparing the fix, merge it back. Merging will trigger the `Deploy to AWS` workflow that will deploy the hotfix to the **running** Pre-prod environment.
- To release a hotfix to Production and Staging, you should fork from the latest release branch, and after preparing the fix, merge it back. For Production you have to make active the `disable_list_uploading` switch. Before deploying to each environment, run the lock check described in step 4 of [Release to Production and Sandbox](#release-to-production-and-sandbox). The last step is to execute the `[Release] Deploy` workflow for each environment separately, which will deploy the fix to these two environments. If OpenSearch indexes and templates must be cleared, set **Which OpenSearch indexes and related templates to clear during deployment** to the affected index (`production-locations`, `moderation-events`, or `both`). At the end for Production make inactive the `disable_list_uploading` switch.

### Quick-fixes

- To deploy a quick-fix to Pre-prod, you should fork from the latest release branch, and after preparing the fix, merge it back. Merging will trigger the `Deploy to AWS` workflow that will deploy the quick-fix to the **running** Pre-prod environment. If it is a stable fix, merge it into the `main` branch as well.

### Shut down the Pre-prod environment

1. Shutting down the Pre-prod environment starts after passing all QA checklist items for the Pre-prod.
2. To shut down Pre-prod, the responsible person must run the `Destroy Environment` workflow from the **same `releases/v.X.Y` branch that was used to deploy Pre-prod**, and select the `Pre-prod` environment. Do **not** run this workflow from `main`.

    Preprod is always deployed from the release branch. Terraform destroy (and the `destroy.yml` workflow itself) uses the selected branch's configuration against Preprod's remote state. After code freeze, `main` continues to receive infrastructure changes that were never applied to this Preprod. Destroying from `main` can fail (config/state mismatch, missing files such as Lambda zips) or skip resources that exist in Preprod but are no longer in `main`'s Terraform, leaving orphaned AWS resources.

### Post Release Notes

On Monday after each release, current metrics should be checked by QA engineer.

1. [Monday](https://opensupplyhub.monday.com/boards/3514246658/views/155598921):
     - check that there are new uploads in Monday after release
2. [Contribot](https://spdfn.slack.com/archives/C04EDHR643E):
    - Make sure that new uploads are displayed in Contribot and they are similar to the Contributor List Approval Queue in Monday

### Reloading the DedupeHub
- To restart DedupeHub the responsible person have to find `ecsOpenSupplyHubProductionCluster` in Amazon Elastic Container Service (ECS), select `OpenSupplyHubProductionAppDD` and press update. Then select `Force New Deployment` and press update button.

### Block loading of new production locations
- To manage the `disable_list_uploading` toggle, follow these steps:
    1. Navigate to [the Switch page in the Django admin panel](https://opensupplyhub.org/admin/login/?next=/admin/waffle/switch/).
    2. Locate the `disable_list_uploading` switch and update its status:
        Active: Disables the ability to upload new production locations.
        Inactive: Enables the functionality for uploading production locations.
    3. To verify whether uploading has been disabled, visit [the List Contribute page](https://opensupplyhub.org/contribute). When the toggle is active, the Submit button will be disabled. Hovering over the disabled button will display a tooltip indicating that the site is under maintenance.
