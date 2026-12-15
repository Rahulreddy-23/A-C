"""Specification-driven document orchestration around pure JSON pipeline steps."""

import hashlib
import json
import re
import subprocess
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import ValidationError

from dhf.config import setting
from dhf.generate.knowledge import KNOWLEDGE_PARAM, knowledge_evidence
from dhf.generate.validator import ID_PATTERN, validate_claims
from dhf.graph.queries import fingerprint, prompt_pack, query
from dhf.llm import LLM, BudgetExceeded, canonical
from dhf.llm.errors import DraftingUnavailable
from dhf.llm.tokens import estimate_tokens
from dhf.models import strict_output_schema


class EvidenceOverBudget(ValueError):
    """Only deterministic internal budget messages, never provider response text."""


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


RECORDED_TEMPLATE = re.compile(r"specs/documents/(?:[a-z0-9_-]+/)?([a-z0-9_]+)\.yaml")


def template_path(doc: str, template: str | None = None) -> Path:
    """Recorded template (regeneration), else the DHF_TEMPLATE_SET variant, else the default."""
    if not doc.replace("_", "").isalnum():
        raise ValueError("Invalid document ID")
    if template:
        match = RECORDED_TEMPLATE.fullmatch(template)
        if not match or match[1] != doc:
            raise ValueError("Invalid recorded template")
        return Path(template)
    chosen = setting("DHF_TEMPLATE_SET", "").strip()
    if chosen and not re.fullmatch(r"[a-z0-9_-]+", chosen):
        raise ValueError("Invalid template set")
    variant = Path("specs/documents", chosen, f"{doc}.yaml")
    return variant if chosen and variant.exists() else Path("specs/documents", f"{doc}.yaml")


PRESENTATION = {"id", "title", "heading_level", "group_title"}


def overlay(layout: dict, base: dict) -> dict:
    """A template set re-presents a base spec: base sections are referenced by ID and may
    change only presentation, so queries, prompts and validators stay identical by
    construction; sections the base lacks must be human-authored."""
    if layout["extends"] != base["id"]:
        raise ValueError("A template set must extend the same document")
    shared = {s["id"]: s for s in base["sections"]}
    sections = []
    for entry in layout["sections"]:
        if entry["id"] in shared:
            if set(entry) - PRESENTATION:
                raise ValueError(f"Template set may only re-present section {entry['id']}")
            sections.append({**shared[entry["id"]], **entry})
        elif entry.get("mode") == "human":
            sections.append(entry)
        else:
            raise ValueError(f"Section {entry['id']} is neither in {base['id']} nor human")
    extra = {k: v for k, v in layout.items() if k not in ("extends", "sections")}
    return {**base, **extra, "sections": sections}


def template_digest(template: str | Path) -> str:
    """Hash of everything a template's sections come from (an overlay plus its base)."""
    text = Path(template).read_text(encoding="utf-8")
    base = yaml.safe_load(text).get("extends")
    return (
        sha(text)
        if not base
        else sha(Path("specs/documents", f"{base}.yaml").read_text(encoding="utf-8") + text)
    )


def load_spec(doc: str, template: str | None = None) -> dict:
    spec = yaml.safe_load(template_path(doc, template).read_text(encoding="utf-8"))
    if "extends" in spec:
        spec = overlay(
            spec, yaml.safe_load(Path("specs/documents", f"{doc}.yaml").read_text(encoding="utf-8"))
        )
    if spec["id"] != doc or len({s["id"] for s in spec["sections"]}) != len(spec["sections"]):
        raise ValueError("Invalid or duplicate spec identifiers")
    return spec


def manifest_template(manifest: dict) -> str:
    """The template a document was generated from; manifests that predate template sets
    recorded no path and always used the default spec."""
    return manifest["template_spec"].get("path") or f"specs/documents/{manifest['doc_id']}.yaml"


def require_synthetic(graph: dict, llm: LLM) -> None:
    """External providers draft only from fully synthetic evidence. Facts derive from the
    whole graph, so a pack with no evidence items must not slip past the per-item check."""
    llm.require_evidence_access(graph["artifacts"])


