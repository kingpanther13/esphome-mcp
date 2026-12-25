"""Guards for the vendored FastMCP / MCP SDK copies.

ESPHome MCP imports only ``custom_components.esphome_mcp._vendor.{fastmcp,mcp,
mcp_types}``, so neither Home Assistant Core's ``mcp`` pin nor another
integration's MCP runtime can conflict with it.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_COMPONENT = _REPO_ROOT / "custom_components" / "esphome_mcp"
_VENDOR = _COMPONENT / "_vendor"
sys.path.insert(0, str(_REPO_ROOT / "scripts"))

import vendor_fastmcp  # noqa: E402


def _pins() -> dict[str, str]:
    return vendor_fastmcp.read_pins(_VENDOR / "requirements.txt")


def _imported_modules(source: str) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            found.add(node.module)
    return found


@pytest.mark.parametrize("spec", vendor_fastmcp.PACKAGES, ids=lambda s: s.package)
class TestVendoredTreeMatchesPin:
    def test_marker_matches_the_pin(self, spec) -> None:
        marker = (_VENDOR / spec.package / "VENDORED").read_text(encoding="utf-8")
        assert marker.startswith(f"{spec.distribution}=={_pins()[spec.distribution]}\n")

    def test_license_ships_with_the_tree(self, spec) -> None:
        assert (_VENDOR / spec.package / "LICENSE").stat().st_size > 0

    def test_tree_matches_the_recorded_manifest(self, spec) -> None:
        tree = _VENDOR / spec.package
        recorded = (tree / vendor_fastmcp.MANIFEST_NAME).read_text(encoding="utf-8")
        assert vendor_fastmcp.manifest_lines(tree) == recorded.splitlines(), (
            f"vendored {spec.package} was edited by hand or partially synced; "
            "re-run scripts/vendor_fastmcp.py and commit the result"
        )


def test_vendored_fastmcp_reports_the_pinned_version() -> None:
    source = (_VENDOR / "fastmcp" / "__init__.py").read_text(encoding="utf-8")
    assert f'__version__ = "{_pins()["fastmcp-slim"]}"' in source


def test_vendored_trees_import_only_their_vendored_copies() -> None:
    offenders = [
        f"{path.relative_to(_REPO_ROOT)}: {names}"
        for path in _VENDOR.rglob("*.py")
        if (names := vendor_fastmcp.remaining_vendored_imports(path.read_text("utf-8")))
    ]
    assert not offenders


def test_vendored_trees_never_import_websockets() -> None:
    """The manifest leaves websockets undeclared because nothing vendored imports it."""
    offenders = [
        str(path.relative_to(_REPO_ROOT))
        for path in _VENDOR.rglob("*.py")
        if any(
            name.split(".")[0] == "websockets"
            for name in _imported_modules(path.read_text("utf-8"))
        )
    ]
    assert not offenders


def test_component_never_imports_shared_or_peer_mcp_runtimes() -> None:
    """First-party code reaches FastMCP only through this component's vendored copy."""
    offenders = []
    for path in _COMPONENT.rglob("*.py"):
        if _VENDOR in path.parents:
            continue
        for name in _imported_modules(path.read_text("utf-8")):
            top = name.split(".")[0]
            if top in {"fastmcp", "mcp", "mcp_types", "ha_mcp"}:
                offenders.append(f"{path.relative_to(_REPO_ROOT)}: {name}")
    assert not offenders


def test_server_imports_the_vendored_fastmcp() -> None:
    server = (_COMPONENT / "server.py").read_text(encoding="utf-8")
    assert re.search(r"^from \._vendor\.fastmcp import FastMCP$", server, re.MULTILINE)


def test_manifest_requirement_merge_keeps_the_highest_floor() -> None:
    assert vendor_fastmcp._merge_clauses({">=2.5.0", ">=2.10.0"}) == [">=2.10.0"]
    assert vendor_fastmcp._merge_clauses({"<0.5.0", ">=0.4.4"}) == ["<0.5.0", ">=0.4.4"]


def _requirements_for(tmp_path: Path, metadata: str, core: vendor_fastmcp.CoreRuntime) -> list[str]:
    for spec in vendor_fastmcp.PACKAGES:
        tree = tmp_path / spec.package
        tree.mkdir()
        (tree / vendor_fastmcp.REQUIRES_NAME).write_text(metadata, encoding="utf-8")
    return vendor_fastmcp.manifest_requirements(core, tmp_path)


def test_manifest_omits_the_packages_the_pinned_core_owns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Hassfest rejects them, and each Core release can own different ones."""
    pin = vendor_fastmcp._CORE_PIN_RE.search(
        vendor_fastmcp._CORE_PIN_FILE.read_text(encoding="utf-8")
    )
    files = {
        "requirements.txt": (
            b"# Home Assistant Core\n-c homeassistant/package_constraints.txt\n\n"
            b"PyJWT==2.15.1\ntruststore==0.10.4\n"
        ),
        ".python-version": b"3.14.10\n",
    }
    monkeypatch.setattr(
        vendor_fastmcp,
        "_download",
        {
            vendor_fastmcp._CORE_RAW_URL.format(version=pin[1], path=path): payload
            for path, payload in files.items()
        }.__getitem__,
    )
    core = vendor_fastmcp.pinned_core_runtime()
    assert core == vendor_fastmcp.CoreRuntime("3.14.10", frozenset({"pyjwt", "truststore"}))
    metadata = (
        "pyjwt[crypto]>=2.10\ntruststore>=0.10.5; (sys_platform != 'emscripten')\nanyio>=4.10\n"
    )
    assert _requirements_for(tmp_path, metadata, core) == ["anyio>=4.10"]


@pytest.mark.parametrize(
    ("marker", "included"),
    [
        ("(python_version >= '3.15')", False),
        ("python_version < '3.15'", True),
        ('(python_version >= "3.14")', True),
        ("python_version >= '3.9'", True),
        ("python_version > '3.14'", False),
        ("python_version <= '3.14'", True),
        ("python_version == '3.14'", True),
        ("python_version != '3.14'", False),
        ("python_version >= '3.14'", True),
        ("python_version < '3.14'", False),
        ("sys_platform == 'win32'", False),
        ("sys_platform != 'emscripten'", True),
        ("sys_platform == 'win32' and python_version < '3.15'", False),
        ("sys_platform == 'win32' or python_version >= '3.14'", True),
        ("python_version == '3.14.*'", True),
        ("python_full_version >= '3.14.11'", False),
        ("platform_machine == 'aarch64'", True),
        ("platform_machine == 'arm64'", False),
    ],
)
def test_manifest_markers_use_the_ha_target(tmp_path: Path, marker: str, included: bool) -> None:
    """The runner's interpreter and platform must not determine HA's dependencies."""
    core = vendor_fastmcp.CoreRuntime(python="3.14.10", packages=frozenset())
    requirements = _requirements_for(tmp_path, f"beartype>=0.23.0rc2; {marker}\n", core)
    assert requirements == (["beartype>=0.23.0rc2"] if included else [])
