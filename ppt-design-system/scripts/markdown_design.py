"""Read explicit Markdown design declarations and validate token-bound extensions."""

import re


HEX = re.compile(r"(?<![a-zA-Z0-9_/#])#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?(?![a-zA-Z0-9_])")
CSS = re.compile(r"(?<![\w-])(--[\w-]+|font-family)\s*:\s*([^;}`\n]+)", re.I)
SANS = re.compile(r"(?<![a-z0-9-])(?:(?:ui-)?sans[ -]serif|geist sans|noto sans(?: (?:sc|tc|jp|kr|hk))?"
                  r"|hiragino sans|pingfang sc|microsoft yahei(?: ui)?)(?![a-z0-9-])|[无無][衬襯][线線]", re.I)
SERIF = re.compile(r"(?<![a-z0-9-])(?:ui-serif|serif|times\b|georgia|garamond|baskerville|cambria|"
                   r"[a-z]*mincho|song\s*ti|sim\s*sun)(?![a-z0-9-])|明朝|[宋明][体體]", re.I)
SANS_FAMILIES = {"arial", "helvetica", "roboto", "inter", "system-ui"}
FONT_NEGATION = re.compile(r"\b(?:no|not|avoid|never|without|don['’]t)\b|禁止|不要|不用|避免", re.I)
PLACEHOLDER_REASONS = {"tbd", "todo", "placeholder", "n/a", "none", "as needed",
                       "all adaptations are acceptable", "待定", "待补", "占位", "按需"}
STYLE_PATH = r"(?:\./)?style\.md"
STYLE_BARE = rf"{STYLE_PATH}(?:#[\w%/-]+(?:[.:][\w%/-]+)*)?"
STYLE_TITLE = r"""(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\([^()]*\))"""
STYLE_LINK = (rf"\[[^\]]*\]\(\s*(?:{STYLE_PATH}(?:#[^\s()<>]+)?|<{STYLE_PATH}(?:#[^<>]+)?>)"
              rf"(?:\s+{STYLE_TITLE})?\s*\)")
STYLE_REFERENCE = re.compile(
    rf"(?:(?:see(?: also)?|refer to|per|as documented in)\s+|(?:见|详见|参见|参考)\s*)?"
    rf"(?:{STYLE_LINK}|{STYLE_BARE})"
    r"(?:\s+for\s+(?:the\s+)?(?:(?:full|more|further)\s+)?"
    r"(?:rationale|details|reason|reasoning|explanation|justification|context))?"
)


def normalize(color):
    color = color.upper()
    return color[:-2] if len(color) == 9 and color.endswith("FF") else color


def is_serif(font):
    return bool(SERIF.search(SANS.sub("", font)))


def has_extension_reason(statement):
    reason = " ".join(statement.casefold().replace("`", "").replace("*", "").split())
    unwrapped = re.sub(r"^[\W_]+|[\W_]+$", "", reason)
    # Match the complete reference in place to preserve prose after a link or sentence boundary.
    return bool(unwrapped and unwrapped not in PLACEHOLDER_REASONS
                and not STYLE_REFERENCE.fullmatch(reason.rstrip(" .。!！?？")))


