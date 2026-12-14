"""--csar: the profile written as one CSAR file."""

import zipfile

import yaml

from any2tosca.cli import main_json

from .test_finishing import RULES, _run
from .test_formats import REDFISH, _write


def _names(csar):
    with zipfile.ZipFile(csar) as z:
        return set(z.namelist())


def test_csar_holds_the_profile(tmp_path):
    csar = tmp_path / "k8s.csar"
    code, out = _run(tmp_path, "--base-types", "--csar", str(csar), rules=RULES)
    assert code == 0
    profile = yaml.safe_load((out / "profile.yaml").read_text())
    written = {i if isinstance(i, str) else i["url"] for i in profile["imports"]}
    assert _names(csar) == {"TOSCA.meta", "profile.yaml", *written}
    with zipfile.ZipFile(csar) as z:
        assert z.read("TOSCA.meta") == (out / "TOSCA.meta").read_bytes()
        assert "Entry-Definitions: profile.yaml" in z.read("TOSCA.meta").decode()


def test_csar_leaves_out_other_files_in_the_output_directory(tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "notes.txt").write_text("not part of the profile")
    csar = tmp_path / "k8s.csar"
    assert _run(tmp_path, "--csar", str(csar))[0] == 0
    assert "notes.txt" not in _names(csar)
    assert "core.yaml" in _names(csar)


def test_csar_includes_imported_files_supplied_beside_the_profile(tmp_path):
    path = _write(tmp_path, "Fan.json", REDFISH)
    out = tmp_path / "out"
    out.mkdir()
    (out / "Core.yaml").write_text("tosca_definitions_version: tosca_2_0\n")
    csar = tmp_path / "fan.csar"
    assert main_json(["--format", "redfish", str(path), "--profile", "fan:1.0",
                      "--csar", str(csar), "-o", str(out)]) == 0
    assert {"Fan.yaml", "Fan_caps.yaml", "Core.yaml"} <= _names(csar)


def test_csar_refused_when_an_import_is_missing(tmp_path, capsys):
    path = _write(tmp_path, "Fan.json", REDFISH)
    csar = tmp_path / "fan.csar"
    assert main_json(["--format", "redfish", str(path), "--profile", "fan:1.0",
                      "--csar", str(csar), "-o", str(tmp_path / "out")]) == 1
    assert "Core.yaml" in capsys.readouterr().err
    assert not csar.exists()


def test_csar_requires_profile(tmp_path, capsys):
    path = _write(tmp_path, "s.json", {"title": "S", "type": "object", "properties": {}})
    assert main_json([str(path), "--csar", str(tmp_path / "s.csar"),
                      "-o", str(tmp_path / "out")]) == 1
    assert "--csar requires --profile" in capsys.readouterr().err
