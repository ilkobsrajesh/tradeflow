# LEARNINGS

| Date | What | Number | Notes |
|---|---|---|---|
| 2026-12-18 | Docker VM limits | 6 CPUs, 10496 MiB | Set in Docker Desktop Resources |
| 2026-12-18 | Baseline before cluster | System-wide memory free percentage: 77%; total = 0.00M  used = 0.00M  free = 0.00M  (encrypted) | Nothing project-related running |
| 2026-12-18 | First cluster build (up.sh) | Ready in 120s | kind node and Argo CD from scratch |
| 2026-12-18 | Memory with kind and Argo CD | node 1.288GiB / 9.95GiB; Mac System-wide memory free percentage: 68% |  |
| 2026-12-18 | Rebuild drill 1 (delete, rename, up.sh) | Ready in 70s | Images cached, so faster than the first build |
