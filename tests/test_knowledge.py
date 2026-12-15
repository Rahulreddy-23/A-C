"""GitHub knowledge base: code_file evidence, explicit located links, search chunks."""

import io
import json
import re
import sqlite3
import tarfile
from contextlib import closing
from pathlib import Path

import pytest
import yaml

from dhf.generate import section_pack
from dhf.generate.knowledge import KNOWLEDGE_PARAM, knowledge_evidence
from dhf.generate.validator import validate_claims
from dhf.ingest.knowledge import INDEX, blob_sha, build_knowledge, resolve_links, unpack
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


# --- code as cited AI context ------------------------------------------------------------------


def indexed(tmp_path: Path) -> tuple[dict, str]:
    """The fixture repo as the workspace holds it: a project graph and a search index."""
    built = knowledge()
    resolved = resolve_links(built, REQUIREMENTS)
    graph = validate_graph(
        {"artifacts": [*REQUIREMENTS, *resolved["artifacts"]], "links": resolved["links"]}
    )
    path = str(tmp_path / "knowledge.sqlite")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(INDEX)
        db.executemany(
            "INSERT INTO chunks(chunk_id, artifact, repo, lines, text) VALUES (?,?,?,?,?)",
            [(c["id"], c["artifact"], c["repo"], c["lines"], c["text"]) for c in built["chunks"]],
        )
    return graph, path


SECTION = {
    "id": "behavior",
    "title": "Alarm latching",
    "knowledge": {"code": True, "max_chunks": 4},
}


def test_linked_code_comes_before_search_hits(tmp_path) -> None:
    graph, path = indexed(tmp_path)
    pack = {"facts": {}, "evidence": [next(a for a in graph["artifacts"] if a["id"] == "SRS-012")]}
    found = knowledge_evidence(SECTION, pack, graph, path)
    first = found[0]
    assert first["id"] == "CODE:kestrel-dev/pump/kestrel/alarm_latch.py"
    assert first["attributes"]["context"] == "linked to SRS-012"
    assert "def latched" in first["body"] and first["body"].startswith("Lines ")
    assert first["source"]["revision"] == blob_sha(FILES["kestrel/alarm_latch.py"])  # pinned
    later = [a["attributes"]["context"] for a in found[1:]]
    assert later and all(c == "search match" for c in later)
    assert len({a["id"] for a in found}) == len(found)  # one item per file, chunks merged
    assert sum(a["body"].count("Lines ") for a in found) <= 4
    assert knowledge_evidence({**SECTION, "knowledge": {}}, pack, graph, path) == []


def test_claim_citing_code_file_validates(tmp_path) -> None:
    graph, path = indexed(tmp_path)
    requirement = next(a for a in graph["artifacts"] if a["id"] == "SRS-012")
    found = knowledge_evidence(SECTION, {"facts": {}, "evidence": [requirement]}, graph, path)
    pack = {"facts": {}, "evidence": [requirement, *found]}
    code = "CODE:kestrel-dev/pump/kestrel/alarm_latch.py"
    claims = {
        "claims": [{"text": "Unsafe states stay latched.", "kind": "sourced", "citations": [code]}]
    }
    checked = validate_claims(claims, pack, ["sourced"])
    assert [c["citations"] for c in checked["claims"]] == [[code]]
    assert not checked["validation"]["rejected"]


def test_section_pack_adds_code_only_when_opted_in_and_indexed(tmp_path) -> None:
    graph, path = indexed(tmp_path)
    section = {**SECTION, "mode": "ai", "query": "architectural_decisions"}
    plain = section_pack(section, graph, {"release": "1"})
    with_code = section_pack(section, graph, {"release": "1", KNOWLEDGE_PARAM: path})
    added = {a["id"] for a in with_code["evidence"]} - {a["id"] for a in plain["evidence"]}
    assert added and all(i.startswith(("CODE:", "DOC:")) for i in added)
    assert path not in json.dumps(with_code)  # the index location never reaches a model
    off = section_pack({**section, "knowledge": {}}, graph, {"release": "1", KNOWLEDGE_PARAM: path})
    assert off == plain


# --- final review fixes -----------------------------------------------------------------------


