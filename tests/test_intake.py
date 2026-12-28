import subprocess
import sys

import pytest
from PIL import Image

from app.services import intake

from .conftest import jpeg_bytes


def test_image_format_of_a_photo(tmp_path):
    (tmp_path / "a").write_bytes(jpeg_bytes())
    assert intake.image_format(tmp_path / "a") == "JPEG"


def test_unreadable_file_is_refused(tmp_path):
    (tmp_path / "a").write_bytes(b"bukan gambar")
    with pytest.raises(intake.UnsupportedImage, match="bukan gambar yang bisa dibaca"):
        intake.image_format(tmp_path / "a")


def test_other_formats_are_refused(tmp_path):
    Image.new("RGB", (8, 8)).save(tmp_path / "a", format="GIF")
    with pytest.raises(intake.UnsupportedImage, match="format GIF tidak didukung"):
        intake.image_format(tmp_path / "a")


@pytest.mark.parametrize("path", ["/v1/pages", "/v1/tus"])
async def test_refusal_reaches_the_phone_as_415(client, path):
    bad = b"bukan gambar"
    if path == "/v1/pages":
        r = await client.post(path, files={"file": ("a.jpg", bad)}, data={"profile": "logbook_operasional"})
    else:
        tus = {"Tus-Resumable": "1.0.0"}
        r = await client.post(path, headers=tus | {"Upload-Length": str(len(bad)),
                                                   "Upload-Metadata": "profile bG9nYm9va19vcGVyYXNpb25hbA=="})
        url = r.headers["location"]
        r = await client.patch(url, content=bad, headers=tus | {
            "Upload-Offset": "0", "Content-Type": "application/offset+octet-stream"})
        assert r.headers["tus-resumable"] == "1.0.0"
        assert (await client.head(url, headers=tus)).status_code == 404  # dropped: it can never become valid
    assert r.status_code == 415 and r.json() == {"detail": "file bukan gambar yang bisa dibaca"}


@pytest.mark.parametrize("module", ["intake", "review", "retention", "pipeline"])
def test_logic_does_not_load_the_web_framework(module):
    code = f"import sys, app.services.{module}; sys.exit('fastapi' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
