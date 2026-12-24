"""Prints a screenshot into the log as text, for machines whose files can't be fetched."""

import base64
import io
import textwrap

from PIL import ImageGrab


def picture(name: str) -> None:
    image = ImageGrab.grab(all_screens=True).convert("RGB")
    image.thumbnail((1280, 1280))
    data = io.BytesIO()
    image.save(data, "JPEG", quality=62)
    print(f"=====PICTURE {name}")
    print("\n".join(textwrap.wrap(base64.b64encode(data.getvalue()).decode(), 2000)))
    print("=====END", flush=True)