def test_code_context_never_truncates_the_sections_own_evidence() -> None:
    from dhf.generate import prepare_ai

    unit = {**artifact("UNIT-alarm", "software_unit"), "body": "Latches unsafe alarms. " * 110}
    need = {**artifact("SRS-012", "software_req"), "body": "Alarm stays latched. " * 70}
    code = [
        {
            **artifact(
                f"CODE:kestrel-dev/pump/f{n}.py", "code_file", "git", context="search match"
            ),
            "body": "x = 1\n" * 900,
        }
        for n in range(4)
    ]
    section = {
        "id": "behavior",
        "title": "Alarm latching",
        "prompt": "design.unit_behavior@3",
        "allowed_kinds": ["sourced"],
        "synthesis": True,
        "mode": "ai",
    }
    _, chunks, reduction = prepare_ai(section, {"facts": {}, "evidence": [unit, need, *code]})
    assert reduction["reduced"] is False  # nothing of the section's own was cut
    shown = {a["id"]: a for a in chunks[0]["evidence"]}
    assert shown["UNIT-alarm"]["body"] == unit["body"] and shown["SRS-012"]["body"] == need["body"]
    assert len(shown) < 6  # only the code that fits came along


def test_reading_again_at_a_new_commit_keeps_unchanged_files_current() -> None:
    files, _ = unpack(tarball(FILES), mapping(), [])

    def hashes(sha: str, branch: str, at: str) -> dict:
        built = build_knowledge(
            REPO, "https://github.com", sha, branch, files, [], [], mapping(), at
        )
        graph = validate_graph({"artifacts": built["artifacts"], "links": []})
        return {a["id"]: (a["source"]["revision"], a["content_hash"]) for a in graph["artifacts"]}

    assert hashes(SHA, "main", AT) == hashes("f" * 40, "release", "2026-12-16T00:00:00+00:00")


def test_ids_inside_longer_tokens_never_link() -> None:
    files = {
        **FILES,
        "kestrel/soak.py": b'"""Soak."""\n# Traces: RUN-5 (nightly soak run), XSRS-12, UN-5\n',
    }
    unpacked, _ = unpack(tarball(files), mapping(), [])
    built = build_knowledge(
        REPO, "https://github.com", SHA, "main", unpacked, [], [], mapping(), AT
    )
    tokens = [r["token"] for r in built["refs"] if r["src"].endswith("/kestrel/soak.py")]
    assert tokens == ["UN-5"]


def test_github_links_never_reach_the_model() -> None:
    from dhf.graph.queries import prompt_pack

    need = artifact("SRS-021", "software_req", github_links=[{"kind": "commit", "ref": "abc"}])
    shown = prompt_pack({"facts": {}, "evidence": [need]})
    assert not any("github" in key.lower() for key in shown["evidence"][0]["properties"])


def test_index_in_a_folder_named_with_hash_still_opens(tmp_path) -> None:
    folder = tmp_path / "C# Projects"
    folder.mkdir()
    graph, path = indexed(folder)
    requirement = next(a for a in graph["artifacts"] if a["id"] == "SRS-012")
    assert knowledge_evidence(SECTION, {"facts": {}, "evidence": [requirement]}, graph, path)
    assert not (tmp_path / "C").exists()  # never a truncated path


def test_manifest_never_stores_index_path(tmp_path) -> None:
    from dhf.generate import generate_document
    from dhf.ingest.fixtures import ingest_fixtures
    from dhf.llm import LLM

    _, path = indexed(tmp_path)
    params = {"release": "1.1", KNOWLEDGE_PARAM: path}
    llm = LLM(root=tmp_path / "llm")
    sad = generate_document("sad", ingest_fixtures(), params, out=tmp_path / "out", llm=llm)
    assert KNOWLEDGE_PARAM not in sad["manifest"]["params"]
    assert path not in json.dumps(sad["manifest"])


def test_module_level_python_code_is_chunked() -> None:
    src = (
        b"MAX_OCCLUSION_KPA = 120\n"
        b"SAFETY_STATES = ('IDLE', 'LATCHED')\n\n"
        b"def check_limit(value: int) -> bool:\n"
        b"    return value <= MAX_OCCLUSION_KPA\n"
    )
    unpacked, _ = unpack(tarball({"kestrel/limits.py": src}), mapping(), [])
    built = build_knowledge(
        REPO, "https://github.com", SHA, "main", unpacked, [], [], mapping(), AT
    )
    texts = [c["text"] for c in built["chunks"] if c["artifact"].endswith("/kestrel/limits.py")]
    assert any("SAFETY_STATES" in t for t in texts)
    assert any("def check_limit" in t for t in texts)


