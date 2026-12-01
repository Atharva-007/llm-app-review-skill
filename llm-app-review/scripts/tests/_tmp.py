"""Where the unit tests put their temporary files: the operating system's temp folder by default (each test cleans up after itself).
Set the environment variable LLM_APP_REVIEW_TMP to use another folder. Imported by the test modules."""
import os
import tempfile
from pathlib import Path

_folder = os.environ.get("LLM_APP_REVIEW_TMP")
if _folder:
    Path(_folder).mkdir(parents=True, exist_ok=True)
    tempfile.tempdir = _folder
