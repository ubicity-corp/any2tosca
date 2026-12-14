"""
tests/test_finishing.py
-----------------------
The options that finish a generated profile: Kubernetes namespacedness,
``--base-types``, the rules file's ``imports`` and ``extend``, and
``--manifest``.
"""

import copy
import json

import pytest
import yaml

from any2tosca.cli import main_json
from any2tosca.kubernetes import (
    NAMESPACED, NAMESPACED_RESOURCE, RESOURCE, BaseTypeError, KubernetesNormalizer,
    RULES_PATH, add_base_types,
)
from any2tosca.openapi import OpenAPIExtractor

API = "io.k8s.api"
META = "io.k8s.apimachinery.pkg.apis.meta.v1"


def _ref(name):
    return {"$ref": f"#/definitions/{name}"}


def _resource(group, kind, extra=None, description="Standard object's metadata."):
    return {"type": "object", "properties": {
        "apiVersion": {"type": "string"},
        "kind": {"type": "string"},
        "metadata": {**_ref(f"{META}.ObjectMeta"), "description": description},
        **(extra or {})},
        "x-kubernetes-group-version-kind": [{"group": group, "kind": kind, "version": "v1"}]}


def _collection(path, name):
    return {path: {"get": {}, "post": {"parameters": [
        {"in": "body", "name": "body", "schema": _ref(name)}]}}}


SPEC = {
    "swagger": "2.0",
    "info": {"title": "Kubernetes", "version": "unversioned"},
    "definitions": {
        f"{META}.ObjectMeta": {"type": "object", "properties": {
            "name": {"type": "string"}, "namespace": {"type": "string"}}},
        f"{API}.core.v1.Namespace": _resource("", "Namespace"),
        f"{API}.core.v1.ConfigMap": _resource("", "ConfigMap", {
            "data": {"type": "object", "additionalProperties": {"type": "string"}}},
            description="metadata is the standard object metadata."),
        f"{API}.apps.v1.DeploymentSpec": {"type": "object", "properties": {
            "config": _ref(f"{API}.core.v1.ConfigMap")}},
        f"{API}.apps.v1.Deployment": _resource("apps", "Deployment", {
            "spec": _ref(f"{API}.apps.v1.DeploymentSpec")}),
    },
    "paths": {
        **_collection("/api/v1/namespaces", f"{API}.core.v1.Namespace"),
        **_collection("/api/v1/namespaces/{namespace}/configmaps", f"{API}.core.v1.ConfigMap"),
        **_collection("/apis/apps/v1/namespaces/{namespace}/deployments", f"{API}.apps.v1.Deployment"),
    },
}

RULES = yaml.safe_load(RULES_PATH.read_text())


def _run(tmp_path, *options, rules=None, spec=SPEC):
    path = tmp_path / "swagger.json"
    path.write_text(json.dumps(spec))
    out = tmp_path / "out"
    argv = ["--format", "kubernetes", *options]
    if rules is not None:
        rules_path = tmp_path / "rules.yaml"
        rules_path.write_text(yaml.safe_dump(rules))
        argv += ["--split", str(rules_path)]
    return main_json([*argv, str(path), "--profile", "io.kubernetes:1.37", "-o", str(out)]), out


def _node_types(out, unit):
    return yaml.safe_load((out / f"{unit}.yaml").read_text())["node_types"]


# ── Namespacedness ────────────────────────────────────────────────────────────

def test_collection_paths_name_the_paths_that_create_each_resource():
    paths = OpenAPIExtractor().collection_paths(SPEC)
    assert paths[f"{API}.core.v1.Namespace"] == ["/api/v1/namespaces"]
    assert paths[f"{API}.apps.v1.Deployment"] == ["/apis/apps/v1/namespaces/{namespace}/deployments"]


def test_collection_paths_openapi_3():
    doc = {"openapi": "3.0.0", "components": {"schemas": {"Pet": {"type": "object"}}},
           "paths": {"/pets": {"get": {}, "post": {"requestBody": {"content": {
               "application/json": {"schema": {"$ref": "#/components/schemas/Pet"}}}}}}}}
    assert OpenAPIExtractor().collection_paths(doc) == {"Pet": ["/pets"]}


def test_namespaced_metadata(tmp_path):
    code, out = _run(tmp_path)
    assert code == 0
    core = _node_types(out, "core")
    assert core["Namespace"]["metadata"][NAMESPACED] is False
    assert core["ConfigMap"]["metadata"][NAMESPACED] is True
    assert _node_types(out, "apps")["Deployment"]["metadata"][NAMESPACED] is True


