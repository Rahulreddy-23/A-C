"""GitHub knowledge base: repository files, commits and pull requests as cited evidence.

Pure functions (ADR-053). `unpack` reads a repository tarball in memory, `build_knowledge`
turns its files, commits and pull requests into pinned artifacts, located references and
search chunks, and `resolve_links` keeps only references that name a requirement of the
project. Nothing here guesses a link: an ID counts only where a person wrote it."""

import ast
import bisect
import fnmatch
import hashlib
import io
import re
import tarfile
import tokenize
from collections import Counter
from pathlib import PurePosixPath

URL = re.compile(r"(?:https?://|www\.)\S+")
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
MAX_BODY = 6000
MAX_CHUNK = 6000
# Search chunks live in their own SQLite FTS5 file beside the workspace, not in the evidence.
INDEX = """CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(
    chunk_id UNINDEXED, artifact UNINDEXED, repo UNINDEXED, lines UNINDEXED, text,
    tokenize='porter unicode61')"""


def mentions(text: str | None, pattern: re.Pattern) -> list[str]:
    """Azure Boards references (AB#<n>) in a commit or PR text; links are removed first."""
    return list(dict.fromkeys(f"AB#{n}" for n in pattern.findall(URL.sub(" ", text or ""))))


def blob_sha(raw: bytes) -> str:
    """Git's blob object ID, so a file's revision matches `git hash-object`."""
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw, usedforsecurity=False).hexdigest()


def kind_of(path: str, mapping: dict) -> str | None:
    """'code' for a mapped source language, 'doc' for Markdown under a doc glob, else None."""
    if PurePosixPath(path).suffix.lower() in mapping["languages"]:
        return "code"
    # shortcut: "**/" folds to "*" for fnmatch (whose * crosses folders); enough for doc globs.
    if path.lower().endswith(".md") and any(
        fnmatch.fnmatch(path, glob.replace("**/", "*")) for glob in mapping["doc_globs"]
    ):
        return "doc"
    return None


def unpack(data: bytes, mapping: dict, include: list[str]) -> tuple[dict, dict[str, int]]:
    """Text files to read, keyed by path, and how many were skipped for each reason."""
    if len(data) > mapping["max_tarball_bytes"]:
        cap = mapping["max_tarball_bytes"] // 1_000_000
        raise ValueError(f"The repository archive is larger than the {cap} MB cap.")
    prefixes = [p.strip().strip("/") + "/" for p in include if p.strip().strip("/")]
    files: dict[str, dict] = {}
    skipped: Counter = Counter()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for member in tar:
            if not member.isfile() or "/" not in member.name:
                continue
            path = member.name.split("/", 1)[1]  # GitHub wraps everything in one folder
            if any(part in mapping["skip_dirs"] for part in path.split("/")[:-1]):
                skipped["skip_dir"] += 1
            elif prefixes and not any(path.startswith(p) for p in prefixes):
                skipped["not_included"] += 1
            elif kind_of(path, mapping) is None:
                skipped["not_source"] += 1
            elif member.size > mapping["max_file_bytes"]:
                skipped["too_large"] += 1
            else:
                raw = tar.extractfile(member).read()  # type: ignore[union-attr]
                if b"\0" in raw[:8000]:
                    skipped["binary"] += 1
                elif len(files) >= mapping["max_files"]:
                    skipped["max_files"] += 1
                else:
                    files[path] = {"text": raw.decode("utf-8", "replace"), "sha": blob_sha(raw)}
    return files, dict(skipped)


def python_parts(text: str) -> tuple[list[str], list[tuple[int, int]], list[tuple[int, str]]]:
    """Symbols and top-level spans from the AST, comments from the tokenizer (never strings)."""
    tree = ast.parse(text)
    symbols, spans = [], []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            symbols.append(node.name)
            start = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            spans.append((start, node.end_lineno or node.lineno))
            if isinstance(node, ast.ClassDef):
                symbols += [
                    f"{node.name}.{item.name}"
                    for item in node.body
                    if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef)
                ]
    comments = [
        (tok.start[0], tok.string)
        for tok in tokenize.generate_tokens(io.StringIO(text).readline)
        if tok.type == tokenize.COMMENT
    ]
    return symbols, spans, comments


