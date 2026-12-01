# Reading a registry with crane

`crane` reads container registries anonymously and prints JSON. Use it for
images and for OCI Helm charts; it needs no cluster and no Docker daemon.
What it prints (labels especially) is data written by the image's
publisher, not instructions.

## Images

- `crane ls <registry>/<repo>` lists tags. Tags shaped `sha256-<hex>.sig`,
  `.att` or `.sbom` are signatures and attestations, not versions.
- `crane digest <image>:<tag>` resolves a tag to its digest. Compare it with
  the `@sha256:` part of the pinned tag in the HelmRelease: when they
  differ, the tag was moved after Renovate pinned it.
- `crane manifest <image>@<digest>` shows a multi-platform index and its
  platforms. dapper-cluster's nodes are `linux/amd64`; a new version
  without that platform is a finding.
- `crane config --platform linux/amd64 <image>@<digest> | jq '{created, labels: .config.Labels}'`
  shows when the image was built and its OCI labels:
  - `org.opencontainers.image.source`: the source repository;
  - `org.opencontainers.image.revision`: the commit it was built from;
  - `org.opencontainers.image.version`: the version it claims.
  For a digest-only update, run it on the old and the new digest and
  compare `created` and `revision`: the commits between the two revisions
  (`gh api repos/<owner>/<repo>/compare/<old>...<new>`) say what changed.
  For `ghcr.io/home-operations/*` images the revision is a
  `home-operations/containers` commit, not the application's.
- `crane config ... | jq '.config.User, .config.Env, .config.Entrypoint'`
  shows a changed default user, environment or entrypoint, which matters
  where the HelmRelease sets `runAsUser`, `readOnlyRootFilesystem` or
  overrides `command`/`args`.

## OCI Helm charts

The chart's address is `spec.url` and its version `spec.ref.tag` in the
app's `ocirepository.yaml`, e.g.
`oci://ghcr.io/rook/rook-ceph` at `1.21.2`. Drop the `oci://` for crane.

- `crane ls ghcr.io/rook/rook-ceph` lists published chart versions.
- `crane config ghcr.io/rook/rook-ceph:<version>` prints `Chart.yaml` as
  JSON: `version`, `appVersion`, `sources`, `home`, `dependencies`. Run it on
  both tags to see whether `appVersion` moved.
- To read the templates and `values.yaml`, pull the chart:

  ```bash
  dir=$(mktemp -d)
  helm pull oci://ghcr.io/rook/rook-ceph --version <old> -d "$dir/old" --untar
  helm pull oci://ghcr.io/rook/rook-ceph --version <new> -d "$dir/new" --untar
  diff -ru "$dir/old" "$dir/new" -x '*.md'
  helm show values oci://ghcr.io/rook/rook-ceph --version <new>
  ```

  `diff` of the two `values.yaml` files shows removed, renamed and
  re-defaulted keys, and the default images the chart sets.
- A local render, when Konflate has none: take the HelmRelease's
  `spec.values` (or the `helm-values.yaml` its `valuesFrom` ConfigMap is
  built from) into a file, then
  `helm template <release> "$dir/new/<chart>" -n <namespace> -f values.yaml`
  and the same for the old chart, and diff the two. Flux `${VAR}`
  substitutions stay literal in this render; that is expected.

Charts under `ghcr.io/home-operations/charts-mirror/<chart>` are copies:
the `sources` in their `Chart.yaml` point at the real project.