def load_prompt(reference: str) -> dict:
    id, version = reference.rsplit("@", 1)
    raw = Path("specs/prompts/" + id + ".md").read_text(encoding="utf-8")
    _, head, body = raw.split("---", 2)
    meta = yaml.safe_load(head)
    if (
        meta["id"] != id
        or str(meta["version"]) != version
        or meta["output_schema"] not in ("claims.v1", "claims.v2", "support.v1", "edits.v1")
    ):
        raise ValueError("Prompt contract mismatch")
    return {**meta, "body": body.strip(), "sha256": sha(raw)}


def expand_sections(spec: dict, graph: dict) -> list[dict]:
    """Pure expansion of data-defined repeated component/unit sections."""
    sections = []
    pending = list(spec["sections"])
    while pending:
        first = pending.pop(0)
        if "repeat" not in first:
            sections.append(first)
            continue
        group = [first]
        while pending and pending[0].get("repeat") == first["repeat"]:
            group.append(pending.pop(0))
        classes = {
            a["id"]: a["attributes"].get("safety_class")
            for a in graph["artifacts"]
            if a["type"] == "component"
        }

        def safety_class(item: dict, classes: dict = classes) -> str | None:
            # A unit's own recorded class wins over its component's.
            own = item["attributes"].get("safety_class")
            return own or classes.get(item["attributes"].get("component"))

        if first.get("repeat_class"):
            # A safety-class filter fails closed: an unknown class must never drop an item
            # from a safety analysis without anyone noticing.
            unknown = sorted(
                a["id"]
                for a in graph["artifacts"]
                if a["type"] == first["repeat"] and safety_class(a) is None
            )
            if unknown:
                raise ValueError(
                    f"{spec['id']} needs a recorded safety class for every {first['repeat']}; "
                    "none is recorded for "
                    + ", ".join(unknown[:10])
                    + (" …" if unknown[10:] else "")
                    + ". Record each class in the design evidence, or add a safety"
                    " classification CSV with Item and Safety class columns."
                )
        for artifact in sorted(graph["artifacts"], key=lambda a: a["id"]):
            if artifact["type"] == first["repeat"] and (
                not first.get("repeat_class") or safety_class(artifact) == first["repeat_class"]
            ):
                for group_index, section in enumerate(group):
                    sections.append(
                        {
                            **section,
                            "id": section["id"] + "." + artifact["id"],
                            "title": section["title"],
                            "heading_level": section.get("heading_level", 3),
                            "group_title": artifact["id"] + ": " + artifact["title"]
                            if group_index == 0
                            else None,
                            "entity": artifact["id"],
                        }
                    )
    return sections


def partition_pack(pack: dict, budget: int) -> list[dict]:
    """Token-estimated evidence bound; never silently discard evidence."""
    groups = []
    current = {"facts": pack["facts"], "evidence": []}
    if estimate_tokens(canonical(current)) > budget:
        raise EvidenceOverBudget("Section facts exceed prompt budget; split the named query")
    nodes = {a["id"]: a for a in pack["evidence"]}

    def context(a: dict) -> list[dict]:
        selected = {a["id"]: a}
        pending = [a]
        while pending:
            item = pending.pop()
            for ref in ID_PATTERN.findall(item.get("body", "")):
                ref = ref.rstrip(".")
                if ref in nodes and ref not in selected:
                    selected[ref] = nodes[ref]
                    pending.append(nodes[ref])
        return list(selected.values())

    seen = set()
    for a in pack["evidence"]:
        if a["id"] in seen:
            continue
        expanded = {item["id"]: item for item in [*current["evidence"], *context(a)]}
        candidate = {"facts": pack["facts"], "evidence": list(expanded.values())}
        if estimate_tokens(canonical(candidate)) > budget:
            if not current["evidence"]:
                raise EvidenceOverBudget(
                    "Single artifact and context exceed prompt budget; split by unit"
                )
            groups.append(current)
            current = {"facts": pack["facts"], "evidence": context(a)}
            if estimate_tokens(canonical(current)) > budget:
                raise EvidenceOverBudget("Single artifact and context exceed prompt budget")
        else:
            current = candidate
        seen.update(item["id"] for item in current["evidence"])
    if current["evidence"] or not groups:
        groups.append(current)
    return groups


