"""Word tracked-change engine for existing .docx review mode (ADR-054).

Adapted from the reference application's `Redliner` (`doc-review-app/backend/app/redline.py`)
with credit to the original reference implementation. Writes genuine OOXML `w:ins` / `w:del`
revisions and Word comments, enables Track Changes, inspects unresolved revisions, accepts all
changes cleanly, and produces structured paragraph previews without raw HTML.
"""

import re
import shutil
import zipfile
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from docx.text.run import Run
from lxml import etree

DEFAULT_AUTHOR = "DHF Assistant (AI review)"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
STORY_RE = re.compile(r"^word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml$")
COMMENT_PARTS_RE = re.compile(r"^word/comments(Extended|Ids|Extensible)?\.xml$")


def _w(tag: str) -> str:
    return f"{{{W_NS}}}{tag}"


def heading_level(style_name: str) -> int:
    match = re.match(r"(?i)^heading\s*(\d+)", (style_name or "").strip())
    return int(match[1]) if match else 0


def _collapsed(text: str) -> tuple[str, list[int]]:
    """The text as document extraction reads it (each whitespace run, including no-break
    spaces, as one space) and the original offset of every character kept."""
    out: list[str] = []
    index: list[int] = []
    for i, ch in enumerate(text):
        if ch.isspace():
            if out and out[-1] == " ":
                continue
            ch = " "
        out.append(ch)
        index.append(i)
    return "".join(out), index


def _inside(el, tag: str, stop) -> bool:
    parent = el.getparent()
    while parent is not None and parent is not stop:
        if parent.tag == tag:
            return True
        parent = parent.getparent()
    return False


