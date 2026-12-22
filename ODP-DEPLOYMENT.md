# Controlled ODP deployment for Cited References

**Plan only · December 22, 2026. No live access or change is authorized by this document.** This is an upgrade of the existing invitation-only pilot. Preserve the current access database, sessions, revocations, cache and all other work. Skip the original pilot initialization steps. Keep full PDFs, Google first, Random and existing traffic controls. The drawing performance experiment stays separate.

## Decisions and authorization

| Gate | Proposed scope | Stop point |
| --- | --- | --- |
| Read-only preflight | With separate approval, verify the host, releases, admission counts, recovery evidence, configuration and capacity. | Report any drift before making changes. |
| Maintenance | With explicit approval, allow a 30-minute window, temporary public maintenance, pausing new admissions, protected backups, release switch, key installation, checks and rollback. | Start disabled. Hold the public route closed until private checks pass. |
| Live ODP | Include explicit permission for two public test publications using the personal account from the server, with a maximum of eight ODP requests. | If omitted, skip these requests. Record live production retrieval as unverified. |
| Pilot use | Separately authorize the eligible audience and start of a one-hour window. | Return to disabled after testing unless pilot use is explicitly approved. Leave admissions paused. |

The owner enters the credential and approves who may use the account. The deployment operator records times, checks and rollback decisions. No invitations, access resets, new cloud resources, DNS changes or snapshot deletion. Scheduled monitoring is outside this plan. Keep the cloud recovery drill deferred.

**Important privacy boundary.** Enablement applies to every admitted regular browser. Pausing admission does not suspend existing sessions. At the last reported check there were two browsers and a pending invitation. Verify current counts and ownership afresh. Do not redeem, share or revoke a link as part of this upgrade. Keep fallback off if the audience is uncertain. Explain before pilot use that fallback can send publication numbers to the personal USPTO account and verified XML enters the shared cache. Private tabs remain on the anonymous path. Review account terms and host-side eligibility before live use.

## Release record

| Purpose | Local artifact | SHA-256 |
| --- | --- | --- |
| Corrected candidate, code at `57ac3c0` | `runs/systemd-odp-477bada/validated.tar.gz` | `390619aa812eb6564f7000b1e0bf0b4ba6ea8d2ff86cab647a420b958511a223` |
| Expected current release and rollback, `7ded274` | `../../random-prod/patent-reader/runs/patent-reader.tar.gz` relative to the hosted ODP checkout | `c19dbba1a61022e273ad0ae886ea4cbc64bf20641b6de913107e665106ae8682` |
| Base systemd unit | `deploy/patent-reader.service` | `9daae14ddf7d9f97efddcf3a8cc9c0737b23901aec986d7cc44b70808fd94907` |
| Caddy template | `deploy/Caddyfile` | `237ca2d7ec563c8e10a167a3a014fa221a682838491e2ee89de0703c6af44522` |
| Python pins | `deploy/requirements.lock` | `55c7a9eae0d15f65bf0ac25c7937f0b920500cd856cccc633aab165cb5593271` |