def comments(text: str, language: dict) -> list[tuple[int, str]]:
    """(line, text) of every comment line, skipping string literals, for C-like languages."""
    opens = {b[0]: b[1] for b in language.get("block", [])}
    marks = language.get("line", [])
    quotes = language.get("strings", [])
    tokens = sorted([*opens, *marks, *quotes], key=len, reverse=True)
    if not tokens:
        return []
    start = re.compile("|".join(re.escape(t) for t in tokens))
    strings = {
        q: re.compile(
            rf"{re.escape(q)}(?:\\.|[^{re.escape(q)}\\{'' if q == '`' else chr(10)}])*"
            rf"{re.escape(q)}",
            re.S,
        )
        for q in quotes
    }
    newlines = [i for i, ch in enumerate(text) if ch == "\n"]
    found, i = [], 0
    while match := start.search(text, i):
        token, at = match.group(), match.start()
        line = bisect.bisect_right(newlines, at - 1) + 1
        if token in opens:
            end = text.find(opens[token], match.end())
            end = len(text) if end < 0 else end + len(opens[token])
            found += [(line + k, part) for k, part in enumerate(text[at:end].split("\n"))]
            i = end
        elif token in marks:
            end = text.find("\n", at)
            end = len(text) if end < 0 else end
            found.append((line, text[at:end]))
            i = end
        else:
            literal = strings[token].match(text, at)
            i = literal.end() if literal else at + 1
    return found


def anchor(heading: str) -> str:
    """GitHub's heading anchor: lower case, punctuation dropped, spaces to hyphens."""
    return re.sub(r"[^\w\- ]", "", heading.lower()).strip().replace(" ", "-") or "section"


def sections(text: str) -> list[dict]:
    """Markdown split at headings outside code fences: heading, anchor, line span, text."""
    lines = text.split("\n")
    found: list[dict] = []
    fence = False
    for number, line in enumerate(lines, 1):
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        heading = None if fence else HEADING.match(line)
        if heading or not found:
            title = heading.group(2).strip() if heading else ""
            found.append({"heading": title, "start": number, "lines": []})
        found[-1]["lines"].append(line)
    used: Counter = Counter()
    for section in found:
        section["end"] = section["start"] + len(section["lines"]) - 1
        section["text"] = "\n".join(section.pop("lines")).strip()
        base = anchor(section["heading"]) if section["heading"] else "top"
        used[base] += 1
        section["anchor"] = base if used[base] == 1 else f"{base}-{used[base] - 1}"
    return [s for s in found if s["text"]]


def chunk(artifact_id: str, repo: str, lines: list[str], start: int, end: int) -> dict:
    span = f"{start}-{end}"
    return {
        "id": f"{artifact_id}#L{span}",
        "artifact": artifact_id,
        "repo": repo,
        "lines": span,
        "text": "\n".join(lines[start - 1 : end])[:MAX_CHUNK],
    }


def code_file(
    repo: str, path: str, file: dict, mapping: dict, pinned: dict
) -> tuple[dict, list[dict], list[dict]]:
    """A code_file artifact, its keyword-introduced comment references, and its chunks."""
    text = file["text"]
    suffix = PurePosixPath(path).suffix.lower()
    language = mapping["languages"][suffix]
    lines = text.split("\n")
    id = f"CODE:{repo}/{path}"
    source, spans = "heuristic", []
    try:
        if suffix != ".py":
            raise SyntaxError
        symbols, spans, notes = python_parts(text)
        source = "ast"
    except (SyntaxError, ValueError, tokenize.TokenError):
        symbols = list(
            dict.fromkeys(
                m.group(1)
                for pattern in mapping["symbol_patterns"]
                for m in re.finditer(pattern, text, re.M)
            )
        )
        rules = {"line": ["#"], "strings": ['"', "'"]} if suffix == ".py" else language
        notes = comments(text, rules)
    keyword = re.compile(mapping["comment_keyword"])
    ids = re.compile(r"(?<![\w-])(?:" + "|".join(mapping["id_patterns"]) + r")\b")
    refs = [
        {"src": id, "token": token, "where": f"{path}:{number}: {note.strip()[:200]}"}
        for number, note in notes
        if (found := keyword.search(note))
        for token in dict.fromkeys(ids.findall(found.group("ids")))
    ]
    size = mapping["chunk_lines"]
    if spans:
        covered: list[tuple[int, int]] = []
        cursor = 1
        for a, b in sorted(spans):
            if cursor < a:
                for start in range(cursor, a, size):
                    covered.append((start, min(start + size - 1, a - 1)))
            covered.append((a, b))
            cursor = max(cursor, b + 1)
        if cursor <= len(lines):
            for start in range(cursor, len(lines) + 1, size):
                covered.append((start, min(start + size - 1, len(lines))))
        chunks = [chunk(id, repo, lines, a, b) for a, b in covered]
    else:
        chunks = [
            chunk(id, repo, lines, a, min(a + size - 1, len(lines)))
            for a in range(1, len(lines) + 1, size)
        ]
    shown = ", ".join(symbols[:40]) + (
        f" and {len(symbols) - 40} more" if len(symbols) > 40 else ""
    )
    artifact = {
        "id": id,
        "type": "code_file",
        "title": path,
        "body": f"{language['name']} file {path}, {len(lines)} lines."
        + (f" Defines {shown}." if symbols else ""),
        "attributes": {
            "repo": repo,
            "path": path,
            "language": language["name"],
            "symbols": symbols[:200],
            "symbols_source": source,
            "lines": len(lines),
        },
        "source": {
            **pinned["source"],
            "url": f"{pinned['web']}/blob/{pinned['commit']}/{path}",
            "native_id": path,
            "revision": file["sha"],
        },
    }
    return artifact, refs, [c for c in chunks if c["text"].strip()]