class Redliner:
    """Apply review findings to an existing .docx as genuine Word tracked changes and comments."""

    def __init__(self, src: str | Path, author: str = DEFAULT_AUTHOR, initials: str = "AI") -> None:
        self.doc = docx.Document(str(src))
        self.body = self.doc.element.body
        self.paras = list(self.doc.paragraphs)
        self.author = author
        self.initials = initials
        self.date = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        ids = [
            int(v)
            for v in (el.get(qn("w:id")) for el in self.body.iter(qn("w:ins"), qn("w:del")))
            if v and v.isdigit()
        ]
        self.rev_id = max(ids + [0]) + 1000
        self.style_names = {s.style_id: s.name or "" for s in self.doc.styles if s.style_id}

    def _mark(self, tag: str):
        el = OxmlElement(tag)
        el.set(qn("w:id"), str(self.rev_id))
        el.set(qn("w:author"), self.author)
        el.set(qn("w:date"), self.date)
        self.rev_id += 1
        return el

    @staticmethod
    def _run(text: str, rpr=None):
        r = OxmlElement("w:r")
        if rpr is not None:
            r.append(deepcopy(rpr))
        t = OxmlElement("w:t")
        t.set(XML_SPACE, "preserve")
        t.text = text
        r.append(t)
        return r

    def _clean_ppr(self, ppr):
        ppr = deepcopy(ppr)
        for tag in ("w:sectPr", "w:pPrChange"):
            for el in ppr.findall(qn(tag)):
                ppr.remove(el)
        rpr = ppr.find(qn("w:rPr"))
        if rpr is not None:
            for el in list(rpr):
                if el.tag in (qn("w:ins"), qn("w:del"), qn("w:rPrChange")):
                    rpr.remove(el)
        return ppr

    def _tracked_paragraph(self, text: str, ppr_template=None):
        p = OxmlElement("w:p")
        ppr = self._clean_ppr(ppr_template) if ppr_template is not None else OxmlElement("w:pPr")
        rpr = ppr.find(qn("w:rPr"))
        if rpr is None:
            rpr = OxmlElement("w:rPr")
            ppr.append(rpr)
        rpr.insert(0, self._mark("w:ins"))
        p.append(ppr)
        ins = self._mark("w:ins")
        r = self._run(text)
        ins.append(r)
        p.append(ins)
        return p, r

    def _add_comment(self, first_r, last_r, text: str) -> None:
        def as_run(r):
            p = r
            while p is not None and p.tag != qn("w:p"):
                p = p.getparent()
            return Run(r, Paragraph(p, self.doc._body))

        self.doc.add_comment(
            [as_run(first_r), as_run(last_r)], text=text, author=self.author, initials=self.initials
        )

    def _level_of(self, el) -> int:
        if el.tag != qn("w:p"):
            return 0
        ppr = el.find(qn("w:pPr"))
        if ppr is None or ppr.find(qn("w:pStyle")) is None:
            return 0
        sid = ppr.find(qn("w:pStyle")).get(qn("w:val"))
        if not "".join(t.text or "" for t in el.iter(qn("w:t"))).strip():
            return 0
        return heading_level(self.style_names.get(sid, sid))

    def _find_heading_para(self, heading_text: str):
        """Return the first matching heading element deterministically, or raise LookupError."""
        needle = heading_text.strip().lower()
        for para in self.paras:
            el = para._p
            if self._level_of(el) > 0:
                text = "".join(t.text or "" for t in el.iter(qn("w:t"))).strip().lower()
                if text == needle:
                    return el
        raise LookupError(f"heading '{heading_text}' not found")

    def _section_end(self, head):
        level = self._level_of(head) or 1
        el = head.getnext()
        last = head
        while el is not None:
            if el.tag == qn("w:sectPr"):
                return el, "before"
            lv = self._level_of(el)
            if lv > 0 and lv <= level:
                return el, "before"
            last = el
            el = el.getnext()
        return last, "after"

    def _insertion_point(self, anchor: dict):
        if anchor.get("after"):  # right after the paragraph that holds this exact text
            para, _ = self._find_text_runs(anchor["after"], heading=anchor.get("heading"))
            if para is None:
                raise LookupError(f"text '{anchor['after']}' not found")
            return para, "after"
        heading = anchor.get("heading")
        if heading:
            head = self._find_heading_para(heading)
            return self._section_end(head)
        sect = self.body.find(qn("w:sectPr"))
        if sect is not None:
            return sect, "before"
        if len(self.body):
            return self.body[-1], "after"
        raise LookupError("empty document body")

    @staticmethod
    def _place(ref, how: str, elements: list) -> None:
        for el in elements:
            if how == "before":
                ref.addprevious(el)
            else:
                ref.addnext(el)
                ref = el

    def _comment_text(self, finding: dict) -> str:
        cat = finding.get("category", "review")
        sev = finding.get("severity", "minor")
        header = f"[{finding['id']}] {cat} ({sev})"
        parts = [header, finding.get("comment", "")]
        ev = finding.get("evidence") or []
        if ev:
            cites = ", ".join(str(e) for e in ev[:5])
            parts.append(f"Evidence: {cites}")
        return "\n".join(p for p in parts if p)

    def _section_paragraphs(self, heading: str | None) -> list:
        if not heading:
            return list(self.body.iter(qn("w:p")))
        head = self._find_heading_para(heading)
        level = self._level_of(head) or 1
        paras = [head]
        el = head.getnext()
        while el is not None and el.tag != qn("w:sectPr"):
            lv = self._level_of(el)
            if lv > 0 and lv <= level:
                break
            paras.extend(el.iter(qn("w:p")))
            el = el.getnext()
        return paras

    def _find_text_runs(self, needle: str, split: bool = False, heading: str | None = None):
        key = _collapsed(needle.strip())[0]
        candidates = (
            self._section_paragraphs(heading) if heading else list(self.body.iter(qn("w:p")))
        )
        if heading:
            # Also fall back to full document if the heading exists but the text is elsewhere.
            all_paras = list(self.body.iter(qn("w:p")))
            seen = set(candidates)
            candidates.extend(p for p in all_paras if p not in seen)
        for p in candidates:
            runs = [
                r
                for r in p.iter(qn("w:r"))
                if not _inside(r, qn("w:del"), p) and (not split or not _inside(r, qn("w:ins"), p))
            ]
            texts = ["".join(t.text or "" for t in r.findall(qn("w:t"))) for r in runs]
            flat, index = _collapsed("".join(texts))
            pos = flat.find(key)
            if pos < 0 or not key:
                continue
            pos, end = index[pos], index[pos + len(key) - 1] + 1
            if split:
                runs, texts = self._split_runs(runs, texts, pos, end)
                if runs is None:
                    continue
                offs, sel = 0, []
                for r, t in zip(runs, texts, strict=True):
                    if offs >= pos and offs + len(t) <= end and t:
                        sel.append(r)
                    offs += len(t)
                return p, sel
            offs, sel = 0, []
            for r, t in zip(runs, texts, strict=True):
                if offs < end and offs + len(t) > pos:
                    sel.append(r)
                offs += len(t)
            return p, sel
        return None, []

    def _split_runs(self, runs, texts, start: int, end: int):
        for boundary in (start, end):
            offs = 0
            for i, (r, t) in enumerate(zip(runs, texts, strict=True)):
                if offs < boundary < offs + len(t):
                    content = [c for c in r if c.tag != qn("w:rPr")]
                    if len(content) != 1 or content[0].tag != qn("w:t"):
                        return None, None
                    cut = boundary - offs
                    clone = deepcopy(r)
                    content[0].text = t[:cut]
                    content[0].set(XML_SPACE, "preserve")
                    ct = clone.find(qn("w:t"))
                    ct.text = t[cut:]
                    ct.set(XML_SPACE, "preserve")
                    r.addnext(clone)
                    runs = runs[: i + 1] + [clone] + runs[i + 1 :]
                    texts = texts[:i] + [t[:cut], t[cut:]] + texts[i + 1 :]
                    break
                offs += len(t)
        return runs, texts

    def insert_paragraph(self, finding: dict) -> None:
        lines = [ln for ln in (finding.get("proposed_text") or "").split("\n") if ln.strip()]
        if not lines:
            raise ValueError("no proposed text")
        ref, how = self._insertion_point(finding.get("anchor") or {})
        made = [self._tracked_paragraph(ln) for ln in lines]
        self._place(ref, how, [p for p, _ in made])
        self._add_comment(made[0][1], made[-1][1], self._comment_text(finding))

    def insert_section(self, finding: dict) -> None:
        anchor = finding.get("anchor") or {}
        tmpl = None
        if anchor.get("heading"):
            tmpl = self._find_heading_para(anchor["heading"]).find(qn("w:pPr"))
        else:
            for p in self.paras:
                if self._level_of(p._p) == 2:
                    tmpl = p._p.find(qn("w:pPr"))
                    break
        ref, how = self._insertion_point(anchor)
        heading_title = finding.get("new_heading") or "New section"
        head, head_r = self._tracked_paragraph(heading_title, tmpl)
        body_lines = [ln for ln in (finding.get("proposed_text") or "").split("\n") if ln.strip()]
        made = [(head, head_r)] + [self._tracked_paragraph(ln) for ln in body_lines]
        self._place(ref, how, [p for p, _ in made])
        self._add_comment(head_r, made[-1][1], self._comment_text(finding))

    def replace(self, finding: dict) -> None:
        anchor = finding.get("anchor") or {}
        old = anchor.get("text") or anchor.get("find") or ""
        if not old:
            raise ValueError("no target text to replace")
        new = finding.get("proposed_text", "")
        p, runs = self._find_text_runs(old, split=True, heading=anchor.get("heading"))
        if p is None or not runs:
            raise LookupError(f"text '{old}' not found as editable run text")
        rpr = runs[0].find(qn("w:rPr"))
        del_el = self._mark("w:del")
        runs[0].addprevious(del_el)
        for r in runs:
            for t in r.findall(qn("w:t")):
                t.tag = qn("w:delText")
            del_el.append(r)
        if new:
            ins = self._mark("w:ins")
            nr = self._run(new, rpr)
            ins.append(nr)
            del_el.addnext(ins)
            last_r = nr
        else:
            last_r = runs[-1]
        self._add_comment(runs[0], last_r, self._comment_text(finding))

    def comment(self, finding: dict) -> None:
        anchor = finding.get("anchor") or {}
        needle = anchor.get("text") or anchor.get("find")
        if needle:
            p, runs = self._find_text_runs(needle, split=False, heading=anchor.get("heading"))
            if p is None or not runs:
                raise LookupError(f"text '{needle}' not found")
        elif anchor.get("heading"):
            p = self._find_heading_para(anchor["heading"])
            runs = [r for r in p.iter(qn("w:r")) if r.find(qn("w:t")) is not None]
        else:
            if not self.paras:
                raise LookupError("document has no paragraphs")
            p = self.paras[0]._p
            runs = [r for r in p.iter(qn("w:r")) if r.find(qn("w:t")) is not None]
        if not runs:
            raise LookupError("no text run to anchor comment")
        self._add_comment(runs[0], runs[-1], self._comment_text(finding))

    def _enable_track_changes(self) -> None:
        settings = self.doc.settings.element
        if settings.find(qn("w:trackRevisions")) is not None:
            return
        followers = {
            qn(f"w:{tag}")
            for tag in (
                "doNotTrackMoves",
                "doNotTrackFormatting",
                "documentProtection",
                "autoFormatOverride",
                "defaultTabStop",
                "compat",
                "docVars",
                "rsids",
            )
        }
        el = OxmlElement("w:trackRevisions")
        for child in settings:
            if child.tag in followers:
                child.addprevious(el)
                return
        settings.append(el)

    def save(self, out: str | Path) -> None:
        self._enable_track_changes()
        self.doc.save(str(out))