def source_declarations(raw):
    lines = raw.decode("utf-8-sig").splitlines()
    colors, fonts, named, literals, aliases = {}, {}, {}, {}, {}
    sans_lines, serif_lines = set(), set()

    def add_color(value, locations, name=None, namespace=None):
        value = normalize(value)
        colors.setdefault(value, set()).update(locations)
        if name:
            named.setdefault((name, value), set()).update(locations)
            literals.setdefault((namespace, name), {}).setdefault(value, set()).update(locations)

    def color_field(namespace, name, value, locations):
        if match := HEX.fullmatch(value):
            add_color(match[0], locations, name, namespace)
        elif match := re.fullmatch(r"(?:var\(\s*--([\w-]+)\s*\)|\{colors\.([\w-]+)\})", value):
            target = ("css", match[1]) if match[1] else ("yaml", match[2])
            aliases.setdefault((namespace, name), {}).setdefault(target, set()).update(locations)

    def add_font(value, locations):
        value = ", ".join(part.strip().strip("\"'") for part in value.split(","))
        if value and all(re.fullmatch(r"[\w -]+", part.strip()) for part in value.split(",")):
            fonts.setdefault(value, set()).update(locations)
            if any(SANS.search(part) or part.strip().casefold() in SANS_FAMILIES for part in value.split(",")):
                sans_lines.update(locations)
            if is_serif(value):
                serif_lines.update(locations)

    end = 0
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() in {"---", "..."}), 0)
        if end:
            from yaml import MappingNode, ScalarNode, SequenceNode, YAMLError, compose

            def walk(node, keys=(), ancestors=(), key_line=None):
                if id(node) in ancestors:  # YAML permits recursive aliases.
                    return
                parents = (*ancestors, id(node))
                if isinstance(node, MappingNode):
                    for key, value in node.value:
                        if isinstance(key, ScalarNode):
                            walk(value, (*keys, key.value), parents, key.start_mark.line + 2)
                elif isinstance(node, SequenceNode):
                    for value in node.value:
                        walk(value, keys, parents, key_line)
                elif isinstance(node, ScalarNode):
                    start, end = node.start_mark, node.end_mark
                    line = start.line + 2
                    name = keys[-1] if keys else ""
                    value = node.value.strip()
                    locations = {line, key_line} if key_line else {line}
                    groups = {key.casefold() for key in keys}
                    explicit = set()
                    for offset in range(start.line, end.line + 1):
                        left = start.column if offset == start.line else 0
                        right = end.column if offset == end.line else None
                        for match in HEX.finditer(lines[offset + 1][left:right]):
                            if match[0] in value:
                                literal_line = offset + 2
                                explicit.add(literal_line)
                                add_color(match[0], {literal_line})
                    if HEX.fullmatch(value) or groups & {"colors", "palette"}:
                        color_field("yaml", name, value, locations | explicit)
                    if groups & {"fonts", "font", "font-family", "fontfamily", "font_family", "font-stack"}:
                        add_font(value, locations)

            # Bound only the frontmatter. The Markdown body stays available even if it is plain prose.
            try:
                walk(compose("\n".join(lines[1:end])))
            except YAMLError as error:
                raise ValueError(f"Invalid Markdown YAML frontmatter: {error}") from error

    for line, value in enumerate(lines, 1):
        if end and line <= end + 1:
            continue
        value = re.sub(r"(?:https?://|\]\()[^\s)]+", "", value)
        for match in HEX.finditer(value):
            add_color(match[0], {line})
        for name, item in CSS.findall(value):
            item = item.split("/*", 1)[0].strip()
            property_name = name.lower()
            if property_name in {"font-family", "--font"} or property_name.startswith(("--font-", "--font_")):
                add_font(item, {line})
            elif name.startswith("--"):
                color_field("css", name[2:], item, {line})
        for clause in re.split(r"[,.;，。；]", value):
            for match in SANS.finditer(clause):
                if FONT_NEGATION.search(clause[:match.start()]):
                    continue
                if not match[0].startswith(("无", "無")):
                    add_font(match[0], {line})
                sans_lines.add(line)
            for match in re.finditer(r"`([\w -]+)`", clause):
                if is_serif(match[1]) and not FONT_NEGATION.search(clause[:match.start()]):
                    add_font(match[1], {line})
        if value.lstrip().startswith("|"):
            cells = value.strip().strip("|").split("|")
            for name in re.findall(r"`--([\w-]+)`", cells[0]):
                for cell in cells[1:]:
                    color_field("css", name, cell.strip().strip("`"), {line})

    # Follow all definitions so that cycles, dangling targets and late conflicts cannot supply evidence.
    for start in aliases:
        todo, active, visited = [(start, False)], set(), set()
        values, locations = set(), set()
        while todo:
            ref, leaving = todo.pop()
            if leaving:
                active.remove(ref)
                visited.add(ref)
                continue
            if ref in visited:
                continue
            if ref in active or (ref not in literals and ref not in aliases):
                break
            active.add(ref)
            todo.append((ref, True))
            for value, source in literals.get(ref, {}).items():
                values.add(value)
                locations.update(source)
            for target, source in aliases.get(ref, {}).items():
                todo.append((target, False))
                locations.update(source)
        else:
            if len(values) == 1:
                named.setdefault((start[1], next(iter(values))), set()).update(locations)
    return lines, colors, named, fonts, sans_lines, serif_lines