def test_namespaced_only_with_collection_paths():
    root, names = OpenAPIExtractor().extract(SPEC)
    root, _ = KubernetesNormalizer().normalize(root, names)
    assert NAMESPACED not in root["definitions"][f"{API}.core.v1.Namespace"]


# ── Base types ────────────────────────────────────────────────────────────────

def test_without_base_types_nothing_derives(tmp_path):
    _, out = _run(tmp_path)
    core = _node_types(out, "core")
    assert "Resource" not in core
    assert "derived_from" not in core["ConfigMap"]
    assert "metadata" in core["ConfigMap"]["properties"]


def test_base_types(tmp_path):
    code, out = _run(tmp_path, "--base-types")
    assert code == 0
    core = _node_types(out, "core")
    assert core["Resource"]["properties"]["metadata"]["type"] == "meta:ObjectMeta"
    assert "derived_from" not in core["Resource"]
    assert core["NamespacedResource"]["derived_from"] == "Resource"
    assert "properties" not in core["NamespacedResource"]
    assert core["Namespace"]["derived_from"] == "Resource"
    assert core["ConfigMap"]["derived_from"] == "NamespacedResource"
    assert "metadata" not in core["ConfigMap"]["properties"]
    assert "properties" not in core["Namespace"]


def test_base_type_in_another_file_is_the_parent(tmp_path):
    _, out = _run(tmp_path, "--base-types")
    apps = yaml.safe_load((out / "apps.yaml").read_text())
    assert apps["node_types"]["Deployment"]["derived_from"] == "core:NamespacedResource"
    assert {"url": "core.yaml", "namespace": "core"} in apps["imports"]


def test_base_metadata_takes_the_most_used_description(tmp_path):
    _, out = _run(tmp_path, "--base-types")
    metadata = _node_types(out, "core")["Resource"]["properties"]["metadata"]
    assert metadata["description"] == "Standard object's metadata."


def test_base_types_and_companions(tmp_path):
    _, out = _run(tmp_path, "--base-types")
    data = yaml.safe_load((out / "core.yaml").read_text())["data_types"]
    assert data["ConfigMapValue"]["derived_from"] == "NamespacedResourceValue"
    assert data["NamespacedResourceValue"]["derived_from"] == "ResourceValue"
    assert "metadata" in data["ResourceValue"]["properties"]


def _normalized():
    extractor = OpenAPIExtractor()
    root, names = extractor.extract(SPEC)
    return KubernetesNormalizer().normalize(root, names, extractor.collection_paths(SPEC))


def test_base_types_refuse_a_taken_name():
    root, names = _normalized()
    root["definitions"][RESOURCE] = {"type": "object"}
    with pytest.raises(BaseTypeError, match="already defines"):
        add_base_types(root, names)


def test_base_types_refuse_a_different_metadata_type():
    root, names = _normalized()
    root["definitions"][f"{API}.core.v1.ConfigMap"]["properties"]["metadata"] = {"type": "object"}
    with pytest.raises(BaseTypeError, match="different type"):
        add_base_types(root, names)


def test_base_types_add_node_type_names():
    root, names = add_base_types(*_normalized())
    assert {RESOURCE, NAMESPACED_RESOURCE} <= names
    assert root["definitions"][f"{API}.core.v1.Namespace"]["allOf"] == [_ref(RESOURCE)]


def test_base_types_refused_for_a_format_without_them(tmp_path, capsys):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"title": "S", "type": "object", "properties": {}}))
    assert main_json(["--base-types", str(path), "-o", str(tmp_path / "out")]) == 1
    assert "the jsonschema format has no base types" in capsys.readouterr().err


# ── imports and extend ────────────────────────────────────────────────────────

FINISHING = {
    "imports": {"core": [{"profile": "com.example.base:1.0", "namespace": "ex"}]},
    "extend": {"core": {
        "Resource": {
            "derived_from": "ex:Root",
            "requirements": [{"cluster": {"capability": "ex:KubernetesHosting",
                                          "count_range": [1, 1]}}],
            "interfaces": {"standard": {"inputs": {"metadata": {"$get_property": ["SELF", "metadata"]}}}},
        },
        "NamespacedResource": {
            "requirements": [{"namespace": {"capability": "ex:Scope", "node": "Namespace",
                                            "count_range": [0, 1]}}],
        },
    }},
}


