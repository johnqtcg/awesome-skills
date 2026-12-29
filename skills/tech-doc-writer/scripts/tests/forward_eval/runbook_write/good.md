**Mode**: Write
**Doc type**: task (runbook) — the request is "complete an operation", so the questions to answer
are How? How to verify? How to rollback?
**Audience**: on-call engineers deploying the REST API; they know kubectl and the service, not this
service's deploy sequence.
**Resolution**: R1 retrieved — repo `CONTRIBUTING.md` names the on-call rota as runbook readers, so
no assumption was needed → Level 1.
**Reference loaded**: templates.md § Task Doc (runbook) skeleton.

<!-- BEGIN DOCUMENT -->
---
title: Deploy REST API
owner: api-platform
status: active
last_updated: 2026-07-26
applicable_versions: kubectl 1.29+, Helm 3.14+
---

# Deploy REST API

Ship a new API image to production in ~10 minutes. Roll back in under 2 if health checks fail.
This runbook is standalone.

## Prerequisites

| Requirement | How to confirm |
|---|---|
| `deploy` role in the `api-prod` namespace | `kubectl auth can-i create deployments -n api-prod` returns `yes` |
| `TAG` holds the image tag to deploy | `echo "${TAG:?not set}"` prints it |
| Image already pushed and scanned | `crane digest "registry.example.com/api:$TAG"` returns a digest |
| Change window open | Deploy freeze calendar shows no active freeze |

Verification level: V3 unverified.
<!-- UNVERIFIED: these checks appear in no checked-in file and were not run -->

## Steps

1. Record the currently running revision, so rollback has a target.

   ```bash
   helm history api -n api-prod | tail -3
   ```

   Expected output: a table whose last row has `STATUS=deployed`. In this shell, set
   `PREVIOUS_REVISION` to that row's revision number, for example `PREVIOUS_REVISION=17`.

   Verification level: V2 sourced from `docs/oncall.md:31`.

2. Apply the new image.

   ```bash
   helm upgrade api ./charts/api -n api-prod --set image.tag="$TAG" --wait --timeout 5m
   ```

   Expected output: `Release "api" has been upgraded. Happy Helming!`

   Verification level: V2 sourced from `.github/workflows/deploy.yml:44`.

3. Wait for the rollout.

   ```bash
   kubectl rollout status deploy/api -n api-prod --timeout=120s
   ```

   Expected output: `deployment "api" successfully rolled out`.

   Verification level: V2 sourced from `.github/workflows/deploy.yml:52`.

4. Check the health endpoint.

   ```bash
   curl -fsS https://api.example.com/healthz
   ```

   Expected output: `{"status":"ok"}`.

   Verification level: V2 sourced from `.github/workflows/deploy.yml:55`.

## Verification

| Check | Command | Pass condition |
|---|---|---|
| Pods ready | `kubectl get deploy/api -n api-prod` | `READY` equals desired replicas |
| Error rate | Grafana `api-slo` dashboard | 5xx rate below 0.5% for 5 minutes |
| Version served | `curl -fsS https://api.example.com/version` | returns the deployed `$TAG` |

Verification level: V3 unverified.
<!-- UNVERIFIED: the cluster, the dashboard and the API were not reachable from this run -->

## Rollback

Trigger: any verification check fails, or 5xx rate exceeds 1% for 2 consecutive minutes.

```bash
helm rollback api "${PREVIOUS_REVISION:?set it to the revision from step 1}" -n api-prod --wait
```

Expected output: `Rollback was a success! Happy Helming!`

Verification level: V3 unverified.
<!-- UNVERIFIED: no checked-in file shows a rollback of this release, and it was not run -->

```bash
kubectl rollout status deploy/api -n api-prod --timeout=120s
```

Expected output: `deployment "api" successfully rolled out`. If rollback itself fails, page the
api-platform on-call and do not retry the upgrade.

Verification level: V2 sourced from `.github/workflows/deploy.yml:52`.

## Maintenance triggers

Update this runbook when the chart path changes, when the namespace is renamed, or when the
health endpoint moves.
<!-- END DOCUMENT -->

**Still to do before the first real use**: the rollback is V3. Please run it once in staging and
paste the output, so that it can be raised to V1.

## Quality Scorecard

Type is `task`, so applicability is taken from Gate 3's tags.

- **Critical**: 5/5 applicable pass (1 N/A — parameter tables, reference-only).
  Commands runnable in form, each with a level, V3 marked as such ✓ · expected output on every
  step ✓ · Prerequisites and Rollback present ✓ · metadata ✓ · terminology consistent ✓
- **Standard**: 5/5 applicable pass (1 N/A — error codes, API-reference only) → PASS (need 4/5).
- **Hygiene**: 3/3 applicable pass (4 N/A — no diagram, no version named in the body, and two
  items for other document types) → PASS (need 2/3).

`lint_doc.py --type task --scorecard` was used to fix the denominators rather than guessing them.