def markdown_draft(raw, fingerprint):
    _, colors, named, fonts, _, _ = source_declarations(raw)
    palette, types, evidence = {}, {}, {}

    def record(identifier, description, locations):
        evidence[identifier] = {"page": 1, "region": [0, 0, 100, 100], "lines": sorted(locations),
                                "finding": f"Line(s) {', '.join(map(str, sorted(locations)))} declare {description}."}

    named_values = {value for _, value in named}
    for (name, value), locations in [*named.items(), *((("", val), locs) for val, locs in colors.items()
                                                       if val not in named_values)]:
        base = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")[:45]
        if not base or not base[0].isalpha():
            base = f"hex-{value[1:].lower()}"
        token = base
        number = 2
        while token in palette:
            token = f"{base}-{number}"
            number += 1
        palette[token] = value
        record(f"color-{len(palette)}", f"`{token}` as `{value}`", locations)
    font_draft = []
    for i, (font, locations) in enumerate(fonts.items(), 1):
        name = f"font-{i}"
        types[name] = {"font": font}
        record(name, f"`{name}` as font `{font}`", locations)
        font_draft.append({"font": font, "lines": sorted(locations)})
    system = {
        "version": 1, "source": {"kind": "markdown", "sha256": fingerprint, "pages": 1},
        "families": {}, "evidence": evidence, "rules": {},
        "tokens": {"colors": palette, "type": types, "radii": {}, "strokes": {}},
        "token_rules": {}, "motifs": {}, "patterns": {},
    }
    return system, font_draft


def markdown_issues(system, raw):
    lines, colors, named, fonts, sans, serif = source_declarations(raw)
    color_lines = {line for group in (*colors.values(), *named.values()) for line in group}
    font_lines = {line for group in fonts.values() for line in group} | sans | serif
    token_rules, rules = system["token_rules"], system["rules"]

    def extended(token, declarations):
        rule_id = token_rules[token]
        rule = rules[rule_id]
        if (rule["kind"] != "extended" or not has_extension_reason(rule["statement"])
                or sum(ref == rule_id for ref in token_rules.values()) != 1):
            return False
        cited = [line for ref in rule["evidence"] for line in system["evidence"][ref].get("lines", [])]
        return (bool(cited) and all(0 < line <= len(lines) and lines[line - 1].strip() for line in cited)
                and (not declarations or bool(declarations.intersection(cited))))

    guidance = "bind this token to its own extended rule with a specific statement and matching Markdown evidence.lines"
    allowed = ", ".join(sorted(colors)) or "(none declared)"
    for key, value in system["tokens"]["colors"].items():
        token = f"colors.{key}"
        if normalize(value) not in colors and not extended(token, color_lines):
            yield f"markdown-color: {token}={value}; allowed palette: {allowed}; {guidance}"
    if sans and not serif:
        basis = ", ".join(map(str, sorted(sans)))
        for key, style in system["tokens"]["type"].items():
            token = f"type.{key}"
            if is_serif(style["font"]) and not extended(token, font_lines):
                yield f"markdown-font: {token}={style['font']}; sans-serif system at lines {basis}; {guidance}"
