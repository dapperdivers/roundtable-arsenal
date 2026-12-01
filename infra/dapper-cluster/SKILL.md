---
name: dapper-cluster
description: >
  Write and modify Kubernetes manifests for the dapper-cluster GitOps repository
  (Talos, Flux, app-template HelmReleases with chartRef to an OCIRepository,
  Infisical ExternalSecrets, Envoy Gateway HTTPRoutes, Rook-Ceph, VolSync).
  Covers file naming, folder structure, Flux Kustomizations, HelmRelease and
  chart-source conventions, shared components and namespace layout. Use when
  creating new apps, modifying deployments, adding HelmReleases or
  OCIRepositories, writing Flux Kustomizations, adding ExternalSecrets,
  configuring VolSync backups, exposing an app through a Gateway, adding
  Authentik forward-auth, or reviewing dapper-cluster PRs.
  Triggers: "add an app", "deploy to cluster", "new helmrelease", "dapper-cluster",
  "homelab", "flux kustomization", "create namespace", "cluster manifest",
  "volsync backup", "externalsecret", "httproute", "gateway", "authentik auth".
---

# dapper-cluster Conventions

Repository: `dapperdivers/dapper-cluster` (Flux reconciles `kubernetes/` from
`main`). Its `CLAUDE.md` and the manifests on `main` are the source of truth;
where this skill and the repository disagree, the repository wins.

Before pushing, run `task validate` in the repository: it renders each
kustomization the branch touches (branch vs. merge base), runs
`kubeconform -strict -ignore-missing-schemas` and `shellcheck`, and prints the
rendered diff for the PR body. It needs no cluster access.

## Directory Layout

```
kubernetes/
├── apps/
│   └── <namespace>/                    # e.g. media, ai, selfhosted
│       ├── kustomization.yaml          # Lists namespace.yaml + every app's ks.yaml
│       ├── namespace.yaml              # Namespace resource (name: _)
│       └── <app-name>/
│           ├── ks.yaml                 # Flux Kustomization(s) for the app
│           └── app/
│               ├── kustomization.yaml  # Kustomize resource list
│               ├── helmrelease.yaml    # HelmRelease (spec.chartRef → OCIRepository)
│               ├── ocirepository.yaml  # Vendor chart source (not for app-template)
│               └── externalsecret.yaml # ExternalSecret (if needed)
├── bootstrap/
│   ├── helmfile.yaml                   # Bootstrap helmfile
│   ├── apps/helmfile.yaml              # Initial apps helmfile
│   └── talos/                          # Talos config: nodes/, patches/, versions.yaml, render.sh
└── flux/
    ├── cluster/ks.yaml                 # Top-level cluster Kustomizations
    ├── components/
    │   ├── common/                     # alerts, repos (app-template), sops, substitutions
    │   └── volsync/                    # repository + operations (backup components)
    └── meta/
        └── repositories/helm/          # Legacy HelmRepositories (emqx, kedacore, nats)
```

Shared components live only under
`kubernetes/flux/components/`.

## Chart Sources

- **app-template** (most apps): `chartRef: {kind: OCIRepository, name: app-template}`.
  The OCIRepository comes from the common component
  (`kubernetes/flux/components/common/repos/app-template/ocirepository.yaml`),
  which every namespace includes, so the app does not add its own.
- **Vendor charts**: the app keeps an `ocirepository.yaml` next to its
  `helmrelease.yaml` and points `chartRef` at it. Use the project's own OCI
  chart when it publishes one; otherwise
  `oci://ghcr.io/home-operations/charts-mirror/<chart>`. The chart version is
  `spec.ref.tag` in `ocirepository.yaml`.
- **Classic HelmRepositories are legacy.** Only emqx, keda and nats still use
  `spec.chart.spec.sourceRef` to `kubernetes/flux/meta/repositories/helm/`
  (agent-sandbox uses a `GitRepository`). Do not add new ones.

Example `ocirepository.yaml` (from `kube-system/cilium/app/`):

```yaml
---
# yaml-language-server: $schema=https://kubernetes-schemas.pages.dev/source.toolkit.fluxcd.io/ocirepository_v1.json
apiVersion: source.toolkit.fluxcd.io/v1
kind: OCIRepository
metadata:
  name: cilium
spec:
  interval: 5m
  layerSelector:
    mediaType: application/vnd.cncf.helm.chart.content.v1.tar+gzip
    operation: copy
  ref:
    tag: 1.20.5
  url: oci://quay.io/cilium/charts/cilium
```

## File Naming Rules

