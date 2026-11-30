"""Prepare a screen copy of a completed client book for Discord attachment delivery."""

import shutil
import subprocess
import tempfile
from pathlib import Path

LIMIT = 9 * 1024 * 1024


def attachment(path):
    if path.stat().st_size <= LIMIT:
        return path.read_bytes()
    gs = shutil.which("gs")
    if not gs:
        raise ValueError(
            "The full book exceeds the Discord limit and the PDF compressor is unavailable."
        )
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "Client-Book.pdf"
        for resolution in (144, 96):
            try:
                subprocess.run(
                    [
                        gs,
                        "-q",
                        "-dSAFER",
                        "-dBATCH",
                        "-dNOPAUSE",
                        "-sDEVICE=pdfwrite",
                        "-dCompatibilityLevel=1.6",
                        "-dPDFSETTINGS=/ebook",
                        "-dAutoFilterColorImages=false",
                        "-dColorImageFilter=/DCTEncode",
                        "-dDownsampleColorImages=true",
                        f"-dColorImageResolution={resolution}",
                        "-dColorImageDownsampleThreshold=1.0",
                        f"-sOutputFile={target}",
                        str(path.resolve()),
                    ],
                    check=True,
                    timeout=120,
                    stdout=subprocess.DEVNULL,
                )
            except (subprocess.SubprocessError, OSError) as exc:
                raise ValueError("The PDF attachment could not be compressed.") from exc
            if 0 < target.stat().st_size <= LIMIT:
                return target.read_bytes()
    raise ValueError(
        "The book is too large for a Discord attachment after compression."
    )
