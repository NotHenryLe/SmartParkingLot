"""A plain pytest never touches the production media folder.

app.main creates settings.media_dir when it is imported. Its default, /app/media, is the
container's path: a GitHub runner cannot create it, and on Windows it silently becomes
D:\\app\\media. conftest.py points MEDIA_DIR at a throwaway folder for every run.
"""

from pathlib import Path

from app.config import settings


def test_the_media_dir_is_a_throwaway_folder_not_the_containers():
    media = Path(settings.media_dir)
    assert media.name.startswith("spl-pytest-media-"), media
    assert media.is_dir()