| File | Name | Notes |
|------|------|-------|
| Flux Kustomization | `ks.yaml` | Always `ks.yaml` at `<namespace>/<app>/` |
| Kustomize manifest | `kustomization.yaml` | Resource list in `app/` and other component dirs |
| HelmRelease | `helmrelease.yaml` | Values inline, except the `helm-values.yaml` apps below |
| Chart source | `ocirepository.yaml` | Vendor charts only; app-template comes from common |
| Helm values file | `helm-values.yaml` + `kustomizeconfig.yaml` | Only for large infrastructure charts (see below) |
| ExternalSecret | `externalsecret.yaml` | Usually targets `<app>-secret` |
| HTTPRoute | `httproute.yaml` | Only when the route is not in app-template's `route:` values |
| PVC | `pvc.yaml` | Only when not created by VolSync or the HelmRelease |
| RBAC | `rbac.yaml` | ServiceAccount, Role, RoleBinding combined |
| Namespace | `namespace.yaml` | At namespace level, `name: _` (rewritten by kustomize) |
| SOPS secret | `secret.sops.yaml` | Cluster-level secrets only; app secrets come from Infisical |
| Prometheus rules | `prometheusrule.yaml` | Alongside the app |

### Naming Anti-Patterns — DO NOT

- `deployment.yaml` / `service.yaml` / `ingress.yaml` for a new app — use an
  app-template HelmRelease instead of raw manifests
- `Ingress` resources at all — HTTP routing is Gateway API (Envoy Gateway)
- `<app>-kustomization.yaml` — it's always `kustomization.yaml`
- A new HelmRepository under `flux/meta/repositories/helm/` — add an
  `ocirepository.yaml` instead

### helm-values.yaml (infrastructure charts only)

Six HelmReleases keep their values in `helm-values.yaml`, because the same
values also feed bootstrap or are very large: `kube-system/cilium/app`,
`kube-system/coredns/app`, `cert-manager/cert-manager/app`,
`external-secrets/external-secrets/app`, `flux-system/flux-operator/app` and
`flux-system/flux-operator/instance`. The pattern:

```yaml
# app/kustomization.yaml
configMapGenerator:
  - name: cilium-helm-values
    files:
      - values.yaml=./helm-values.yaml
configurations:
  - kustomizeconfig.yaml
```

```yaml
# app/kustomizeconfig.yaml — rewrites the hashed ConfigMap name into the HelmRelease
---
nameReference:
  - kind: ConfigMap
    version: v1
    fieldSpecs:
      - path: spec/valuesFrom/name
        kind: HelmRelease
```

```yaml
# app/helmrelease.yaml
  valuesFrom:
    - kind: ConfigMap
      name: cilium-helm-values
```

Every other app keeps its values inline under `spec.values`.

## Standard App Structure

### ks.yaml (Flux Kustomization)

```yaml
---
# yaml-language-server: $schema=https://kubernetes-schemas.pages.dev/kustomize.toolkit.fluxcd.io/kustomization_v1.json
apiVersion: kustomize.toolkit.fluxcd.io/v1
kind: Kustomization
metadata:
  name: &app <app-name>
  namespace: &namespace <namespace>
spec:
  targetNamespace: *namespace
  commonMetadata:
    labels:
      app.kubernetes.io/name: *app
  dependsOn:
    - name: external-secrets-stores
      namespace: external-secrets
  path: ./kubernetes/apps/<namespace>/<app-name>/app
  prune: true
  sourceRef:
    kind: GitRepository
    name: flux-system
    namespace: flux-system
  wait: true
  interval: 30m
  retryInterval: 1m
  timeout: 10m
  postBuild:
    substitute:
      APP: *app
```

#### dependsOn Common Targets

| Dependency | Namespace | When to add |
|-----------|-----------|-------------|
| `external-secrets-stores` | `external-secrets` | App has an ExternalSecret |
| `cloudnative-pg-cluster` | `database` | App uses PostgreSQL |
| `dragonfly-cluster` | `database` | App uses Dragonfly (Redis) |
| `emqx-cluster` | `database` | App uses MQTT |
| `volsync` | `storage` | App uses VolSync backups |
| `rook-ceph-cluster` | `rook-ceph` | App needs Ceph storage before it starts |

#### VolSync Components

Add when the app's PVC should be backed up (VolSync creates the PVC):

```yaml
spec:
  components:
    - ../../../../flux/components/volsync/repository
    - ../../../../flux/components/volsync/operations
  dependsOn:
    - name: volsync
      namespace: storage
  postBuild:
    substitute:
      APP: *app
      VOLSYNC_CAPACITY: 5Gi
```