def reduce_synthesis(model_pack: dict, source_pack: dict, budget: int) -> tuple[dict, dict]:
    """Deterministic context reduction; adverse outcomes and defects retain priority."""

    def token_size(value: dict) -> int:
        # Also bound ordinary JSON transports that insert whitespace/escape Unicode.
        return max(estimate_tokens(canonical(value)), estimate_tokens(json.dumps(value)))

    if token_size(model_pack) <= budget:
        return model_pack, {"reduced": False}
    sources = {a["id"]: a for a in source_pack["evidence"]}
    priority = [
        a
        for a in model_pack["evidence"]
        if sources[a["id"]]["type"] in ("defect", "review")
        or (
            sources[a["id"]]["type"] == "test_result"
            and sources[a["id"]]["attributes"].get("outcome") in ("Failed", "Blocked")
        )
    ]
    if not priority:
        priority = model_pack["evidence"]
    required = {id.rstrip(".") for id in ID_PATTERN.findall(canonical(model_pack["facts"]))}
    compact = [
        {
            "id": a["id"],
            "title": a["title"],
            "revision": a["revision"],
            "body": "",
            "attributes": a["attributes"],
            "properties": {},
            "compact_context": True,
        }
        for a in model_pack["evidence"]
        if a["id"] in required and a["id"] not in {p["id"] for p in priority}
    ]
    priority += compact
    priority_ids = {a["id"] for a in priority}
    omitted = [a for a in model_pack["evidence"] if a["id"] not in priority_ids]
    facts = {
        **model_pack["facts"],
        "summarized_context_counts": dict(Counter(sources[a["id"]]["type"] for a in omitted)),
    }
    reduced = {"facts": facts, "evidence": priority}
    audit = {
        "reduced": True,
        "omitted_context_ids": [a["id"] for a in omitted],
        "original_tokens": token_size(model_pack),
        "excerpted_ids": [],
        "compact_context_ids": [a["id"] for a in compact],
        "injected_facts": facts,
    }
    # Preserve full narratives in the manifest; compact only the provider view.
    for limit in (512, 256, 128, 0):
        if token_size(reduced) <= budget:
            break
        reduced = {
            "facts": facts,
            "evidence": [
                {
                    "id": a["id"],
                    "title": a["title"],
                    "revision": a["revision"],
                    "body": a["body"][:limit],
                    **({"body_excerpt": True} if limit else {}),
                    "attributes": a["attributes"],
                    "properties": {
                        k: v
                        for k, v in a["properties"].items()
                        if k
                        in (
                            "Status",
                            "Severity",
                            "Outcome",
                            "Test case",
                            "Run",
                            "Listed as residual anomaly",
                        )
                    },
                }
                for a in priority
            ],
        }
        audit["excerpted_ids"] = [a["id"] for a in priority]
    audit["reduced_tokens"] = token_size(reduced)
    if audit["reduced_tokens"] > budget:
        raise EvidenceOverBudget(
            "Critical evidence and gap facts exceed the synthesis token budget"
        )
    return reduced, audit


def render_section(section: dict, pack: dict, claims: list[dict]) -> str:
    env = Environment(
        loader=FileSystemLoader("specs/templates"),
        undefined=StrictUndefined,
        autoescape=False,
        keep_trailing_newline=True,
    )

    nodes = {a["id"]: a for a in pack["evidence"]}

    def rev(value: str) -> str:
        return value[:8] if len(value) > 12 else value

    def cell(value: object) -> str:
        if isinstance(value, list):
            return "<br>".join(cell(v) for v in value) or "—"
        if isinstance(value, dict):
            return "; ".join(f"{k.replace('_', ' ')}: {cell(v)}" for k, v in value.items())
        text = str(value).replace("|", "\\|").replace("\n", "<br>")

        def link(match):
            id = match[0].rstrip(".")
            if id not in nodes:
                return match[0]
            a = nodes[id]
            label = id + (
                "@" + rev(a["source"]["revision"]) if a["source"]["system"] == "git" else ""
            )
            return f"[{label}]({a['source']['url']})" + match[0][len(id) :]

        return ID_PATTERN.sub(link, text)

    env.filters["revision"] = rev
    env.filters["cell"] = cell
    env.filters["claim_key"] = lambda c: sha(canonical(c))[:16]
    return env.get_template("section.md.j2").render(
        section=section,
        facts=pack["facts"],
        claims=claims,
        evidence={a["id"]: a for a in pack["evidence"]},
    )


