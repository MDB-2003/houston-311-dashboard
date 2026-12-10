# Docker Desktop rehearsal architecture (recorded before building)

Scope: one new named Docker volume, one container, eight-row synthetic A/B/C only.
No production paths, official exports, source credentials or host data mounts.

Image: allowlisted code context excludes all production summary/public JSON, `.env`,
venvs, node_modules and existing builds. Install runtime in image, build synthetic
release assets there. The immutable image ID and dependency inventory are recorded.
Runtime checks retain existing release manifest, exact-sample and runtime validation.

Storage: volume mounted at `/rehearsal`; narrowly scoped `DockerManager` accepts
only `/rehearsal/store`, a real mount in a Linux container, a distinct initialized
marker, no symlinks, and only the image's known synthetic CSV hashes. Existing lab
and staging manager restrictions remain unchanged. Explicit init creates bundles;
serve/health/restart never initialize, ingest, build or activate. Missing previously
selected state fails closed. No accepted-release cleanup.

Single controller: persistent nonblocking owner flock excludes a second serving
process/container and offline maintenance. Manual commands enter a private Unix
socket through docker exec, never an HTTP activation route. Existing generation
lock serializes commands; repeated selection of current release is rejected.
All A/B/C workers restart at boot, supporting older tabs beyond rollback. Worker
failure terminates the controller and Docker's bounded on-failure restart policy
reconstructs the whole process namespace; no orphan-worker adoption. Health probes
check identities and active selection. Restart never changes the selector.

Routing: existing gateway serves only manifest-listed dist files, immutable
`/releases/R/` paths and R's backend. Root reads one active reference and redirects.
Only synthetic A is legacy baseline. Summary, analytics, exact samples and backend
code/docs are packaged together. C may share B's data but has separate release
and manifest identity. Every test listener binds 127.0.0.1. Container uses network
none and no published ports. A host loopback-only relay forwards HTTP via docker
exec to the container loopback gateway; it cannot submit control commands. This
is real container/browser traffic but not production proxy/TLS evidence.

Recovery: offline explicit backup/restore under owner lock, manifest verification,
complete store restored to fresh directory and damaged store quarantined. No
picking newest directory or regenerating checksums to accept corrupt artifacts.
Same-volume backups exercise mechanics only, not an independent disaster backup.

Docker Desktop can test volume survival across recreation, Linux locks/renames,
process/container termination, single-owner exclusion, immutable routing, manual
activation/rollback and backup recovery. It cannot establish Mac power-loss/disk
failure guarantees, Linux-host reboot/mount policy, public DNS/TLS/CDN behavior,
real workload capacity or independent backup survival. No production readiness claim.