Other substitutions the components read (all optional): `VOLSYNC_SCHEDULE`,
`VOLSYNC_ACCESSMODES`, `VOLSYNC_STORAGECLASS`, `VOLSYNC_SNAPSHOTCLASS`,
`VOLSYNC_COPYMETHOD`, `VOLSYNC_CACHE_CAPACITY`, `VOLSYNC_CACHE_STORAGECLASS`,
`VOLSYNC_CACHE_ACCESSMODES`, `VOLSYNC_PUID`, `VOLSYNC_PGID`. See
`kubernetes/flux/components/volsync/README.md` for their defaults. The
HelmRelease then mounts it with `existingClaim: <app>`, and the namespace
needs the `volsync.backube/privileged-movers: "true"` annotation.

### app/helmrelease.yaml (app-template pattern)

```yaml
---
# yaml-language-server: $schema=https://raw.githubusercontent.com/bjw-s/helm-charts/main/charts/other/app-template/schemas/helmrelease-helm-v2.schema.json
apiVersion: helm.toolkit.fluxcd.io/v2
kind: HelmRelease
metadata:
  name: &app <app-name>
spec:
  interval: 30m
  chartRef:
    kind: OCIRepository
    name: app-template
  install:
    remediation:
      retries: 3
  upgrade:
    cleanupOnFail: true
    remediation:
      strategy: rollback
      retries: 3
  values:
    controllers:
      <app-name>:
        annotations:
          reloader.stakater.com/auto: "true"
        containers:
          app:
            image:
              repository: <image>
              tag: <version>@sha256:<digest>
            env:
              TZ: ${TIME_ZONE}
            securityContext:
              allowPrivilegeEscalation: false
              readOnlyRootFilesystem: true
              capabilities: { drop: ["ALL"] }
            resources:
              requests:
                cpu: 10m
              limits:
                memory: 256Mi
    defaultPodOptions:
      securityContext:
        runAsNonRoot: true
        runAsUser: 1000
        runAsGroup: 1000
        fsGroup: 1000
        fsGroupChangePolicy: OnRootMismatch
        seccompProfile: { type: RuntimeDefault }
    service:
      app:
        controller: <app-name>
        ports:
          http:
            port: &port 80
    route:
      app:
        hostnames: ["<app>.${SECRET_DOMAIN}"]
        parentRefs:
          - name: internal
            namespace: network
    persistence:
      config:
        existingClaim: <app-name>
      tmp:
        type: emptyDir
```

### Exposing an App: Envoy Gateway

HTTP routing is Gateway API with Envoy Gateway. TLS terminates at the
Gateway, so routes carry no TLS settings. The Gateways are in
`kubernetes/apps/network/envoy-gateway/gateway/`:

| Gateway (`parentRefs` name, namespace `network`) | Use when |
|-----------|----------|
| `internal` | LAN-only access (most apps) |
| `external` | Public through the Cloudflare tunnel |
| `media` | Direct WAN streaming (Plex), not through Cloudflare |

external-dns takes the DNS target from the Gateway, so routes need no
`external-dns` target annotation. Hostnames use the domain variables from
the cluster substitutions: `${SECRET_DOMAIN}` (most apps),
`${SECRET_DOMAIN_MEDIA}` (media), `${SECRET_DOMAIN_PERSONAL}` (personal apps
such as resume); `${SECRET_DOMAIN_DIVING}` and `${SECRET_DOMAIN_WIFE}` exist
for a few apps.

### Authentik Forward-Auth

For admin UIs and apps without their own login, annotate the route:

```yaml
    route:
      app:
        annotations:
          authentik.home.arpa/forward-auth: "true"
```

The Kyverno ClusterPolicy
`kubernetes/apps/kyverno/kyverno/policies/httproute-authentik-forward-auth.yaml`
generates the Envoy Gateway `SecurityPolicy` from that annotation. Kyverno
skips `kube-system`, so routes there need a hand-written SecurityPolicy (see
`kubernetes/apps/kube-system/cilium/app/securitypolicy.yaml`).

### Gatus Monitoring

Gatus endpoints are discovered from HTTPRoutes by gatus-sidecar. Each Gateway
sets a base config in its `gatus.home-operations.com/endpoint` annotation;
override per route with the same annotation on the route (e.g. a custom
`path:` or alerts). There are no gatus Flux components.

### app/externalsecret.yaml

```yaml
---
# yaml-language-server: $schema=https://kubernetes-schemas.pages.dev/external-secrets.io/externalsecret_v1beta1.json
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata:
  name: <app-name>
spec:
  secretStoreRef:
    kind: ClusterSecretStore
    name: infisical
  target:
    name: <app-name>-secret
    template:
      engineVersion: v2
      data:
        KEY_NAME: "{{ .INFISICAL_KEY }}"
  dataFrom:
    - find:
        name:
          regexp: ^INFISICAL_KEY$
```