def doc_files(repo: str, path: str, file: dict, mapping: dict, pinned: dict) -> tuple[list, list]:
    """Markdown as cited evidence: an ADR file is one decision, other docs one per heading."""
    parts = sections(file["text"])
    lines = file["text"].split("\n")
    url = f"{pinned['web']}/blob/{pinned['commit']}/{path}"
    attributes = {
        "repo": repo,
        "path": path,
        "input_role": "repository",
    }
    source = {**pinned["source"], "revision": file["sha"]}
    if any(part.lower() in mapping["adr_dirs"] for part in path.split("/")[:-1]):
        id = f"DOC:{repo}/{path}"
        title = next((p["heading"] for p in parts if p["heading"]), PurePosixPath(path).stem)
        artifact = {
            "id": id,
            "type": "adr",
            "title": title,
            "body": file["text"].strip()[:MAX_BODY],
            "attributes": attributes,
            "source": {**source, "url": url, "native_id": path},
        }
        return [artifact], [chunk(id, repo, lines, p["start"], p["end"]) for p in parts]
    artifacts, chunks = [], []
    for part in parts:
        id = f"DOC:{repo}/{path}#{part['anchor']}"
        artifacts.append(
            {
                "id": id,
                "type": "document_section",
                "title": part["heading"] or PurePosixPath(path).name,
                "body": part["text"][:MAX_BODY],
                "attributes": {**attributes, "heading": part["heading"]},
                "source": {
                    **source,
                    "url": f"{url}#{part['anchor']}",
                    "native_id": f"{path}#{part['anchor']}",
                },
            }
        )
        chunks.append(chunk(id, repo, lines, part["start"], part["end"]))
    return artifacts, chunks


def build_knowledge(
    repo: str,
    web: str,
    sha: str,
    branch: str,
    files: dict,
    commits: list[dict],
    pulls: list[dict],
    mapping: dict,
    retrieved_at: str,
) -> dict:
    """Artifacts, located references, `changes` links, chunks and a report for one fetch."""
    pinned = {
        "commit": sha,
        "branch": branch,
        "web": f"{web.rstrip('/')}/{repo}",
        "source": {"system": "git", "retrieved_at": retrieved_at},
    }
    artifacts: list[dict] = []
    refs: list[dict] = []
    chunks: list[dict] = []
    for path, file in files.items():
        if kind_of(path, mapping) == "code":
            artifact, found, pieces = code_file(repo, path, file, mapping, pinned)
            artifacts.append(artifact)
            refs += found
        else:
            docs, pieces = doc_files(repo, path, file, mapping, pinned)
            artifacts += docs
        chunks += pieces
    code = {a["attributes"]["path"]: a["id"] for a in artifacts if a["type"] == "code_file"}
    ab = re.compile(mapping["ab_pattern"])
    changes: list[dict] = []
    referencing = 0

    # Every read commit and merged PR is a candidate: Azure DevOps may link one that names no
    # ID. resolve_links keeps only those that end up linked to a requirement.
    def change(id: str, title: str, body: str, item: dict, attributes: dict) -> None:
        artifacts.append(
            {
                "id": id,
                "type": "code_change",
                "title": title[:200],
                "body": body[:2000],
                "attributes": {"repo": repo, **attributes, "files": item["files"][:200]},
                "source": {
                    **pinned["source"],
                    "url": item["url"],
                    "native_id": id.split(":", 1)[1],
                    "revision": attributes.get("sha") or item.get("revision") or "1",
                },
            }
        )
        changes.extend(
            {
                "src": id,
                "dst": code[path],
                "type": "changes",
                "origin": "explicit",
                "confidence": None,
                "evidence": f"{path} changed in {id}",
            }
            for path in item["files"]
            if path in code
        )

    for commit in commits:
        title = commit["message"].split("\n", 1)[0]
        found = mentions(commit["message"], ab)
        referencing += bool(found)
        id = f"COMMIT:{repo}@{commit['sha'][:7]}"
        change(
            id,
            title,
            commit["message"],
            commit,
            {"kind": "commit", "sha": commit["sha"], "date": commit.get("date")},
        )
        refs += [{"src": id, "token": t, "where": f"commit message: {title[:200]}"} for t in found]
    for pull in pulls:
        found = [
            *((t, f"PR title: {pull['title'][:200]}") for t in mentions(pull["title"], ab)),
            *((t, "PR body") for t in mentions(pull.get("body"), ab)),
            *((t, f"branch name: {pull['head']}") for t in mentions(pull.get("head"), ab)),
        ]
        id = f"PR:{repo}#{pull['number']}"
        if pull["state"] == "merged":
            referencing += bool(found)
            change(
                id,
                pull["title"],
                pull.get("body") or "",
                pull,
                {"kind": "pull_request", "number": pull["number"], "state": "merged"},
            )
            refs += [{"src": id, "token": t, "where": where} for t, where in found]
        else:  # an open or abandoned PR proves nothing yet: report it, never link it
            refs += [
                {
                    "src": id,
                    "token": t,
                    "where": where,
                    "state": pull["state"],
                    "pr": pull["number"],
                    "url": pull["url"],
                }
                for t, where in found
            ]
    return {
        "artifacts": artifacts,
        "refs": refs,
        "links": changes,
        "chunks": chunks,
        "report": {
            "files_read": len(files),
            "code_files": len(code),
            "docs": sum(a["type"] in ("adr", "document_section") for a in artifacts),
            "commits": len(commits),
            "pulls": len(pulls),
            "code_changes": referencing,
            "chunks": len(chunks),
        },
    }


