"""Start the Design Agent folder's mcp_server.py (path given as the first argument).

The real tools live in that folder, so updating mcp_server.py there needs no
new extension.

Claude Desktop can pass the folder setting through unexpanded (for example the
manifest default "${HOME}/Projects/Design Agent"), so this expands ${HOME},
$HOME, %USERPROFILE% and ~ itself, and reads a relative path from the home
folder rather than from Claude's working folder (C:\\Windows\\System32).
"""
import os
import re
import runpy
import sys
from pathlib import Path


def project_folder(raw: str) -> Path:
    text = raw.strip().strip('"').strip()
    home = str(Path.home())
    # HOME is often not set on Windows, so substitute it directly.
    text = re.sub(r"\$\{HOME\}|\$HOME\b", lambda _m: home, text)
    text = os.path.expanduser(os.path.expandvars(text))
    path = Path(text)
    if not path.is_absolute():
        path = Path(home) / path
    return path.resolve()


if len(sys.argv) < 2:
    sys.exit("usage: launcher.py <Design Agent folder>")
folder = project_folder(sys.argv[1])
server = folder / "mcp_server.py"
if not server.is_file():
    sys.exit(
        f"mcp_server.py not found in {folder} (setting was {sys.argv[1]!r}). "
        "Set 'Design Agent folder' in Claude > Settings > Extensions > Design Tools."
    )
sys.argv = [str(server)]
sys.path.insert(0, str(folder))
runpy.run_path(str(server), run_name="__main__")
