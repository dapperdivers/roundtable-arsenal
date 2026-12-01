#!/usr/bin/env python3
"""Tests for collect.py against small fixtures; no cluster needed.

Run: python3 -B infra/cluster-unused-check/scripts/test_collect.py
"""

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "collect.py")
NOW = "2026-12-01T00:00:00Z"
OLD = "2026-11-01T00:00:00Z"


def meta(name, ns=None, labels=None):
    m = {"name": name, "creationTimestamp": OLD}
    if ns:
        m["namespace"] = ns
    if labels:
        m["labels"] = labels
    return m


def pod(name, ns, phase="Running", claims=(), node="n1", mem="100Mi", cpu="100m"):
    return {
        "metadata": meta(name, ns),
        "spec": {
            "nodeName": node,
            "containers": [{"name": "app", "resources": {"requests": {"cpu": cpu, "memory": mem}}}],
            "volumes": [{"name": c, "persistentVolumeClaim": {"claimName": c}} for c in claims],
        },
        "status": {"phase": phase},
    }


def pvc(name, ns, sc="ceph-block", labels=None):
    return {
        "metadata": meta(name, ns, labels),
        "spec": {"storageClassName": sc, "resources": {"requests": {"storage": "1Gi"}}},
        "status": {"phase": "Bound", "capacity": {"storage": "1Gi"}},
    }


def workload(name, ns, replicas=1, mem_req=None, mem_lim=None, claims=()):
    res = {}
    if mem_req:
        res.setdefault("requests", {})["memory"] = mem_req
    if mem_lim:
        res.setdefault("limits", {})["memory"] = mem_lim
    return {
        "metadata": meta(name, ns),
        "spec": {"replicas": replicas, "template": {"spec": {
            "containers": [{"name": "app", "resources": res}],
            "volumes": [{"name": c, "persistentVolumeClaim": {"claimName": c}} for c in claims],
        }}},
    }


def vpa(name, ns, kind, target_name, target, upper="4Gi", container="app"):
    return {
        "metadata": meta(name, ns),
        "spec": {"targetRef": {"kind": kind, "name": target_name}},
        "status": {"recommendation": {"containerRecommendations": [
            {"containerName": container, "target": {"memory": target}, "upperBound": {"memory": upper}},
        ]}},
    }