def finish_section(
    section: dict,
    pack: dict,
    validated: list[dict],
    prompts: list[dict],
    failure: dict | None = None,
) -> dict:
    claims = list({canonical(c): c for response in validated for c in response["claims"]}.values())
    validation = {
        kind: [event for response in validated for event in response["validation"][kind]]
        for kind in ("rejected", "downgraded", "coerced", "normalized")
    }
    if section["mode"] == "ai":
        # Each chunk is validated against exactly its injected facts and evidence.
        # Enforce the global cap without revalidating against unreduced query facts.
        limit = section.get("max_claims", 6)
        validation["rejected"].extend(
            {"claim_index": index, "reason": "max_claims"} for index in range(limit, len(claims))
        )
        claims = claims[:limit]
    ids = (
        {a["id"] for a in pack["evidence"]}
        if section["mode"] == "deterministic" or section.get("columns")
        else {id for c in claims for id in c["citations"]}
    )
    rendered = render_section(
        {**section, **({"ai_unavailable": failure} if failure else {})}, pack, claims
    )
    counts = Counter(c["kind"] for c in claims)
    asked = {canonical(q): q for r in validated for q in r.get("questions", [])}
    return {
        **({"questions": list(asked.values())[:3]} if asked else {}),
        "id": section["id"],
        "title": section["title"],
        "mode": section["mode"],
        "query": section.get("query"),
        "entity": section.get("entity"),
        "query_fingerprint": fingerprint(pack),
        "facts": pack["facts"],
        "status": "ai_unavailable"
        if failure
        else ("human_input_required" if section["mode"] == "human" else "draft"),
        "ai_unavailable": failure,
        "cited_revisions": {
            a["id"]: a["source"]["revision"] for a in pack["evidence"] if a["id"] in ids
        },
        "claim_counts": {k: counts[k] for k in ("sourced", "inferred", "suggested")},
        "claims": claims,
        "validation": validation,
        "prompts": prompts,
        "markdown": rendered,
        "sha256": sha(rendered),
        "standard_refs": section.get("standard_refs", []),
    }


def section_pack(section: dict, graph: dict, params: dict) -> dict:
    if section["mode"] == "human":
        return {"facts": {}, "evidence": []}
    index = params.get(KNOWLEDGE_PARAM)
    params = {k: v for k, v in params.items() if k != KNOWLEDGE_PARAM}
    pack = query(
        graph,
        section["query"],
        {
            **params,
            **section.get("query_params", {}),
            **({"entity": section["entity"]} if "entity" in section else {}),
        },
    )
    if index and section["mode"] == "ai":  # opted-in sections also get repository code
        known = {a["id"] for a in pack["evidence"]}
        found = knowledge_evidence(section, pack, graph, index)
        pack = {
            **pack,
            "evidence": [*pack["evidence"], *(a for a in found if a["id"] not in known)],
        }
    answers = [
        a
        for a in graph["artifacts"]
        if a["type"] == "review" and a["attributes"].get("answers_section") == section["id"]
    ]
    if answers:
        from dhf.models.values import fact_numbers

        answered_ids = {a["id"] for a in answers}
        nums = set(pack["facts"].get("source_numbers", [])) | fact_numbers(
            [{"body": a["body"], "attributes": a["attributes"]} for a in answers]
        )
        pack = {
            **pack,
            "facts": {**pack["facts"], "source_numbers": sorted(nums)},
            "evidence": [*answers, *(a for a in pack["evidence"] if a["id"] not in answered_ids)],
        }
    return pack


def fit_code_context(model_pack: dict, pack: dict, budget: int) -> dict:
    """Repository code (ADR-053) only fills the room the section's own evidence leaves, so it
    never truncates or splits the evidence the section is about."""
    extra = {a["id"] for a in pack["evidence"] if a["attributes"].get("context")}
    if not extra:
        return model_pack
    own = [a for a in model_pack["evidence"] if a["id"] not in extra]
    kept: list[dict] = []
    for item in (a for a in model_pack["evidence"] if a["id"] in extra):
        trial = {**model_pack, "evidence": [*own, *kept, item]}
        if max(estimate_tokens(canonical(trial)), estimate_tokens(json.dumps(trial))) <= budget:
            kept.append(item)  # a later, smaller item may still fit after a large one
    return {**model_pack, "evidence": [*own, *kept]}