#### ClusterSecretStore Variants

| Store Name | Use When |
|-----------|----------|
| `infisical` | Default — most app secrets |
| `infisical-postgres` | App needs PostgreSQL credentials |
| `infisical-authentik` | App needs Authentik OAuth credentials |
| `infisical-hass` | Home Assistant secrets |
| `infisical-chelonian` | Chelonian apps' secrets |

#### PostgreSQL databases

Apps that need a database on the shared CloudNative-PG cluster do not create
it themselves: annotate the HelmRelease with `postgres-init.home.arpa/*`
(`enabled`, `user-key`, `pass-key`, `dbname`, `secret-store`) and Kyverno
(`kubernetes/apps/kyverno/kyverno/policies/postgres-init/`) injects the init
container. See `kubernetes/apps/selfhosted/atuin/app/helmrelease.yaml`.

### app/kustomization.yaml

```yaml
---
# yaml-language-server: $schema=https://json.schemastore.org/kustomization
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - ./externalsecret.yaml
  - ./helmrelease.yaml
```

### Namespace-level kustomization.yaml

```yaml
---
# yaml-language-server: $schema=https://json.schemastore.org/kustomization
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
namespace: <namespace>
components:
  - ../../flux/components/common
resources:
  - ./namespace.yaml
  - ./<app-name>/ks.yaml
```

### namespace.yaml

```yaml
---
apiVersion: v1
kind: Namespace
metadata:
  name: _
  annotations:
    kustomize.toolkit.fluxcd.io/prune: disabled
  labels:
    goldilocks.fairwinds.com/enabled: "true"
```

Add the `volsync.backube/privileged-movers: "true"` annotation if apps in the
namespace use VolSync.

## Shared Components

| Component | Path (from where it is used) | Purpose |
|-----------|------|---------|
| common | `../../flux/components/common` (namespace `kustomization.yaml`) | Alerts, app-template OCIRepository, SOPS, cluster substitutions |
| volsync/repository | `../../../../flux/components/volsync/repository` (`ks.yaml`) | Restic repository PV/PVC |
| volsync/operations | `../../../../flux/components/volsync/operations` (`ks.yaml`) | App PVC, ReplicationSource/Destination |

## Multi-Component Apps

When an app has parts beyond `app/`, use named subdirectories with their own
`kustomization.yaml`, each referenced by its own Flux Kustomization in the
app's `ks.yaml` (e.g. `envoy-gateway/{app,gateway}`,
`flux-operator/{app,instance}`, `cert-manager/cert-manager/{app,tls}`):

```
<app-name>/
├── ks.yaml                    # One Kustomization per component, with dependsOn between them
├── app/
│   ├── kustomization.yaml
│   └── helmrelease.yaml
└── <component>/
    ├── kustomization.yaml
    └── <resources>.yaml
```

## Removing Apps

`main` keeps no `.archive/` directories. Remove an app by deleting its
directory and its `ks.yaml` line from the namespace `kustomization.yaml`;
git history keeps it.

## Key Rules

1. **`ks.yaml` at `<namespace>/<app>/ks.yaml`** — never at namespace level
2. **`chartRef` to an `OCIRepository`** — app-template from common, vendor charts from the app's `ocirepository.yaml`; no new HelmRepositories
3. **Inline HelmRelease values** — `helm-values.yaml` + `kustomizeconfig.yaml` only for the six infrastructure releases listed above
4. **Use app-template** for standard apps — no raw Deployment/Service/Ingress
5. **Gateway API routes** — `route:` in app-template values (or `httproute.yaml`) with `parentRefs` to `internal`, `external` or `media` in `network`
6. **YAML anchors** for DRY — `&app`, `&namespace`, `&port` are idiomatic
7. **Security context on every container** — `allowPrivilegeEscalation: false`, `readOnlyRootFilesystem: true`, `capabilities: { drop: ["ALL"] }`
8. **Resource requests and a memory limit** on every container
9. **`reloader.stakater.com/auto: "true"`** on controllers using secrets/configmaps
10. **Schema comments** at the top of YAML files (`# yaml-language-server: $schema=...`)
11. **Common component** in every namespace kustomization
12. **Secrets from Infisical** via ExternalSecret targeting `<app>-secret`; SOPS only for cluster-level secrets
13. **Run `task validate`** before pushing and paste its rendered diff into the PR
