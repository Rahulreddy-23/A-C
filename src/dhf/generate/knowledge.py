"""Repository code as cited AI context (ADR-053).

A section opts in with `knowledge: {code: true, max_chunks: 8}`. Code linked to the pack's
requirements comes first, then search matches; each item is the pinned code_file (or doc)
artifact from the graph, so a claim cites a file the validator and the graph both know.
Only the chunk text goes to the model; the index location never does."""

import re
import sqlite3
from contextlib import closing
from pathlib import Path

KNOWLEDGE_PARAM = "knowledge_db"
WORD = re.compile(r"[A-Za-z][A-Za-z0-9]{2,}")
MAX_TERMS = 30


def knowledge_evidence(section: dict, pack: dict, graph: dict, db_path: str) -> list[dict]:
    config = section.get("knowledge") or {}
    if not config.get("code"):
        return []
    limit = int(config.get("max_chunks", 8))
    nodes = {a["id"]: a for a in graph["artifacts"]}
    subjects = {a["id"] for a in pack["evidence"]}
    # Requirements one link away (a unit's or component's requirements) count as subjects too.
    subjects |= {
        peer
        for e in graph["links"]
        for here, peer in ((e["src"], e["dst"]), (e["dst"], e["src"]))
        if here in subjects and nodes.get(peer, {}).get("type", "").endswith(("_req", "_need"))
    }
    linked: dict[str, str] = {}
    changed = {e["src"]: e["dst"] for e in graph["links"] if e["type"] == "implements"}
    for e in graph["links"]:
        if e["type"] == "implements" and e["dst"] in subjects:
            if nodes.get(e["src"], {}).get("type") == "code_file":
                linked.setdefault(e["src"], e["dst"])
        if e["type"] == "changes" and changed.get(e["src"]) in subjects:
            linked.setdefault(e["dst"], changed[e["src"]])
    terms = list(
        dict.fromkeys(
            word.lower()
            for text in (section.get("title", ""), *(a["title"] for a in pack["evidence"]))
            for word in WORD.findall(text)
        )
    )[:MAX_TERMS]
    picked: dict[str, list[tuple[str, str]]] = {}
    context: dict[str, str] = {}
    used = 0
    reserved = max(1, limit // 4) if limit > 1 else 0  # room for search matches
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"  # percent-encodes '#' and spaces
    with closing(sqlite3.connect(uri, uri=True)) as db:
        for artifact, requirement in sorted(linked.items()):
            for lines, text in db.execute(
                "SELECT lines, text FROM chunks WHERE artifact=? ORDER BY rowid", (artifact,)
            ):
                if used >= limit - reserved:
                    break
                picked.setdefault(artifact, []).append((lines, text))
                context[artifact] = f"linked to {requirement}"
                used += 1
        if terms and used < limit:
            match = " OR ".join(f'"{term}"' for term in terms)
            for artifact, lines, text in db.execute(
                "SELECT artifact, lines, text FROM chunks WHERE chunks MATCH ? "
                "ORDER BY bm25(chunks) LIMIT ?",
                (match, limit * 4),
            ):
                if used >= limit:
                    break
                if (
                    artifact not in nodes
                    or artifact in subjects
                    or (lines, text) in picked.get(artifact, [])
                ):
                    continue
                picked.setdefault(artifact, []).append((lines, text))
                context.setdefault(artifact, "search match")
                used += 1
    return [
        {
            **nodes[artifact],
            "body": "\n\n".join(f"Lines {lines}:\n{text}" for lines, text in chunks),
            "attributes": {**nodes[artifact]["attributes"], "context": context[artifact]},
        }
        for artifact, chunks in picked.items()
    ]