def prepare_ai(section: dict, pack: dict) -> tuple[dict, list[dict], dict]:
    """Pure section plan shared by generation, preview and folder batching."""
    prompt = load_prompt(section["prompt"])
    budget = (
        prompt["max_input_tokens"]
        - estimate_tokens(prompt["body"] + canonical(strict_output_schema(prompt["output_schema"])))
        - 512
    )
    reduction = {"reduced": False}
    model_pack = fit_code_context(prompt_pack(pack), pack, budget)
    if section.get("synthesis"):
        model_pack, reduction = reduce_synthesis(model_pack, pack, budget)
        chunks = [model_pack]
    else:
        chunks = partition_pack(model_pack, budget)
    for chunk in chunks:
        chunk["max_claims"] = section.get("max_claims", 6)
        chunk["section_title"] = section.get("title", "")
        chunk["preferred_kind"] = (
            "suggested" if section["allowed_kinds"] == ["suggested"] else "sourced"
        )
    return prompt, chunks, reduction


def generate_section(section: dict, graph: dict, params: dict, llm: LLM) -> dict:
    if section["mode"] == "ai":
        require_synthetic(graph, llm)
    pack = section_pack(section, graph, params)
    responses = []
    prompts = []
    tier = section.get("model_tier", "default")
    answered: list[str] = []
    model = {"provider": llm.provider, "name": llm.model_for(tier), "tier": tier}
    if section["mode"] == "ai" and llm.real_data_approval:
        model["real_data_approval"] = llm.real_data_approval
    if section["mode"] == "ai":
        prompt = load_prompt(section["prompt"])
        prompts = [{k: prompt[k] for k in ("id", "version", "sha256")}]
        try:
            prompt, chunks, reduction = prepare_ai(section, pack)
            for chunk in chunks:
                raw = llm.generate(
                    prompt["id"],
                    prompt["version"],
                    prompt["body"],
                    chunk,
                    prompt["max_output_tokens"],
                    model_tier=tier,
                    output_schema=prompt["output_schema"],
                )
                if llm.provider == "copilot" and llm.last_model:
                    # Fusion may answer each chunk with a different model: record them all.
                    answered.append(llm.last_model)
                    model["name"] = " + ".join(dict.fromkeys(answered))
                chunk_ids = {a["id"] for a in chunk["evidence"]}
                validation_pack = {
                    "facts": chunk["facts"],
                    "evidence": [a for a in pack["evidence"] if a["id"] in chunk_ids],
                }
                responses.append(validate_claims(raw, validation_pack, section["allowed_kinds"]))
        except DraftingUnavailable as exc:
            return {**finish_section(section, pack, [], prompts, exc.details), "model": model}
        except (BudgetExceeded, ValidationError, json.JSONDecodeError, ValueError) as exc:
            reason = (
                "budget_exceeded"
                if isinstance(exc, BudgetExceeded)
                else (
                    "evidence_over_budget"
                    if isinstance(exc, EvidenceOverBudget)
                    else "invalid_output"
                )
            )
            failure = DraftingUnavailable(reason, llm.provider, error_type=type(exc).__name__)
            failure.details["internal_message"] = (
                str(exc)
                if isinstance(exc, (BudgetExceeded, EvidenceOverBudget))
                else "Generated output failed local parsing or validation"
            )
            return {**finish_section(section, pack, [], prompts, failure.details), "model": model}
    result = {**finish_section(section, pack, responses, prompts), "model": model}
    if section["mode"] == "ai":
        result["evidence_reduction"] = reduction
    return result


