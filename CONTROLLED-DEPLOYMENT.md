# Cited References controlled deployment

**Draft for approval · 21 December 2026 · No live steps authorized.** The release owner records each decision and names an operator available through the observation window. Stop at any unmet gate. No DNS, static IP, firewall, SSH key, account or cache retention changes are included. No ODP account, credentials, employer services, range experiment, load test or cloud restore enters this rollout.

## 1. Identify the candidate

Use the Stage D runtime at `587b844ef3fcee84cc0b609546387e0a18fd4210`, based on Stages A–C, with the **revised proxy template** identified below. The original proxy from that commit is superseded. Last observed production was `a09252c`, archive prefix `2f0e42c595b0`, with Level 0 entry. Treat those observations as historical. Confirm the full live digest at the approved preflight. Do not infer release identity from a branch name.

| Component | Change to verify |
| --- | --- |
| Access | Server-side admission, single-use links, atomic reader revocation, expired-record cleanup, request budgets and separate operator credentials |
| Pilot | Fresh origin-bound database, invitation-only Level 6 and suspended Level 7, server rejection of levels 0–3 even through direct admin requests |
| Reader | PDF.js 6.2.108 and matching worker, full PDFs, protected assets, private exit and cache integrity |
| Privacy | Reader CSP, admin and admission nonces, HSTS, no-store, no-referrer, redacted application logs, restricted proxy logs and generic proxy errors |
| Release | Clean directory, constrained Python runtime, startup file verification and single-worker service limits |

Local reference hashes for the last tested build follow. The archive is ignored by Git. A fresh build may have different archive metadata. Record, stage and deploy the **same reviewed bytes**. Independently verify the full SHA-256 at transfer and before extraction. If bytes change, repeat review and staging.

| Artifact | SHA-256 |
| --- | --- |
| Local application archive | `7f8d012a3e64e76518875e5a9ed2e2205b65c19fb590e37eb85b3b9b3848c9b9` |
| [Unit](deploy/patent-reader.service) | `9daae14ddf7d9f97efddcf3a8cc9c0737b23901aec986d7cc44b70808fd94907` |
| [Proxy](deploy/Caddyfile) | `237ca2d7ec563c8e10a167a3a014fa221a682838491e2ee89de0703c6af44522` |
| [Constraints](deploy/requirements.lock) | `55c7a9eae0d15f65bf0ac25c7937f0b920500cd856cccc633aab165cb5593271` |

## 2. Gates before scheduling