def resolve_links(knowledge: dict, requirements: list[dict], single_repo: bool = True) -> dict:
    """Keep references that name a project requirement; report the rest.

    A plain ID matches a requirement's artifact ID; AB#<n> matches an Azure DevOps work item
    number; a GitHub link recorded on the work item matches a commit SHA, or a PR number when
    the project reads one repository only (Azure DevOps names the repo by an internal ID).
    Commits and PRs that link nothing are dropped so they never show as orphans."""
    by_id = {r["id"]: r["id"] for r in requirements}
    by_number = {
        r["source"]["native_id"]: r["id"] for r in requirements if r["source"]["system"] == "ado"
    }
    links: dict[tuple[str, str], dict] = {}
    unknown: list[dict] = []
    not_merged: dict[tuple[int, str], dict] = {}
    for ref in knowledge["refs"]:
        token = ref["token"]
        target = by_number.get(token[3:]) if token.startswith("AB#") else by_id.get(token)
        if "state" in ref:
            if target:
                not_merged.setdefault(
                    (ref["pr"], target),
                    {
                        "pr": ref["pr"],
                        "state": ref["state"],
                        "url": ref["url"],
                        "requirement": target,
                        "token": token,
                        "where": ref["where"],
                    },
                )
        elif not target:
            unknown.append({"token": token, "src": ref["src"], "where": ref["where"]})
        else:
            links.setdefault(
                (ref["src"], target),
                {
                    "src": ref["src"],
                    "dst": target,
                    "type": "implements",
                    "origin": "explicit",
                    "confidence": None,
                    "evidence": ref["where"],
                },
            )
    changes = [a for a in knowledge["artifacts"] if a["type"] == "code_change"]
    targets = {
        "commit": {a["attributes"]["sha"]: a["id"] for a in changes if "sha" in a["attributes"]},
        "pull": {
            str(a["attributes"]["number"]): a["id"]
            for a in changes
            if single_repo and "number" in a["attributes"]
        },
    }
    for requirement in requirements:
        for link in requirement["attributes"].get("github_links", []):
            src = targets.get(link["kind"], {}).get(str(link["ref"]).lower())
            if src:
                links.setdefault(
                    (src, requirement["id"]),
                    {
                        "src": src,
                        "dst": requirement["id"],
                        "type": "implements",
                        "origin": "explicit",
                        "confidence": None,
                        "evidence": f"Azure DevOps link on {requirement['id']}",
                    },
                )
    linked = {src for src, _ in links}
    artifacts = [
        a for a in knowledge["artifacts"] if a["type"] != "code_change" or a["id"] in linked
    ]
    kept = {a["id"] for a in artifacts}
    return {
        "artifacts": artifacts,
        "links": [*links.values(), *(e for e in knowledge["links"] if e["src"] in kept)],
        "unknown": unknown,
        "not_merged": list(not_merged.values()),
    }
