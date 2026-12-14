"""Build an unapproved copy map from the visible copy of a compiled manuscript."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import BadZipFile

from jsonschema import ValidationError

from check_manuscript_copy import normalize, pack_model, targets, width_chars
from compile_story import check_manuscript
from design_replay import load


def searchable(original):
    chars, offsets, gap = [], [], None
    for char, start, end in width_chars(original):
        if char.isspace():
            if chars:
                gap = (gap[0] if gap else start, end)
            continue
        if gap:
            chars.append(" ")
            offsets.append(gap)
            gap = None
        chars.append(char)
        offsets.append((start, end))
    return "".join(chars), offsets


def target_record(address):
    if address[0] == "layer":
        return {"page": address[1], "layers": list(address[2:])}
    record = {"path": address[1]}
    if len(address) == 3:
        record["data_path"] = address[2]
    return record


def build_map(raw, copy):
    original = raw.decode("utf-8")
    text, offsets = searchable(original)
    needles = {key: normalize(value) for key, value in copy.items() if value.strip()}
    claimed = bytearray(len(original))
    matched = {}
    for key in sorted(needles, key=lambda key: -len(needles[key])):
        needle = needles[key]
        if not needle:
            continue
        position = text.find(needle)
        while position >= 0:
            start = offsets[position][0]
            end = offsets[position + len(needle) - 1][1]
            if claimed.find(b"\1", start, end) == -1 and normalize(original[start:end]) == needle:
                claimed[start:end] = b"\1" * (end - start)
                matched[key] = (start, end)
                break
            position = text.find(needle, position + 1)

    intervals = []
    end = 0
    for start, next_end in [*sorted(matched.values()), (len(original), len(original))]:
        gap = original[end:start]
        if gap.strip():
            intervals.append((end + len(gap) - len(gap.lstrip()), end + len(gap.rstrip())))
        if start < next_end:
            intervals.append((start, next_end))
        end = next_end
    ids = {interval: f"f{index}" for index, interval in enumerate(intervals, 1)}
    records = []
    for key in needles:
        record = target_record(key)
        if key in matched:
            record.update(origin="source", fragments=[ids[matched[key]]])
        else:
            record["origin"] = "added"
        records.append(record)
    return {"version": 1, "original_sha256": sha256(raw).hexdigest(),
            "fragments": [{"id": ids[start, end], "start": start, "end": end} for start, end in intervals],
            "targets": records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manuscript", type=Path)
    parser.add_argument("--original", required=True, type=Path, help="Original copy in UTF-8")
    parser.add_argument("--pack", required=True, type=Path, help="Design pack directory or ZIP")
    parser.add_argument("--out", required=True, type=Path, help="New copy-map file")
    args = parser.parse_args()
    try:
        manuscript = load(args.manuscript)
        check_manuscript(manuscript)
        model, _, _ = pack_model(args.pack, manuscript, None)
        copy, _ = targets(manuscript, *model)
        mapping = build_map(args.original.read_bytes(), copy)
        encoded = (json.dumps(mapping, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        with args.out.open("xb") as output:
            output.write(encoded)
    except (ValueError, TypeError, KeyError, OSError, ValidationError, BadZipFile) as error:
        parser.exit(2, f"Copy map could not be written: {error}\n")
    print(f"Copy map written to {args.out}. Run check_manuscript_copy.py to verify it.")


if __name__ == "__main__":
    main()
