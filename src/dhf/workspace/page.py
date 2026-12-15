"""Assemble the workspace page from its source files into one self-contained response.

One response keeps the page policy strict: inline script and style only, images as data
URLs, nothing fetched after load.
"""

import base64
from pathlib import Path

PARTS = (
    ('<link rel="stylesheet" href="styles.css">', "styles.css", "<style>\n{}\n</style>"),
    ('<script src="app.js"></script>', "app.js", "<script>\n{}\n</script>"),
)


def assemble_page(folder: Path = Path("specs/render/workspace")) -> bytes:
    page = (folder / "index.html").read_text(encoding="utf-8")
    for marker, name, wrap in PARTS:
        if marker not in page:
            raise ValueError(f"workspace page part missing: {name}")
        text = (folder / name).read_text(encoding="utf-8").rstrip("\n")
        page = page.replace(marker, wrap.format(text))
    if "{{BD_LOGO}}" not in page:
        raise ValueError("workspace page part missing: bd-logo.png")
    logo = base64.b64encode((folder / "bd-logo.png").read_bytes()).decode("ascii")
    return page.replace("{{BD_LOGO}}", "data:image/png;base64," + logo).encode("utf-8")
