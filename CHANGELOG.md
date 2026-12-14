# Changes

What changed in each release, and what to do about it.

## 1.1.0

New options and Kubernetes finishing; output without the new options changes
only by the `namespaced` metadata on Kubernetes resources. Since 1.0.0:

- **`any2tosca --format`** reaches every input format from one command:
  `jsonschema` (the default), `openapi`, `kubernetes`, `redfish` and `yang`.
  It converts exactly as the format's own command does (`--format kubernetes`
  is `oas2tosca --kubernetes`), and the relationship model defaults to the
  format's. The other commands are unchanged.
- **Kubernetes: `namespaced` metadata.** Each resource node type says whether
  it is created in a namespace, read from the collection paths that create it.
- **`--base-types`** (Kubernetes): every resource derives from `Resource` or
  `NamespacedResource`, generated in `core.yaml`, which hold the `metadata`
  property the resources share.
- **Finishing the files from the rules file.** `imports` adds import entries to
  a unit's file, and `extend` merges TOSCA declarations (a parent type,
  requirements, interfaces, ...) into the types generated in it.
- **`--manifest FILE`** lists the node types of each file written, with their
  metadata.
- **`--csar FILE`** writes the `--profile` output as one CSAR file, ready to
  onboard or share.
- **Fix:** with `--split`, an `allOf` whose single reference the split places
  in another unit is that type's parent (`derived_from: core:Resource`); its
  properties were merged in instead.

## 1.0.0

The first stable release. The commands, their options and the form of their
output follow semantic versioning from here on; the Python API is provisional
and may change in a minor release. Since 0.1.0:

- **Several TOSCA files from one input.** `--split RULES` divides the schemas of
  one input file among several TOSCA files by name, with imports between them.
  Available on all four commands. Output without the option is unchanged.
- **Output as a profile.** `--profile NAME:VERSION` also writes `profile.yaml`,
  importing every file the run writes in dependency order, and `TOSCA.meta`,
  for any run: a split, a directory of schemas, or a single file. A warning
  names imported files the run did not write.
- **Relationship model.** `--relationship-model links|value` chooses how
  references to node types are converted. `links` is the existing behaviour:
  requirements, `feature` and `containable` capabilities, `<name>_caps.yaml`
  and the `Core.yaml` import. `value` treats a reference as an embedded value:
  a property whose schema is a node type's schema is typed with a companion
  data type `<Name>Value`, and none of the `links` additions are generated.
- **Extension metadata.** `--extension-metadata KEY` (repeatable) copies a
  schema key, typically a vendor extension such as `x-kubernetes-list-type`,
  into the `metadata` of the type or property it appears on. Values are kept
  as YAML lists and maps.
- **`readOnly` becomes an attribute.** A node-type property whose schema has
  `readOnly: true` is converted to a TOSCA attribute (without `required`)
  instead of a property, in every command. Data types are unchanged.
- **OpenAPI node types are resources.** A request body becomes a node type
  only when it is posted to a path that also supports `GET`. Bodies posted
  only to action paths (such as a Kubernetes `pods/{name}/binding`) become
  data types.
- **Kubernetes.** `oas2tosca --kubernetes` converts the Kubernetes OpenAPI
  specification into one file per GA API group, using packaged split rules,
  with `x-kubernetes-*` extensions as metadata, resource types without
  `apiVersion`/`kind` properties, and `status` as an attribute. A GA field
  whose type is an alpha or beta type falls back to its JSON type.
- **Property names keep the schema's spelling.** Property and attribute names
  are no longer sanitized: `cpu-count` stays `cpu-count` (it was `cpu_count`),
  and names such as `$ref` and `x-kubernetes-list-type` are kept. Type names
  are still sanitized. This changes YANG output for every leaf whose name
  contains `-`.
- **Untyped definitions derive from `string`.** A definition with no `type`
  and no structure (any JSON value) becomes a data type derived from `string`,
  as an untyped property already was, instead of an empty data type.
- **Redfish rules for Redfish only.** Versioned schema families (the latest
  `Name.vX_Y_Z` as the base type, one capability file per family), the
  `redfish.dmtf.org` file-root heuristic, and the `Links`/`Actions` expansion
  apply under `redfish2tosca` only. `any2tosca` on Redfish schema files now
  converts them as plain JSON Schema; use `redfish2tosca` for Redfish.
- **`--extension-metadata` works for Redfish.** The Redfish normalizer keeps
  `x-` keywords.
- **Python API: input formats and conventions.** `any2tosca.formats` holds the
  formats the commands use (`JSON_SCHEMA`, `OPENAPI`, `KUBERNETES`, `REDFISH`,
  `YANG`), each with its loader, normalizers and `Conventions`.
  `convert_schema(..., conventions=Conventions(relationship_model, redfish,
  extension_metadata))` converts with a format's conventions; without them it
  uses `links` and no Redfish rules.
- **`any2tosca`, `oas2tosca` and `yang2tosca` now default to `value`.** Their
  output no longer has `feature` and `containable` capabilities, requirements,
  `_caps.yaml` files or a `Core.yaml` import, and a data type holding a node
  type's schema stays a data type: nothing these formats generate targets
  those capabilities, and `Core.yaml` had to be supplied by hand. Pass
  `--relationship-model links` for the previous output. `redfish2tosca` keeps
  `links`.
- **Fixed:** an `allOf`, `anyOf` or `oneOf` written inline in a property, which
  adds properties to a `$ref` (or merges several `$ref`s), lost that parent: the
  inline data type now derives from it.
- **Fixed:** OpenAPI schema names containing dots (such as
  `io.k8s.api.apps.v1.Deployment`) produced no node types. They now do.

## 0.1.0

The first release published on PyPI, under the Apache 2.0 license. Four
commands convert schemas to TOSCA 2.0 node types and data types:
`any2tosca` (JSON Schema), `oas2tosca` (OpenAPI 2.0 and 3.x),
`redfish2tosca` (Redfish JSON Schema) and `yang2tosca` (YANG modules).
