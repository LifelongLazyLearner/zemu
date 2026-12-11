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
```

The checks cover the output file list, data shape, privacy regression cases, local HTTP paths and simulated DOM interactions. Verify mobile and desktop layouts, filters, saved jobs, external links and console errors in a browser. Check hiring status directly with employers' public sources.

## Public data contract

Use docs/data/dashboard.json as the only published dataset. Use UTF-8, two-space JSON.stringify formatting and a trailing newline. Preserve stable identifiers, unrelated fields and the schema version. Use the existing records as templates for localized values.

| Scope | Fields |
| --- | --- |
| Root | Numeric schemaVersion 1, actual batch verification time checkedAt in UTC, and arrays jobs, companies, watchlist. |
| Job identity | Stable id, exact company name matching a profile when available, original title, and family. |
| Location | Nonempty cities array, pool of local or remote, and mode documenting office or residence constraints. |
| Evidence | HTTPS url and source of official or legacy Jobicy. Official jobs require HTTPS applyUrl and evidence. For email applications link to the public page with instructions. |
| Description | Chinese roleSummary. Optional experience, salary, category and sector. Use evidence or unknown for hours, flexibility, autonomy and international within signals. |
| Timing | verifiedAt uses YYYY-MM-DD. reviewUntil is the internal UTC review timestamp ending in Z. It is independent of the application deadline. Overdue records remain public and move into the review filter based on the device clock. |
| Company | name, product, audience and HTTPS source. Include checkedOn as YYYY-MM-DD for new profiles. Preserve unknown legacy dates. Optional legalName, extraSource and remoteEligibility with text and source. |
| Watchlist | employer, category, careers and optional presenceUrl. A hiring page alone does not establish an opening. |

## Release and rollback

Follow AGENTS.md. Inspect the raw diff, then review the Dashboard workflow in .github/workflows/check.yml. The owner merges the PR. Vercel deploys main from the repository root with the Other preset. vercel.json validates the build and publishes only docs/. No application secrets or package installation are required.

Check the Vercel status for the merged SHA and compare https://zemu-brown.vercel.app/ and its assets, including /data/dashboard.json, with that commit. Record deployment and live verification separately. For rollback, open a revert PR and repeat verification after owner merge. If using GitHub Pages, publish main /docs and retest under the project subpath. Recheck security headers on any new host.

## Privacy and history

The public site does not require a login. Search and filters run locally. Favorites use browser localStorage and do not transfer between domains. Hosting providers may log requests. Never use a private backup as public JSON.

scripts/privacy.mjs checks accepted fields, URL parameters, common identifiers and secrets. Review free text manually for names and contextual disclosures. If something leaks, remove it through an urgent PR, verify the redeployment, inspect caches, prior deployments and Git history, and have the owner revoke exposed credentials.

The initial 2026-12-11 import used the public job snapshot and company directory. Three legacy Jobicy review windows used the prior 48-hour policy. The import did not independently reverify each posting. Scheduled updates now use GitHub data PRs. Never write back to the old site.