def test_commit_naming_multiple_requirements_feeds_all_of_them(tmp_path) -> None:
    graph, path = indexed(tmp_path)
    # COMMIT:kestrel-dev/pump@c1aaaaa implements both SRS-012 and SRS-013 (via AB#1012, AB#1013).
    # Create a dedicated code file linked ONLY via a commit naming both SRS-021 and SRS-030.
    req1 = next(a for a in graph["artifacts"] if a["id"] == "SRS-021")
    req2 = next(a for a in graph["artifacts"] if a["id"] == "SRS-030")
    code = next(a for a in graph["artifacts"] if a["type"] == "code_file")
    commit_art = {
        "id": "COMMIT:kestrel-dev/pump@deadbee",
        "type": "code_change",
        "title": "Address AB#1021 and AB#1030",
        "body": "AB#1021 AB#1030",
        "attributes": {"repo": REPO, "kind": "commit", "sha": "deadbee" + "0" * 33},
        "source": {
            "system": "git",
            "url": "https://github.com/kestrel-dev/pump/commit/deadbee",
            "native_id": "kestrel-dev/pump@deadbee",
            "revision": "deadbee",
            "retrieved_at": AT,
        },
    }
    mini = validate_graph(
        {
            "artifacts": [req1, req2, code, commit_art],
            "links": [
                {
                    "src": commit_art["id"],
                    "dst": req1["id"],
                    "type": "implements",
                    "origin": "explicit",
                    "evidence": "commit",
                },
                {
                    "src": commit_art["id"],
                    "dst": req2["id"],
                    "type": "implements",
                    "origin": "explicit",
                    "evidence": "commit",
                },
                {
                    "src": commit_art["id"],
                    "dst": code["id"],
                    "type": "changes",
                    "origin": "explicit",
                    "evidence": "changed",
                },
            ],
        }
    )
    sec = {
        "id": "s",
        "title": "Nothing matching title",
        "knowledge": {"code": True, "max_chunks": 4},
    }
    for req in (req1, req2):
        found = knowledge_evidence(sec, {"facts": {}, "evidence": [req]}, mini, path)
        assert any(
            a["id"] == code["id"] and a["attributes"]["context"] == f"linked to {req['id']}"
            for a in found
        )


def test_unknown_ids_in_open_pull_requests_are_reported() -> None:
    open_pr = {
        "number": 99,
        "title": "Draft fix for AB#99999",
        "body": "",
        "head": "fix/ab-99999",
        "state": "open",
        "url": "https://github.com/kestrel-dev/pump/pull/99",
        "revision": "abc1234",
        "files": [],
    }
    built = build_knowledge(
        REPO, "https://github.com", SHA, "main", {}, [], [open_pr], mapping(), AT
    )
    resolved = resolve_links(built, REQUIREMENTS)
    assert any(
        u["token"] == "AB#99999" and u["src"] == "PR:kestrel-dev/pump#99"
        for u in resolved["unknown"]
    )


def test_pages_reports_capped_only_when_more_than_cap_exist() -> None:
    import respx

    from dhf.ingest.github import GitHubReader

    reader = GitHubReader("https://api.github.com", "github_pat_ABCDEFGH1234")
    try:
        with respx.mock() as wire:
            wire.get(
                "https://api.github.com/items", params={"per_page": "100", "page": "1"}
            ).respond(200, json=[{"id": i} for i in range(100)])
            wire.get(
                "https://api.github.com/items", params={"per_page": "100", "page": "2"}
            ).respond(200, json=[])
            exact, capped = reader.pages("/items", {}, 100)
            assert len(exact) == 100 and capped is False
        with respx.mock() as wire:
            wire.get(
                "https://api.github.com/items", params={"per_page": "100", "page": "1"}
            ).respond(200, json=[{"id": i} for i in range(100)])
            wire.get(
                "https://api.github.com/items", params={"per_page": "100", "page": "2"}
            ).respond(200, json=[{"id": 100}])
            over, capped = reader.pages("/items", {}, 100)
            assert len(over) == 100 and capped is True
    finally:
        reader.close()