ACTIONS = {
    "insert_paragraph": "insert_paragraph",
    "insert_paragraphs": "insert_paragraph",
    "insert_section": "insert_section",
    "replace": "replace",
    "replace_text": "replace",
    "comment": "comment",
}


def generate_redline(
    src: str | Path,
    out: str | Path,
    findings: list[dict],
    author: str = DEFAULT_AUTHOR,
) -> dict:
    """Apply findings as Word tracked changes and comments; report unplaceable IDs."""
    rl = Redliner(src, author=author)
    placed = 0
    not_placed: list[str] = []
    for finding in findings:
        method = ACTIONS.get(finding.get("action", "comment"))
        if not method:
            not_placed.append(finding["id"])
            continue
        try:
            getattr(rl, method)(finding)
            placed += 1
        except (LookupError, ValueError):
            not_placed.append(finding["id"])
    rl.save(out)
    counts = inspect_revisions(out)
    return {
        "placed": placed,
        "not_placed": not_placed,
        "insertions": counts["insertions"],
        "deletions": counts["deletions"],
        "comments": counts["comments"],
    }


def inspect_revisions(path: str | Path) -> dict:
    """Count open insertions, deletions and comments in a .docx package."""
    ins = dels = moves = fmt = 0
    comments = 0
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if STORY_RE.match(name):
                root = etree.fromstring(z.read(name))
                for el in root.iter(_w("ins"), _w("del"), _w("moveFrom"), _w("moveTo")):
                    parent = el.getparent()
                    if parent is not None and parent.tag in (_w("rPr"), _w("trPr"), _w("numPr")):
                        continue
                    tag = etree.QName(el).localname
                    if tag == "ins":
                        ins += 1
                    elif tag == "del":
                        dels += 1
                    else:
                        moves += 1
                fmt += sum(1 for _ in root.iter(_w("rPrChange"), _w("pPrChange")))
            elif name == "word/comments.xml":
                root = etree.fromstring(z.read(name))
                comments += sum(1 for _ in root.iter(_w("comment")))
    return {
        "insertions": ins,
        "deletions": dels,
        "comments": comments,
        "unresolved": ins + dels + moves + fmt + comments,
    }


