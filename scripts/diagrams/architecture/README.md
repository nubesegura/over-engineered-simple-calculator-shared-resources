# Architecture scenarios page generator

Sources of `docs/architecture-scenarios.html`, the offline page that animates what this repository provides and how:
the API request, the ws and ai hosts, the certificates and their SSM pointers, the DNS contract with the DNS repository,
the expiry alerts, weights and drift, the CloudFormation deploy, the Terraform path, migrations and teardown, and the
stacks with a table of every resource of the templates.

| File | What it holds |
|---|---|
| `layout.py` | Canvas size, the shared zones (owner and internet, AWS account, other repositories and foundation, shared-services account of the DNS repository) and the slots where nodes may sit. |
| `scenes.py` | Nodes, edges and steps of scenes 1 to 10. Each node and edge belongs to one scene; the build hides the others. |
| `stacks.py` | The two stacks, the nested stacks of the root, the consumers of the pointers and publishers of the registry, the plain text of every condition and the purpose of every resource, with the node that shows it. |
| `icons/` | Official AWS Architecture Icons (release 07312025), copied byte for byte from the icon registry; file name = registry key. Never edit, recolour or crop them. |
| `engine.html` | The scenario animation engine (layout, playback, themes, resource table). Vendored as is; the data is injected. |
| `build.py` | Checks the data against `aws/cloudformation/certificates.yaml`, `template.yaml`, the nested templates, their parameter files and `aws/scripts/edge_inputs.py`, and writes the page. |

## Regenerate

```bash
python3 scripts/diagrams/architecture/build.py          # writes docs/architecture-scenarios.html
python3 scripts/diagrams/architecture/build.py --check  # exit 1 if the committed page differs from what the sources give
```

The build fails (and writes nothing) when a resource of a template (the certificates stack, the root stack or one of its
nested stacks) has no row in `stacks.py` or a row names a resource that no longer exists, when a condition has no plain
text, when a template gains an `Export` or `Fn::ImportValue` (draw it), when a nested output passed by the root is not an
edge label of the Stacks scene, when the SSM pointers or the registry names drawn differ from the templates and
`aws/scripts/edge_inputs.py`, when a stack name is not in its template, when a step names a node or edge of another
scene, when a scene passes 14 nodes or 9 steps, when a box text does not fit, when an icon file is missing or unused, or
when the data holds a 12-digit number, an e-mail address or an ARN with an account.
Stacks come from CloudFormation only; the Terraform units in `aws/terraform` are described, not counted. The DNS
contract parameters are written by the workflows, outside every stack, and are drawn but not counted.

## When to update

- A resource added, removed or renamed in a template: the build fails until `stacks.py` describes it.
- A change in the workflows, `aws/scripts/`, the local CloudFormation scripts or the contracts with other
  repositories: read the changed code and update the captions in `scenes.py`. The build cannot check prose.
- Set `AS_OF` in `build.py`, run the build, look at the changed scenes (light and dark), commit sources and page.

## Rules for the data

Draw only what the code says; plain English, one idea per step; no account ids, e-mail addresses, ARNs with account
numbers or secret values (`<env>`, `<account-id>`, `<web domain>` placeholders). New icon:
`python <diagram-standards skill>/scripts/icons.py path <key> --cloud aws`, copy it to `icons/<key>.svg`. GitHub and
Terraform have no official AWS icon: a generic AWS icon is used and named in the node detail.
