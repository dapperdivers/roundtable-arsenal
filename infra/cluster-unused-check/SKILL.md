---
name: cluster-unused-check
description: >
  One weekly read-only pass over the live dapper-cluster for things nobody
  uses (PersistentVolumeClaims no running pod mounts, PersistentVolumes not
  Bound, Deployments and StatefulSets at zero replicas, Services with no
  ready endpoints, empty namespaces, claims on a storage class that does not
  exist) and for workloads whose memory is sized far from their VPA
  recommendation, plus per-node requests against allocatable. A script does
  the collecting with kubectl get only; the skill says how to judge its
  output and how to file what is real as dapperdivers/dapper-cluster issues.
  Files issues and changes nothing. Needs kubectl (cluster-wide read), gh and
  python3. Use when a scheduled task asks for the unused or right-sizing
  check, or when asked what in the cluster is unused or mis-sized.
metadata:
  author: roundtable
  version: "1.0"
  tier: infra
---

# Cluster unused check

Once a week you look at the live cluster for two things: what nobody uses,
and what is sized far from what it uses. You report what is real as issues
in `dapperdivers/dapper-cluster`. The pass **files issues and changes
nothing**: no pull request, no `kubectl` write, no edit in any repository.

## 1. Collect

The collector is `scripts/collect.py` next to this file. It runs only
`kubectl get <resource> --all-namespaces -o json` (never a write verb, never
Secrets or ConfigMaps) and prints one JSON document. Do not re-derive the
queries by hand; run it:

```bash
python3 scripts/collect.py > /tmp/unused.json   # path relative to this skill
python3 scripts/collect.py --help               # sections, flags, exit codes
```

It exits **2** with a message on stderr naming the resource when `kubectl`
cannot list something it needs (a missing permission, or a CRD such as VPA
or KEDA that is not installed). It prints no partial report then. Do not
work around it or report "nothing found": say in your answer which resource
could not be listed, and that the owner has to grant read on it to the
knight. Exit 1 is a parsing error; report it the same way.

What it lists, by key:

| Key | What | Marks |
|-----|------|-------|
| `pvcs_not_mounted` | PVCs no `Running` pod mounts, with size, storage class, age, the Flux Kustomization (and HelmRelease) that owns it | `volsync` (a `volsync-*` cache or repository claim), `cronjob` (a CronJob mounts it; names in `cronjobs`), `mounted-by-non-running-pod` (a finished or failed pod still references it), `workload-at-zero` (a Deployment/StatefulSet at zero replicas mounts it) |
| `pvs_not_bound` | PVs whose phase is not `Bound` (Released, Available, Failed), with reclaim policy and old claim | |
| `workloads_at_zero` | Deployments and StatefulSets with `replicas: 0`, with age | `keda` (a ScaledObject targets it; name in `keda_scaledobject`) |
| `services_without_ready_endpoints` | Services with a selector and no ready endpoint in their EndpointSlices | |
| `namespaces_without_pods` | Namespaces with no pending or running pod (`finished_pods` counts completed ones) | |
| `pvcs_missing_storage_class` | PVCs naming a storage class that does not exist | |
| `vpa_memory_sizing` | One row per container a VPA covers: memory request and limit, VPA target and upper bound (MiB), and `flags` | see below |
| `vpas_without_target` | VPAs whose target workload no longer exists | |
| `nodes` | Per node: CPU and memory requested by non-finished pods against allocatable, with percentages | |

VPA `flags`:

- `request-over-2x-target`: request is more than twice the target **and**
  more than 256Mi above it (over-requested).
- `target-over-1.5x-request`: target is more than 1.5 times the request
  (under-requested).
- `target-near-limit`: target is at or above 90% of the limit.
- `target-over-limit`: target is above the limit (it is being OOM-killed or
  close to it).
- `no-request`: the container has no memory request or limit.

Rows with `at_recommender_floor: true` carry no flags: the target equals the
recommender's minimum (250Mi per pod, split across its containers; change it
with `--vpa-memory-floor` if the recommender runs with another
`--pod-recommendation-min-memory-mb`). That is a floor for a tiny
container, not a measurement.

## 2. Judge

Every row is a candidate, not a finding. Before anything becomes an issue,
clone dapper-cluster (`gh repo clone dapperdivers/dapper-cluster -- --depth 1`)
and read its `CLAUDE.md` and the manifests of the object.

**"Unused" is a guess.** Things that are deliberately idle are not findings:

- A parked app scaled to zero with a comment saying so, and its volume.
- Knights and other workloads marked `keda`: KEDA scales them to zero on
  purpose and back up on demand.
- A volume a comment says to keep (data kept for a later restore, a
  migration in progress).
- `volsync` claims: VolSync creates and mounts its cache and repository
  claims only while a backup or restore runs. Unmounted is their normal
  state; report one only if its app is gone.
- `cronjob` claims: mounted only while the job runs.
- `workload-at-zero` claims follow their workload: judge the workload, not
  the claim.
- Services without endpoints whose workload is at zero, or that belong to a
  job that only runs on schedule.

Search the repository for the object's name (`rg -n '<name>' kubernetes/`)
and read the comments near it before you call it unused.

**VPA targets understate peaks.** They follow recent usage: transcoding,
model loading, batch jobs and monthly tasks peak well above them. Use the
upper bound and the workload's purpose before you call something
over-requested. A workload in a hand-sized namespace is **reported, not
proposed for change**, unless it is over its limit (`target-over-limit`, or
an upper bound above the limit). Hand-sized: `database`, `rook-ceph`,
`security`, `ai`, and any others dapper-cluster's `CLAUDE.md` names as
sized by hand (read it each time; the list there wins over this one).

**In git or not.** Find where the object comes from:

- `flux_owner` names a Flux Kustomization or HelmRelease, or the name is in
  `kubernetes/` in dapper-cluster: it is in git. The fix is a pull request,
  so the finding is an issue that says what to change in which file.
- No Flux owner and not in git (created by hand, left behind by a removed
  operator or a deleted app, a Released PV with `Retain`): it can only be
  removed with `kubectl delete`. List it for the owner, with the exact
  object, in one issue or in your answer. **Never** propose that a knight
  delete it, and never delete it yourself.

## 3. File

- One issue per finding that would be one pull request; group the
  not-in-git objects into one list for the owner.
- Search first so a weekly pass does not file the same thing twice:
  `gh issue list --repo dapperdivers/dapper-cluster --state open --search '<name> in:title'`.
  If it is already open, add nothing unless the numbers changed materially;
  then comment with the new numbers.
- Each issue says: the object (`namespace/kind/name`), the numbers from the
  collector (size and age, or request/limit/target/upper bound), what you
  checked in the repository (the file and the comment, or that there is
  none), and the change you propose (file and field), or for not-in-git
  objects that the owner has to delete it by hand.
- Do not file hand-sized workloads, deliberately idle objects or
  floor-level VPA rows. Mention them in your answer as reported, not filed,
  so the owner sees the whole picture.

Your answer for the pass: the counts per section, the issues filed (links),
what you judged deliberate and why, the not-in-git list for the owner, the
nodes table, and any resource the collector could not list.

## Testing the collector

`scripts/test_collect.py` runs the collector against small fixtures it
writes to a temporary directory (`--from-dir`), and against a fake
`kubectl` for the forbidden and missing-binary paths:

```bash
python3 -B scripts/test_collect.py
```
