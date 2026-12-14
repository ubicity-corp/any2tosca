"""
kubernetes.py
-------------
Kubernetes conventions for converting the Kubernetes OpenAPI specification
(``oas2tosca --kubernetes``).  See ``docs/kubernetes.md``.

``KubernetesNormalizer`` runs after ``OpenAPIExtractor`` and adjusts the
schemas: a single group-version-kind becomes a map; and on the resource
(node-type) schemas the ``apiVersion`` and ``kind`` properties go (the node
type determines them), ``status`` is marked ``readOnly`` so that it converts
to an attribute, and ``namespaced`` records whether the resource lives in a
namespace.

``add_base_types`` (``--base-types``) adds the ``Resource`` and
``NamespacedResource`` base types and derives every resource from one of them.
"""

from __future__ import annotations

__author__ = "Chris Lauwers"
__copyright__ = "Copyright (c) 2022-2026, Ubicity Corp."
__email__ = "info@ubicity.com"

import copy
import re
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any

__all__ = [
    "BASE_TYPES", "EXTENSION_METADATA", "GVK", "NAMESPACED", "RULES_PATH",
    "BaseTypeError", "KubernetesNormalizer", "add_base_types",
]

#: The group-version-kind extension.
GVK = "x-kubernetes-group-version-kind"

#: The key that records whether a resource lives in a namespace.  Kubernetes
#: states it only through the collection paths; the normalizer adds it.
NAMESPACED = "namespaced"

#: The schema keys copied into TOSCA metadata.
EXTENSION_METADATA: tuple[str, ...] = (
    GVK,
    NAMESPACED,
    "x-kubernetes-list-type",
    "x-kubernetes-list-map-keys",
    "x-kubernetes-map-type",
)

#: A collection path of a namespaced resource.
_NAMESPACED_PATH = re.compile(r"/namespaces/\{namespace\}/")

#: The definitions ``add_base_types`` synthesizes: (definition name, type name).
#: They are named in the core group, so the packaged rules write them to
#: core.yaml beside Namespace, which a profile's namespace requirement names.
_CORE = "io.k8s.api.core.v1."
RESOURCE = _CORE + "Resource"
NAMESPACED_RESOURCE = _CORE + "NamespacedResource"
BASE_TYPES: tuple[str, ...] = (RESOURCE, NAMESPACED_RESOURCE)

#: The packaged split rules: one unit per GA API group.
RULES_PATH: Path = Path(__file__).parent / "rules" / "kubernetes.yaml"

#: Properties of a resource that its node type determines.
_TYPE_DETERMINED = ("apiVersion", "kind")


class KubernetesNormalizer:
    """
    Adjusts the resource schemas of a Kubernetes OpenAPI root schema.

    Usage::

        root_schema, node_type_names = OpenAPIExtractor().extract(spec)
        root_schema, node_type_names = KubernetesNormalizer().normalize(
            root_schema, node_type_names)
    """

    def normalize(
        self,
        root_schema: dict[str, Any],
        node_type_names: Collection[str],
        collection_paths: Mapping[str, Collection[str]] | None = None,
    ) -> tuple[dict[str, Any], set[str]]:
        """
        Return a copy of *root_schema* with every node-type schema adjusted,
        and the node-type names (unchanged).

        For each node-type definition:

        1. the ``apiVersion`` and ``kind`` properties are removed (also from
           ``required``);
        2. the ``status`` property is marked ``readOnly: true``;
        3. with *collection_paths* (``OpenAPIExtractor.collection_paths``),
           ``namespaced`` is set: true when a path that creates the resource
           is under ``/namespaces/{namespace}/``.

        On every definition, a single-entry ``x-kubernetes-group-version-kind``
        list is replaced by its entry, so the metadata is a map.  A list with
        several entries (``DeleteOptions``, ``WatchEvent``) stays a list.
        """
        names = set(node_type_names)
        result = copy.deepcopy(root_schema)
        definitions = result.get("definitions") or {}
        for name, schema in definitions.items():
            if not isinstance(schema, dict):
                continue
            gvk = schema.get(GVK)
            if isinstance(gvk, list) and len(gvk) == 1:
                schema[GVK] = gvk[0]
            if name in names:
                self._adjust(schema)
                if collection_paths is not None:
                    schema[NAMESPACED] = any(
                        _NAMESPACED_PATH.search(path) for path in collection_paths.get(name, ()))
        return result, names

    @staticmethod
    def _adjust(schema: dict[str, Any]) -> None:
        properties = schema.get("properties")
        if isinstance(properties, dict):
            for prop in _TYPE_DETERMINED:
                properties.pop(prop, None)
            status = properties.get("status")
            if isinstance(status, dict):
                status["readOnly"] = True
        required = schema.get("required")
        if isinstance(required, list):
            schema["required"] = [p for p in required if p not in _TYPE_DETERMINED]
            if not schema["required"]:
                del schema["required"]