- [ ] **Build and staging.** Follow the [release checks](DEPLOYMENT.md#stage-c-release-checks) on a clean, isolated Ubuntu 24.04 target with synthetic credentials and saved public fixtures. No production snapshot required. Review dependency advisories, native tools, fonts and isolated Python 3.12 wheels. Inspect archive contents for unexpected code, ODP adapters, credentials, databases or caches. Run the offline tests, tooltip and both HTTPS suites. Record any unresolved advisory or test failure as a blocker.
- [ ] **Validate the actual configuration.** Run `systemd-analyze verify deploy/patent-reader.service` and `caddy validate --adapter caddyfile --config deploy/Caddyfile` with target versions. Exercise startup, restart, stale-file rejection, redirect, denied requests, oversized bodies and an unavailable upstream. Check response policies and all log sinks with disposable markers. Verify aggregate error counts are available without request logging. Confirm anonymous HTML retrieval remains the hosted default and no authenticated fallback activates.
- [ ] **Rehearse the switch and rollback in staging.** Use two independent release directories, matching environments, test databases and a disposable cache. Prove the maintenance response blocks both hostnames and all reader, admin and asset paths, including during restarts. Verify a trusted independent operator path works with public service closed. Measure outage and reversal time. Resolve any access or compatibility issue before scheduling.
- [ ] **Obtain explicit production authorization.** Agree on the candidate hashes, operator, maintenance window, expected interruption and intentional sign-out of every prior browser and operator. Include live preflight, protected backups, maintenance response, service and proxy changes, pilot initialization, limited smoke checks and emergency rollback. Obtain separate consent for any new billable snapshot. No invitations to other people under deployment approval.

## 3. Approved window only

1. **Preflight.** Match host, running release, full digest, effective unit, proxy, admission level and free space to the approved record. Confirm independent administrative access and review any remaining temporary SSH access. Check the latest completed snapshot is under 24 hours old. Retain both manual snapshots, including `citedref-20261221-a09252c`. If the baseline changed, backups are stale or unverified, or space cannot hold both runtimes, protected copies and 15 GiB of reserve, stop before switching.
2. **Prepare reversal.** Locate the exact current archive, independently verify its full digest and stage it cleanly with the corresponding Python environment, unit, proxy and restricted configuration. Preserve configuration outside the public tree. Do not copy the live static directory into a new release. Record existing cache cleanup settings and review background update compatibility. If startup could trigger deletion, stop and resolve preservation before starting. Do not run backup rotation or cleanup.
3. **Close public access first.** Activate the rehearsed maintenance response on both hosts. Check anonymously that no reader or admin routes are reachable. Stop the reader and all other cache writers. Preserve a consistent protected copy of the access store, including SQLite sidecars, and cache state needed for rollback. Keep the original store quarantined. Do not move secrets into Git, chat, shell history or rollout records.
4. **Install.** Switch the stopped runtime at `/opt/patent-reader` to a clean, independently verified release. Set up its dedicated environment at the final path. Keep the runtime read-only to the service user, with writable data under `/var/lib/patent-reader`. Install the matching unit and validate the candidate proxy while maintenance remains active. Run `.venv/bin/python -IB deploy/verify_release.py` as the service user from the release root. Verify the full archive digest in the deployment revision record.
5. **Initialize pilot access.** In both service and operator environments use the following settings. Verify the database path and sidecars are unused before first launch. If occupied, stop and select a new approved path. Never overwrite or reuse a prior store. The ordinary environment template alone leaves pilot mode off.

   ```dotenv
   PATENT_READER_ORIGIN=https://citedref.com
   PATENT_READER_PILOT=1
   PATENT_READER_ACCESS_DB=/var/lib/patent-reader/private/pilot.sqlite3
   PATENT_READER_CACHE=/var/lib/patent-reader/cache
   ```

6. **Start privately.** Reload systemd and start one worker behind maintenance. Confirm the verifier passed, the service listens only on loopback and initial Level 6 has zero readers and pending links. Use the restricted service environment and service identity for `.venv/bin/python -B -m patent_reader.invitations pause`. Verify Level 7 with Level 6 as the resume policy. Check background update status and cache integrity. Use the rehearsed private HTTPS route for fresh operator activation. Keep the one-time setup link private.
7. **Expose only the gated service.** After private checks pass, validate and reload the candidate Caddy configuration. Verify TLS, redirect, privacy headers and generic errors. Confirm anonymous browsers cannot access protected PDFs, scripts, APIs or admin data. Check prior-browser denial with synthetic legacy state in staging. Confirm the pilot indicator and denied policy downgrade. Use disposable credentials for tests. Never replay historic bearer tokens.
8. **Owner smoke test.** Resume Level 6 briefly for a single disposable owner invitation. Check explicit acceptance, reuse denial, full PDF and text for a cached grant and application, a reviewed citation, private exit without a new retrieval, revocation and operator logout. Confirm private exit before revocation and verify access denial after revocation. Use the operator CLI to pause if logged out. Verify no sensitive markers in logs. Pause again and verify Level 7 with no pending links. After the maintenance window, check service uptime, queue and free space at 5, 15 and 30 minutes. Leave the pilot closed pending the next decision.

## 4. Proposed pilot limits and monitoring

**Invitation approval is separate.** Before inviting anyone, review the smoke record, measured rollback, privacy and backup evidence. The cloud recovery drill is deferred. The two-hour host recovery target remains unproven. Require a completed recovery check or explicit owner acceptance of that residual risk before external participation. Obtain approval for recipients and delivery method. Use only public, non-confidential examples and disclose shared cache retention and provider visibility.

| Phase | Manual enrollment ceiling | Advance only after |
| --- | --- | --- |
| Owner observation | One owner browser, no guests | 24 hours stable and approval for the named first cohort |
| First cohort | Three total browsers including owner | 48 hours stable, feedback reviewed and explicit expansion approval |
| Second cohort | Five total browsers including owner | Seven days stable and a new capacity review |

Count admitted browsers plus pending invitations against each ceiling. One browser per participant, one outstanding single-use link at a time, one-hour redemption window, neutral labels. Revoke unused links before pausing. Issue and deliver only during an attended Level 6 window. Return to Level 7 immediately after redemption. Pausing blocks new entry but leaves recognized browsers active. Link expiry does not end an admitted browser's access. Revoke departing browsers and review all admissions at pilot end.

These are operator-managed caps. The app does not enforce a total participant count. Keep the prior ceiling of ten concurrent readers for any separately authorized production test. Do not infer capacity from cached PDF benchmarks. Keep the [existing resource controls](DEPLOYMENT.md#resource-controls) and [rolling quotas](patent_reader/traffic.py) unchanged.

| Existing guard | Limit |
| --- | --- |
| Worker, HTTP concurrency, memory ceiling | 1 worker, 48 requests, 2,800 MiB |
| Processing | 2 active jobs, 10 queued, 15-second wait |
| Private reading | 4 tabs total, 192 MiB stored per private document |
| Requests per minute | 300 per browser, 2,400 global |
| Opens per minute | 15 per browser, 120 global |
| External artifact fetches per hour | 60 per browser, 600 global |

During onboarding, sample the dashboard every five minutes for 30 minutes and daily thereafter. Record UTC, uptime, host memory, service memory separately, CPU, free disk, queue depth, changes in rejected jobs, mean and maximum server open times, and aggregate errors. Counters reset on restart. Do not record URLs, identifiers, IPs, invitation links, cookies or document histories.

- **Hold enrollment** for any unexplained rejection, repeated 429s, two 5xx responses in five minutes, or free disk below 15 GiB. Also hold for two successive samples with six or more queued jobs, host memory above 85%, or cached smoke opens above ten seconds. These are proposed operator thresholds. Investigate and require a clean 30-minute window before resuming.
- **Close immediately** for access bypass, credential or research data exposure, incorrect release, corrupt data, process restart loop or failed critical smoke check. Restore maintenance and stop the service if necessary. Pause alone cannot contain existing sessions. Preserve sanitized evidence, isolate affected credentials and escalate to the owner.
- **Decision deadline.** Propose a 30-minute maintenance window with a go/no-go call by minute 15. Reserve at least the rehearsed reversal time plus five minutes. Extend the planned window before approval if staging shows that is insufficient. Keep maintenance active if safety cannot be verified by the deadline.

## 5. Rollback under the approved window

1. Record the failure and time. Restore verified maintenance on both hosts, stop the service and writers, and preserve the failed release and current access database privately. Keep all revocations. Do not restore a historical admissions database or production snapshot.
2. Verify the prior archive and matching configuration against the preflight record. Switch to the prepared clean runtime, compatible environment and matching unit. Keep maintenance active. Review cache compatibility first. If unsafe, isolate the changed cache and use a verified compatible copy only after checking retention and deletion history. Otherwise remain closed.
3. **Legacy rollback is maintenance-only.** The prior release lacks the pilot guard and patched viewer. Never attach the pilot database or old Level 0 database to it. Use a fresh isolated access store with suspended admissions for private diagnostics. Keep the old proxy configuration staged without reopening traffic. Prefer a corrected Stage D build. Require a new security decision and explicit approval before any legacy exposure.
4. For a compatible pilot-aware rollback, retain the trusted current pilot database and Level 7. If trust is lost, quarantine it and initialize fresh credentials with explicit approval. Repeat private checks, verify denial and revocations, then repeat the approved gated smoke checks before reopening. Leave new admissions paused.
5. Record final digest, restoration time, policy, outstanding risks and owner decision. Retain previous archives, backups and snapshots. [Rollback rotation](deploy/rollback.py) verifies and retires old copies only. It does not switch the application. No deletion or host-loss drill belongs to this plan.

## Decision record

Record only aggregate outcomes in a private operator record. Leave unperformed steps pending.

| Decision | Current status |
| --- | --- |
| Stage D local checks | 71 Python checks, three tooltip checks, both loopback HTTPS suites and packaged startup verification passed |
| Linux staging and maintenance-only rollback | [Proxy retest and rollback passed](STAGING-2026-12-21.md#proxy-retest). Target-host checks remain pending. |
| Dependency review | npm audit clear. [Pillow assessment complete](STAGING-2026-12-21.md#pillow-risk-decision). Owner acceptance or patched retest pending before scheduling. |
| Production preflight, deployment and smoke authorization | Pending |
| Recovery drill | Deferred by owner |
| Owner observation, external invitations and expansion | Pending separate decisions |
