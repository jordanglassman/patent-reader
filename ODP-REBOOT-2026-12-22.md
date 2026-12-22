# Encrypted ODP recovery rehearsal • December 22, 2026

Passed locally on branch codex/always-odp at 7312be4. Production was untouched. No personal credentials, real admissions, production cache or provider requests were used.

## What ran

The Ubuntu 24.04 ARM64 guest used Linux 6.8.0-163-generic and systemd 255.4-1ubuntu8.19 as PID 1. The unprivileged Docker runner used no network and a read-only input mount. QEMU had no network adapter. Each of four fresh kernel boots reused the same ext4 disk with a new tmpfs at /run. The test target requested the actual reader service at boot after first-time setup. All HTTP checks used loopback and a synthetic operator. A separate container downloaded Ubuntu packages before the test, with no project mount.

| Input | SHA-256 |
| --- | --- |
| Candidate | 968bfa64e0c6210f053ab228a1841f1cb3ba9353d2275263f3eb68b19f52fe85 |
| Prior XML-compatible release | 390619aa812eb6564f7000b1e0bf0b4ba6ea8d2ff86cab647a420b958511a223 |
| Credential service | 7acd8789eca5eb9c1f2327b8cc040d34f44a6c06b83a21457610564ac620f5b8 |
| Reader drop-in | 4fa39f8a45b4aa068a88d84024c6e5c1ca84218c886048221bf73d71a7ca4933 |

## Observations

1. Boot one converted an existing seven-charge synthetic ledger once. The installer encrypted a generated key. The reader loaded it with automatic fallback ready. The service account could not read the root-only ciphertext. The runtime file was service-owned, mode 0400, and unreadable by an unrelated user.
2. Boot two recovered the same credential automatically. The administrator disabled fallback over the API. A service restart kept it off.
3. Boot three kept fallback disabled until explicit re-enablement. Missing and damaged ciphertext each failed the optional helper while the reader stayed available with no credential. Restoring the file and separately rotating it both worked. After another emergency stop the previous XML-capable release ran without a binding. Returning to the candidate preserved the stop and the rotated credential.
4. Boot four began without the encrypted file. The reader started, reported credential unavailable and retained the automatic preference. Restoring the ciphertext and restarting recovered the ready state.

All 13 worker checks passed with zero unplanned restarts. The daily counter stayed at seven with limits of 60 hourly and 200 daily. Anonymous library and admin status requests were denied. No synthetic secrets were found in the checked responses, worker arguments, environment or service journals.

**Shutdown timing.** The first attempt asserted file absence immediately after stopping the reader and failed on boot two. A fresh run waited up to ten seconds for cleanup. One stop returned while the runtime file still existed. It was gone at the next check 53 ms later. Do not assume that stopping the reader alone has completed helper shutdown. Explicitly stop both units, verify neither is running and confirm the runtime file is absent before key maintenance or rollback. If removal is unconfirmed, keep maintenance active and investigate.

The minimal guest reported an unsupported binfmt automount and a shutdown bus warning after each passing phase. All four boots powered down. The optional helper failure on the fourth boot was intentional. This rehearsal covers service startup, access checks and saved policy on ARM64. It does not establish live provider behavior, public TLS, production x86-64 compatibility or recovery from loss of the host encryption secret.

## Local evidence

The ignored runs/reboot-7312be4 directory contains the original attempt, final boot2.log, input2 harness, tool preparation script and Docker build record. Disposable containers and guest disks were removed. Docker also pruned the untagged parent during temporary image cleanup. The original image index and verified ARM64 runtime were restored from Docker build history and cached layers. Image ID 6a95c8e0b74e, platform manifest, configuration and layer hashes matched. The restored image ran systemd's version check and passed pip check. The original build record is preserved in original.dockerbuild. The separate OCI attestation attachment was unavailable in the platform-only restore. The four pre-existing image IDs remain present.