def _unwrap(el) -> None:
    parent = el.getparent()
    idx = parent.index(el)
    for child in list(el):
        parent.insert(idx, child)
        idx += 1
    parent.remove(el)


def _accept_tree(root) -> None:
    for el in list(root.iter(_w("del"), _w("moveFrom"))):
        parent = el.getparent()
        if parent is None:
            continue
        if parent.tag == _w("trPr"):
            tr = parent.getparent()
            if tr is not None and tr.getparent() is not None:
                tr.getparent().remove(tr)
            continue
        if parent.tag in (_w("rPr"), _w("numPr")):
            parent.remove(el)
            if (
                parent.tag == _w("rPr")
                and parent.getparent() is not None
                and parent.getparent().tag == _w("pPr")
            ):
                p = parent.getparent().getparent()
                if p is not None and p.tag == _w("p"):
                    p.set("_dhf_mark_deleted", "1")
            continue
        parent.remove(el)
    for p in list(root.iter(_w("p"))):
        if p.get("_dhf_mark_deleted"):
            del p.attrib["_dhf_mark_deleted"]
            text = "".join(t.text or "" for t in p.iter(_w("t")))
            if (
                not text.strip()
                and p.getparent() is not None
                and p.find(f".//{_w('drawing')}") is None
            ):
                p.getparent().remove(p)
    for el in list(root.iter(_w("ins"), _w("moveTo"))):
        parent = el.getparent()
        if parent is None:
            continue
        if parent.tag in (_w("rPr"), _w("trPr"), _w("numPr")):
            parent.remove(el)
        else:
            _unwrap(el)
    for tag in (
        "rPrChange",
        "pPrChange",
        "sectPrChange",
        "tblPrChange",
        "tcPrChange",
        "trPrChange",
        "tblGridChange",
        "numberingChange",
        "moveFromRangeStart",
        "moveFromRangeEnd",
        "moveToRangeStart",
        "moveToRangeEnd",
        "commentRangeStart",
        "commentRangeEnd",
    ):
        for el in list(root.iter(_w(tag))):
            el.getparent().remove(el)
    for ref in list(root.iter(_w("commentReference"))):
        r = ref.getparent()
        r.remove(ref)
        if r.tag == _w("r") and all(c.tag == _w("rPr") for c in r):
            r.getparent().remove(r)


