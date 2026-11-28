"""Try at most three explicitly reviewed recipe variants without changing copy or tokens."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile
from jsonschema import ValidationError

from check_style_selection import add_selection_arguments, production_preflight
from compile_story import check_manuscript
from design_replay import digest, load, require
from make_deck import make, save_json
from package_design import check_directory, check_zip, ZIP_ROOT


def reviewed_candidates(review, manuscript, system):
    check_manuscript(manuscript)
    require(isinstance(review, dict) and review.keys() == {"version", "source_sha256", "candidates"}
            and review["version"] == 1 and review["source_sha256"] == system["source"]["sha256"],
            "Layout review must name the current source fingerprint")
    candidates = review["candidates"]
    require(isinstance(candidates, list) and 1 <= len(candidates) <= 2,
            "Review 1–2 fallback candidates; the original is always tried first")
    chapters = {chapter["id"]: chapter for chapter in manuscript["chapters"]}
    ids = {"original"}
    results = [("original", deepcopy(manuscript), "Unchanged first match", [])]
    for candidate in candidates:
        require(isinstance(candidate, dict) and candidate.keys() == {"id", "variants", "reason", "evidence"},
                "Candidate needs id, variants, reason and evidence")
        identifier, variants = candidate["id"], candidate["variants"]
        require(isinstance(identifier, str) and identifier.isascii() and identifier.replace('-', '').isalnum()
                and 1 <= len(identifier) <= 40 and identifier not in ids, "Invalid candidate ID")
        ids.add(identifier)
        require(isinstance(variants, dict) and variants and variants.keys() <= chapters.keys(), "Unknown candidate chapter")
        require(isinstance(candidate["reason"], str) and candidate["reason"].strip()
                and isinstance(candidate["evidence"], list) and candidate["evidence"]
                and all(x in system["evidence"] for x in candidate["evidence"]), "Candidate needs source evidence and a reason")
        adjusted = deepcopy(manuscript)
        for chapter in adjusted["chapters"]:
            if chapter["id"] not in variants:
                continue
            variant = variants[chapter["id"]]
            require(isinstance(variant, str) and variant.strip(), "Candidate variant must be named")
            require("variant" not in chapter or chapter["variant"] == variant,
                    f"Explicit variant is locked: {chapter['id']}")
            chapter["variant"] = variant
        results.append((identifier, adjusted, candidate["reason"], candidate["evidence"]))
    return results


def browser_audit(args, replay):
    result = subprocess.run([getattr(args, "node", "node"), str(Path(__file__).with_name("audit_replay.cjs")),
                             str(replay)], capture_output=True, text=True, timeout=90)
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise ValueError("Browser verification unavailable; no layout selected: " + result.stderr.strip())
    require(isinstance(report, dict) and isinstance(report.get("checks"), list) and report["checks"],
            "Invalid browser audit; no layout selected")
    report["passed"] = result.returncode == 0 and report.get("passed") is True
    return report


def try_layouts(args, audit=browser_audit):
    # Keep the source-research gate on every entry, including candidate production.
    production_preflight(args)
    require(not args.out.exists(), "Use a new output directory")
    require(not args.out.resolve().is_relative_to(args.pack.resolve()), "Keep trial outputs outside the source pack")
    errors = check_directory(args.pack, None) if args.pack.is_dir() else check_zip(args.pack)
    require(not errors, "Design pack rejected: " + ' / '.join(errors))
    if args.pack.is_dir():
        system = load(args.pack / "design-system.json")
    else:
        with ZipFile(args.pack) as zipped:
            system = json.loads(zipped.read(f"{ZIP_ROOT}design-system.json"))
    manuscript = load(args.manuscript)
    candidates = reviewed_candidates(load(args.review), manuscript, system)
    args.out.mkdir(parents=True)
    report = {"version": 1, "selected": None, "attempts": [], "scope": "technical fit among reviewed variants; visual approval remains separate",
              "inputs_sha256": {"manuscript": digest(args.manuscript), "review": digest(args.review)}}
    for identifier, adjusted, reason, evidence in candidates:
        target = args.out / identifier
        target.mkdir()
        save_json(target / "candidate-manuscript.json", adjusted)
        with TemporaryDirectory(dir=args.out) as temporary:
            request = Path(temporary) / "manuscript.json"
            save_json(request, adjusted)
            made = Path(temporary) / "made"; made.mkdir()
            candidate_args = argparse.Namespace(**{**vars(args), "manuscript": request})
            success = make(candidate_args, made)
            # Retain every attempted render and its first-match/fit failure evidence.
            for path in made.iterdir(): path.rename(target / path.name)
        attempt = {"id": identifier, "reason": reason, "evidence": evidence, "compiled": success}
        if success:
            checked = audit(args, target / "replay.html")
            save_json(target / "browser-report.json", checked)
            attempt["rendered_fit"] = checked["passed"]
            if checked["passed"]:
                report["selected"] = identifier
        report["attempts"].append(attempt)
        save_json(args.out / "fit-report.json", report)
        if report["selected"] is not None:
            return report
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_selection_arguments(parser)
    parser.add_argument("pack", type=Path)
    parser.add_argument("manuscript", type=Path)
    parser.add_argument("review", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--assets", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--inheritance-review", type=Path)
    parser.add_argument("--node", default="node")
    args = parser.parse_args(); args.edits = None; args.html_only = False
    try:
        result = try_layouts(args)
    except (ValueError, KeyError, TypeError, OSError, BadZipFile, ValidationError, subprocess.TimeoutExpired) as error:
        parser.exit(2, f"Reviewed fitting stopped: {error}\n")
    if result["selected"] is None:
        parser.exit(2, "No reviewed candidate passed. Keep the gap and review fit-report.json.\n")
    print(f"Technical fit: {result['selected']}. Review {args.out / 'fit-report.json'}")


if __name__ == "__main__":
    main()