def assemble(spec: dict, graph: dict, params: dict, sections: list[dict], context: dict) -> dict:
    text = "# " + spec["title"] + "\n\n" + "\n".join(s["markdown"] for s in sections)
    validation = {
        k: [{"section": s["id"], **e} for s in sections for e in s["validation"][k]]
        for k in ("rejected", "downgraded", "coerced", "normalized")
    }
    prompts = {p["id"]: p for s in sections for p in s["prompts"]}
    manifest = {
        "doc_id": spec["id"],
        "doc_version": context["doc_version"],
        "generated_at": context["generated_at"],
        "generator_version": context["generator_version"],
        "template_spec": {
            "id": spec["id"],
            "version": spec["spec_version"],
            "sha256": context["template_sha256"],
            "path": context["template"],
        },
        "prompts": list(prompts.values()),
        "model": context["model"],
        "llm_cost_usd": context["llm_cost_usd"],
        **({"copilot_credits": context["copilot_credits"]} if "copilot_credits" in context else {}),
        "source_snapshot": [
            {
                "artifact_id": a["id"],
                **{k: a["source"][k] for k in ("system", "native_id", "revision")},
                "content_hash": a["content_hash"],
            }
            for a in graph["artifacts"]
        ],
        "params": {k: v for k, v in params.items() if k != KNOWLEDGE_PARAM},  # no local path
        "sections": sections,
        "component_set": sorted(
            {
                a["id"]
                for a in graph["artifacts"]
                if a["type"] == "component"
                and any(a["id"] in s["cited_revisions"] for s in sections)
            }
        ),
        "component_names": {
            a["id"]: a["title"]
            for a in graph["artifacts"]
            if a["type"] == "component" and any(a["id"] in s["cited_revisions"] for s in sections)
        },
        "validation": validation,
        "document_sha256": sha(text),
        "review": {"pr_url": None, "reviewers": [], "status": "draft"},
        "telemetry": context["telemetry"],
    }
    return {"markdown": text, "manifest": manifest}


def generate_document(
    doc: str,
    graph: dict,
    params: dict,
    provider: str = "mock",
    out: Path = Path("out/documents"),
    llm: LLM | None = None,
) -> dict:
    template = template_path(doc).as_posix()
    spec = load_spec(doc, template)
    for key, definition in spec.get("params", {}).items():
        if definition.get("required") and not params.get(key):
            raise ValueError("Missing required parameter: " + key)
    llm = llm or LLM(provider)
    require_synthetic(graph, llm)  # before any folder hand-off writes request files
    start = time.monotonic()
    initial_cost, initial_hits, initial_calls = llm.run_spend, llm.hits, llm.calls
    expanded = expand_sections(spec, graph)
    sections = [generate_section(section, graph, params, llm) for section in expanded]
    version = (
        subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, encoding="utf-8"
        ).stdout.strip()
        or "uncommitted"
    )
    context = {
        "doc_version": 1,
        "generated_at": datetime.now(UTC).isoformat(),
        "generator_version": version,
        "template": template,
        "template_sha256": template_digest(template),
        "model": {
            "provider": llm.provider,
            "name": llm.model,  # sections record the models that answered
            **({"real_data_approval": llm.real_data_approval} if llm.real_data_approval else {}),
        },
        "llm_cost_usd": 0 if llm.provider == "copilot" else llm.run_spend - initial_cost,
        **({"copilot_credits": llm.run_spend - initial_cost} if llm.provider == "copilot" else {}),
        "telemetry": {
            "seconds": time.monotonic() - start,
            "cache_hits": llm.hits - initial_hits,
            "calls": llm.calls - initial_calls,
        },
    }
    result = assemble(spec, graph, params, sections, context)
    if doc == "sfmea":
        from dhf.graph.reviews import risk_gaps

        result["manifest"]["risk_gaps"] = risk_gaps(
            graph, [c for s in sections for c in s["claims"]]
        )
    out.mkdir(parents=True, exist_ok=True)
    from dhf.render.diagram import write_diagrams

    result["manifest"]["diagrams"] = write_diagrams(doc, sections, out)
    from dhf.render import render_docx

    result["manifest"]["docx"] = render_docx(
        result["markdown"], out / (doc + ".docx"), timestamp=context["generated_at"]
    )
    result["manifest"]["docx"]["sha256"] = hashlib.sha256(
        (out / (doc + ".docx")).read_bytes()
    ).hexdigest()
    (out / (doc + ".md")).write_text(result["markdown"], encoding="utf-8", newline="\n")
    (out / (doc + ".manifest.json")).write_text(
        json.dumps(result["manifest"], indent=2), encoding="utf-8", newline="\n"
    )
    return result
