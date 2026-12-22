# ODP pilot staging · December 22, 2026

**Rollback requires a cache decision.** The candidate read the older release’s HTML records. The older reader could not reopen XML records offline without publishing degraded revisions. Keep the candidate running with fallback disabled for a provider incident. For an application rollback, use the previous binary with an isolated pre-upgrade HTML cache.

## Artifacts and isolation

| Release | Local commit | SHA-256 of tested archive |
| --- | --- | --- |
| Previous Random reader | `7ded274` | `c19dbba1a61022e273ad0ae886ea4cbc64bf20641b6de913107e665106ae8682` |
| ODP candidate | `477bada` | `edeb978c4bf338fdf7a1836787f24784b294b18716b4fc39167fb773d630fbc5` |

Ubuntu 24.04.5 LTS, arm64, Docker Desktop. The build used Ubuntu packages and locked Python dependencies. Test containers used no external network, published no ports, had a 2,800 MiB limit and ran the application as the unprivileged service account. The tests used disposable databases, local synthetic credentials, and digest-checked public samples from the earlier study. No production cache, real account key, live ODP service, DNS change or cloud restore was involved.

Both archive digests and release manifests passed. The service and a temporary variant with a LoadCredential directive passed systemd-analyze verify. Caddy accepted the unchanged template. The release service file itself does not load a credential. No production configuration was edited.

## Cache and fallback

- The previous reader seeded US8672134B2, US20180000016A1 and US20040000001A1. The candidate reopened these without provider traffic. The revision IDs matched and the test verified the returned text, full PDF and every drawing sheet against the manifest.
- Simulated Google failure led to verified XML from the saved US12500000B2 and US20260000001A1 records. Six authenticated API calls and two anonymous redirects were simulated. The key was checked at the API host and absent from the public file requests. Raw XML stayed out of the reader manifest. Reopening consumed no requests.
- Missing, world-readable and symlinked credentials did not allow enablement. Ordinary readers could not reach the admin controls. A stale enable request failed and the emergency stop succeeded. A new process remained disabled even when the prior process exited enabled. The usage ledger retained all eight charges.
- On a disposable copy the older release returned missing text and a new revision for both XML editions when opened offline. An in-place downgrade is unsafe. Restoring the HTML-only cache with the current pilot database and ledger passed. Returning to the candidate with the preserved mixed cache restored both XML reads.

## Extended Linux checks

The final run installed both releases into separate virtual environments from offline wheels. Both matched all 24 locked packages and passed pip check. A simulated private-tab failure did not reach the authenticated transport while fallback was enabled. With the credential removed, the candidate retained XML text and could not enable fallback. An empty, damaged usage ledger also blocked enablement. A replacement synthetic credential loaded at startup with fallback disabled and the original counters intact. We checked for synthetic credential bytes in application state, reader and status responses and captured worker output.

A synthetic invitation was issued and revoked after the snapshot. The later roster version, reader and admin sessions, paused admissions and eight charges survived the cache rollback. The prior worker also passed an actual loopback Uvicorn check. The measured cache switch and reader checks took about one second on this tiny cache. This excludes maintenance, cloud transfer, production backups and DNS and is not a downtime estimate.

Local evidence lives in the ignored `runs/odp-linux-477bada/` directory. See `run4.log`, `input/SHA256SUMS`, `input/test.sh`, `input/check.py` and `input/live.py`. The disposable containers used archived releases, a private mock credential directory and a mocked upstream transport. Earlier runs corrected a network isolation assertion that counted inactive tunnel devices and a secret scan that followed the deliberately rejected test symlink. Neither required an application change.

**Limits.** No systemd boot, actual service-manager credential delivery, public TLS or production journal was exercised. Check the credential binding in a systemd-managed environment before enabling production fallback. Loopback Uvicorn checks used the application worker directly. The previous binary test reproduced degradation on offline open, without measuring a live Google recovery. The five public samples do not characterize every production cache entry.

## Operational procedure for a separately authorized release

1. Keep a verified copy of each archive. Before cutover, pause admissions, enter maintenance and stop all writers. Preserve a consistent copy of the entire pre-upgrade cache, including its index and blobs. Keep access state and the budget ledger separate from cache snapshots.
2. For an ODP incident, disable fallback and verify the state. Stop the worker and withdraw the credential for a suspected secret exposure. Rotate the key separately if necessary. Existing cached XML stays readable with the candidate.
3. If the binary must be reverted, close ingress and stop writers. Preserve the complete mixed cache separately. Remove the ODP credential binding from the rollback runtime. Start the verified previous release against a restored **copy** of the pre-upgrade HTML cache. Retain current trusted pilot admissions, revocations and usage counts. Do not restore stale access state.
4. Verify anonymous denial, paused admissions, operator access and known cached text, PDFs and sheets before reopening. Documents first cached after cutover will be absent from the restored cache. Review subsequent changes and retention decisions before any later return to the mixed cache. Never merge two live cache indexes.

## Final systemd credential rehearsal

**Use the corrected local candidate for any later review.** Archive SHA-256 `390619aa812eb6564f7000b1e0bf0b4ba6ea8d2ff86cab647a420b958511a223` is saved separately at `runs/systemd-odp-477bada/validated.tar.gz`. The earlier archive remains intact. Its manifest differs only in `patent_reader/odp_controls.py`. This rehearsal supersedes the systemd limitation in the earlier report.

A disposable Ubuntu ARM64 guest ran kernel 6.8.0-163-generic and systemd 255.4-1ubuntu8.19 as PID 1 inside QEMU. The outer test container had networking disabled. The guest had no network card. Public packages were prepared separately. Synthetic secrets were generated in the guest. No personal key or live provider traffic was involved.

- The original permission check would reject the root-owned 0440 file delivered by systemd. The ACL mask represented read access for the named service UID, while group and other permissions were zero.
- The corrected reader accepts that precise Linux ACL only for a root-owned regular file on a read-only filesystem. Ordinary group-readable files, other identities, extra grants and writable mounts fail the new check. Existing private file support remains intact.
- The rehearsal used the original service unit and a temporary LoadCredential drop-in. Automatic restarts were disabled during fault injection. The reader account could not directly read the root-only source. The guest checked the delivered bytes inside the running worker's mount namespace. The HTTP admin status showed a loaded key and disabled fallback. Operator enablement worked.
- Replacing the source did not change the running worker's credential. Stopping removed the delivery path. Starting loaded the replacement key with fallback disabled. Operator enablement and emergency disable both worked.
- A malformed key left the worker healthy and prevented enablement. A missing explicitly bound source caused a service startup failure. Removing the binding, reloading systemd and starting the original unit restored the reader with no loaded key and no fallback. No synthetic key bytes appeared in the worker command line, environment, checked HTTP responses or service journal.
- The corrected archive passed the offline Linux cache and rollback rehearsal again. All 135 targeted local regression tests passed with one existing Starlette test-client deprecation warning.

Evidence is in the ignored local directory `runs/systemd-odp-477bada/`. See `acl.log`, `boot2.log`, `linux-retest.log` and `regression.log`. The minimal guest reported an unsupported binfmt automount and a bus warning during shutdown after successful assertions. It powered down normally. No production host, its systemd version, or its actual key configuration was checked. Automatic restart loops, public TLS and live ODP behavior were outside this rehearsal.
