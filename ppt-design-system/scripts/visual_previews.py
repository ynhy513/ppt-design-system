"""Contact sheets, source-page rendering and browser preview overviews."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw

from source_artwork import rank_artwork


def overview(entries, output):
    cols = 2
    width, height = 448, 270
    canvas = Image.new("RGB", (cols * width, ((len(entries) + 1) // cols) * height), "#eeeeee")
    draw = ImageDraw.Draw(canvas)
    for i, (path, title) in enumerate(entries):
        x, y = i % cols * width, i // cols * height
        with Image.open(path) as im:
            im.thumbnail((width - 12, height - 26))
            canvas.paste(im, (x + (width - im.width) // 2, y + 3))
        draw.text((x + 6, y + height - 19), title, fill="black")
    canvas.save(output)


INSTALL = "macOS: brew install --cask libreoffice; brew install poppler. Ubuntu: sudo apt-get install libreoffice-impress poppler-utils."


def soffice():
    override = os.environ.get("SOFFICE_BIN")
    return shutil.which(override) if override else (
        shutil.which("soffice") or shutil.which("/Applications/LibreOffice.app/Contents/MacOS/soffice"))


def run_renderer(args, *, env=None):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=240, env=env)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"{args[0]} timed out after 240 seconds") from exc
    if result.returncode:
        raise ValueError(f"{args[0]} failed ({result.returncode}): {result.stderr or result.stdout}")


def convert_pptx(source, directory):
    executable = soffice()
    if not executable:
        raise ValueError("Missing soffice. " + INSTALL)
    env = os.environ.copy()
    if sys.platform == "darwin" and "FONTCONFIG_FILE" not in env:
        # Headless LibreOffice can otherwise see only its bundled Latin fonts on macOS.
        for config in (Path("/opt/homebrew/etc/fonts/fonts.conf"), Path("/usr/local/etc/fonts/fonts.conf")):
            if config.is_file():
                env["FONTCONFIG_FILE"] = str(config)
                break
    with TemporaryDirectory() as profile:
        run_renderer([executable, "-env:UserInstallation=" + Path(profile).as_uri(), "--headless",
                      "--convert-to", "pdf", "--outdir", directory, source.resolve()], env=env)
    pdf = directory / source.with_suffix(".pdf").name
    if not pdf.is_file():
        raise ValueError("LibreOffice produced no PDF")
    return pdf


def source_pages(source, out, count):
    destination = out / "source-pages"
    destination.mkdir()
    with TemporaryDirectory(dir=out) as tmp:
        directory = Path(tmp)
        if source.suffix.lower() in {".pptx", ".pdf"}:
            poppler = shutil.which("pdftoppm")
            if not poppler:
                raise ValueError("Missing pdftoppm. " + INSTALL)
            pdf = convert_pptx(source, directory) if source.suffix.lower() == ".pptx" else source
            run_renderer([poppler, "-scale-to", "1080", "-png", pdf.resolve(), directory / "render"])
            pages = sorted(directory.glob("render-*.png"), key=lambda p: int(p.stem.split("-")[-1]))
            if len(pages) != count:
                raise ValueError(f"Rendered {len(pages)} pages, expected {count}")
            for i, page in enumerate(pages, 1):
                page.rename(destination / f"page-{i:02}.png")
        else:
            with Image.open(source) as image:
                image.thumbnail((1080, 1080))
                image.save(destination / "page-01.png")
    overview([(destination / f"page-{n:02}.png", f"Page {n}") for n in range(1, count + 1)],
             destination / "overview.png")
    return {"status": "rendered", "pages": count, "overview": "source-pages/overview.png"}


def contact_sheets(out, catalog, manifest):
    dest = out / "asset-contact-sheets"
    dest.mkdir()
    originals = {item["id"]: item["media"] for item in manifest["objects"]}
    rows = rank_artwork(catalog, originals, catalog["source_kind"])[0]
    with TemporaryDirectory(dir=out) as tmp:
        directory = Path(tmp)
        svgs = [row["file"] for row in rows if row["mime"] == "image/svg+xml"]
        sizes = {}
        if svgs:
            (directory / "files.json").write_text(json.dumps(svgs))
            run_renderer(["node", Path(__file__).with_name("svg_thumbnails.cjs"), out / "assets", directory])
            sizes = json.loads((directory / "sizes.json").read_bytes())
        entries = draw_contact_sheets(rows, out / "assets", dest, directory, sizes)
    (dest / "index.json").write_text(json.dumps(entries, indent=2) + "\n")
    return {e["sha256"]: e["number"] for e in entries}


def draw_contact_sheets(rows, assets, dest, directory, sizes):
    entries = []
    tile = Image.new("RGB", (216, 128), "#dddddd")
    grid = ImageDraw.Draw(tile)
    for y in range(0, 128, 12):
        for x in range(0, 216, 12):
            if (x // 12 + y // 12) % 2:
                grid.rectangle((x, y, x + 11, y + 11), fill="white")
    for start in range(0, len(rows), 16):
        group = rows[start:start + 16]
        sheet = f"sheet-{start // 16 + 1:02}.png"
        page = Image.new("RGB", (4 * 228, ((len(group) + 3) // 4) * 190), "white")
        draw = ImageDraw.Draw(page)
        for i, row in enumerate(group):
            number = f"#{start + i + 1:02}"
            x, y = (i % 4) * 228 + 6, i // 4 * 190 + 4
            page.paste(tile, (x, y))
            name = row["file"]
            path = directory / (name + ".png") if name in sizes else assets / name
            with Image.open(path) as image:
                w, h = sizes.get(name, image.size)
                image.thumbnail(tile.size)
                rgba = image.convert("RGBA")
                page.paste(rgba, (x + (216 - rgba.width) // 2, y + (128 - rgba.height) // 2), rgba)
            pages = ",".join(f"p{n}" for n in row["pages"])
            short = row["sha256"][:12]
            draw.multiline_text((x, y + 132), f"{number}   {w}x{h}   {row['bytes']:,} B\n{pages[:31]}{'...' if len(pages)>31 else ''}\nasset-{short}", fill="black")
            entries.append({**{k: row[k] for k in ("id", "file", "sha256", "bytes", "pages")},
                            "number": number, "size": [w, h], "sheet": sheet})
        page.save(dest / sheet)
    return entries


def verify_html_delivery(stage, node="node"):
    """Keep rejected artifacts and the real browser report for diagnosis."""
    result = None
    try:
        result = subprocess.run([node, str(Path(__file__).with_name("audit_replay.cjs")), str(stage / "replay.html"),
                                 "--screenshots-dir", str(stage / "previews")],
                                capture_output=True, text=True, timeout=90)
        report = json.loads(result.stdout)
        if not isinstance(report, dict):
            raise ValueError("Browser audit did not return an object")
        passed = result.returncode == 0 and report.get("passed") is True
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:
        passed, report = False, {"passed": False, "error": str(error)}
    if result is not None:
        report["process_returncode"] = result.returncode
        if result.stderr.strip():
            report["stderr"] = result.stderr.strip()
    (stage / "replay-audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    files = sorted((stage / "previews").glob("slide-*.png"), key=lambda p: int(p.stem.split("-")[1]))
    ids = list(next((c.get("screenshots", {}) for c in report.get("checks", []) if c.get("width") == 1200), {}))
    previews = {"slides": [path.relative_to(stage).as_posix() for path in files]}
    if files:
        if not ids:
            for name in ("storyboard.json", "receipt.json"):
                if (stage / name).is_file():
                    ids = [p["id"] for p in json.loads((stage / name).read_bytes())["pages"]]
                    break
        overview([(path, f"{i + 1:02}  {ids[i] if i < len(ids) else path.stem}") for i, path in enumerate(files)],
                 stage / "previews/overview.png")
        previews["overview"] = "previews/overview.png"
    return {"status": "passed" if passed else "failed", "previews": previews, "report": "replay-audit.json",
            "replay_sha256": sha256((stage / "replay.html").read_bytes()).hexdigest(),
            "scope": "Static replay layout/font checks; editor interaction, visual identity and native Office remain separate."}
