"""GitHub knowledge base: code_file evidence, explicit located links, search chunks."""

import io
import re
import tarfile
from pathlib import Path

import pytest
import yaml

from dhf.ingest.knowledge import blob_sha, build_knowledge, resolve_links, unpack
from dhf.models.evidence import validate_graph
from dhf.trace import rtm
from dhf.workspace.insights import requirement_trace

AT = "2026-12-15T00:00:00+00:00"


def artifact(id: str, type: str, system: str = "ado", **attributes) -> dict:
    return {
        "id": id,
        "type": type,
        "title": id,
        "body": "",
        "attributes": attributes,
        "source": {
            "system": system,
            "url": "https://example.test/" + id,
            "native_id": id,
            "revision": "1",
            "retrieved_at": AT,
        },
    }


def test_code_file_counts_as_code_coverage() -> None:
    graph = validate_graph(
        {
            "artifacts": [
                artifact("SRS-001", "software_req"),
                artifact("SRS-002", "software_req"),
                artifact("CODE:kestrel/pump/alarm.py", "code_file", "git", path="alarm.py"),
            ],
            "links": [
                {
                    "src": "CODE:kestrel/pump/alarm.py",
                    "dst": "SRS-001",
                    "type": "implements",
                    "origin": "explicit",
                    "confidence": None,
                    "evidence": "alarm.py:2",
                }
            ],
        }
    )
    code = next(c for c in requirement_trace(graph)["coverage"] if c["id"] == "code")
    assert (code["covered"], code["total"]) == (1, 2)
    rows = {row["requirement"]: row for row in rtm(graph)}
    assert rows["SRS-001"]["changes"] == ["CODE:kestrel/pump/alarm.py"]
    assert rows["SRS-001"]["units"] == []  # a repository file is not a design unit


# --- a fictional repository built from the Kestrel fixture code ---------------------------------


KESTREL = Path("data/synthetic/code/kestrel")
REPO, SHA = "kestrel-dev/pump", "c0ffee" + "0" * 34
STATUS_TS = """// Implements: AB#1001
export function status(): string {
  return "Implements: SRS-099";  // an ID in a string never links
}
/* Requirements: SRS-014 */
export class Panel {}
"""


def mapping(**override) -> dict:
    data = yaml.safe_load(Path("specs/github_mapping.yaml").read_text(encoding="utf-8"))
    return {**data, **override}


