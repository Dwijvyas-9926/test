"""Pictures of 3D parts, drawn from their triangles without a graphics card."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw, ImageFont

PAPER, INK, MUTED = (250, 250, 248), (38, 40, 44), (110, 114, 120)


@dataclass
class Part:
    corners: np.ndarray  # triangles, n x 3 x 3
    colour: tuple[int, int, int]
    lift: float = 0.0  # moved up in the picture


def _camera(turn: float, tilt: float) -> np.ndarray:
    """Rows: to the right in the picture, up in the picture, towards the viewer."""
    a, b = np.radians(turn), np.radians(tilt)
    right = np.array([np.cos(a), np.sin(a), 0])
    back = np.array([np.sin(a) * np.cos(b), -np.cos(a) * np.cos(b), np.sin(b)])
    return np.array([right, np.cross(back, right), back])


def draw(parts: list[Part], width: int, height: int, turn: float = -35, tilt: float = 28,
         margin: float = 0.08) -> Image.Image:
    """Seen from far away, so what is parallel stays parallel. turn: 0 looks at the front."""
    fine = 2
    w, h = width * fine, height * fine
    camera = _camera(turn, tilt)
    seen = [((p.corners + [0, 0, p.lift]) @ camera.T).astype(np.float32) for p in parts]
    every = np.concatenate([s.reshape(-1, 3) for s in seen])
    low, high = every.min(0), every.max(0)
    scale = min(w * (1 - 2 * margin) / (high[0] - low[0]),
                h * (1 - 2 * margin) / (high[1] - low[1]))
    middle = (low + high) / 2
    picture = np.full((h, w, 3), PAPER, dtype=np.float32)
    depth = np.full((h, w), -1e9, dtype=np.float32)
    facing = np.zeros((h, w, 3), dtype=np.float32)  # which way each point looks
    light = np.array([-0.35, 0.55, 0.76])
    for part, points in zip(parts, seen):
        flat = points.copy()
        flat[..., 0] = (points[..., 0] - middle[0]) * scale + w / 2
        flat[..., 1] = h / 2 - (points[..., 1] - middle[1]) * scale
        normals = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
        length = np.linalg.norm(normals, axis=1)
        keep = length > 1e-9
        flat, normals = flat[keep], normals[keep] / length[keep, None]
        flat, normals = flat[normals[:, 2] > 1e-4], normals[normals[:, 2] > 1e-4]
        shade = 0.42 + 0.58 * np.clip(normals @ light, 0, 1)
        for triangle, dark, normal in zip(flat, shade, normals):
            _fill(picture, depth, facing, triangle, np.array(part.colour) * dark, normal)
    _outline(picture, depth, facing, scale)
    done = Image.fromarray(np.clip(picture, 0, 255).astype(np.uint8))
    return done.resize((width, height), Image.LANCZOS)


def _fill(picture, depth, facing, corners, colour, normal) -> None:
    h, w = depth.shape
    x0, y0 = np.floor(corners[:, :2].min(0)).astype(int)
    x1, y1 = np.ceil(corners[:, :2].max(0)).astype(int) + 1
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, w), min(y1, h)
    if x0 >= x1 or y0 >= y1:
        return
    (ax, ay, az), (bx, by, bz), (cx, cy, cz) = corners
    area = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
    if abs(area) < 1e-9:
        return
    x = np.arange(x0, x1, dtype=np.float32) + 0.5
    y = (np.arange(y0, y1, dtype=np.float32) + 0.5)[:, None]
    u = ((x - ax) * (cy - ay) - (cx - ax) * (y - ay)) / area
    v = ((bx - ax) * (y - ay) - (x - ax) * (by - ay)) / area
    z = az + u * (bz - az) + v * (cz - az)
    there = depth[y0:y1, x0:x1]
    hit = (u >= -1e-4) & (v >= -1e-4) & (u + v <= 1.0001) & (z > there)
    there[hit] = z[hit]
    picture[y0:y1, x0:x1][hit] = colour
    facing[y0:y1, x0:x1][hit] = normal


def _outline(picture, depth, facing, scale) -> None:
    """Dark lines where a face ends, and none on what is round."""
    edge = np.zeros(depth.shape, dtype=bool)
    for axis in (0, 1):
        a = [slice(None), slice(None)]
        b = [slice(None), slice(None)]
        a[axis], b[axis] = slice(1, None), slice(None, -1)
        a, b = tuple(a), tuple(b)
        jump = np.abs(depth[a] - depth[b]) > 0.6 + 3 / scale
        change = (np.einsum("...i,...i", facing[a], facing[b]) < 0.88) & (
            (depth[a] > -1e8) | (depth[b] > -1e8)) | jump
        edge[a] |= change
        edge[b] |= change
    picture[edge] = picture[edge] * 0.35 + np.array(INK) * 0.65


def sheet(views: list[tuple[Image.Image, str]], title: str, lines: list[str]) -> Image.Image:
    """The views next to each other with a title above and facts below."""
    big, small = _font(30), _font(20)
    width = sum(v.width for v, _ in views) + 40
    tall = max(v.height for v, _ in views)
    page = Image.new("RGB", (width, tall + 110 + 28 * len(lines)), PAPER)
    pen = ImageDraw.Draw(page)
    pen.text((28, 20), title, INK, big)
    x = 20
    for view, name in views:
        page.paste(view, (x, 62))
        pen.text((x + 12, 62 + tall - 6), name, MUTED, small)
        x += view.width
    for n, line in enumerate(lines):
        pen.text((32, tall + 96 + 28 * n), line, INK, small)
    return page


def _font(size: int):
    for name in ("segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)
