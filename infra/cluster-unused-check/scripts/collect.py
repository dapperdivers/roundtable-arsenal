#!/usr/bin/env python3
"""Collect unused-resource and VPA sizing facts from the live cluster.

Read-only: runs only `kubectl get <resource> -A -o json` (never a write verb,
never Secrets) and prints one JSON document on stdout. See ../SKILL.md for how
to judge the output.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone

# (key, kubectl resource name). The key is also the fixture file name in
# --from-dir mode: <dir>/<key>.json holding the `kubectl get -o json` List.
RESOURCES = [
    ("pods", "pods"),
    ("pvcs", "persistentvolumeclaims"),
    ("pvs", "persistentvolumes"),
    ("storageclasses", "storageclasses.storage.k8s.io"),
    ("deployments", "deployments.apps"),
    ("statefulsets", "statefulsets.apps"),
    ("daemonsets", "daemonsets.apps"),
    ("cronjobs", "cronjobs.batch"),
    ("services", "services"),
    ("endpointslices", "endpointslices.discovery.k8s.io"),
    ("namespaces", "namespaces"),
    ("nodes", "nodes"),
    ("vpas", "verticalpodautoscalers.autoscaling.k8s.io"),
    ("scaledobjects", "scaledobjects.keda.sh"),
]
CLUSTER_SCOPED = {"pvs", "storageclasses", "namespaces", "nodes"}

MI = 1024 * 1024
FLUX_KS_NAME = "kustomize.toolkit.fluxcd.io/name"
FLUX_KS_NS = "kustomize.toolkit.fluxcd.io/namespace"
FLUX_HR_NAME = "helm.toolkit.fluxcd.io/name"
FLUX_HR_NS = "helm.toolkit.fluxcd.io/namespace"
ACTIVE_PHASES = ("Pending", "Running", "Unknown")

_SUFFIX = {
    "Ki": 2 ** 10, "Mi": 2 ** 20, "Gi": 2 ** 30, "Ti": 2 ** 40, "Pi": 2 ** 50, "Ei": 2 ** 60,
    "n": 1e-9, "u": 1e-6, "m": 1e-3, "": 1,
    "k": 1e3, "M": 1e6, "G": 1e9, "T": 1e12, "P": 1e15, "E": 1e18,
}
_QTY_RE = re.compile(r"^([+-]?[0-9.]+)(?:([eE][+-]?[0-9]+)|(Ki|Mi|Gi|Ti|Pi|Ei|n|u|m|k|M|G|T|P|E)?)$")


class CollectError(Exception):
    pass


def parse_quantity(value):
    """Kubernetes resource quantity -> float (bytes for memory, cores for CPU)."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    m = _QTY_RE.match(str(value).strip())
    if not m:
        raise ValueError(f"unparseable quantity {value!r}")
    number = float(m.group(1))
    if m.group(2):
        return number * 10 ** int(m.group(2)[1:])
    return number * _SUFFIX[m.group(3) or ""]


def mib(value):
    return None if value is None else round(value / MI, 1)


def cores(value):
    return None if value is None else round(value, 3)


def age_days(meta, now):
    ts = (meta or {}).get("creationTimestamp")
    if not ts:
        return None
    created = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return round((now - created).total_seconds() / 86400, 1)


def flux_owner(meta):
    labels = (meta or {}).get("labels") or {}
    owner = {}
    if labels.get(FLUX_KS_NAME):
        owner["kustomization"] = f"{labels.get(FLUX_KS_NS, '?')}/{labels[FLUX_KS_NAME]}"
    if labels.get(FLUX_HR_NAME):
        owner["helmrelease"] = f"{labels.get(FLUX_HR_NS, '?')}/{labels[FLUX_HR_NAME]}"
    return owner or None


def nsname(obj):
    meta = obj.get("metadata") or {}
    return meta.get("namespace"), meta.get("name")


# --------------------------------------------------------------------------
# Fetching


