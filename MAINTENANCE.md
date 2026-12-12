# Maintaining Zemu

## Layout and preview

The static site lives in docs/. The entry point is index.html, style.css handles responsive layouts, and app.js loads ./data/dashboard.json. Use relative paths for site resources. Render imported content with textContent. Never inject HTML or hardcode listings.

From the repository root, serve the site with Python 3. On Windows, substitute py -3 for python3.

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory docs
```

Open http://127.0.0.1:8000/ in a browser. Direct file access can block JSON loading. In a second terminal, run the checks with Node.js 22 or later.

```sh
node --check docs/app.js
node scripts/check.mjs
node scripts/privacy.test.mjs
node scripts/test.mjs
python3 -B scripts/triage_test.py
python3 -B scripts/monitor_test.py
python3 -B scripts/freshness_test.py
python3 -B scripts/pilot_test.py
python3 -B scripts/verify_release_test.py
python3 -B scripts/browser_smoke.py
```

The browser smoke check uses Chrome or Chromium with a temporary profile, a loopback server and simulated review dates. It runs on the hosted runner even when a local browser is unavailable. The checks cover the output file list, data shape, privacy regression cases, local HTTP paths and simulated DOM interactions. Verify mobile and desktop layouts, filters, saved jobs, external links and console errors in a browser. Check hiring status directly with employers' public sources.

## Public data contract

Use docs/data/dashboard.json as the only published dataset. Use UTF-8, two-space JSON.stringify formatting and a trailing newline. Preserve stable identifiers, unrelated fields and the schema version. Use the existing records as templates for localized values.

Version 2 uses one employer registry. The reader and checks also accept the prior v1 snapshot during rollout. Merge the reader first. Roll back data before rolling back the reader.

| Scope | Contract |
| --- | --- |
| Root | schemaVersion 2, checkedAt (actual batch time, UTC), employers and jobs arrays |
| Employer | Immutable slug employerId, name, industry, ownership. Use ownershipSource for any documented background. A multinational group label describes affiliation only. Never infer local equity percentages. |
| Profile | product, audience, source and checkedOn (YYYY-MM-DD) for new profiles. Optional legalName, extraSource, careers, presenceUrl and remoteEligibility. Keep unknown legacy dates absent. Directory-only entries require careers and cannot host jobs. |
| Job | Preserve id for favorites. Link employerId to one full profile. Use employmentType full_time when explicit or regular for a confirmed regular position without stated hours. Include requisitionId when a public ID can be safely represented. For long numeric SmartRecruiters IDs use the canonical URL only. Preserve title. Choose family by the primary deliverable, independent of employer industry and seniority. A manager title alone does not establish direct reports. |
| Location | cities, pool (local or remote), mode and workMode. Use local for commuting restrictions. Require explicit mainland permission in workplaceEvidence.location for remote. Check both header and body. |
| Source | source is official. Use public HTTPS url, applyUrl and evidence. A posting with a working embedded application or an explicit route can be its own applyUrl. Review the employer, actual application path, employment type and location. Exclude internships. |
| Details | roleSummary, optional salary and experience. Include only explicit job facts under workplaceEvidence. Each fact must be traceable to url or evidence. Omit unreported facts. An optional workplaceEvidence.application string may summarize a material, verified screening question traceable to the public form at applyUrl. Do not store raw forms or applicant data. Do not convert language requirements to office language or benefits to hours. |
| Time | verifiedAt (YYYY-MM-DD), reviewUntil (UTC timestamp ending in Z). Due roles move out of the default feed. Internal review is independent of employer closing dates. |

See scripts/model.mjs for enums and scripts/privacy.mjs for accepted keys. Run the validation commands above on each change. Review high concentration without suppressing valid openings. The default view prioritizes Hangzhou and mainland remote work and shows one expandable group per employer. Search, filters and saved jobs show all matches.

## Read-only triage and pilot

From outside GitHub Actions, run `python3 -B scripts/schedule_status.py` with curl 7.83+ to check all three schedules independently. Read each state even on exit zero. Compare no-scheduled-history or none-since-slot with the previous observation and recheck for delays. Unknown means the metadata could not be verified. A launch since the UTC slot can be delayed from an earlier slot. Check its job results and board artifact separately. A rerun of an older launch does not fill a new slot. Keep the first eligible slots and tests aligned when changing schedules.

The Posting triage workflow runs on main on Tuesdays and Fridays at 00:30 UTC. Read the job summary for IDs needing inspection. An empty queue is not verification. New hosts are flagged for review until separately allowlisted. Do not follow redirects in automation, store responses, retry blocked sites aggressively or update dates based on a status code. Recheck flagged pages and actual application paths with permitted employer sources. Keep failure reasons, rejected leads and dated retries outside this repository. If a summary is unavailable, check the live postings directly.

For the first 30 days, compare weekly counts of unique new employers, new roles at known employers, active functions, engineering plus product share, employer concentration, one and two distinct workplace facts, missing profiles, link failures and review effort. Count new employers by identity across all historical tables. Measure the full dataset separately from the current feed. The check script reports snapshot metrics. Treat targets as diagnostics and never as admission rules. At day 90, revisit the first cohort without openings. Test mainland availability from real local networks before making availability claims. Evaluate a weekly digest before adding a subscription service. No tracking is required.

When the Employer boards workflow is installed, it checks registered public feeds daily at 00:08 UTC. Review the summary and the review.json file in board-state. Never promote automated findings directly. A board needs a successful fetch before you report it as monitored. Missing, partial or repeated pages and 48-hour absence hints require inspection. Website-only employers remain in manual rotation. Test the monitoring scripts with python3 -B scripts/monitor_test.py when available. Track owner review time against a two-hour weekly pilot budget. The operator may merge verified listing batches under the current rules. Refer eligibility rule changes to the owner.

Run `git fetch origin main` in a full clone, then `python3 -B scripts/pilot.py` for the original cohort and upcoming review load. The report uses origin/main and first-parent merge dates. Keep actual first production sightings and successful board scans separate.

### Daily verification and twice-weekly listing releases

At 09:00 Asia/Shanghai each day, compare current main with production and check open and recently merged data PRs. Forecast the next seven days with `scripts/pilot.py`. For the near-term risk run

```sh
python3 -B scripts/freshness.py --dashboard docs/data/dashboard.json --as-of "$(date -u +%FT%TZ)" --json
```

Handle overdue IDs separately first. The rolling `reviewQueue168` lists active jobs due within seven days once each. Jobs due within 48 hours come first. Within each urgency group, Hangzhou and mainland remote precede Shanghai-only jobs, then earlier deadlines come first. Each market has a `dueByDayShanghai` breakdown. These are work priorities, never renewal decisions.

Start rechecks at least 72 hours ahead. For each upcoming Monday or Thursday 20:00 release, also cover all deadlines through the following release, including its exact timestamp. A Thursday batch must cover the four-day interval through Monday evening. Use actual verification times and keep employer deadlines distinct. Market counts and forecast flags are diagnostics only. Never extend dates, relax eligibility or trigger extra publications to maintain volume.

Stage one dashboard-only PR per release from fresh main on data/YYYY-MM-DD-listings, using the intended Shanghai release date. Reconcile by stable ID against open, merged and live changes. Update only the listing operator's matching branch. Publish verified changes at 20:00 Monday and Thursday, skipping empty batches. The release operator must inspect the current base and reviewed head, apply every release gate below and verify production. Reconcile blocked or missed batches before proceeding. Never duplicate changes or bypass checks to meet a slot.

For a transient failure on an existing listing, leave both dates unchanged and privately record the attempt and retry time. Let the dashboard move it to pending review on expiry. Remove as unverifiable at the next routine release after two consecutive failed source checks at least 48 hours apart. A successful verification resets the sequence. A feed omission, automated probe or unavailable checker does not count. Never label uncertainty as closure. Keep new unverifiable roles unpublished. Correct confirmed closures, unsafe links and material errors immediately with a minimal independently verified PR.

Consolidate major incidents and recoveries in the existing operator updates. Deduplicate reports and leave GitHub notification settings unchanged.

## Release and rollback

Follow AGENTS.md. Inspect the raw diff, then review the Dashboard workflow in .github/workflows/check.yml. Use the routine merge procedure in AGENTS.md. Vercel deploys main from the repository root with the Other preset. vercel.json validates the build and publishes only docs/. No application secrets or package installation are required.

The deployed configuration serves docs/ with a global indexing exclusion. Keep that exclusion and the existing live file comparison until the owner approves a separate cutover. Never run the legacy in-place indexing script on the working tree.

### Isolated discovery preview

Use Node.js 22 or later. The generator replaces only the disposable dist/ directory. Run both commands with the same environment. CI also exercises the production variant without deploying it.

```sh
node scripts/build-seo.mjs
node scripts/check-dist.mjs
node scripts/seo.test.mjs
python3 -m http.server 8000 --bind 127.0.0.1 --directory dist
```

Review /, /hangzhou/ and /remote-china/ with and without JavaScript. Check both topic links into the dashboard. Only an explicit production build of validated v2 data may opt in. The production origin is fixed. Keep the dashboard resource crawlable and retain its HTTP indexing exclusion at cutover.

Review each content entry against a dated employer source. Reference the registry by employerId and either a sourceKey or jobId. Use observedOn for the actual evidence review and updatedOn for substantive page edits. Never advance either on a rebuild. The generator omits examples for retired job IDs. Review removed examples and changes to referenced URLs, geography or employment terms in the data diff. Recheck the editorial text separately before making new claims. Keep live status and expiry filtering in the dashboard.

Check the Vercel status for the merged SHA and compare https://zemu-brown.vercel.app/ and its assets, including /data/dashboard.json, with that commit. After fetching the merged commit, run `python3 -B scripts/verify_release.py FULL_MERGED_SHA` with curl 7.83 or later. It checks all four assets and configured headers against Git objects, ignores working tree edits and rejects redirects. A nonzero exit means parity is unconfirmed. Check the deployment status, current main and any newer releases before diagnosing drift. Record deployment and live verification separately. For rollback, open a revert PR and repeat verification after merge. If using GitHub Pages, publish main /docs and retest under the project subpath. Recheck security headers on any new host.

## Privacy and history

The public site does not require a login. Search and filters run locally. Favorites, last view, followed employer IDs and seen job IDs use browser localStorage and do not transfer between domains or browsers. Following an employer snapshots current IDs. Newly listed IDs remain unread until explicitly acknowledged. A verification date change alone never fires an alert. Hosting providers may log requests. Never use a private backup as public JSON.

scripts/privacy.mjs checks accepted fields, URL parameters, common identifiers and secrets. Review free text manually for names and contextual disclosures. If something leaks, remove it through an urgent PR, verify the redeployment, inspect caches, prior deployments and Git history, and have the owner revoke exposed credentials.

The initial 2026-12-11 import used the public job snapshot and company directory. Three legacy Jobicy review windows used the prior 48-hour policy. The import did not independently reverify each posting. Scheduled updates now use GitHub data PRs. Never write back to the old site.

### Board history recovery

Leave reset_baseline off for normal dispatches. Only after confirming corrupt history, preserve the last usable artifact and run Employer boards on main with reset_baseline enabled once. This skips restore for that manual run only. Check baselineOnly, individual failures, state upload and cache save before relying on the next comparison. A manual Market freshness run reads history without saving to the scheduled cache. Manual runs can restore operational coverage but never establish that cron fired.

Check review.json for baselineOnly and priorSuccessOver36h. These describe observation gaps, not closures. When continuity is uncertain, use the most recent complete main Employer boards run before the gap. A health failure can still have a valid snapshot. Exclude branch probes. Download the original board-state ZIP from that run without repacking it. In a temporary directory outside the repository, set RUN_ID to the run number from the Actions URL (the numeric run ID) and WORK to the absolute temporary directory path. From the repository root run

```sh
python3 -B scripts/recover_board.py "$RUN_ID" "$WORK/board-state.zip" "$WORK/previous.json"
python3 -B scripts/monitor.py --previous "$WORK/previous.json" --out "$WORK/comparison"
```

Recovery reads public GitHub metadata and verifies the archive digest, run origin, attempt time, state shape and reported counts. It refuses existing output paths. Inspect comparison/review.json privately. This local comparison cannot seed the Actions cache, reconstruct unobserved events or prove a closing date. Do not commit the files. A lost cache starts a new baseline. Corrupt cache contents stop the scan pending recovery.
