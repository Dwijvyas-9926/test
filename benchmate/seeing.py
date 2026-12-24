"""Reads text from a picture with the text recognition that is built into Windows. Offline.

Some programs draw their own buttons and tell Windows nothing about them. Their text can still be
read from the screen, together with where it is, and clicked there.
"""

from __future__ import annotations

import asyncio
import struct

from .system import ControlError

Line = tuple[str, tuple[int, int, int, int]]  # the text, and left, top, right, bottom


def read(image, grow: int = 2) -> list[Line]:
    """Every line of text in a picture. Small letters are read better when enlarged."""
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        raise ControlError("Windows has no text recognition for your language installed.")
    if max(image.size) * grow > OcrEngine.max_image_dimension:
        grow = 1
    big = image.convert("RGBA").resize((image.width * grow, image.height * grow))
    writer = DataWriter()
    writer.write_bytes(big.tobytes())
    bitmap = SoftwareBitmap.create_copy_from_buffer(
        writer.detach_buffer(), BitmapPixelFormat.RGBA8, big.width, big.height)

    async def recognise():
        return await engine.recognize_async(bitmap)
    lines = []
    for line in asyncio.run(recognise()).lines:
        boxes = [w.bounding_rect for w in line.words]
        lines.append((line.text, (
            int(min(b.x for b in boxes) / grow), int(min(b.y for b in boxes) / grow),
            int(max(b.x + b.width for b in boxes) / grow),
            int(max(b.y + b.height for b in boxes) / grow),
        )))
    return lines


def window(handle: int):
    """A picture of one window, even while other windows cover it."""
    import ctypes
    from ctypes import wintypes

    from PIL import Image

    user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    for call in (user32.GetWindowDC, gdi32.CreateCompatibleDC, gdi32.CreateCompatibleBitmap,
                 gdi32.SelectObject):
        call.restype = ctypes.c_void_p
    place = wintypes.RECT()
    user32.GetWindowRect(wintypes.HWND(handle), ctypes.byref(place))
    width, height = place.right - place.left, place.bottom - place.top
    if width <= 0 or height <= 0:
        raise ControlError("That window has no size.")
    source = ctypes.c_void_p(user32.GetWindowDC(wintypes.HWND(handle)))
    memory = ctypes.c_void_p(gdi32.CreateCompatibleDC(source))
    bitmap = ctypes.c_void_p(gdi32.CreateCompatibleBitmap(source, width, height))
    try:
        old = ctypes.c_void_p(gdi32.SelectObject(memory, bitmap))
        user32.PrintWindow(wintypes.HWND(handle), memory, 2)  # 2: also what the graphics card drew
        gdi32.SelectObject(memory, old)
        # BITMAPINFOHEADER for 32 bits a pixel. A negative height means top row first.
        header = struct.pack("<IiiHHI", 40, width, -height, 1, 32, 0) + bytes(32)
        pixels = ctypes.create_string_buffer(width * height * 4)
        gdi32.GetDIBits(memory, bitmap, 0, height, pixels, header, 0)
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory)
        user32.ReleaseDC(wintypes.HWND(handle), source)
    return Image.frombuffer("RGB", (width, height), pixels.raw, "raw", "BGRX", 0, 1)


def screen(area: tuple[int, int, int, int]) -> list[Line]:
    """The text in one part of the screen, placed in screen coordinates."""
    from PIL import ImageGrab

    left, top = area[:2]
    return [
        (text, (left + a, top + b, left + c, top + d))
        for text, (a, b, c, d) in read(ImageGrab.grab(area, all_screens=True))
    ]