def fixtures():
    flux = {"kustomize.toolkit.fluxcd.io/name": "app", "kustomize.toolkit.fluxcd.io/namespace": "media"}
    return {
        "pods": [
            pod("web-1", "media", claims=["used"]),
            pod("job-1", "media", phase="Succeeded", claims=["job-data"]),
            pod("big", "media", node="n1", mem="1Gi", cpu="1"),
        ],
        "pvcs": [
            pvc("used", "media"),
            pvc("orphan", "media", labels=flux),
            pvc("volsync-orphan-cache", "media"),
            pvc("backup-data", "media"),
            pvc("job-data", "media"),
            pvc("parked-data", "media"),
            pvc("lost-class", "media", sc="gone"),
        ],
        "pvs": [
            {"metadata": meta("pv-bound"), "spec": {}, "status": {"phase": "Bound"}},
            {"metadata": meta("pv-released"),
             "spec": {"capacity": {"storage": "5Gi"}, "persistentVolumeReclaimPolicy": "Retain",
                      "claimRef": {"namespace": "media", "name": "old"}},
             "status": {"phase": "Released"}},
        ],
        "storageclasses": [{"metadata": meta("ceph-block")}],
        "deployments": [
            workload("parked", "media", replicas=0, claims=["parked-data"]),
            workload("knight", "roundtable", replicas=0),
            workload("over", "media", mem_req="2Gi", mem_lim="4Gi"),
            workload("under", "media", mem_req="100Mi", mem_lim="1Gi"),
            workload("nearlimit", "media", mem_req="900Mi", mem_lim="1Gi"),
            workload("floor", "media", mem_req="2Gi"),
            workload("fine", "media", mem_req="512Mi", mem_lim="1Gi"),
        ],
        "statefulsets": [],
        "daemonsets": [],
        "cronjobs": [{
            "metadata": meta("backup", "media"),
            "spec": {"jobTemplate": {"spec": {"template": {"spec": {
                "containers": [{"name": "c"}],
                "volumes": [{"name": "d", "persistentVolumeClaim": {"claimName": "backup-data"}}],
            }}}}},
        }],
        "services": [
            {"metadata": meta("web", "media"), "spec": {"selector": {"app": "web"}}},
            {"metadata": meta("dead", "media"), "spec": {"selector": {"app": "dead"}}},
            {"metadata": meta("headless-manual", "media"), "spec": {}},
            {"metadata": meta("ext", "media"), "spec": {"type": "ExternalName", "selector": {"a": "b"}}},
        ],
        "endpointslices": [
            {"metadata": meta("web-abc", "media", {"kubernetes.io/service-name": "web"}),
             "endpoints": [{"conditions": {"ready": True}}]},
            {"metadata": meta("dead-abc", "media", {"kubernetes.io/service-name": "dead"}),
             "endpoints": [{"conditions": {"ready": False}}]},
        ],
        "namespaces": [
            {"metadata": meta("media"), "status": {"phase": "Active"}},
            {"metadata": meta("empty"), "status": {"phase": "Active"}},
        ],
        "nodes": [{"metadata": meta("n1"),
                   "status": {"allocatable": {"cpu": "4", "memory": "8Gi", "pods": "110"}}}],
        "vpas": [
            vpa("v-over", "media", "Deployment", "over", "200Mi"),
            vpa("v-under", "media", "Deployment", "under", "300Mi"),
            vpa("v-near", "media", "Deployment", "nearlimit", "950Mi"),
            vpa("v-floor", "media", "Deployment", "floor", "250Mi"),
            vpa("v-fine", "media", "Deployment", "fine", "400Mi"),
            vpa("v-gone", "media", "Deployment", "removed", "100Mi"),
        ],
        "scaledobjects": [{"metadata": meta("knight", "roundtable"),
                           "spec": {"scaleTargetRef": {"name": "knight"}}}],
    }


def write_fixtures(directory, data):
    for key, items in data.items():
        with open(os.path.join(directory, f"{key}.json"), "w", encoding="utf-8") as fh:
            json.dump({"apiVersion": "v1", "kind": "List", "items": items}, fh)


def run(*args, env=None):
    return subprocess.run([sys.executable, "-I", SCRIPT, *args], capture_output=True,
                          text=True, check=False, env=env)


class CollectTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        write_fixtures(cls.tmp.name, fixtures())
        proc = run("--from-dir", cls.tmp.name, "--now", NOW)
        if proc.returncode != 0:
            raise AssertionError(proc.stderr)
        cls.out = json.loads(proc.stdout)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def by_name(self, section):
        return {r["name"]: r for r in self.out[section]}

    def test_unmounted_pvcs(self):
        rows = self.by_name("pvcs_not_mounted")
        self.assertNotIn("used", rows)
        self.assertEqual(rows["orphan"]["marks"], [])
        self.assertEqual(rows["orphan"]["flux_owner"], {"kustomization": "media/app"})
        self.assertEqual(rows["orphan"]["age_days"], 30.0)
        self.assertEqual(rows["orphan"]["size"], "1Gi")
        self.assertIn("volsync", rows["volsync-orphan-cache"]["marks"])
        self.assertIn("cronjob", rows["backup-data"]["marks"])
        self.assertEqual(rows["backup-data"]["cronjobs"], ["backup"])
        self.assertIn("mounted-by-non-running-pod", rows["job-data"]["marks"])
        self.assertIn("workload-at-zero", rows["parked-data"]["marks"])

    def test_unbound_pvs(self):
        rows = self.by_name("pvs_not_bound")
        self.assertEqual(list(rows), ["pv-released"])
        self.assertEqual(rows["pv-released"]["claim"], "media/old")

    def test_zero_replicas_and_keda(self):
        rows = self.by_name("workloads_at_zero")
        self.assertEqual(set(rows), {"parked", "knight"})
        self.assertEqual(rows["knight"]["marks"], ["keda"])
        self.assertEqual(rows["knight"]["keda_scaledobject"], "knight")
        self.assertEqual(rows["parked"]["marks"], [])

    def test_services(self):
        self.assertEqual(list(self.by_name("services_without_ready_endpoints")), ["dead"])

    def test_namespaces_and_storage_class(self):
        self.assertEqual(list(self.by_name("namespaces_without_pods")), ["empty"])
        self.assertEqual([r["name"] for r in self.out["pvcs_missing_storage_class"]], ["lost-class"])

    def test_vpa_flags(self):
        rows = {r["workload"]: r for r in self.out["vpa_memory_sizing"]}
        self.assertEqual(rows["Deployment/over"]["flags"], ["request-over-2x-target"])
        self.assertEqual(rows["Deployment/under"]["flags"], ["target-over-1.5x-request"])
        self.assertEqual(rows["Deployment/nearlimit"]["flags"], ["target-near-limit"])
        self.assertEqual(rows["Deployment/floor"]["flags"], [])
        self.assertTrue(rows["Deployment/floor"]["at_recommender_floor"])
        self.assertEqual(rows["Deployment/fine"]["flags"], [])
        self.assertEqual(rows["Deployment/over"]["memory_request_mib"], 2048.0)
        self.assertEqual(rows["Deployment/over"]["vpa_upper_bound_mib"], 4096.0)
        self.assertEqual(self.out["vpas_without_target"][0]["target"], "Deployment/removed")
        self.assertEqual(self.out["vpa_flagged_count"], 3)

    def test_nodes(self):
        node = self.out["nodes"][0]
        # web-1 (100m, 100Mi) + big (1, 1Gi); the Succeeded job pod does not count.
        self.assertEqual(node["cpu_requested"], 1.1)
        self.assertEqual(node["memory_requested_mib"], 1124.0)
        self.assertEqual(node["memory_percent"], 13.7)
        self.assertEqual(node["pods"], 2)


class ErrorPathTest(unittest.TestCase):
    def test_help(self):
        proc = run("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("Read-only collector", proc.stdout)

    def test_missing_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = run("--from-dir", tmp)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("cannot list pods", proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_kubectl_forbidden(self):
        """A fake kubectl that lists pods but is forbidden from listing PVCs."""
        with tempfile.TemporaryDirectory() as tmp:
            fake = os.path.join(tmp, "kubectl")
            with open(fake, "w", encoding="utf-8") as fh:
                fh.write(
                    "#!/bin/sh\n"
                    "echo \"$*\" >> \"$0.log\"\n"
                    "case \"$*\" in\n"
                    "  *'get pods '*) echo '{\"items\": []}' ;;\n"
                    "  *) echo 'Error from server (Forbidden): persistentvolumeclaims is forbidden:"
                    " User \"x\" cannot list resource \"persistentvolumeclaims\"' >&2; exit 1 ;;\n"
                    "esac\n")
            os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
            proc = run("--kubectl", fake)
            with open(fake + ".log", encoding="utf-8") as fh:
                calls = fh.read().splitlines()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("kubectl cannot list persistentvolumeclaims", proc.stderr)
        self.assertIn("Forbidden", proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertEqual(calls, [
            "get pods --all-namespaces -o json",
            "get persistentvolumeclaims --all-namespaces -o json",
        ])

    def test_kubectl_not_found(self):
        proc = run("--kubectl", "/nonexistent/kubectl")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("cannot run kubectl", proc.stderr)


if __name__ == "__main__":
    unittest.main()
