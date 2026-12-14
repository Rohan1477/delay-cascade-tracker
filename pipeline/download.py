"""Find the month's BTS file: a local copy first, then BTS, then the Internet Archive."""

import http.client
import shutil
import urllib.request
import zipfile
from pathlib import Path

from pipeline import config
from pipeline.errors import PipelineError


def get_zip() -> Path:
    """Return the path of the month's zip, downloading it if it is not there yet."""
    path = config.RAW_DIR / config.BTS_FILENAME.format(year=config.YEAR, month=config.MONTH)
    if path.exists():
        print(f"Using the local file {path}")
        return path

    problems = []
    for template in (config.BTS_URL, config.ARCHIVE_URL):
        url = template.format(year=config.YEAR, month=config.MONTH)
        try:
            download(url, path)
        except (OSError, http.client.HTTPException, zipfile.BadZipFile) as error:
            problems.append(f"  {url}\n    ({error})")
        else:
            print(f"Downloaded from {url}")
            return path
    raise PipelineError(
        "Could not download the data. Open one of these links in a browser:\n"
        + "\n".join(problems)
        + f"\nand put the file, still zipped, in this folder:\n  {path.parent}"
    )


def download(url: str, path: Path) -> None:
    """Save `url` to `path`. `path` only ever appears once the file is complete."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    try:
        with urllib.request.urlopen(url, timeout=60) as response, open(partial, "wb") as out:
            shutil.copyfileobj(response, out)
        if not zipfile.is_zipfile(partial):
            raise zipfile.BadZipFile("what arrived is not a complete zip file")
        partial.rename(path)
    finally:
        partial.unlink(missing_ok=True)
