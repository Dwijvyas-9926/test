"""PowerPoint files with a design of their own: wide, calm, one idea on each slide. The look sits
in the master slide, so what the user adds later looks the same."""

from __future__ import annotations

import copy
import math
import re
from datetime import date
from pathlib import Path

INK, PALE, ACCENT = "1F3347", "EEF2F5", "2A78B8"
COLOURS = {"dk2": INK, "lt2": PALE, "accent1": ACCENT, "accent2": "C8742B", "accent3": "3C8D6B",
           "accent4": "7A5EA8", "accent5": "4C9BB0", "accent6": "B24A5A", "hlink": ACCENT}
WIDTH, HEIGHT = 12192000, 6858000
LEFT, INSIDE = 838200, 10515600  # where text begins, and how wide it may be
PER_SLIDE = 9  # points; more than that go on to another slide
DRAWN = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
SHOWN = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
SHORT = 38  # letters before a colon that are shown in bold


def write(path: Path, title: str, slides: list[dict], below: str = "") -> None:
    """slides: [{"title": ..., "points": [...], "picture": a path}]. A point that begins with "- "
    belongs to the one above it."""
    from pptx import Presentation

    show = Presentation()
    show.slide_width, show.slide_height = WIDTH, HEIGHT
    _design(show)
    show.core_properties.title = title
    first = show.slides.add_slide(show.slide_layouts[0])
    first.shapes.title.text = title
    first.placeholders[1].text = below or f"{date.today():%d %B %Y}".lstrip("0")
    for slide in slides:
        name = str(slide.get("title", "")).strip()
        points = [str(p).strip() for p in slide.get("points") or [] if str(p).strip()]
        picture = Path(str(slide.get("picture") or ""))
        each = math.ceil(len(points) / math.ceil(len(points) / PER_SLIDE)) if points else 1
        parts = [points[i:i + each] for i in range(0, len(points), each)] or [[]]
        for i, part in enumerate(parts):
            _page(show, name if not i else f"{name} (continued)", part,
                  picture if not i and picture.is_file() else None)
    for number, page in enumerate(show.slides, 1):
        if number > 1:
            _foot(page, title)
    show.save(str(path))


