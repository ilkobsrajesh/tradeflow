# 07 GitOps

```mermaid
flowchart LR
  git[Git repo: desired state] --> root[Root app: app of apps]
  root --> child[Child apps: gitops/apps/*.yaml, one per component]
  child --> live[Cluster: live state]
  live -. "every ~3 min: compare, fix drift" .-> child
  sec[scripts/secrets.sh: never in Git] -. stdin .-> live
```

Files: `gitops/apps/*.yaml` (which apps exist), `gitops/platform/<name>/` (what runs), `versions.lock.yaml` (pins), `scripts/up.sh`, `scripts/secrets.sh`.

## Decisions

| Decision | We chose | Alternative | Why / trade-off |
|---|---|---|---|
| Model | Pull (Argo CD watches Git) | Push (CI runs kubectl/helm) | No cluster creds in CI; drift visible and fixed; Git = audit log. Cost: Argo to run, ~3 min loop, "Synced to old commit" trap |
| Structure | App of apps | ApplicationSet, one big app | Per-component health; ApplicationSet better for many similar apps |
| Auto sync, prune, selfHeal | On | Manual | Git is truth. Cost: manual fixes reverted (skip-reconcile for tests); deleted file deletes live resource |
| Ordering | Sync waves (instrumentation -1; cert-manager before operator) | Retries | Dependencies first. Cost: hidden ordering |
| Apply | Server-side apply | Client-side | Large CRDs exceed client-side limit; field ownership. Cost: manager conflicts |
| Helm | Argo renders upstream chart + values, pinned | helm install by hand | One path for all. Cost: hook differences |
| Secrets | Outside Git via secrets.sh (stdin) | SOPS, Sealed Secrets, External Secrets | Public repo, simplest. Cost: not rebuildable from Git alone. Prod: External Secrets + Vault |
| Images | Local build, kind load, pullPolicy Never, VERSION tag | Registry + CI | No registry. Cost: tag immutability not guaranteed |

## Failures

| What breaks | Effect | How you would know |
|---|---|---|
| Synced to an old commit | Change believed live but is not | `.status.sync.revision` vs `git rev-parse HEAD` |
| Chart rejects a values key (incident 2) | App Unknown/Degraded | `helm template` before push |
| Missing secret (incident 3) | CreateContainerConfigError | secrets.sh in up.sh |
| Manual kubectl fix | Reverted by selfHeal | skip-reconcile annotation during experiments |
| File deleted by mistake | Prune deletes live resource | Review diffs; `Prune=false` on critical resources |
| Argo CD down | No deploys or drift fixes; workloads unaffected | App status, Argo pods |

At scale: ApplicationSets across clusters, PR-based promotion between environments, sync windows (no deploys during trading hours), per-team projects, notifications, External Secrets.

Interview line: "Pull-based GitOps: Argo CD reconciles Git every few minutes with prune and selfHeal, so Git is the truth and drift is reverted. App of apps for per-component health, sync waves for dependencies, secrets out of the public repo. 'Synced' only means synced to the commit Argo last read, so I check revision against HEAD."