def tarball(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for path, raw in files.items():
            info = tarfile.TarInfo("kestrel-dev-pump-c0ffee/" + path)
            info.size = len(raw)
            tar.addfile(info, io.BytesIO(raw))
    return buffer.getvalue()


FILES = {
    "kestrel/alarm_latch.py": (KESTREL / "alarm_latch.py").read_bytes(),
    "kestrel/infusion_bounds.py": (KESTREL / "infusion_bounds.py").read_bytes(),
    "web/status.ts": STATUS_TS.encode(),
    "README.md": b"# Kestrel pump\nFictional fixture.\n## Alarms\nAlarms latch until acked.\n",
    "docs/adr/0001-latching.md": b"# Latch unsafe alarms\nUnsafe states stay latched.\n",
    "assets/logo.png": b"\x89PNG\r\n\x1a\n\x00\x00binary",
    "kestrel/blob.h": b"\x00\x01// Implements: SRS-012\n",
    "node_modules/left-pad/index.js": b"// Implements: SRS-012\n",
    "notes.txt": b"Implements: SRS-012\n",
    "kestrel/huge.py": b"# Implements: SRS-012\n" + b"x = 1\n" * 40000,
}
COMMITS = [
    {
        "sha": "c1" + "a" * 38,
        "message": "Latch alarm on unsafe state AB#1013",
        "url": "https://github.com/kestrel-dev/pump/commit/c1",
        "date": AT,
        "files": ["kestrel/alarm_latch.py"],
    },
    {
        "sha": "c2" + "b" * 38,
        "message": "Docs: see https://dev.azure.com/org/p/_workitems/edit/1021?ref=AB#1021",
        "url": "https://github.com/kestrel-dev/pump/commit/c2",
        "date": AT,
        "files": [],
    },
    {
        "sha": "c3" + "c" * 38,
        "message": "Refs AB#4040",
        "url": "https://github.com/x/c3",
        "date": AT,
        "files": [],
    },
]
PULLS = [
    {
        "number": 7,
        "title": "Status panel",
        "body": "Closes AB#1014",
        "head": "feature/AB#1021-panel",
        "state": "merged",
        "url": "https://github.com/kestrel-dev/pump/pull/7",
        "revision": "m7",
        "files": ["web/status.ts"],
    },
    {
        "number": 8,
        "title": "Pressure filter AB#1012",
        "body": "",
        "head": "filter",
        "state": "open",
        "url": "https://github.com/kestrel-dev/pump/pull/8",
        "revision": "h8",
        "files": ["kestrel/infusion_bounds.py"],
    },
    {
        "number": 9,
        "title": "Abandoned AB#1013",
        "body": "",
        "head": "old",
        "state": "closed",
        "url": "https://github.com/kestrel-dev/pump/pull/9",
        "revision": "h9",
        "files": [],
    },
]


def requirement(id: str, native: str) -> dict:
    item = artifact(id, "software_req")
    item["source"]["native_id"] = native
    return item


NUMBERS = {
    "SRS-012": "1012",
    "SRS-013": "1013",
    "SRS-014": "1014",
    "SRS-020": "1001",
    "SRS-021": "1021",
    "SRS-001": "1101",
    "SRS-003": "1103",
    "SRS-004": "1104",
    "SRS-005": "1105",
    "SRS-030": "1130",
}
REQUIREMENTS = [requirement(id, native) for id, native in NUMBERS.items()]


def knowledge(**override) -> dict:
    files, _ = unpack(tarball(FILES), mapping(**override), [])
    return build_knowledge(
        REPO, "https://github.com", SHA, "main", files, COMMITS, PULLS, mapping(**override), AT
    )


def test_fixture_repo_links_have_full_precision_and_recall() -> None:
    bounds = (KESTREL / "infusion_bounds.py").read_text(encoding="utf-8")
    bound_ids = sorted(set(re.findall(r"SRS-\d+", bounds.split("\n", 3)[1])))
    expected = {
        ("CODE:kestrel-dev/pump/kestrel/alarm_latch.py", "SRS-012"),
        ("CODE:kestrel-dev/pump/kestrel/alarm_latch.py", "SRS-013"),
        *{
            ("CODE:kestrel-dev/pump/kestrel/infusion_bounds.py", i)
            for i in bound_ids
            if i in {r["id"] for r in REQUIREMENTS}
        },
        ("CODE:kestrel-dev/pump/web/status.ts", "SRS-020"),  # AB#1001 in a line comment
        ("CODE:kestrel-dev/pump/web/status.ts", "SRS-014"),  # block comment
        ("COMMIT:kestrel-dev/pump@c1aaaaa", "SRS-013"),
        ("PR:kestrel-dev/pump#7", "SRS-014"),  # PR body
        ("PR:kestrel-dev/pump#7", "SRS-021"),  # branch name
    }
    resolved = resolve_links(knowledge(), REQUIREMENTS)
    found = {(e["src"], e["dst"]) for e in resolved["links"] if e["type"] == "implements"}
    assert found == expected  # precision and recall 1.0
    assert all(e["origin"] == "explicit" and e["evidence"] for e in resolved["links"])
    where = {(e["src"], e["dst"]): e["evidence"] for e in resolved["links"]}
    assert where[("CODE:kestrel-dev/pump/web/status.ts", "SRS-014")].startswith("web/status.ts:5")
    changes = {(e["src"], e["dst"]) for e in resolved["links"] if e["type"] == "changes"}
    assert changes == {
        ("COMMIT:kestrel-dev/pump@c1aaaaa", "CODE:kestrel-dev/pump/kestrel/alarm_latch.py"),
        ("PR:kestrel-dev/pump#7", "CODE:kestrel-dev/pump/web/status.ts"),
    }


def test_negative_cases_never_link() -> None:
    built = knowledge()
    resolved = resolve_links(built, REQUIREMENTS)
    ids = {a["id"] for a in built["artifacts"]}
    assert "SRS-099" not in str(resolved)  # the string literal
    c2 = "COMMIT:kestrel-dev/pump@c2bbbbb"  # AB# only inside a URL
    assert c2 in ids and not any(e["src"] == c2 for e in resolved["links"])
    assert [u["token"] for u in resolved["unknown"]] == ["AB#4040"]
    assert {(n["pr"], n["requirement"]) for n in resolved["not_merged"]} == {
        (8, "SRS-012"),
        (9, "SRS-013"),
    }
    assert not {"PR:kestrel-dev/pump#8", "PR:kestrel-dev/pump#9"} & ids
    kept = {a["id"] for a in resolved["artifacts"]}
    assert "COMMIT:kestrel-dev/pump@c3ccccc" in ids  # it names a work item ...
    assert "COMMIT:kestrel-dev/pump@c3ccccc" not in kept  # ... outside the project: no orphan
    assert c2 not in kept and len(kept) == len(ids) - 2
    assert not any(a["attributes"].get("synthetic") for a in built["artifacts"])


def test_unpack_reports_every_skip() -> None:
    files, skipped = unpack(tarball(FILES), mapping(), [])
    assert set(files) == {
        "kestrel/alarm_latch.py",
        "kestrel/infusion_bounds.py",
        "web/status.ts",
        "README.md",
        "docs/adr/0001-latching.md",
    }
    assert skipped == {"binary": 1, "skip_dir": 1, "not_source": 2, "too_large": 1}
    assert files["web/status.ts"]["sha"] == blob_sha(STATUS_TS.encode())
    only, skipped = unpack(tarball(FILES), mapping(), ["web"])
    assert set(only) == {"web/status.ts"} and skipped["not_included"] == 8
    capped, skipped = unpack(tarball(FILES), mapping(max_files=2), [])
    assert len(capped) == 2 and skipped["max_files"] == 3
    with pytest.raises(ValueError, match="larger than"):
        unpack(tarball(FILES), mapping(max_tarball_bytes=100), [])


def test_blob_sha_matches_git() -> None:
    assert blob_sha(b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"


def test_code_and_docs_become_cited_evidence_and_chunks() -> None:
    built = knowledge()
    nodes = {a["id"]: a for a in built["artifacts"]}
    latch = nodes["CODE:kestrel-dev/pump/kestrel/alarm_latch.py"]
    assert latch["type"] == "code_file" and latch["source"]["system"] == "git"
    assert latch["source"]["url"] == f"https://github.com/{REPO}/blob/{SHA}/kestrel/alarm_latch.py"
    assert latch["source"]["revision"] == blob_sha(FILES["kestrel/alarm_latch.py"])
    assert "latched" in latch["attributes"]["symbols"]
    assert latch["attributes"]["symbols_source"] == "ast"
    assert (
        nodes["CODE:kestrel-dev/pump/web/status.ts"]["attributes"]["symbols_source"] == "heuristic"
    )
    assert nodes["DOC:kestrel-dev/pump/README.md#alarms"]["type"] == "document_section"
    adr = nodes["DOC:kestrel-dev/pump/docs/adr/0001-latching.md"]  # one decision per file
    assert (adr["type"], adr["title"]) == ("adr", "Latch unsafe alarms")
    assert (
        nodes["DOC:kestrel-dev/pump/README.md#alarms"]["attributes"]["input_role"] == "repository"
    )
    chunk = next(c for c in built["chunks"] if "def latched" in c["text"])
    assert chunk["artifact"] == latch["id"] and chunk["id"] == latch["id"] + "#L" + chunk["lines"]
    report = built["report"]
    assert report["files_read"] == 5 and report["code_changes"] == 3  # c1, c3 and PR 7 name IDs
    assert (report["commits"], report["pulls"]) == (3, 3)


def test_azure_devops_github_links_are_kept() -> None:
    linked = [dict(r, attributes=dict(r["attributes"])) for r in REQUIREMENTS]
    by_id = {r["id"]: r for r in linked}
    by_id["SRS-030"]["attributes"]["github_links"] = [{"kind": "commit", "ref": COMMITS[1]["sha"]}]
    by_id["SRS-005"]["attributes"]["github_links"] = [{"kind": "pull", "ref": "7"}]
    found = {
        (e["src"], e["dst"]): e["evidence"] for e in resolve_links(knowledge(), linked)["links"]
    }
    assert found[("COMMIT:kestrel-dev/pump@c2bbbbb", "SRS-030")] == "Azure DevOps link on SRS-030"
    assert ("PR:kestrel-dev/pump#7", "SRS-005") in found
    # A PR number alone is ambiguous once a project reads several repositories.
    several = resolve_links(knowledge(), linked, single_repo=False)["links"]
    assert ("PR:kestrel-dev/pump#7", "SRS-005") not in {(e["src"], e["dst"]) for e in several}