def _page(show, title: str, points: list[str], picture: Path | None) -> None:
    from PIL import UnidentifiedImageError
    from pptx.util import Pt

    page = show.slides.add_slide(show.slide_layouts[1 if points else 5])
    page.shapes.title.text = title
    wide = INSIDE
    if picture:
        room = (LEFT + INSIDE * 45 // 100, INSIDE * 55 // 100) if points else (LEFT, INSIDE)
        try:
            image = page.shapes.add_picture(str(picture), 0, 0)
        except (OSError, UnidentifiedImageError, ValueError):
            image = None
        if image is not None:
            size = min(room[1] / image.width, 4500000 / image.height)
            image.width, image.height = int(image.width * size), int(image.height * size)
            image.left = room[0] + (room[1] - image.width) // 2
            image.top = 1500000 + (4500000 - image.height) // 2
            wide = INSIDE * 43 // 100
    if not points:
        return
    holder = page.placeholders[1]
    top, height = holder.top, holder.height
    holder.left, holder.top, holder.width, holder.height = LEFT, top, wide, height
    letters = sum(len(p) + 25 for p in points) * INSIDE // wide
    size = 24 if letters < 330 else 20 if letters < 620 else 18 if letters < 850 else 16
    for i, point in enumerate(points):
        line = holder.text_frame.paragraphs[0] if not i else holder.text_frame.add_paragraph()
        below = re.match(r"(?:[-*•–]|\d+[.)])\s+", point)
        line.level = 1 if below and i and point[0] == "-" else 0
        text = point[below.end():] if below else point
        lead = re.match(rf"([^:.]{{2,{SHORT}}}:) (?=\S)", text)
        for words, bold in ((lead[1], True), (text[lead.end(1):], False)) if lead else (
                (text, False),):
            run = line.add_run()
            run.text, run.font.size = words, Pt(size - 2 * line.level)
            if bold:
                run.font.bold = True


def _foot(page, title: str) -> None:
    """The name of the presentation and the number of the slide, as the layout places them."""
    for shape in page.slide_layout.placeholders:
        kind = shape.element.find(f".//{SHOWN}ph").get("type")
        if kind in ("ftr", "sldNum"):
            new = copy.deepcopy(shape.element)
            page.shapes._spTree.append(new)
            if kind == "ftr":
                page.shapes[-1].text_frame.text = title[:80]


def _design(show) -> None:
    from pptx.opc.constants import RELATIONSHIP_TYPE
    from pptx.oxml import parse_xml

    master = show.slide_master
    theme = master.part.part_related_by(RELATIONSHIP_TYPE.THEME)
    look = theme.blob.decode("utf-8")
    for name, colour in COLOURS.items():
        look = re.sub(rf"(<a:{name}>)<a:srgbClr val=\"\w+\"/>", rf'\1<a:srgbClr val="{colour}"/>',
                      look)
    font = '<a:latin typeface="Calibri"/>'
    look = look.replace(font, '<a:latin typeface="Segoe UI Semibold"/>', 1).replace(
        font, '<a:latin typeface="Segoe UI"/>')
    theme._blob = look.encode("utf-8")
    styles = master.element.find(f"{SHOWN}txStyles")
    head = styles.find(f"{SHOWN}titleStyle/{DRAWN}lvl1pPr")
    head.set("algn", "l")
    head.find(f"{DRAWN}defRPr").set("sz", "3000")
    head.find(f".//{DRAWN}schemeClr").set("val", "tx2")
    for level, (size, before) in enumerate(((2000, 1000), (1800, 400), (1600, 300)), 1):
        body = styles.find(f"{SHOWN}bodyStyle/{DRAWN}lvl{level}pPr")
        body.find(f"{DRAWN}defRPr").set("sz", str(size))
        space = body.find(f"{DRAWN}spcBef")
        space.clear()
        space.append(parse_xml(f'<a:spcPts xmlns:a="{DRAWN[1:-1]}" val="{before}"/>'))
        body.set("marL", str(285750 * level))
        body.set("indent", "-285750")
        if level == 1:
            body.insert(1, parse_xml(f'<a:buClr xmlns:a="{DRAWN[1:-1]}"><a:schemeClr '
                                     'val="accent1"/></a:buClr>'))
    places = {0: (LEFT, 420000, INSIDE, 900000), 1: (LEFT, 1500000, INSIDE, 4600000),
              11: (LEFT, 6350000, 7000000, 300000), 12: (10744200, 6350000, 609600, 300000)}
    for holder in [*master.placeholders, *show.slide_layouts[1].placeholders,
                   *show.slide_layouts[5].placeholders]:
        index = {"title": 0, "body": 1, "ftr": 11, "sldNum": 12}.get(
            holder.element.find(f".//{SHOWN}ph").get("type"), holder.placeholder_format.idx)
        if index in places:
            holder.left, holder.top, holder.width, holder.height = places[index]
        if index == 0:
            _anchor(holder, "b")
        if index in (11, 12):
            holder.element.find(f".//{DRAWN}bodyPr").set("lIns", "0")
        if index == 11:
            for level in holder.element.iter(f"{DRAWN}lvl1pPr"):
                level.set("algn", "l")
    _cover(show.slide_layouts[0])


def _cover(layout) -> None:
    """The first slide: the title large on a dark ground."""
    from pptx.dml.color import RGBColor
    from pptx.oxml import parse_xml

    layout.background.fill.solid()
    layout.background.fill.fore_color.rgb = RGBColor.from_string(INK)
    for holder in layout.placeholders:
        index = holder.placeholder_format.idx
        if index > 1:
            holder.element.getparent().remove(holder.element)
            continue
        holder.left, holder.width = LEFT, INSIDE
        holder.top, holder.height = (1700000, 2300000) if index == 0 else (4200000, 900000)
        _anchor(holder, "b" if index == 0 else "t")
        style = holder.element.find(f".//{DRAWN}lstStyle")
        style.clear()
        size, colour = ("4800", "bg1") if index == 0 else ("2000", "bg2")
        style.append(parse_xml(
            f'<a:lvl1pPr xmlns:a="{DRAWN[1:-1]}" marL="0" indent="0" algn="l"><a:buNone/>'
            f'<a:defRPr sz="{size}"><a:solidFill><a:schemeClr val="{colour}"/></a:solidFill>'
            "</a:defRPr></a:lvl1pPr>"))


def _anchor(holder, where: str) -> None:
    body = holder.element.find(f".//{DRAWN}bodyPr")
    body.set("anchor", where)
    body.set("lIns", "0")
    for fitting in body:
        body.remove(fitting)
    from pptx.oxml import parse_xml
    body.append(parse_xml(f'<a:normAutofit xmlns:a="{DRAWN[1:-1]}"/>'))
