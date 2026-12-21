# DNS contract

**Status:** draft (stays a draft until the closing documentation, task 9.1). **Schema version:** 1.

This repository makes no Route 53 call. Instead it publishes the DNS records it needs as a contract in SSM Parameter Store. A separate DNS repository reads the contract and applies it. The wording is producer-neutral: any workload repository can publish the same schema under its own account and path.

## Location and naming

All parameters are `String`, `Standard` tier, compact JSON under 4 KB, in the workload account, region `us-east-2`.

| Parameter | Content |
|---|---|
| `/oecalc/<env>/dns-contract/records/<id>` | one record |
| `/oecalc/<env>/dns-contract/manifests/<kind>` | manifest of one record kind (`validation` or `alias`) |

- `<env>` matches `[a-z][a-z0-9]{1,15}`.
- Record ids use the host label: `validation-api`, `validation-ws`, `validation-ai`, `alias-api-<backend>` (`sls`, `ecs`, `eks`, `instance`), `alias-ws`, `alias-ai`.
- Tags: `Name = ssmp-useast2-oecalc-dns-contract-<id>-<env>` (manifests use the id `manifest-<kind>`) plus the five mandatory tags. Tags are set only when a parameter is created: `put-parameter` rejects `--tags` together with `--overwrite`, so later updates change the value only.
- Pointers `/oecalc/<env>/{api,ws,ai}-certificate-arn` are not part of the contract and are never written by the publisher.

## Schema version

`schema_version` is `1`. Increase it for any change a reader of version 1 could misread: a removed or renamed field, a changed meaning, a new record type or routing. Adding an optional field a reader may ignore does not need a new version. A reader rejects the whole set when it does not know the version.

## Record fields

Common to all records: `id`, `kind` (`validation` or `alias`), `name` (lowercase, fully qualified, no trailing dot), `type`.

| Kind | Field | Meaning |
|---|---|---|
| validation | `type` | `CNAME` |
| validation | `value` | validation target, always ending in `.acm-validations.aws` |
| validation | `ttl` | 300 |
| validation | `validates` | host the certificate covers |
| validation | `permanent` | `true`: needed for automatic renewal, never remove while the certificate exists |
| alias | `type` | `A` |
| alias | `alias.dns_name` | alias target DNS name |
| alias | `alias.hosted_zone_id` | alias target hosted zone id (`Z` plus capitals or digits) |
| alias | `alias.evaluate_target_health` | always `false` |
| alias | `routing` | `weighted` (for `api`) or `simple` (for `ws`, `ai`) |
| alias | `set_identifier` | weighted only: the backend name |
| alias | `weight` | weighted only: integer 0-255 |

Alias records carry no TTL. Values never contain an account id, an ARN, an email or a secret; the publisher refuses to emit them.

## Manifest fields

`schema_version`, `producer` (value `shared-resources` for this repository), `environment`, `web_domain`, `kind`, `record_ids` (sorted), `sha256`. The hash is the SHA-256 of the canonical JSON (sorted keys, compact separators) of the kind's records in id order. The hash proves consistency, not authenticity (see Reader requirements). The manifest is written last, so a reader that sees a matching manifest sees a complete set.

The full document printed by `build`, used for the job summary and the artifact, repeats `schema_version`, `producer`, `environment` and `web_domain`, and adds `manifests` (one manifest per kind) and `records` (all records, kind then id order). Only the individual parameters above are read by the DNS repository.

## Record kinds and ownership

| Kind | Written by | Parameters |
|---|---|---|
| validation | Certificates workflow | `records/validation-<label>`, `manifests/validation` |
| alias | Deploy workflow | `records/alias-*`, `manifests/alias` |

Each workflow writes only changed parameters and deletes only stale ids of its own kind. The contract is declarative but limited: a record absent from the contract may be removed by the reader only if this producer published it before, never zone-wide.

## Two-phase sequence

1. Certificates workflow requests the certificates, publishes the validation records and waits.
2. The DNS repository applies the validation records; ACM issues the certificates.
3. Certificates workflow runs again, finds the certificates issued and publishes the pointers.
4. Deploy workflow publishes the alias records; the DNS repository applies them.

A change in either manifest hash is shown in the job summary with the text "contract changed, apply the DNS repository".

## Operations

`contract_publisher.py` (`aws/scripts/`) has three subcommands: `build` (offline), `publish --kind validation|alias` and `diff`. Exit code 0 is success, 1 any error (nothing is written when the backend registry cannot be read), and 2 only for `diff` when the published contract differs from a fresh build.

