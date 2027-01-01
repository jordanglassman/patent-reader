# Cloud deployment and anonymous admission

See the [controlled deployment plan](CONTROLLED-DEPLOYMENT.md) for the Stage D approval gates, cutover, rollback and proposed pilot limits.

See [automatic hosted fallback](ODP-AUTOMATIC.md) for the new local candidate. The volatile instructions below describe the preceding release.

## Previous volatile ODP pilot

Use the [controlled ODP deployment plan](ODP-DEPLOYMENT.md) for the proposed upgrade of the existing pilot. The original Stage D initialization steps apply only to the earlier deployment.

Production remains on its existing release. Do not install a key or change a unit without separate approval. This candidate includes three runtime modules under patent_reader. The personal launchers, test clients, private inputs and budget database stay outside the archive.

The online single-worker pilot accepts an optional service credential named `odp-key` under `CREDENTIALS_DIRECTORY`. The service reads a private regular file once at startup. Never put the key in an environment variable, command line, web form, archive or repository. With no credential binding, the reader starts with fallback unavailable. A malformed delivered key also prevents enablement. **An explicit LoadCredential binding to a missing source prevents the service from starting.** For a separately authorized installation, provision the root-only source before adding the binding. Verify the operator status after starting. Key rotation takes effect on restart and fallback must be enabled again. To withdraw the credential, disable fallback, remove the binding, reload systemd and restart before retiring the source. If the file has already disappeared, remove the binding, reload and restart to restore Google-only retrieval. See the [systemd rehearsal](ODP-STAGING-2026-12-22.md#final-systemd-credential-rehearsal). A restart resets enablement. The adjacent private `odp-limits.sqlite3` ledger persists UTC counters across restarts. Preserve it when restoring or rolling back. The [Linux rehearsal](ODP-STAGING-2026-12-22.md) reproduced missing text on both XML documents in the previous reader. For a provider incident, disable fallback in place. For binary rollback, isolate the mixed cache and restore a copy of the pre-upgrade HTML cache while keeping the current pilot database and ledger.

The administrator must explicitly enable a one-hour window. The default ledger caps are 60 requests per UTC hour and 200 per UTC day, with a 300-request process ceiling. A single lookup can consume four requests. The emergency stop blocks additional requests and prevents publication of pending XML. It cannot recall traffic already sent. Cached verified text remains accessible. Review account terms, privacy disclosure, credential provisioning and Linux staging before proposing production use.

## Rollout decision

Start with personal use on a dedicated HTTPS origin, with a possible invitation-only pilot later. Keep local mode independent. The last recorded Lightsail policy for https://citedref.com was unrestricted entry (Level 0, December 19, 2026). Obtain separate authorization before checking production, including its policy, logs, snapshots or endpoints. Source code stays open. No employer services, ODP access, external identity provider, analytics, browser fingerprinting or reputation service.

Use Level 6 to admit a browser on each personal device, then Level 7 to pause new admissions. Previously admitted browsers remain recognized. Resume Level 6 to admit colleagues. Share each link privately. Whoever uses the link first controls that admission. A link establishes browser access only, without proving a person's identity.

## Stage C release checks

These changes are local. The application archive, service unit and proxy configuration are separate artifacts. Review all three before scheduling any rollout.

1. Use a fresh build directory and Node 24. Run `npm ci --ignore-scripts`, `npm audit` and `npm run build` in web. The lock pins PDF.js 6.2.108 for [GHSA-hq66-cqwq-w95j](https://github.com/advisories/GHSA-hq66-cqwq-w95j). Discard stale local builds. Packaging checks the viewer, installed worker and lock.
2. In a clean Python 3.12 virtual environment without system packages, install with `python -m pip install --only-binary=:all: -r requirements.txt -c deploy/requirements.lock`, then run `python -m pip check`. Check the resolved versions against current advisories using `pip-audit --no-deps --disable-pip -r deploy/requirements.lock` from a separate tools environment. The pins record the tested versions. Recheck target Linux wheels and native tools on an isolated staging host. The public advisory checks use package metadata and require network access.
3. With development test dependencies installed, run `python -m pytest test_readiness.py test_package.py test_rollback.py test_eviction.py` and the two HTTPS browser suites on loopback. Run `PATENT_READER_OFFLINE=1 python -B -m deploy.rehearse` from the project root with the saved December 12 fixtures. This builds a temporary archive, verifies static assets, extracts into an empty directory and exercises the restored application in process. The drill uses a disposable cache seeded with a grant and an application. It quarantines synthetic old admissions, starts at Level 6, checks fresh and stale credentials, reads full PDFs and text, and verifies private exit and revocation. It never reads cloud snapshots or actual access databases.
4. On an isolated Linux staging system validate the proposed unit and Caddy configuration with `systemd-analyze verify deploy/patent-reader.service` and `caddy validate --adapter caddyfile --config deploy/Caddyfile`. Check the absolute logging configuration path and keep the prior templates paired with each rollback. An older archive may lack the logging configuration required by this unit.
5. Keep the live review separate. With explicit authorization, verify active release and policy, HTTPS headers, full PDF rendering, service and proxy logging settings, snapshot age, and rollback availability. Use disposable identifiers for log checks and record only aggregate outcomes. An isolated cloud restore requires its own approved scope. No pilot invitations until access, recovery and privacy checks are complete.

The hosted reader limits scripts to local code, WebAssembly and the hashed theme bootstrap. Updating that bootstrap requires updating its hash and rerunning browser checks. Admission and administration retain their separate nonce policies. The service disables core dumps and request logging. Its formatter keeps severity and event categories while dropping messages, parameters and exception details. The proxy template excludes request-bearing log categories. Validate actual journal, proxy and infrastructure sinks separately.

## Stage D pilot safeguards

These changes are local. The regular service retains its configured policy. Do not activate a pilot by pointing it at an existing access database.

1. Build in a clean checkout with an empty Vite output directory. Independently compare the archive SHA-256 to the trusted build record before extraction. Use a new empty release directory, owned by the deployment account and read-only to the service. Keep mutable data outside it. Use Python with `-B` for operator commands to avoid stale bytecode. Run `.venv/bin/python -IB deploy/verify_release.py` there as the service user. The new unit repeats this check before every start. Retain each rollback with its matching unit and environment. Never overlay static directories or mix a legacy unit with a pilot store.
2. For a separately approved pilot, stop the service and preserve the old database offline. Set `PATENT_READER_PILOT=1` and use a fresh private path such as `PATENT_READER_ACCESS_DB=/var/lib/patent-reader/private/pilot.sqlite3` in the service **and** operator environment. Verify the origin and file permissions. Keep the same protected cache. Create fresh operator access and check that old reader and operator credentials fail, that the dashboard reports pilot mode and Level 6, and that pause resumes only to Level 6. A backup of an existing pilot store still contains historical credentials and must remain quarantined during recovery.
3. In isolated staging, validate the unit and Caddyfile as described above. Test the www redirect and a simulated unavailable upstream for no-store, no-referrer, HSTS and restrictive CSP. Expect a generic error with the original status and no exception details. Confirm ordinary responses preserve their application CSP. Check proxy and service journals using disposable identifiers. Do not send invitations until the readiness review is complete.

### Proxy regression

Run `python3 -B test_proxy.py` on isolated Linux with the intended Caddy installed. Confirm that the test runs without a skip. It starts temporary loopback listeners and a synthetic body consumer. Repeat HTTPS checks with the real staged application for both declared-length and chunked requests. Verify 413 above 16,000 bytes and 502 for a stopped upstream. Confirm privacy headers and generic messages in both cases. Recheck after any proxy change because the wrapped error wording depends on the Caddy version. See the [staging evidence](STAGING-2026-12-21.md#proxy-retest).

## Backup and recovery

These are operating targets, not proof of a completed cloud backup. Target one day of data loss and two hours to restore. Measure both in a recovery exercise. Keep source, reviewed corrections, tests and sanitized deployment templates on GitHub. Keep server secrets, actual databases and snapshots outside Git.

1. In the dedicated personal Lightsail account, match the production instance to the attached static IP. On **Snapshots**, [enable daily snapshots](https://docs.aws.amazon.com/lightsail/latest/userguide/amazon-lightsail-configuring-automatic-snapshots.html). Check the first completed snapshot and monitor the date of the latest daily copy. AWS retains seven automatic snapshots. Deleting the instance removes those automatic copies. Snapshot storage incurs charges.
2. [Create a manual snapshot](https://docs.aws.amazon.com/lightsail/latest/userguide/lightsail-how-to-create-a-snapshot-of-your-instance.html) named `citedref-YYYYMMDD-shortcommit` after a stable release. Keep the previous manual copy until its replacement is verified. A manual copy survives instance deletion within the same AWS account. Restrict access to snapshots because they include server configuration, admission data and cache files. No separate recurring cache backup is needed.
3. After a successful deployment and live checks, run `sudo python3 -B deploy/rollback.py` from a trusted copy of this repository on the host, or pipe the script over the pinned project SSH connection to `sudo python3 -B -`. Review the preview and repeat with `--apply`. This is a release step, not a scheduled job. Verify the three preceding archives against their recorded digests and saved web files. Retire only redundant static-only folders. Folders with legacy data, configuration or unknown files require separate review. Run `python -m pytest test_rollback.py` locally after script changes.

### Recovery drill and actual restore

- For application rollback, select the previous digest from the current release’s backup directory. Use its rollback archive or the matching candidate archive, verify the full SHA-256 digest and unpack into an empty staging directory. Check compatibility with current databases, dependencies and service configuration. Switch runtime files with the reader stopped. Keep current admission state and user revocations. Verify the new runtime digest, restart, and check HTTPS and a known pinpoint.
- For host loss, create a replacement from the verified snapshot with public ingress blocked and production DNS unchanged. Do not connect the restored instance to production traffic or reuse historic sessions. Preserve a trusted current access database if available. Otherwise isolate the stale database, initialize fresh admission and operator state with the service stopped during the switch, and require fresh operator authorization. Verify the intended admission policy before exposing the replacement. Never carry old tokens or suspended invitations forward from a stale snapshot.
- Verify cache integrity, application release, service startup, and local HTTPS behavior. Check the admission policy, revocation, private exit and a cached grant and application. Rebuild disposable cache data if necessary. During an exercise record elapsed time and snapshot age, then dispose of the isolated test instance after review. During real recovery reassign the static IP only after verification and repeat the browser checks. Keep the previous instance isolated until recovery is confirmed.

## Lightsail service

The root-owned runtime under `/opt/patent-reader` uses a dedicated virtual environment. [systemd](deploy/patent-reader.service) runs one unprivileged process bound to loopback with [hosted settings](deploy/patent-reader.env) installed at `/etc/patent-reader.env`. Its cache and admissions are separate from the development preview. [Caddy](deploy/Caddyfile) terminates TLS and redirects www to the apex. Both services are enabled on boot. Allow HTTP and HTTPS through Lightsail. Keep port 8000 private.

Run the following in the server shell to inspect admissions without printing links. Replace `list` with the required operator command below. Keep the same service user and environment.

```sh
cd /opt/patent-reader
set -a
. /etc/patent-reader.env
set +a
sudo -u patent-reader --preserve-env=PATENT_READER_ORIGIN,PATENT_READER_ACCESS_DB .venv/bin/python -m patent_reader.invitations list
```

Release `dbd2b2ad8f9f` passed server-side HTTPS checks for both hostnames, protected assets, one-time redemption, revocation and US8429346B1 citation mapping. External Chrome checks passed for admission, PDF highlighting and refusal of a reused invitation. Advertise HTTP/1.1 and HTTP/2 only. A second browser timed out with HTTP/3 advertised on the TCP-only setup. Retest both browsers after firewall or proxy changes. Keep the personal rollout separate from a wider pilot until backups and traffic controls have been reviewed.

## Administrator dashboard

Use the same shell setup as above with `-m patent_reader.admin create` instead of `-m patent_reader.invitations list`. The CLI prints a single-use setup link valid for 24 hours. Open it only on a trusted personal device. Keep the link out of chat, logs and source control. Click **Activate administrator access** and bookmark `https://citedref.com/admin`. The browser is authorized for seven days without renewal. Sign out to end that session early. A new setup link is required after logout or expiration. Run `-m patent_reader.admin revoke-all` in the same environment to invalidate all operator links and sessions in an emergency. Reader admissions are independent.

Create a reader invitation with an optional private label and lifetime. Copy it before dismissing or leaving the page. Refresh the dashboard to see redemptions, activity and usage. Pausing admissions suspends every pending reader link while previously admitted browsers keep working. Revoke individual records to prevent further use. Admin links cannot be created by the dashboard. The active count covers currently admitted browsers with activity in the last 24 hours. Disk free refers to the cache filesystem. Cache bytes include the revision index and stored blobs. The service status reflects a successful dashboard read, without probing external providers.

Test with `python -m pytest test_admin.py test_package.py test_invitations.py` and `bash test_admin_https.sh`. The latter uses a temporary SQLite database and two Chrome contexts on loopback port 18678. The live release `2d2979e86928` passed operator activation, reader creation, reader exclusion from administration, revocation and sign-out over public HTTPS.

## Implemented operator workflow

The hosted dashboard at `/admin` uses independent operator access. A shell operator can still manage readers directly. Protect shell access separately. Use the same environment for the service and CLI. Example values below require a real domain and private writable storage outside the web root.

```sh
export PATENT_READER_ORIGIN=https://reader.example
export PATENT_READER_ACCESS_DB=/var/lib/patent-reader/private/access.sqlite3
export PATENT_READER_CACHE=/var/lib/patent-reader/cache
umask 077
python -m uvicorn patent_reader.api:create_hosted_app --factory --host 127.0.0.1 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips=127.0.0.1 --no-access-log
```

Place an HTTPS reverse proxy on the same host. Preserve the configured Host, replace forwarded scheme headers and proxy every path to the application, including static files. Do not expose the application port, publish web/dist separately or cache responses at the edge. Hosted mode requires HTTPS. The local factory rejects hosted settings. Never publish the local factory through a proxy.

```sh
python -m patent_reader.invitations create --label "Personal laptop" --hours 24
python -m patent_reader.invitations list
python -m patent_reader.invitations pause
python -m patent_reader.invitations resume
python -m patent_reader.invitations revoke 1
```

- Create prints a single-use invitation once. The default validity is 24 hours. Labels are optional and private to the operator. List shows record IDs, labels, state and expiration in UTC. The same ID follows a pending link into its admitted browser. Revoking that ID invalidates either. To force a new admission, revoke the browser and issue another link.
- The secret is in the URL fragment. A normal preview GET receives a generic page. The page removes the fragment from the address bar and submits it in a same-origin POST only on confirmation. A recognized browser goes directly to the reader without consuming another invitation. Avoid copying tokens into logs, tickets or shared chats.
- Pause blocks redemption immediately, including outstanding invitations. Pending links can be used again at level 6 if still valid. Revoke any unwanted links before resuming.
- Each browser has a rolling 90-day credential and a separate session with a 24-hour absolute limit and two-hour idle limit. Sessions renew silently while the credential is recognized. The device credential remains sufficient for access. Do not use shared browser profiles. Tokens contain 256 bits of randomness and the database stores hashes. Both cookies use host scope, Secure, HttpOnly, SameSite=Lax and path /. Browser access is rechecked for every request. Revocation cannot remove already downloaded files or displayed pages.
- In the Stage A branch, Forget this browser is available at all levels. Level 0 registers the browser again on the next visit. Forget this browser revokes the current admission and clears local preferences, custom names and figure labels on the dedicated origin. The current admission rules apply on the next visit. Clearing cookies alone can leave browser history and personalizations behind. Server-side revocation does not erase browser storage.
- Hosted readers have no personal Library. Regular startup retires the two browser history keys. Reload older tabs after upgrading. The hosted API omits the server inventory. Public documents, normalized text and derived images use a shared cache. The admissions database does not associate browsers with document numbers. Shared cache timing, requests and server files can still reveal activity. Do not promise anonymity from the operator or upstream providers. Never store confidential work product in shared records.
- Hosted pages and assets have no-store, no-referrer and noindex directives. No sitemap or document preview is provided. Keep proxy logs free of bodies, invitation tokens, cookies, document paths and personal identifiers.

## Admission policy selector

In **Admin → Access**, choose an admission level, select **Apply policy** and confirm. The change takes effect immediately on this server. Refresh before editing if another operator changed the policy. The invitation-only default and the previous pause state survive upgrades.

| Level | What a new browser sees | Availability |
|---|---|---|
| 0 | The reader opens immediately and remembers the browser | Local hosted preview |
| 1 | A notice about browser recognition and a Continue button | Local hosted preview |
| 2 | A displayed code to enter or paste | Local hosted preview |
| 3 | The same code with a wait of 1–300 seconds, initially 5 | Local hosted preview |
| 4 | CAPTCHA | Deferred |
| 5 | Privately distributed shared password | Deferred |
| 6 | A single-use invitation link with confirmation | Hosted default |
| 7 | New admissions suspended | Available |

**Levels 0–3 allow anyone with the URL to enter.** The displayed code discourages casual visits and can be automated. Local Stage A limits are described below. Verify the deployed revision before relying on them. Keep Level 6 for an invitation-only deployment. At levels 0–3, revoking a browser removes its credential but the visitor can enter again. Switching back to 6 or 7 leaves every previously admitted browser recognized until revoked or expired.

Pause and Level 7 do the same thing. Resume restores the last active level, which may allow public entry. Only level 6 accepts invitations. Pending links keep their original expiry and remain unused at other levels. A policy change invalidates outstanding displayed codes. Codes accept paste and ignore case, expire after ten minutes and are single-use. Use a separate unrecognized browser profile when testing the selector. Administrator access is independent at every level.

### Pilot controls on the Stage A branch (local only)

Use **Revoke all reader access** only for an intentional reset. Review counts across all pages and filters. Confirmation selects Level 6 and permanently removes all existing reader grants, pending links and entry codes. Refresh and review again if the list or policy changed. Verify zero readers and links before issuing fresh invitations. Existing operator sessions, downloaded copies, cache files and backups remain. Ordinary level changes still preserve recognized browsers.

The admission store removes expired records, challenges and operator credentials on initialization and at each maintenance poll (normally every minute). Access checks enforce expiry immediately. The dashboard lists 50 live records per page and reports recent activity in aggregate. Session management still requires the latest activity timestamp in SQLite. Use nonidentifying invitation labels. Existing snapshots have their own retention period.

| Rolling allowance | Site total | Per admitted browser |
|---|---:|---:|
| Reader requests per minute, including assets | 2,400 | 300 |
| Document opens per minute | 120 | 15 |
| HTML or PDF fetch attempts per hour | 600 | 60 |
| Concurrent private sessions | 4 | 2 |

Unrecognized entry page loads and submissions share 30 requests per minute. A visit may require both. Separate per-minute limits allow 60 forget requests and 240 admin requests, including at most 10 activation attempts. Rate responses include HTTP 429 and Retry-After. A cold document typically takes two fetches. These are provisional single-worker defaults in [traffic.py](patent_reader/traffic.py). Counters reset on restart. Validate against real pilot traffic before increasing participation. No live policy changes are part of this branch.

## Before exposing the service

- Select a provider, region, domain and spending ceiling. Start with one Linux server, persistent storage, a dedicated unprivileged account, Caddy or an equivalent HTTPS proxy, and a repeatable container build. Restrict inbound ports, establish updates, backups and restore tests. A restored access database can revive revoked links. Invalidate stale credentials after a rollback.
- Check the installed Liberation Serif family for printed labels and Folio on each host. Test Poppler, Tesseract and representative artwork on the target machine. Verify anonymous Google HTML and public USPTO PDF retrieval from that host before committing to it. Review source usage, redistribution terms and dependencies before inviting others.
- Bound upload and response sizes, processing time, memory, disk growth and concurrent jobs. Prioritize per-browser and global limits for uncached downloads, refreshes, drawing extraction and Folio. Online hosted Random uses the public test pool and normal Open limits without listing cached editions. Add a queue and avoid duplicate work. Implement configurable hourly and daily admission caps, active visitor limits, short-lived IP-based admission limits and failed-attempt limits. Do not retain raw IP history for analytics.
- Extend the admin dashboard with queue health, errors, limits and forced revalidation. Consider automatic escalation only after observing actual usage. Avoid collecting reading history. Keep personal corrections browser-local.
- Verify a real TLS deployment with a disposable invitation, a separate browser, no access to protected files before admission, browser isolation, revocation, restart persistence and the absence of sensitive logs. Do not share invitations externally until the operator is ready.

## Local verification

Run `python -m pytest -q test_invitations.py` for admission and cookie controls. With the web build, Chrome, OpenSSL, the two offline M1 fixtures and the project virtual environment available, run `bash test_invitations_https.sh` for a disposable loopback HTTPS check. It uses isolated storage under ignored runs/ and never sends links.

### PDF tool discovery

The hosted factory checks for pdfinfo, pdftoppm, pdfimages and tesseract before serving requests. On macOS it appends existing Homebrew executable directories to the service search path so launchd can find those tools. Test a cold open as well as a cached read. A preprocessed record alone cannot verify the runtime dependencies. [Offline preview regression](test_api.py) covers US20170265100A1.

### Lightsail private installation check

From the project root, run `(cd web && npm run build)` followed by `python3 deploy/package.py`. Transfer only runs/patent-reader.tar.gz and compare the printed SHA-256 with the copy on Ubuntu. Extract into an empty directory, create an isolated Python 3.12 virtual environment and install the constrained requirements as described above. No server-side Node build is necessary.

On Ubuntu 24.04 install `fonts-liberation` or unpack it locally with `apt download fonts-liberation` and `dpkg-deb -x`. For an unpacked package export `PATENT_READER_FONT_DIR` as the absolute path to its `usr/share/fonts/truetype/liberation` directory for both checks and the server process. Keep the package copyright file. Restart after font changes. Standard system installations under `/usr/share/fonts/truetype/liberation2` or `/usr/share/fonts/truetype/liberation` need no override.

From the extracted directory run `OMP_THREAD_LIMIT=1 .venv/bin/python -m deploy.check_reader /tmp/patent.html /tmp/patent.pdf` with the downloaded public HTML and PDF for US20260380856A1. The test processes 23 sheets in a temporary cache without publishing a service. The deployment check requires all three font faces. No system fonts are bundled.


The archive must include the hashed PDF.js module worker (`web/dist/assets/pdf.worker*.mjs`). In a newly admitted browser, leave the PDF pane hidden and verify that the worker loads, the coverage count replaces “Checking printed lines…” and a citation opens the highlighted PDF. Backend checks alone cannot catch a missing browser asset.

Before rollout check US8429346B1 at 2:10–20 for the reviewed endpoints and qualified intermediate rows, then reopen it to verify cached lookup. Confirm three column pairs for US4548249A and 21 PDF-verified list labels for US20170265100A1 on the reviewed inputs. See [Folio verification](FOLIO.md) for limitations.

### Cache accounting

Choose **Cache** under **Administration**, then **Refresh** for a new snapshot. The operator-only GET `/admin/cache` returns aggregate numbers. Storage totals include the SQLite index and unique cache object sizes in bytes across all revisions. They exclude filesystem allocation overhead and temporary files. Optional Folio maps, figure labels and cover matches count toward usage. Unreferenced objects may include work in progress. Missing files are counted by distinct reference without verifying file contents. The accounting view never deletes files.

The cache database adds two tables on startup. Successful regular opens, retries and refreshes update the latest UTC day per edition. Startup reduces legacy timestamps to UTC days. The dashboard counts today and the previous 29 UTC days among editions with known dates. No historical times are inferred. Neither table stores a visitor ID or a sequence of events.

Regular successful opens count as hits when they require no upstream request, including local reprocessing and partial offline results. A successful open that attempts either source counts as one miss. Failed opens, explicit retry and refresh operations, and individual asset reads are excluded from the hit rate. Counts persist across restarts and start with the first qualifying open. Statistics are best effort if the index is locked. Test with `python -m pytest test_cache_stats.py test_api.py test_admin.py` and `bash test_admin_https.sh`.

### Manual cache cleanup

Under **Administration → Cache → Manual cleanup**, select an operation and choose **Preview cleanup**. Review the revision count, analysis records, files and estimated savings. The estimate counts unique file lengths, excluding SQLite page reuse and filesystem overhead. **Cancel** leaves everything intact. **Confirm removal** affects every reader of that cache. Manual removal cannot be undone. Automatic cleanup has its own settings.

- **Unreferenced files** removes only regular objects with digest filenames and no index references. Temporary files and symlinks are skipped.
- **Older revisions** keeps the newest saved revision per edition, even when incomplete. Removing previous revisions breaks historical links and may remove snapshots needed for reproducing bug reports.
- **Selected editions** takes up to 50 exact US edition identifiers including kind codes. It removes their revisions and last-access records. It also removes linked cover matches, figure analysis for discarded sheets and identifiable Folio maps. An edition can be fetched again online. Browser histories remain separate.
- **All Folio maps and figure analysis** clears regenerable analysis including negative or unidentifiable map entries. Future use may take longer.

The operator-only POST endpoint `/admin/cache/cleanup` accepts an action and optional edition list. No edition inventory is returned. Confirmation requires the signed preview from the same operator within five minutes. The service recomputes the plan under an exclusive file lock and rejects changes. SQLite removals commit before file deletion. If files remain after a failure, preview unreferenced files again.

Use the single-worker configuration on a local filesystem. Restart every service sharing the cache after upgrading so all readers use the same lock. Avoid concurrent external scripts that write directly to the cache. Run `python -m pytest test_cleanup.py test_admin.py test_cache_stats.py` and `bash test_admin_https.sh` to check the behavior in disposable caches.


### Automatic cache cleanup

In **Administration → Cache → Automatic cleanup**, choose **Preview limits** to simulate a pass with the displayed settings. **Save limits** persists the policy for all services sharing this cache. Automatic removal defaults to off. Enabling it requires confirmation. To stop future runs, clear the checkbox and save again. Removal can break saved revision links, including bug report snapshots, and prevent offline reading.

| Setting | Default | Behavior |
| --- | ---: | --- |
| Cache limit | 40 GiB | At or above this amount, attempt to shrink to the target. |
| Cleanup target | 32 GiB | Must be below the limit. |
| Free disk reserve | 15 GiB | Below the reserve, try to recover the deficit even when the cache is small. Zero disables this trigger. |
| Remove idle editions | 0 (off) | At 2–3650 UTC days of inactivity, remove all revisions, tracked access and linked derivatives even with ample space. Missing access dates remain protected. |
| Keep older revisions | 30 days | Count from supersession, or the first migration for existing older revisions. Whole-edition eviction removes all its revisions regardless of age. |

The reader checks settings and disk conditions once per minute while running. With cleanup enabled it scans on startup, when the object directory changes, on a new UTC day, when the free-space threshold is crossed or after saving settings. A busy cache defers the pass. With automatic cleanup enabled, a new object write is declined if its bytes would breach the configured free-space reserve. Existing objects remain readable. These are soft limits. Large downloads and other disk activity can temporarily exceed them. Refresh the dashboard to see the last pass and any remaining shortfall.

Each pass removes unreferenced files and expired older revisions. A missing file referenced by the newest revision postpones removal of its superseded copies. A configured whole-edition idle cutoff takes precedence. Unknown derivative ownership and independent snapshots can leave residual data. If additional space is needed, the worker discards regenerable analysis starting with the largest files, then whole editions least recently opened first. Editions without access dates or opened today or yesterday (UTC) are excluded from whole-edition eviction. Saved drawings stay with their editions. File counts respect shared references across all revisions and analysis tables. Browser history and admissions remain separate.

Operator endpoints are POST `/admin/cache/preview` and `/admin/cache/policy`. Both require a complete policy with boolean `enabled` and whole numbers `limit`, `target`, `reserve` and `days`. Optional `idle_days` defaults to zero for older policies. GET `/admin/cache` includes the saved policy and aggregate report. See [offline maintenance tests](test_eviction.py) and [operator checks](test_admin.py).


### Saved document updates

After startup, one background worker per cache checks the installed processors against the last completed pass. The first run and processor changes trigger a pass over the latest saved revision of each edition. The reader remains available. A large grant may take time to align. Restart all services sharing a cache together when upgrading. An interrupted pass restarts its checks and reuses completed work.

Under **Administration → Cache → Update saved documents**, choose **Check for updates** to rerun the local checks, including retries after failures. This never calls a patent source. Missing downloads still require the reader’s online retry. Operator-only GET and POST requests to `/admin/cache/updates` return progress and queue a pass respectively. The report contains counts only. The check does not record document opens or affect the eviction order.

- The worker checks input hashes and HTML edition identity, updates metadata and uses the same version and integrity checks as the reader for normalized text, paragraph labels and drawing sheets. Unverified previews never become PDF inputs.
- Eligible grants use the local Folio processor. Previously requested cover matches and figure labels use their existing versioned caches. Browser-only PDF.js alignment still runs when viewing a document. Rebuilt analysis can leave the document revision unchanged.
- **Skipped** covers absent or damaged source files and snapshots overtaken by a refresh. **Need review** covers a changed publication date for a verified PDF or a downgrade of a previously ready artifact. **Failed** covers processing errors. These outcomes leave the prior revision in place. The pass never deletes older revisions. Manual and scheduled cleanup remain separate.

Bump the relevant processor version when processing rules change. The worker also tracks edition-specific normalization rules, review data, metadata code and Folio dependencies. A new version triggers a check. Each processor’s input and version keys determine whether its output needs rebuilding. See [offline regression tests](test_reprocess.py) and [operator browser checks](web/tests/admin.mjs).

## Resource controls

Use one Uvicorn worker. Each worker owns its own processing budget and private sessions. Production keeps the service memory ceiling at 2,800 MiB, HTTP concurrency at 48, four private tabs and 192 MiB of stored artifacts per private document. Each upstream file is limited to 64,000,000 bytes. Temporary working memory can exceed the stored size.

On **Administration → Access & usage**, press **Refresh** to read host CPU utilization since the previous status check, host memory in use, disk space, active and queued processing jobs, declined jobs, and mean and maximum open times. CPU and memory are Linux host metrics. Open times cover regular and private server open attempts including queue waits, failures and retries. They exclude client rendering and subsequent asset requests. Counters reset on restart. No per-request timing records or document identifiers are kept in these metrics.

Enable automatic removal for the hosted cache after previewing the existing 40 GiB limit, 32 GiB target, 15 GiB free reserve and 30 days for superseded revisions. These are maintenance thresholds, not hard disk quotas. Monitor the last pass for a shortfall. New and development caches remain opt-in. Reverting application code does not revert saved policy. To pause removal, clear the checkbox and save limits.

Exercise queue behavior with offline synthetic fixtures. Schedule production stress testing separately.

## Private tabs

Keep a single reader worker. Its in-memory private sessions disappear on restart. Allow the same-origin `X-Reader-Session` header through the proxy and exclude it, bodies and document paths from logging. Disable access logs. Check memory headroom for four tabs plus concurrent processing. Private reading excludes editions from application storage and history. It does not conceal requests from providers, remove admission records or guarantee forensic erasure of browser data, swap, crash dumps or temporary files left by a process crash.

### Optional reader report email

Hosted online instances enable voluntary submissions only when the service receives a valid systemd credential named `report-mail`. Provision it separately as encrypted JSON using the host's credential management process. The fields are `host` (SMTP hostname), `username`, `password`, `sender` and `recipient` (one bare address each). Use a dedicated project mail account, a verified sender and a fixed recipient. Keep secrets out of the environment file, repository, logs and command arguments. Use a service override with `LoadCredentialEncrypted=report-mail:/etc/credstore.encrypted/report-mail` only after provisioning. Omit the directive to leave mail disabled. The credential is read at startup.

The mail provider must accept authenticated SMTP over implicit TLS on port 465. Before activation, verify the intended recipient and test inbox delivery separately. Browser confirmation means the relay accepted the message. No application queue, automatic retries or issue database are involved. Mailbox retention is separate from the application cache. Removing the credential directive and restarting disables new sends. The reader then offers local copying.

### Combined reader release checks

The hosted factory enables US, EP and WO routes behind the existing admission middleware. The release includes epo_preview.py, epo_live.py and wo_live.py plus only the two international review manifests, evidence/epo-preview.json and evidence/wo-sheets.json. Check the extracted archive with deploy/verify_release.py before startup. Run the smoke test from the release directory without adding checkout paths or supplementary modules.

Keep ep-traffic.sqlite3 and wo-traffic.sqlite3 in the persistent cache directory across service restarts. They store transfer timing, byte reservations and cooldowns. Do not replace them with empty files during a release. Verify the hidden library, US fallback controls, EP-to-WO relationship checks, private session expiry and both hosted and provider limits through the proxy. Rehearse rollback with mixed cached editions before production deployment.

### Optional US application lookup

Keep immutable, versioned SQLite catalogs outside the release, reader cache and web root. Give the service read-only access. Set PATENT_READER_FILING_INDEX to the absolute path of a stable symlink and restart on first configuration. Omit the setting to retain limited hosted coverage. Verify admission, both choices for 18/680,514, correction labels, withdrawal warnings and private session enforcement.

Use trusted, independently verified USPTO bibliographic archives on an offline build host with Python 3.12 and lxml. For example, with a snapshot through December 2026, run the following with the next scheduled archives when available.

    python update_filing_catalog.py current.db next.db ipgb20270105_wk01.zip ipab20270107_wk01.zip

Use a fresh output name and allow space for another complete catalog plus temporary journal files. Never edit the base in place. Exact repeats are safe. Corrections require a higher numbered revision. Unexpected formats or schedule changes require review. The bootstrap September 22, 2026 grant warning remains until replaced with reconciled bibliographic data.

Verify the output digest after transfer and check representative additions, withdrawals and unchanged choices before activation. Atomically rename a temporary symlink over the active link on the same filesystem. Retain the previous file and reverse the switch for rollback. No restart is needed for catalog swaps. If rolling back the application, reload existing reader tabs and start fresh private sessions. A configured catalog outage returns 503. Restore the last known good version.

### Stage it and Ship it

Run `deploy/release.sh stage` or `deploy/release.sh ship` from the reviewed release checkout with its local Python environment, locked web dependencies, offline test cache, Chrome and the validated Docker image. Set READER_CATALOG to the absolute public database path, READER_RUNS to the private operations directory and READER_HOST to the pinned Lightsail IPv4 address for shipping. The operations directory holds lightsail/static-host, current-production.commit and current-production.manifest (SHA-256 of the deployed deploy/release.json). Keep these inputs outside Git.

Ship runs staging first and waits for console verification of the single named snapshot. Keep the terminal alive. Inspect the printed release directory and the server's safe/result if interrupted. Check safe/verified and the live manifest before retrying. The transient unit owns recovery during maintenance. Preserve the previous runtime, prior configuration and protected backup. Roll back code and index together without restoring stale admissions. Push only the verified commit to its reviewed branch. For schema or dependency changes, extend the rehearsal and recovery procedure first.

For the one-time private report cutover, set ACTIVATE_GITHUB=1. Use the current, unchanged catalog. After snapshot verification run deploy/enter_github.py with the printed release directory's credential FIFO. Supply a dedicated fine-grained token for the private report repository with Issues read/write, metadata read and no account permissions. SSH streams it to host-bound encrypted storage. A separate oneshot makes only the runtime copy available. Retain the prior encrypted mail configuration for rollback. A failed GitHub request cannot route to SMTP. Check renewal before token expiration.

Activation verifies delivery twice using synthetic data with an isolated temporary access store. Verify and close only the resulting test issue. Rollback removes the new service and drop-in, restores the previous release and configuration, and retains the protected backups. Subsequent releases leave the installed reporting drop-in in place.