def fetch_kubectl(kubectl, context, key, resource):
    cmd = [kubectl]
    if context:
        cmd += ["--context", context]
    cmd += ["get", resource]
    if key not in CLUSTER_SCOPED:
        cmd.append("--all-namespaces")
    cmd += ["-o", "json"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except FileNotFoundError as exc:
        raise CollectError(f"cannot run kubectl ({kubectl}): {exc}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip() or f"exit code {proc.returncode}"
        raise CollectError(f"kubectl cannot list {resource}: {detail}")
    try:
        return json.loads(proc.stdout).get("items") or []
    except json.JSONDecodeError as exc:
        raise CollectError(f"kubectl returned invalid JSON for {resource}: {exc}") from exc


def fetch_dir(directory, key, resource):
    path = os.path.join(directory, f"{key}.json")
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh).get("items") or []
    except FileNotFoundError as exc:
        raise CollectError(f"cannot list {resource}: fixture {path} missing") from exc
    except json.JSONDecodeError as exc:
        raise CollectError(f"cannot list {resource}: {path} is not JSON: {exc}") from exc


def fetch_all(args):
    data = {}
    for key, resource in RESOURCES:
        if args.from_dir:
            data[key] = fetch_dir(args.from_dir, key, resource)
        else:
            data[key] = fetch_kubectl(args.kubectl, args.context, key, resource)
    return data


# --------------------------------------------------------------------------
# Helpers over pod specs


def pod_spec_of(workload):
    """Pod spec of a Deployment/StatefulSet/DaemonSet/CronJob/Pod."""
    kind = workload.get("kind")
    spec = workload.get("spec") or {}
    if kind == "CronJob":
        return (((spec.get("jobTemplate") or {}).get("spec") or {}).get("template") or {}).get("spec") or {}
    if kind == "Pod":
        return spec
    return (spec.get("template") or {}).get("spec") or {}


def claim_names(pod_spec):
    names = set()
    for vol in pod_spec.get("volumes") or []:
        pvc = vol.get("persistentVolumeClaim")
        if pvc and pvc.get("claimName"):
            names.add(pvc["claimName"])
    return names


def container_requests(container):
    res = container.get("resources") or {}
    req = res.get("requests") or {}
    lim = res.get("limits") or {}
    # A container with a limit and no request gets request = limit.
    cpu = req.get("cpu", lim.get("cpu"))
    mem = req.get("memory", lim.get("memory"))
    return parse_quantity(cpu) or 0.0, parse_quantity(mem) or 0.0


def pod_requests(pod_spec):
    """Effective scheduling requests (cpu cores, memory bytes) of a pod."""
    cpu = mem = 0.0
    for c in pod_spec.get("containers") or []:
        c_cpu, c_mem = container_requests(c)
        cpu += c_cpu
        mem += c_mem
    init_cpu = init_mem = 0.0
    sidecar_cpu = sidecar_mem = 0.0
    for c in pod_spec.get("initContainers") or []:
        c_cpu, c_mem = container_requests(c)
        if c.get("restartPolicy") == "Always":
            sidecar_cpu += c_cpu
            sidecar_mem += c_mem
        else:
            init_cpu = max(init_cpu, sidecar_cpu + c_cpu)
            init_mem = max(init_mem, sidecar_mem + c_mem)
    cpu = max(cpu + sidecar_cpu, init_cpu)
    mem = max(mem + sidecar_mem, init_mem)
    overhead = pod_spec.get("overhead") or {}
    cpu += parse_quantity(overhead.get("cpu")) or 0.0
    mem += parse_quantity(overhead.get("memory")) or 0.0
    return cpu, mem


# --------------------------------------------------------------------------
# Checks


def check_unmounted_pvcs(data, now):
    running_mounts, other_mounts, cron_mounts = set(), set(), {}
    for pod in data["pods"]:
        ns = pod["metadata"].get("namespace")
        phase = (pod.get("status") or {}).get("phase")
        target = running_mounts if phase == "Running" else other_mounts
        for claim in claim_names(pod.get("spec") or {}):
            target.add((ns, claim))
    for cj in data["cronjobs"]:
        ns, name = nsname(cj)
        for claim in claim_names(pod_spec_of(dict(cj, kind="CronJob"))):
            cron_mounts.setdefault((ns, claim), []).append(name)

    zero_refs = {}
    for key, kind in (("deployments", "Deployment"), ("statefulsets", "StatefulSet")):
        for wl in data[key]:
            if (wl.get("spec") or {}).get("replicas") != 0:
                continue
            ns, name = nsname(wl)
            claims = claim_names(pod_spec_of(dict(wl, kind=kind)))
            for tmpl in (wl.get("spec") or {}).get("volumeClaimTemplates") or []:
                prefix = f"{tmpl['metadata']['name']}-{name}-"
                claims.update(
                    p["metadata"]["name"] for p in data["pvcs"]
                    if p["metadata"].get("namespace") == ns and p["metadata"]["name"].startswith(prefix)
                )
            for claim in claims:
                zero_refs.setdefault((ns, claim), []).append(f"{kind}/{name}")

    out = []
    for pvc in data["pvcs"]:
        ns, name = nsname(pvc)
        if (ns, name) in running_mounts:
            continue
        spec, status = pvc.get("spec") or {}, pvc.get("status") or {}
        marks = []
        if name.startswith("volsync-"):
            marks.append("volsync")
        if (ns, name) in cron_mounts:
            marks.append("cronjob")
        if (ns, name) in other_mounts:
            marks.append("mounted-by-non-running-pod")
        if (ns, name) in zero_refs:
            marks.append("workload-at-zero")
        out.append({
            "namespace": ns,
            "name": name,
            "size": ((status.get("capacity") or {}).get("storage")
                     or ((spec.get("resources") or {}).get("requests") or {}).get("storage")),
            "storage_class": spec.get("storageClassName"),
            "phase": status.get("phase"),
            "volume": spec.get("volumeName"),
            "age_days": age_days(pvc["metadata"], now),
            "flux_owner": flux_owner(pvc["metadata"]),
            "marks": marks,
            "cronjobs": sorted(cron_mounts.get((ns, name), [])),
            "zero_replica_workloads": sorted(zero_refs.get((ns, name), [])),
        })
    return sorted(out, key=lambda x: (x["namespace"] or "", x["name"]))


def check_unbound_pvs(data, now):
    out = []
    for pv in data["pvs"]:
        status, spec = pv.get("status") or {}, pv.get("spec") or {}
        if status.get("phase") == "Bound":
            continue
        ref = spec.get("claimRef") or {}
        out.append({
            "name": pv["metadata"]["name"],
            "phase": status.get("phase"),
            "size": (spec.get("capacity") or {}).get("storage"),
            "storage_class": spec.get("storageClassName"),
            "reclaim_policy": spec.get("persistentVolumeReclaimPolicy"),
            "claim": f"{ref.get('namespace')}/{ref.get('name')}" if ref else None,
            "age_days": age_days(pv["metadata"], now),
        })
    return sorted(out, key=lambda x: x["name"])


def check_zero_replicas(data, now):
    keda = {}
    for so in data["scaledobjects"]:
        ns, name = nsname(so)
        ref = (so.get("spec") or {}).get("scaleTargetRef") or {}
        keda[(ns, ref.get("kind") or "Deployment", ref.get("name"))] = name
    out = []
    for key, kind in (("deployments", "Deployment"), ("statefulsets", "StatefulSet")):
        for wl in data[key]:
            if (wl.get("spec") or {}).get("replicas") != 0:
                continue
            ns, name = nsname(wl)
            so = keda.get((ns, kind, name))
            out.append({
                "namespace": ns,
                "kind": kind,
                "name": name,
                "age_days": age_days(wl["metadata"], now),
                "keda_scaledobject": so,
                "marks": ["keda"] if so else [],
                "flux_owner": flux_owner(wl["metadata"]),
            })
    return sorted(out, key=lambda x: (x["namespace"] or "", x["kind"], x["name"]))


def check_services_without_endpoints(data):
    ready = {}
    for es in data["endpointslices"]:
        ns = es["metadata"].get("namespace")
        svc = ((es["metadata"].get("labels") or {}).get("kubernetes.io/service-name"))
        if not svc:
            continue
        count = sum(
            1 for ep in es.get("endpoints") or []
            if (ep.get("conditions") or {}).get("ready") is not False
        )
        ready[(ns, svc)] = ready.get((ns, svc), 0) + count
    out = []
    for svc in data["services"]:
        spec = svc.get("spec") or {}
        if not spec.get("selector") or spec.get("type") == "ExternalName":
            continue
        ns, name = nsname(svc)
        if ready.get((ns, name), 0) > 0:
            continue
        out.append({
            "namespace": ns,
            "name": name,
            "selector": spec["selector"],
            "flux_owner": flux_owner(svc["metadata"]),
        })
    return sorted(out, key=lambda x: (x["namespace"] or "", x["name"]))


def check_empty_namespaces(data, now):
    total, active = {}, {}
    for pod in data["pods"]:
        ns = pod["metadata"].get("namespace")
        total[ns] = total.get(ns, 0) + 1
        if (pod.get("status") or {}).get("phase") in ACTIVE_PHASES:
            active[ns] = active.get(ns, 0) + 1
    out = []
    for ns in data["namespaces"]:
        name = ns["metadata"]["name"]
        if active.get(name):
            continue
        out.append({
            "name": name,
            "finished_pods": total.get(name, 0),
            "phase": (ns.get("status") or {}).get("phase"),
            "age_days": age_days(ns["metadata"], now),
            "flux_owner": flux_owner(ns["metadata"]),
        })
    return sorted(out, key=lambda x: x["name"])


def check_missing_storage_class(data):
    classes = {sc["metadata"]["name"] for sc in data["storageclasses"]}
    out = []
    for pvc in data["pvcs"]:
        sc = (pvc.get("spec") or {}).get("storageClassName")
        if sc and sc not in classes:
            ns, name = nsname(pvc)
            out.append({"namespace": ns, "name": name, "storage_class": sc,
                        "flux_owner": flux_owner(pvc["metadata"])})
    return sorted(out, key=lambda x: (x["namespace"] or "", x["name"]))


def check_vpa_sizing(data, floor_bytes):
    workloads = {}
    for key, kind in (("deployments", "Deployment"), ("statefulsets", "StatefulSet"),
                      ("daemonsets", "DaemonSet"), ("cronjobs", "CronJob")):
        for wl in data[key]:
            ns, name = nsname(wl)
            workloads[(ns, kind, name)] = dict(wl, kind=kind)
    out, missing = [], []
    for vpa in data["vpas"]:
        ns, vpa_name = nsname(vpa)
        ref = (vpa.get("spec") or {}).get("targetRef") or {}
        kind, wname = ref.get("kind"), ref.get("name")
        recs = (((vpa.get("status") or {}).get("recommendation") or {})
                .get("containerRecommendations") or [])
        wl = workloads.get((ns, kind, wname))
        if wl is None:
            missing.append({"namespace": ns, "vpa": vpa_name, "target": f"{kind}/{wname}"})
            continue
        spec = pod_spec_of(wl)
        containers = {c.get("name"): c for c in
                      (spec.get("containers") or []) + (spec.get("initContainers") or [])}
        floors = {floor_bytes / n for n in range(1, max(len(recs), 1) + 1)}
        for rec in recs:
            cname = rec.get("containerName")
            res = (containers.get(cname) or {}).get("resources") or {}
            request = parse_quantity((res.get("requests") or {}).get("memory"))
            limit = parse_quantity((res.get("limits") or {}).get("memory"))
            if request is None and limit is not None:
                request = limit
            target = parse_quantity((rec.get("target") or {}).get("memory"))
            upper = parse_quantity((rec.get("upperBound") or {}).get("memory"))
            flags = []
            at_floor = target is not None and any(abs(target - f) < MI for f in floors)
            if target is not None and not at_floor:
                if request is None:
                    flags.append("no-request")
                else:
                    if request > 2 * target and request - target > 256 * MI:
                        flags.append("request-over-2x-target")
                    if target > 1.5 * request:
                        flags.append("target-over-1.5x-request")
                if limit is not None:
                    if target >= 0.9 * limit:
                        flags.append("target-near-limit")
                    if target > limit:
                        flags.append("target-over-limit")
            out.append({
                "namespace": ns,
                "workload": f"{kind}/{wname}",
                "vpa": vpa_name,
                "container": cname,
                "in_pod_spec": cname in containers,
                "memory_request_mib": mib(request),
                "memory_limit_mib": mib(limit),
                "vpa_target_mib": mib(target),
                "vpa_upper_bound_mib": mib(upper),
                "at_recommender_floor": at_floor,
                "flags": flags,
            })
    out.sort(key=lambda x: (x["namespace"] or "", x["workload"], x["container"] or ""))
    return out, missing


def check_nodes(data):
    used = {}
    for pod in data["pods"]:
        if (pod.get("status") or {}).get("phase") in ("Succeeded", "Failed"):
            continue
        node = (pod.get("spec") or {}).get("nodeName")
        if not node:
            continue
        cpu, mem = pod_requests(pod.get("spec") or {})
        u = used.setdefault(node, [0.0, 0.0, 0])
        u[0] += cpu
        u[1] += mem
        u[2] += 1
    out = []
    for node in data["nodes"]:
        name = node["metadata"]["name"]
        alloc = (node.get("status") or {}).get("allocatable") or {}
        a_cpu = parse_quantity(alloc.get("cpu")) or 0.0
        a_mem = parse_quantity(alloc.get("memory")) or 0.0
        cpu, mem, pods = used.get(name, [0.0, 0.0, 0])
        out.append({
            "name": name,
            "unschedulable": bool((node.get("spec") or {}).get("unschedulable")),
            "cpu_requested": cores(cpu),
            "cpu_allocatable": cores(a_cpu),
            "cpu_percent": round(100 * cpu / a_cpu, 1) if a_cpu else None,
            "memory_requested_mib": mib(mem),
            "memory_allocatable_mib": mib(a_mem),
            "memory_percent": round(100 * mem / a_mem, 1) if a_mem else None,
            "pods": pods,
            "pods_allocatable": alloc.get("pods"),
        })
    return sorted(out, key=lambda x: x["name"])


def collect(data, now, floor_bytes):
    vpa_rows, vpa_missing = check_vpa_sizing(data, floor_bytes)
    return {
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "vpa_memory_floor_mib": mib(floor_bytes),
        "pvcs_not_mounted": check_unmounted_pvcs(data, now),
        "pvs_not_bound": check_unbound_pvs(data, now),
        "workloads_at_zero": check_zero_replicas(data, now),
        "services_without_ready_endpoints": check_services_without_endpoints(data),
        "namespaces_without_pods": check_empty_namespaces(data, now),
        "pvcs_missing_storage_class": check_missing_storage_class(data),
        "vpa_memory_sizing": vpa_rows,
        "vpa_flagged_count": sum(1 for r in vpa_rows if r["flags"]),
        "vpas_without_target": vpa_missing,
        "nodes": check_nodes(data),
    }


def parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="collect.py",
        description=(
            "Read-only collector for the cluster-unused-check skill. Runs only "
            "`kubectl get <resource> --all-namespaces -o json` (never a write "
            "verb, never Secrets) and prints one JSON document: PVCs no running "
            "pod mounts, PVs not Bound, Deployments/StatefulSets at zero "
            "replicas, Services with a selector and no ready endpoints, "
            "namespaces with no active pods, PVCs whose storage class does not "
            "exist, memory request/limit against VPA target/upper bound, and "
            "per-node requests against allocatable."),
        epilog=(
            "Exit codes: 0 success; 2 kubectl could not list a resource the "
            "check needs (missing permission or CRD), the message on stderr "
            "names it; 1 any other error. Resources listed: "
            + ", ".join(r for _, r in RESOURCES)),
    )
    parser.add_argument("--context", help="kubectl context to use (default: current)")
    parser.add_argument("--kubectl", default=os.environ.get("KUBECTL", "kubectl"),
                        help="kubectl binary (default: $KUBECTL or kubectl)")
    parser.add_argument("--vpa-memory-floor", default="250Mi",
                        help="the VPA recommender's pod minimum memory (default 250Mi, "
                             "--pod-recommendation-min-memory-mb); targets equal to it, "
                             "or to it split across the pod's containers, are not flagged")
    parser.add_argument("--from-dir", metavar="DIR",
                        help="read <DIR>/<key>.json instead of calling kubectl (testing); "
                             "keys: " + ", ".join(k for k, _ in RESOURCES))
    parser.add_argument("--now", help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    now = (datetime.strptime(args.now, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
           if args.now else datetime.now(timezone.utc))
    try:
        floor = parse_quantity(args.vpa_memory_floor)
        data = fetch_all(args)
        result = collect(data, now, floor)
    except CollectError as exc:
        print(f"collect.py: {exc}", file=sys.stderr)
        print("collect.py: stopping; no partial report is printed so a gap is "
              "not mistaken for a clean result.", file=sys.stderr)
        return 2
    except (ValueError, KeyError, TypeError) as exc:
        print(f"collect.py: cannot parse cluster data: {exc!r}", file=sys.stderr)
        return 1
    json.dump(result, sys.stdout, indent=2, sort_keys=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