def accept_all(src: str | Path, out: str | Path) -> dict:
    """Accept every remaining revision, strip all comments and turn off Track Changes."""
    before = inspect_revisions(src)
    tmp = Path(out).with_suffix(".tmp")
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if STORY_RE.match(item.filename):
                root = etree.fromstring(data)
                _accept_tree(root)
                data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            elif COMMENT_PARTS_RE.match(item.filename):
                root = etree.fromstring(data)
                for child in list(root):
                    root.remove(child)
                data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            elif item.filename == "word/settings.xml":
                root = etree.fromstring(data)
                for el in list(root.iter(_w("trackRevisions"))):
                    el.getparent().remove(el)
                data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            zout.writestr(item, data)
    shutil.move(str(tmp), str(out))
    after = inspect_revisions(out)
    return {"accepted": before["unresolved"], "before": before, "after": after}


def preview(path: str | Path, limit: int = 400) -> list[dict]:
    """Structured paragraph preview with insertions, deletions and comments (no raw HTML)."""
    with zipfile.ZipFile(path) as z:
        root = etree.fromstring(z.read("word/document.xml"))
        styles: dict[str, str] = {}
        if "word/styles.xml" in z.namelist():
            sroot = etree.fromstring(z.read("word/styles.xml"))
            for s in sroot.iter(_w("style")):
                name = s.find(_w("name"))
                styles[s.get(_w("styleId"), "")] = (
                    name.get(_w("val"), "") if name is not None else ""
                )
        comments: dict[str, str] = {}
        if "word/comments.xml" in z.namelist():
            croot = etree.fromstring(z.read("word/comments.xml"))
            for c in croot.iter(_w("comment")):
                cid = c.get(_w("id"), "")
                comments[cid] = "\n".join(
                    "".join(t.text or "" for t in p.iter(_w("t"))) for p in c.iter(_w("p"))
                )
    out: list[dict] = []
    section = ""
    body = root.find(_w("body"))
    if body is None:
        return out
    for p in body.iter(_w("p")):
        ppr = p.find(_w("pPr"))
        pstyle = ppr.find(_w("pStyle")) if ppr is not None else None
        sid = pstyle.get(_w("val"), "") if pstyle is not None else ""
        is_heading = heading_level(styles.get(sid, sid)) > 0
        plain = "".join(t.text or "" for t in p.iter(_w("t")))
        has_ins = any(not _inside(el, _w("pPr"), p) for el in p.iter(_w("ins")))
        has_del = p.find(f".//{_w('del')}") is not None
        if is_heading and plain.strip() and not has_ins:
            section = plain.strip()
        refs = [r.get(_w("id"), "") for r in p.iter(_w("commentReference"))]
        runs: list[dict] = []
        for el in p.iter(_w("t"), _w("delText")):
            txt = el.text or ""
            if not txt:
                continue
            if el.tag == _w("delText"):
                runs.append({"kind": "del", "text": txt})
            elif _inside(el, _w("ins"), p):
                runs.append({"kind": "ins", "text": txt})
            else:
                runs.append({"kind": "equal", "text": txt})
        full_text = "".join(r["text"] for r in runs)
        if not full_text.strip() and not refs:
            continue
        if has_ins and has_del:
            change = "edit"
        elif has_ins:
            change = "insert"
        elif has_del:
            change = "delete"
        else:
            change = "equal"
        kind = (
            "heading" if is_heading else ("table" if _inside(p, _w("tbl"), body) else "paragraph")
        )
        out.append(
            {
                "type": kind,
                "text": full_text,
                "change": change,
                "section": section,
                "runs": runs,
                "comments": [comments[i] for i in refs if i in comments],
            }
        )
        if len(out) >= limit:
            break
    return out