**Empty backend registry.** When the registry holds no backend and the previously published alias manifest lists ids, `publish --kind alias` fails with a clear message and writes nothing, so a lost registry cannot remove the alias records. To remove them on purpose, set the environment variable `ALLOW_EMPTY_ALIASES=true` (exact value; anything else is not allowed). In the deploy workflow it comes from the GitHub environment variable `ALLOW_EMPTY_ALIASES` (unset by default). An empty registry with no previously published ids still publishes an empty alias set, with no failure.

## Reader requirements

- Keep a pinned allowlist per producer (account and path) in the reader; never read it from the contract.
- Names only `{api,ws,ai}.<pinned web domain>` and `_<token>.{api,ws,ai}.<pinned web domain>`.
- CNAME values only `*.acm-validations.aws`.
- Alias hosted zone ids only the regional API Gateway and ELB service zones of the region.
- `web_domain` must equal the pinned value.
- Reject the whole set on any violation, a missing manifest or a hash mismatch.
- Access is read-only: `ssm:GetParameter`, `GetParameters` on the path with and without `/*`, and `GetParametersByPath` on the path.
- Recommended service control policy (baseline repository): deny parameter writes, deletes and tag changes on `/oecalc/*/dns-contract` and `/*` for every principal except the deploy role.

## Example

Produced by `contract_publisher.py build` on the test fixtures (`--ws --ai`, weights 100 and 50). `example.test` stands for the web domain, and all values are placeholders.

```json
{
    "environment": "dev",
    "manifests": {
        "alias": {
            "environment": "dev",
            "kind": "alias",
            "producer": "shared-resources",
            "record_ids": [
                "alias-ai",
                "alias-api-ecs",
                "alias-api-sls",
                "alias-ws"
            ],
            "schema_version": 1,
            "sha256": "24cdc3da85b8ba61c0f25635704cfb4e765ab5d291d10a93f9ed207b2b0d10e9",
            "web_domain": "example.test"
        },
        "validation": {
            "environment": "dev",
            "kind": "validation",
            "producer": "shared-resources",
            "record_ids": [
                "validation-api",
                "validation-ws"
            ],
            "schema_version": 1,
            "sha256": "e9a92fd77b890c67a9948e38b92c037885ccfd83f7c844736e845d8b58989d3a",
            "web_domain": "example.test"
        }
    },
    "producer": "shared-resources",
    "records": [
        {
            "alias": {
                "dns_name": "dualstack.alb-ai.us-east-2.elb.amazonaws.com",
                "evaluate_target_health": false,
                "hosted_zone_id": "ZAIZONE1234"
            },
            "id": "alias-ai",
            "kind": "alias",
            "name": "ai.example.test",
            "routing": "simple",
            "type": "A"
        },
        {
            "alias": {
                "dns_name": "dualstack.alb-ecs.us-east-2.elb.amazonaws.com",
                "evaluate_target_health": false,
                "hosted_zone_id": "ZECSZONE1234"
            },
            "id": "alias-api-ecs",
            "kind": "alias",
            "name": "api.example.test",
            "routing": "weighted",
            "set_identifier": "ecs",
            "type": "A",
            "weight": 50
        },
        {
            "alias": {
                "dns_name": "d-sls111.execute-api.us-east-2.amazonaws.com",
                "evaluate_target_health": false,
                "hosted_zone_id": "ZSLSZONE1234"
            },
            "id": "alias-api-sls",
            "kind": "alias",
            "name": "api.example.test",
            "routing": "weighted",
            "set_identifier": "sls",
            "type": "A",
            "weight": 100
        },
        {
            "alias": {
                "dns_name": "d-ws222.execute-api.us-east-2.amazonaws.com",
                "evaluate_target_health": false,
                "hosted_zone_id": "ZWSZONE1234"
            },
            "id": "alias-ws",
            "kind": "alias",
            "name": "ws.example.test",
            "routing": "simple",
            "type": "A"
        },
        {
            "id": "validation-api",
            "kind": "validation",
            "name": "_aaaa1111.api.example.test",
            "permanent": true,
            "ttl": 300,
            "type": "CNAME",
            "validates": "api.example.test",
            "value": "_bbbb2222.cccc3333.acm-validations.aws"
        },
        {
            "id": "validation-ws",
            "kind": "validation",
            "name": "_dddd4444.ws.example.test",
            "permanent": true,
            "ttl": 300,
            "type": "CNAME",
            "validates": "ws.example.test",
            "value": "_eeee5555.ffff6666.acm-validations.aws"
        }
    ],
    "schema_version": 1,
    "web_domain": "example.test"
}
```
