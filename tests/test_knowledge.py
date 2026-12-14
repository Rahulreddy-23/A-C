"""GitHub knowledge base: code_file evidence, explicit located links, search chunks."""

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
