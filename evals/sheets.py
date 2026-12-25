"""Does the finder of datasheets get real ones? Prints where from, and the first pages."""
import tempfile, time
from pathlib import Path
from benchmate.documents import pdf_pages
from benchmate.web import Web, WebError
from benchmate.workshop import datasheets
for part in ("STM32F405RG", "STM32F722RE", "STM32H743VI", "STM32G473CE", "BMI270", "BMP388"):
    began, web = time.monotonic(), Web()
    try:
        path, url = datasheets.from_web(part, web, Path(tempfile.mkdtemp()), lambda t: None)
        pages = pdf_pages(path, 3)
        print(f"#### {part} {url} {path.stat().st_size} bytes {time.monotonic() - began:.1f}s")
        print("\n".join(f"-- page {n}\n{t[:4500]}" for n, t in enumerate(pages, 1) if n < 3))
    except WebError as error:
        print(f"#### {part} NOTHING: {error} {time.monotonic() - began:.1f}s")
        for r in getattr(web, "last", [])[:12]:
            print("   ", r)