class BaseTypeError(Exception):
    """Raised when the base types cannot be added."""


def add_base_types(
    root_schema: dict[str, Any], node_type_names: Collection[str]
) -> tuple[dict[str, Any], set[str]]:
    """
    Return a copy of *root_schema* with the ``Resource`` and
    ``NamespacedResource`` base types, and the node-type names with them.

    ``Resource`` holds the ``metadata`` property; ``NamespacedResource``
    derives from it.  Every resource (node-type definition) drops its own
    ``metadata`` and gets a single ``allOf`` reference to ``NamespacedResource``
    when its ``namespaced`` key is true, to ``Resource`` otherwise.  Run it
    after ``KubernetesNormalizer.normalize`` with collection paths.

    Resources declare ``metadata`` with one type (``ObjectMeta``) and
    descriptions that reword the standard object-metadata text; ``Resource``
    takes the description most of them use.

    Raises
    ------
    BaseTypeError
        When the specification already defines a base-type name, a resource
        already has an ``allOf``, or resources give ``metadata`` different types.
    """
    names = set(node_type_names)
    result = copy.deepcopy(root_schema)
    definitions = result.setdefault("definitions", {})
    taken = [name for name in BASE_TYPES if name in definitions]
    if taken:
        raise BaseTypeError(f"the specification already defines {', '.join(taken)}")

    resources = [name for name in definitions if name in names]
    metadata: dict[str, Any] | None = None
    descriptions: dict[str, int] = {}
    for name in resources:
        schema = definitions[name]
        if "allOf" in schema:
            raise BaseTypeError(f"resource '{name}' already has an allOf")
        if NAMESPACED not in schema:
            raise BaseTypeError(f"resource '{name}' does not say whether it is namespaced")
        prop = (schema.get("properties") or {}).get("metadata")
        if prop is None:
            raise BaseTypeError(f"resource '{name}' has no metadata property")
        if metadata is None:
            metadata = prop
        elif _without_description(prop) != _without_description(metadata):
            raise BaseTypeError(
                f"resource '{name}' gives metadata a different type from the others")
        if "description" in prop:
            descriptions[prop["description"]] = descriptions.get(prop["description"], 0) + 1

    if metadata is None:
        return result, names
    metadata = _without_description(metadata)
    if descriptions:
        # The most used; on a tie, the first met.
        metadata["description"] = max(descriptions, key=descriptions.__getitem__)
    for name in resources:
        schema = definitions[name]
        del schema["properties"]["metadata"]
        if "required" in schema:
            schema["required"] = [p for p in schema["required"] if p != "metadata"]
            if not schema["required"]:
                del schema["required"]
        base = NAMESPACED_RESOURCE if schema[NAMESPACED] else RESOURCE
        schema["allOf"] = [{"$ref": f"#/definitions/{base}"}]

    definitions[RESOURCE] = {
        "description": "A Kubernetes API resource: an object created in a cluster.",
        "type": "object",
        "properties": {"metadata": metadata},
    }
    definitions[NAMESPACED_RESOURCE] = {
        "description": "A Kubernetes API resource that is created in a namespace.",
        "type": "object",
        "allOf": [{"$ref": f"#/definitions/{RESOURCE}"}],
    }
    names.update(BASE_TYPES)
    return result, names


def _without_description(schema: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in schema.items() if k != "description"}