Use the exact reviewed bytes. The generic `runs/patent-reader.tar.gz` in the hosted ODP checkout predates the credential fix. The archives are ignored local evidence. Preserve independent copies. Verify both hashes before and after transfer, extract each into a clean directory and run its packaged verifier. The earlier [Linux and systemd report](ODP-STAGING-2026-12-22.md#final-systemd-credential-rehearsal) covers the service ACL fix, cache compatibility and failure tests. The reader assets and dependency lock match the previous release.

## Before the window

1. Confirm the personal host via the pinned SSH host key, the public TLS identity, running revision, service user, single worker, unit and drop-ins, proxy, pilot flag, current private database path, cache root, log exclusions and core-dump limit. Check systemd version and credential support. Obtain aggregate policy and health only. Do not fetch the homepage to test admission or create any session in preflight.
2. Verify an independent operator recovery path, a completed backup under 24 hours old and retained manual snapshots. Review background rebuild and eviction policy. Confirm enough capacity for both releases, the original cache, an independent consistent backup and a working restore with 15 GiB free afterward. Keep the backup outside the live cache and cleanup paths. Halt for unknown drift, insufficient capacity, untrusted access state or missing backup evidence.
3. Before entering maintenance, stage the two verified release trees, matching Python environments and a private copy of the known-good configuration under the approved change scope. Check the locked dependencies and full PDF tools. Keep the runtime read-only to the service user. Preserve the existing unit, paths and proxy. Rehearse the private HTTPS path to the origin through the operator tunnel with the public maintenance route closed. Establish the rollback time reserve using actual copy sizes and observed throughput. The tiny staging cache is not a timing estimate.
4. Confirm the owner is available and the private terminal path can accept hidden input without session recording, shell tracing, sudo input logging or command capture. Check for pre-existing credential bindings, files and ledger. Never overwrite an unexpected file. If safe input cannot be assured, defer installation.

## Window and credential installation

**Minutes 0–5.** Record UTC, active release, aggregate admission counts, previous policy, available disk and service health. Check for active private sessions and warn the owner before a restart, which discards in-memory private tabs. Pause admissions at Level 7 with Level 6 as resume policy. Keep existing recognized readers. Serve the rehearsed maintenance 503 on both public names and verify reader, asset and admin paths are closed. Stop the service and any other cache writers. Preserve a consistent protected copy of the entire cache including SQLite files, sidecars and blobs, and separate protected copies of the access store, budget ledger if present, and configuration. Confirm SQLite integrity, manifest references and copy completeness. Never restore stale revocations.

**Minutes 5–15.** Switch the stopped runtime at `/opt/patent-reader` to the candidate, retaining the prior tree and virtual environment independently. Verify the final paths, archive digest, revision marker and packaged manifest as the service account. Keep the existing trusted pilot DB and cache in place. Do not initialize an empty pilot. Test startup without a binding first behind maintenance. Require Google-only health, disabled fallback and intact access, then stop the worker.

**First-pilot proposal.** Use a volatile root-only source and a matching runtime-only systemd drop-in. Both must disappear together on reboot. This limits persistence and means the owner will need to enter the key again after reboot. Verify the host uses a volatile `/run`, review swap and backup policy, and exclude persistent overrides. A persistent installation requires a separate decision. The guest validated the credential delivery mechanism with a temporary test path. The proposed production paths still need verification. See [systemd credentials](https://systemd.io/CREDENTIALS/) and [runtime drop-in precedence](https://github.com/systemd/systemd/blob/main/man/systemd.unit.xml).

1. During the authorized window only, have the owner use a non-recorded, hidden Terminal prompt on the pinned personal connection. Use a reviewed root-only input helper with core dumps disabled and a restrictive umask. Read from the controlling terminal. Never send the key through chat, a browser form, shell arguments, environment variables, clipboard automation, repository, service unit or logs. Never echo or print a digest of it.
2. Verify root ownership and no symlinks along the path. Create `/run/citedref-odp/` with mode 0700. Validate 12–256 printable ASCII characters without spaces. Write to an exclusive same-directory temporary file as root, set mode 0400 and atomically install `/run/citedref-odp/odp-key`. Reject invalid input and clean only the new temporary file. Verify owner, mode and service-account denial without displaying contents.
3. Only after the source is ready, create `/run/systemd/system/patent-reader.service.d/80-odp.conf` with these two lines. Preserve unrelated drop-ins and the base restart policy.

```ini
[Service]
LoadCredential=odp-key:/run/citedref-odp/odp-key
```

4. Validate the effective unit with systemd, reload the manager and start the reader. Verify one healthy worker, the expected effective binding and the application’s loaded-but-disabled status. Do not relax filesystem permissions to overcome a failed read. The corrected loader accepts the tested read-only service ACL. Keep the private `odp-limits.sqlite3` ledger beside the live access store, mode 0600. A missing or corrupt existing ledger requires investigation before enabling.
5. For rotation, disable, stop, replace the root source atomically, then start and verify disabled status. For removal, stop, remove only this binding, reload the manager, start without it and verify Google-only health before retiring the source. A missing explicitly bound source prevents startup. Restarting the service resets enablement. A host reboot should also remove both volatile files. Verify recovery on the next authorized reboot.

**Decision at minute 15 or earlier if needed.** Preserve verified rollback time plus five minutes. If safe reversal no longer fits, stop optional tests and begin recovery. Do not reopen an unverified service to meet a deadline.

## Verification and activation

Keep public traffic closed for the private checks. Use the existing authorized personal operator and reader over the private HTTPS path. If unavailable, stop before testing. Do not issue replacement invitations or setup links without permission.

| Check | Required evidence |
| --- | --- |
| Identity and isolation | Correct release, one worker, protected responses, anonymous library denied, reader denied admin status, correct TLS origin, Level 7, unchanged admitted browsers and accounted-for expirations. |
| Existing data | Reopen a known HTML grant and application. Compare revision and text/PDF/sheet digests, verify one reviewed citation and confirm no ODP charges. Confirm Random remains available and full PDF downloads work. |
| Credentials | Loaded and disabled initially. No key or setup links exposed in responses or logs. Withhold activation on any credential, clock or ledger fault. |
| Primary path | A verified Google success leaves ODP request counts unchanged. A private-tab open must also leave ODP counters unchanged. Use non-confidential public examples only. |
| Emergency stop | Enable briefly under maintenance only if approved. Disable immediately, refresh and confirm disabled status. Confirm cached XML remains usable if present. Stop cannot recall requests already sent. |
| Public reopening | Restore the verified Caddy configuration, confirm the canonical redirect, privacy headers, admission gate and protected assets. Verify owner access, service stability, usage and disk. Keep admissions paused. |

**Live fallback check, only if authorized.** Do not break Google or change outbound routing on the running server. Use a reviewed one-shot process isolated from public traffic, with the same corrected package, systemd-delivered credential, a temporary cache and saved verified PDFs. Stop the main worker while using the single production budget ledger. Read baseline totals. Simulate Google failure only inside that process. Use US12500000B2 and US20260000001A1, one lookup each. Cap the test at eight actual upstream requests including redirects. Count each against the durable ledger. Stop on the first failure or rate-limit response. Never reset existing counters. Check edition, date, XML source, normalized text, full PDF identity and zero added calls on warm reuse. End the test process, confirm the ledger delta and restart the normal worker disabled. The earlier personal Terminal helper creates a separate test ledger and must not be run unchanged on the host. A separate one-shot process validates the account and adapter. Only an observed real failure in the serving worker verifies the entire public path. Prepare and review the one-shot check before scheduling this step. If skipped, record that production account connectivity remains unverified.

The admin control allows one hour per activation. Default ceilings are 60 requests per UTC hour, 200 per UTC day and 300 per process. Every upstream hop consumes budget. The hosted reader also limits external fetches to 60 per browser and 600 globally per rolling hour. Review current ceilings and remaining balance first. At expiry, disable explicitly and refresh before any later enablement. Confirm the owner’s decision before allowing use by admitted browsers.

Budget a separate 30 minutes of attended observation after the maintenance window. Check aggregate status at reopening and after 5, 15 and 30 minutes. Record ODP counts and failures, restarts, 429/5xx responses where observable, queue depth, rejected work, memory, disk, and cached open times. Exclude addresses, document histories, tokens, keys and response bodies. No unattended or overnight monitoring. Do not claim a successful end-to-end production fallback based solely on a loaded key.

## Stop and recovery

| Trigger | Action and evidence |
| --- | --- |
| Provider failure, quota surprise, 401/403/429, unavailable budget or unexpected fallback | Disable immediately. Check that counts stop increasing after in-flight activity settles. Leave the corrected reader serving Google and verified cached XML if healthy. Investigate before re-enabling. |
| Credential exposure or unexpected recipient | Close public access, stop the worker, withdraw the binding and isolate the source. Notify the owner for revocation and replacement through the personal account. Preserve only sanitized evidence. |
| Missing bound file or restart loop | Stop the unit, remove only the ODP drop-in, reload systemd, clear the failed state if necessary, start the corrected release and verify Google-only operation with no key loaded. |
| Access bypass, data mismatch, wrong release, critical smoke failure or unstable service | Keep both public names under maintenance and stop writers. Apply the binary rollback below. Remain closed if access integrity is uncertain. |

**Binary rollback.** Keep the complete mixed cache quarantined. The prior release produced missing text and a new revision for both XML documents in the staging probe. Never attach that reader to the mixed cache. Withdraw the binding, reload systemd and restore the verified Random release, matching environment, unit and configuration. Restore a working copy of the pre-upgrade HTML cache after checking retention and intervening deletions. Retain the trusted current pilot database with its latest revocations and the current budget ledger. Preserve the original backup. Documents added after cutover will be unavailable in the restored cache. Do not merge live indexes. Verify denial, paused admission, operator access, known text, PDF, sheets, citation and proxy behavior before reopening. Report the final release, exposure window, cache consequences, elapsed recovery time and outstanding findings.