def test_imports_and_extend(tmp_path):
    code, out = _run(tmp_path, "--base-types", rules={**RULES, **FINISHING})
    assert code == 0
    doc = yaml.safe_load((out / "core.yaml").read_text())
    assert doc["imports"][0] == {"profile": "com.example.base:1.0", "namespace": "ex"}
    assert {"url": "meta.yaml", "namespace": "meta"} in doc["imports"]
    resource = doc["node_types"]["Resource"]
    assert resource["derived_from"] == "ex:Root"
    assert resource["requirements"][0]["cluster"]["capability"] == "ex:KubernetesHosting"
    assert list(resource) == ["description", "derived_from", "properties", "requirements",
                              "interfaces"]
    assert "metadata" in resource["properties"]          # generated entries are kept
    namespaced = doc["node_types"]["NamespacedResource"]
    assert namespaced["derived_from"] == "Resource"
    assert namespaced["requirements"][0]["namespace"]["node"] == "Namespace"


def test_extend_appends_requirements_and_merges_maps(tmp_path):
    rules = copy.deepcopy({**RULES, **FINISHING})
    rules["extend"]["core"]["ConfigMap"] = {
        "description": "A ConfigMap.",
        "properties": {"data": {"type": "map", "required": True}},
    }
    _, out = _run(tmp_path, "--base-types", rules=rules)
    config_map = _node_types(out, "core")["ConfigMap"]
    assert config_map["description"] == "A ConfigMap."
    assert config_map["properties"]["data"] == {"type": "map", "required": True}
    assert config_map["derived_from"] == "NamespacedResource"


def test_extend_of_a_type_that_is_not_generated_is_an_error(tmp_path, capsys):
    rules = {**RULES, "extend": {"core": {"Resource": {"description": "x"}}}}
    code, out = _run(tmp_path, rules=rules)             # no --base-types: no Resource
    assert code == 1
    assert "extend names type 'Resource', which unit 'core' does not define" in capsys.readouterr().err
    assert not (out / "core.yaml").exists()              # nothing is written


def test_finishing_a_unit_that_is_not_written_is_an_error(tmp_path, capsys):
    rules = {**RULES, "imports": {"batch": [{"profile": "com.example.base:1.0"}]}}
    code, _ = _run(tmp_path, rules=rules)
    assert code == 1
    assert "the split does not write: batch" in capsys.readouterr().err


@pytest.mark.parametrize("finishing,message", [
    ({"imports": {"core": {"profile": "x"}}}, "imports of unit 'core' must be a list"),
    ({"imports": {"core": [{"namespace": "x"}]}}, "gives a 'url' or a 'profile'"),
    ({"extend": {"core": {"Resource": {"node_filter": {}}}}}, "unknown keys: node_filter"),
    ({"extend": {"core": {"Resource": {"requirements": {}}}}}, "'requirements' is a list"),
    ({"extend": {"core": {"Resource": {"properties": []}}}}, "'properties' is a mapping"),
])
def test_malformed_finishing_is_refused(tmp_path, capsys, finishing, message):
    code, _ = _run(tmp_path, "--base-types", rules={**RULES, **finishing})
    assert code == 1
    assert message in capsys.readouterr().err


# ── Manifest ──────────────────────────────────────────────────────────────────

def test_manifest(tmp_path):
    manifest = tmp_path / "manifest.yaml"
    code, _ = _run(tmp_path, "--base-types", "--manifest", str(manifest))
    assert code == 0
    data = yaml.safe_load(manifest.read_text())
    assert list(data) == ["meta.yaml", "core.yaml", "apps.yaml"]
    assert data["meta.yaml"] == {}
    assert data["core.yaml"]["Namespace"] == {
        "x-kubernetes-group-version-kind": {"group": "", "kind": "Namespace", "version": "v1"},
        NAMESPACED: False}
    assert data["core.yaml"]["Resource"] == {}
    assert data["apps.yaml"]["Deployment"][NAMESPACED] is True


def test_manifest_without_split(tmp_path):
    schema = tmp_path / "s.json"
    schema.write_text(json.dumps({"title": "S", "type": "object", "properties": {}}))
    manifest = tmp_path / "manifest.yaml"
    assert main_json([str(schema), "--manifest", str(manifest), "-o", str(tmp_path / "out")]) == 0
    assert yaml.safe_load(manifest.read_text()) == {"s.yaml": {}}
