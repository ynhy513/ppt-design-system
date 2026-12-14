"""Inventory source artwork and check component coverage against a neutral manuscript."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from jsonschema import ValidationError
from PIL import Image

from scaffold_baseline import complete_baseline
from compile_story import check_manuscript, compile_story
from design_replay import digest, load, reject_constant, reject_duplicates, require
from visual_previews import contact_sheets, source_pages
from artwork_scaffold import scaffold_artwork
from image_decisions import ACTIONS, image_report, pdf_signals, separate_lines
from markdown_design import markdown_draft
from package_design import MANIFEST, ZIP_ROOT, check_directory, check_zip
from source_artwork import SOURCE_ARTWORK_KINDS, inventory_from_scan
from style_catalog import catalog as pptx_catalog


DEFAULT_PROBE = Path(__file__).resolve().parents[1] / "references" / "coverage-probe.json"
PACK_FILES = ("design-system.json", "element-catalog.json", "style-grammar.json", MANIFEST)
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
IMAGE_FORMATS = {"PNG", "JPEG", "WEBP"}
DECISIONS = {
    "ready-to-fill": "可直接填槽",
    "completed": "补足后可填槽",
    "adapt": "可改造现有结构",
    "extend": "需按风格延展",
    "pending": "待人工核对",
}


def save_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def table(headers, rows):
    def line(cells):
        return "| " + " | ".join(str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                                  .replace("|", "&#124;").replace("\n", " ") for value in cells) + " |"
    return "\n".join([line(headers), line(["---"] * len(headers)), *(line(row) for row in rows)])


def pdf_inventory(source, assets, catalog, signals):
    import pdfplumber
    from pdfminer.pdfexceptions import PDFException
    from pdfminer.pdftypes import PDFStream, resolve1
    from pdfminer.psparser import literal_name

    objects = []

    def extract_stream(stream, context):
        raw = stream.get_rawdata()
        if not raw:
            return None
        filters = [literal_name(name) for name, _ in stream.get_filters()]
        suffix, mime = (".jpg", "image/jpeg") if filters == ["DCTDecode"] and raw.startswith(b"\xff\xd8") else (
            ".bin", "application/octet-stream"
        )
        fingerprint = sha256(raw).hexdigest()
        filename = fingerprint + suffix
        destination = assets / filename
        if not destination.exists():
            destination.write_bytes(raw)
        return {"part": f"xref:{stream.objid}" if stream.objid is not None else "inline",
                "file": filename, "sha256": fingerprint, "mime": mime, "crop": {},
                "filters": filters, "needs_context": context or suffix == ".bin"}

    try:
        with pdfplumber.open(source) as pdf:
            require(not pdf.doc.encryption, "PDF inventory requires an unencrypted PDF")
            catalog["pages"] = len(pdf.pages)
            require(catalog["pages"] > 0, "PDF contains no pages")
            for page in pdf.pages:
                start = len(objects)
                def frame(x, y, width, height):
                    return [round(value / dimension, 6) for value, dimension in zip(
                        (x - page.bbox[0], y - page.bbox[1], width, height),
                        (page.width, page.height, page.width, page.height))]

                for index, image in enumerate(page.images, 1):
                    stream = image["stream"]
                    masks = [resolve1(stream.attrs[key]) for key in ("SMask", "Mask") if key in stream.attrs]
                    contextual = bool(image["imagemask"] or masks or stream.attrs.get("Decode")
                                      or stream.attrs.get("SMaskInData"))
                    original = extract_stream(stream, contextual)
                    media = [original] if original else []
                    for mask in masks:
                        if isinstance(mask, PDFStream) and (record := extract_stream(mask, True)):
                            if record not in media:
                                media.append(record)
                    identifier = f"p{page.page_number}-image-{index}"
                    bounds = frame(image["x0"], image["top"], image["width"], image["height"])
                    token_ids = []
                    for record in media:
                        value = {key: record[key] for key in ("sha256", "mime", "crop", "needs_context")}
                        token_id = "asset-" + sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:16]
                        catalog["tokens"][token_id] = {"kind": "asset", "value": value}
                        if token_id not in token_ids:
                            token_ids.append(token_id)
                    obj = {"page": page.page_number, "object": index, "kind": "PDF_IMAGE",
                           "bounds": bounds, "pixel_size": list(image["srcsize"]), "xref": stream.objid}
                    catalog["objects"][identifier] = {**obj, "tokens": token_ids}
                    objects.append({"id": identifier, **obj, "media": media,
                                    "status": "exported" if media else "no-embedded-image"})
                lines = separate_lines(page)
                for index, line in enumerate(lines, 1):
                    catalog["objects"][f"p{page.page_number}-text-{index}"] = {
                        "page": page.page_number, "object": len(page.images) + index,
                        "kind": "PDF_TEXT", "has_text": True, "tokens": [],
                        "bounds": frame(line["x0"], line["top"], line["x1"] - line["x0"],
                                        line["bottom"] - line["top"]),
                    }
                signals[page.page_number] = pdf_signals(page, objects[start:], lines=lines)
                page.close()
    except PDFException as error:
        raise ValueError(f"Cannot read PDF image evidence: {error}") from error
    return objects


def scan_source(source, out, *, image_context=None, context_sha=None):
    assets = out / "assets"
    suffix = source.suffix.lower()
    signals = {}
    if suffix == ".pptx":
        catalog = pptx_catalog(source, assets_out=assets)
        kind, manifest = "pptx", load(assets / "assets-manifest.json")
    else:
        assets.mkdir()
        catalog = {"version": 1, "source_sha256": digest(source), "pages": 1, "objects": {}, "tokens": {}}
        if suffix == ".pdf":
            kind, objects = "pdf", pdf_inventory(source, assets, catalog, signals)
        else:
            require(suffix in IMAGE_SUFFIXES, "Expected PPTX, PDF, PNG, JPEG or WebP")
            kind, objects = "image", []
            with Image.open(source) as image:
                require(image.format in IMAGE_FORMATS and getattr(image, "n_frames", 1) == 1,
                        "Expected a single screenshot")
                image.verify()
                catalog["tokens"]["raster-frame"] = {"kind": "raster-frame",
                                                      "value": {"pixel_size": list(image.size),
                                                                "format": image.format}}
            catalog["objects"]["p1-frame"] = {"page": 1, "object": 1, "kind": "RASTER_FRAME",
                                              "bounds": [0, 0, 1, 1], "tokens": ["raster-frame"]}
        manifest = {"version": 1, "source_sha256": catalog["source_sha256"], "objects": objects}
        require(digest(source) == catalog["source_sha256"], "Source changed during extraction")
        save_json(assets / "assets-manifest.json", manifest)
    catalog["source_kind"] = kind
    if kind in SOURCE_ARTWORK_KINDS:
        catalog["embedded_media"] = inventory_from_scan(catalog, manifest, assets)
    save_json(out / "element-catalog.json", catalog)
    decisions = image_report(catalog, manifest, signals, image_context, context_sha)
    save_json(out / "image-decisions.json", decisions)
    (out / "image-decisions.md").write_text(image_decisions_markdown(decisions), encoding="utf-8")
    return catalog, manifest


def image_decisions_markdown(report):
    lines = ["# 逐页图像判断", "", f"来源 SHA-256 `{report['source_sha256']}`", "",
             "自动初判依据是源文件图注、独立对象、矢量线索和可选的新稿目标主体。"
             "可复用候选仍需核对画面、许可和裁切。没有可用线索的图片保留为待核对。", ""]
    for page in report["pages"]:
        lines.extend([f"## 第 {page['page']} 页", ""])
        if not page["decisions"]:
            lines.extend(["未发现可自动判定的图像或结构线索。可结合页面预览补充。", ""])
            continue
        lines.extend([table(("对象", "源图注", "新稿主体", "建议", "理由", "不确定项"), (
            (row["object"] or "页级线索", row["caption"] or "—",
             row["target"]["subject"] if row["target"] else "—", ACTIONS[row["action"]], row["reason"],
             " ".join(row["uncertainty"])) for row in page["decisions"])), ""])
    return "\n".join(lines)


def inventory_markdown(catalog, manifest, numbers=None):
    kind = catalog["source_kind"]
    rows, unique = [], set()
    for obj in manifest["objects"]:
        for item in obj["media"] or [{}]:
            source = item.get("part", "—")
            crop = ", ".join(f"{edge}={value}" for edge, value in item.get("crop", {}).items()) or "—"
            file = item.get("file", "—")
            if item:
                unique.add(item["sha256"])
            status = "需解码或合成" if item.get("needs_context") else (
                "原件已剥离" if item else "未发现独立媒体"
            )
            if item and not item.get("needs_context") and item["mime"] not in {
                "image/png", "image/jpeg", "image/jpg", "image/webp", "image/svg+xml",
            }:
                status += " · HTML 需转格式"
            bounds = ", ".join(f"{value:.3f}" for value in obj.get("bounds", ())) or "—"
            rows.append(((numbers or {}).get(item.get("sha256"), "—"), obj["id"], source, bounds, crop, file, status,
                         obj.get("role", "待判定"), obj.get("follows", "待判定")))
    output = ["# 素材清单", "", f"来源 **{kind}** · {catalog['pages']} 页 · "
              f"{len(manifest['objects'])} 个登记实例 · {len(unique)} 份去重原件", "",
              f"来源 SHA-256 `{catalog['source_sha256']}`", "",
              "原件可导出是文件证据。页面角色、取舍和实际渲染效果需结合预览核对。", ""]
    if kind == "pdf":
        output += ["PDF 的区域来自图像绘制实例。实际裁切、遮挡和透明度以页面预览为准。",
                   "本表只列图片流，不含矢量角色/贴纸等路径组；见逐页图像判断中的矢量待核对项。", ""]
    if kind == "pptx":
        output += ["组内对象保留原始坐标及父组地址。摆放时结合父组变换与预览核对。", ""]
    if kind == "image":
        size = catalog.get("tokens", {}).get("raster-frame", {}).get("value", {}).get("pixel_size")
        output += [f"整张截图提供视觉证据{' · ' + ' × '.join(map(str, size)) if size else ''}。"
                   "裁切与重建件可在审阅后登记，截图内的独立原件和图层待确认。", ""]
    if rows:
        output.append(table(("编号", "实例", "包内地址", "画幅内区域", "源裁切", "文件", "文件状态", "视觉角色", "跟随"), rows))
    derivatives = manifest.get("derivatives", [])
    if derivatives:
        output += ["", "## 衍生件", "", table(("文件", "来源", "处理", "角色"), (
            (d["file"], "、".join(d.get("sources", []) + d.get("evidence", [])),
             d["treatment"], d.get("role", "待判定")) for d in derivatives))]
    if photos := manifest.get("stock_photos", []):
        output += ["", "## 随包复用的外部照片", "", table(
            ("文件", "作者", "作品页", "许可", "角色", "摆放和裁切", "分发依据"),
            ((photo["file"], photo["creator"], photo["source_url"], photo["license_url"],
              photo["role"], photo["reuse"], photo["distribution_basis"]) for photo in photos))]
    return "\n".join(output) + "\n"


def read_pack(path, catalog, probe):
    errors = check_directory(path, None) if path.is_dir() else check_zip(path)
    require(not errors, "Design pack rejected: " + "; ".join(errors))
    if path.is_dir():
        system, pack_catalog, grammar, manifest = (load(path / name) for name in PACK_FILES)
    else:
        with ZipFile(path) as archive:
            system, pack_catalog, grammar, manifest = (
                json.loads(archive.read(ZIP_ROOT + name), object_pairs_hook=reject_duplicates,
                           parse_constant=reject_constant) for name in PACK_FILES
            )
    require(system["source"] == {"kind": catalog["source_kind"], "sha256": catalog["source_sha256"],
                                  "pages": catalog["pages"]}, "Design pack does not describe the scanned source")
    require(not system.get("sequences") or "sequence" in probe, "Probe must name the design pack's approved sequence")
    _, matches = compile_story(system, pack_catalog, grammar, probe)
    for row in matches["compiled"]:
        recipe = grammar["recipes"][row["recipe"]]
        layers = system["patterns"][row["pattern"]]["layers"]
        focus = next(layer for layer in layers if layer["id"] == recipe["focus"])
        row["placement"] = "slot-bound-motif" if focus.get("bindings") else "page-recipe"
        row["slot_limits"] = recipe["limits"]
    return matches, manifest, pack_catalog


def coverage(catalog, probe, probe_sha, current=None, baseline=None, review=None):
    review = {} if review is None else review
    chapters = probe["chapters"]
    require(isinstance(review, dict) and review.keys() <= {c["id"] for c in chapters},
            "Review entries must name probe chapter IDs")
    matches = {row["chapter"]: row for row in (current or {}).get("compiled", [])}
    gaps = {row["chapter"]: row for row in (current or {}).get("extensions_needed", [])}
    before = {row["chapter"]: row for group in (baseline or {}).values() for row in group}
    previously_matched = {row["chapter"] for row in (baseline or {}).get("compiled", [])}
    rows = []
    for chapter in chapters:
        identifier = chapter["id"]
        judgment = review.get(identifier)
        if identifier in review:
            require(isinstance(judgment, dict) and judgment.keys() == {"decision", "evidence", "note"}
                    and judgment["decision"] in {"adapt", "extend", "pending"}
                    and isinstance(judgment["evidence"], list) and judgment["evidence"]
                    and all(ref in catalog["objects"] for ref in judgment["evidence"])
                    and isinstance(judgment["note"], str) and judgment["note"].strip(),
                    f"Review needs a decision, known evidence IDs and a note: {identifier}")
        match, gap = matches.get(identifier), gaps.get(identifier)
        if match:
            state = "completed" if baseline is not None and identifier not in previously_matched else "ready-to-fill"
        elif judgment is not None:
            state = judgment["decision"]
        else:
            state = "pending"
        rows.append({"id": identifier, "relation": chapter["relation"],
                     "fields": list(chapter["fields"]), "item_fields": [list(item) for item in chapter["items"]],
                     "status": state, "match": match, "gap": gap,
                     "baseline": before.get(identifier), "review": judgment})
    return {"version": 1, "source_sha256": catalog["source_sha256"], "probe_sha256": probe_sha,
            "phase": "assessed" if current is not None else "scanned", "rows": rows}


def coverage_markdown(report):
    rows = []
    for row in report["rows"]:
        match, gap, judgment = row["match"], row["gap"], row["review"]
        if match:
            placement = "独立绑定图形" if match["placement"] == "slot-bound-motif" else "整页配方"
            note = f"{match['recipe']}（{placement}）"
        else:
            note = gap["reason"] if gap else "等待设计包与语义配方"
        if gap:
            details = [f"{name}：{reason}" for name, reason in gap["rejected"].items()]
            if gap["candidates"]:
                details.append("待取舍配方 " + "、".join(gap["candidates"]))
            if gap["reusable_elements"]:
                details.append("相关元素 " + "、".join(gap["reusable_elements"]))
            note = "；".join([note, *details])
        evidence = sorted({ref for item in (match or {}).get("elements", {}).values() for ref in item["source"]})
        if judgment:
            evidence += [ref for ref in judgment["evidence"] if ref not in evidence]
            note += "。人工评审：" + judgment["note"]
        baseline = row["baseline"]
        before = (baseline.get("recipe") or baseline.get("reason")) if baseline else "—"
        fields = "、".join(row["fields"]) or "—"
        item_fields = "、".join(dict.fromkeys(key for item in row["item_fields"] for key in item))
        contract = f"{fields} / {len(row['item_fields'])} 项" + (f" × {item_fields}" if item_fields else "")
        rows.append((row["id"], row["relation"], contract, DECISIONS[row["status"]],
                     before, note, "、".join(evidence) or "—"))
    return "\n".join(["# 组件覆盖表", "", f"试验稿 SHA-256 `{report['probe_sha256']}`", "",
                      "填槽状态由正式编译器按试验稿检查。视觉复用和字符上限仍需回放核对。"
                      "改造与延展结论来自带来源证据的人工评审。", "",
                      table(("章节", "内容关系", "字段与项数", "状态", "原包结果", "本轮依据", "来源证据"), rows), ""])


def scaffold(scan, out):
    if scan.is_file():
        require(scan.suffix.lower() in {".md", ".markdown"}, "Scaffold source file must be Markdown")
        raw = scan.read_bytes()
        fingerprint = sha256(raw).hexdigest()
        draft, fonts = markdown_draft(raw, fingerprint)
        save_json(out / "design-system.draft.json", draft)
        save_json(out / "style-grammar.draft.json", {
            "version": 1, "source_sha256": fingerprint, "elements": {}, "recipes": {},
        })
        save_json(out / "scaffold-report.json", {
            "status": "draft", "source_sha256": fingerprint, "fonts": fonts,
            "pending": ["primary_family", "families", "rules", "tokens.type", "token_rules",
                        "patterns", "elements", "recipes"],
        })
        return
    catalog_path = scan / "element-catalog.json"
    manifest_path = scan / "assets/assets-manifest.json"
    require(all(path.resolve().is_relative_to(scan.resolve()) for path in (catalog_path, manifest_path)),
            "Scan catalog and asset manifest must be inside the scan directory")
    catalog, manifest = load(catalog_path), load(manifest_path)
    fingerprint = catalog["source_sha256"]
    kind, pages = catalog["source_kind"], catalog["pages"]
    require(type(pages) is int and pages >= 1 and kind in {"pptx", "pdf", "image"}
            and isinstance(fingerprint, str) and len(fingerprint) == 64
            and all(char in "0123456789abcdef" for char in fingerprint)
            and manifest["source_sha256"] == fingerprint and catalog["version"] == manifest["version"] == 1,
            "Scan catalog and asset manifest must identify the same source")
    draft = {
        "version": 1, "source": {"kind": kind, "sha256": fingerprint, "pages": pages},
        "families": {}, "evidence": {}, "rules": {}, "tokens": {}, "token_rules": {}, "motifs": {}, "patterns": {},
    }
    report = {
        "status": "draft", "source_sha256": fingerprint,
        "scan_inputs_sha256": {"element-catalog.json": digest(catalog_path), MANIFEST: digest(manifest_path)},
        "pending": ["primary_family", "families", "evidence", "rules", "tokens", "token_rules",
                    "patterns", "elements", "recipes"],
    }
    grammar = {"version": 1, "source_sha256": fingerprint, "elements": {}, "recipes": {}}
    if kind in SOURCE_ARTWORK_KINDS:
        fields, draft_assets, artwork_report = scaffold_artwork(catalog, manifest, scan / "assets", out / "assets")
        draft.update(fields)
        grammar, plan = complete_baseline(draft, catalog)
        save_json(out / "baseline-plan.json", plan)
        report["pending"] = ["Review family, semantic bindings, tokens and representative layouts."]
        report.update(artwork_report)
        save_json(out / "element-catalog.json", catalog)
        save_json(out / MANIFEST, draft_assets)
    save_json(out / "design-system.draft.json", draft)
    save_json(out / "style-grammar.draft.json", grammar)
    save_json(out / "scaffold-report.json", report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    scan = subcommands.add_parser("scan", help="Extract source media and write initial coverage")
    scan.add_argument("--no-source-preview", action="store_true")
    scan.add_argument("source", type=Path)
    scan.add_argument("--image-context", type=Path, help="Optional target subjects by source-page region")
    assess = subcommands.add_parser("assess", help="Reassess coverage with a reviewed design pack")
    assess.add_argument("scan", type=Path, help="Output directory of the scan command")
    assess.add_argument("--pack", type=Path, required=True, help="Reviewed design pack directory or ZIP")
    assess.add_argument("--baseline", type=Path, help="Optional baseline pack for before/after comparison")
    assess.add_argument("--review", type=Path, help="Optional source-backed manual gap decisions")
    draft = subcommands.add_parser("scaffold", help="Write a source-bound skeleton for human review")
    draft.add_argument("scan", type=Path, help="Scan output directory or source Markdown file")
    draft.add_argument("--out", type=Path, required=True, help="New skeleton directory")
    for command in (scan, assess):
        command.add_argument("--out", type=Path, required=True, help="New report directory")
        command.add_argument("--probe", type=Path, default=DEFAULT_PROBE, help="Neutral semantic manuscript")
    args = parser.parse_args()
    try:
        require(not args.out.exists() and not args.out.is_symlink(), f"Output already exists: {args.out}")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=args.out.parent) as temporary:
            out = Path(temporary) / "result"
            out.mkdir()
            if args.command == "scaffold":
                scaffold(args.scan, out)
                out.rename(args.out)
                print(f"Scaffold written to {args.out}")
                return
            probe = load(args.probe)
            check_manuscript(probe)
            numbers = {}
            if args.command == "scan":
                context = load(args.image_context) if args.image_context else None
                catalog, manifest = scan_source(args.source, out, image_context=context,
                                                context_sha=digest(args.image_context) if args.image_context else None)
                numbers = contact_sheets(out, catalog, manifest)
                report = coverage(catalog, probe, digest(args.probe))
                report["source_preview"] = ({"status": "skipped", "reason": "--no-source-preview"}
                                            if args.no_source_preview else source_pages(args.source, out, catalog["pages"]))
            else:
                scan_catalog = load(args.scan / "element-catalog.json")
                matches, manifest, catalog = read_pack(args.pack, scan_catalog, probe)
                catalog["source_kind"] = scan_catalog["source_kind"]
                catalog["objects"] = {**scan_catalog["objects"], **catalog["objects"]}
                before = read_pack(args.baseline, scan_catalog, probe)[0] if args.baseline else None
                review = load(args.review) if args.review else None
                report = coverage(catalog, probe, digest(args.probe), matches, before, review)
                decisions = args.scan / "image-decisions.json"
                if decisions.is_file():
                    image_actions = load(decisions)
                    require(image_actions["source_sha256"] == scan_catalog["source_sha256"],
                            "Image decisions do not describe the scanned source")
                    save_json(out / "image-decisions.json", image_actions)
                    (out / "image-decisions.md").write_text(image_decisions_markdown(image_actions), encoding="utf-8")
            (out / "asset-inventory.md").write_text(inventory_markdown(catalog, manifest, numbers), encoding="utf-8")
            save_json(out / "component-coverage.json", report)
            (out / "component-coverage.md").write_text(coverage_markdown(report), encoding="utf-8")
            out.rename(args.out)
    except (ValueError, OSError, KeyError, TypeError, BadZipFile, ValidationError, Image.DecompressionBombError) as error:
        parser.exit(2, f"Extract review rejected: {error}\n")
    print(f"Extract review written to {args.out}")


if __name__ == "__main__":
    main()
