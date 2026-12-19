"""Create a manual macOS Terminal launcher. This never starts the server."""
import argparse
import os
from pathlib import Path
from shlex import quote
from shutil import which
import sys


def install(lab, destination):
    if sys.prefix == sys.base_prefix:
        raise SystemExit("Activate the project's Python virtual environment first.")
    project = Path(__file__).resolve().parents[1]
    lab = lab.expanduser().resolve()
    venv = Path(sys.prefix).resolve()
    for item in (project/"backend/server.py", lab/"tools/mobility.py",
                 lab/"bin/ns3-replay", lab/"bin/live-worker", venv/"bin/netconvert"):
        if not item.is_file():
            raise SystemExit(f"Missing {item}")
    bins = [str(venv/"bin")]
    for name in ("gh", "cloudflared"):
        path = which(name)
        if not path:
            raise SystemExit(f"Missing {name}")
        bins.append(str(Path(path).absolute().parent))
    path = ":".join(dict.fromkeys(bins + ["/opt/homebrew/bin","/usr/local/bin",
                                          "/usr/bin","/bin","/usr/sbin","/sbin"]))
    script = f"""#!/bin/bash
set -eu
umask 077
unset SUMO_HOME PYTHONPATH PYTHONHOME
export PATH={quote(path)}
export VIRTUAL_ENV={quote(str(venv))}
cd {quote(str(project))}
echo 'Starting a temporary Roadside Lab session. Press Ctrl+C to stop.'
gh auth status --hostname github.com >/dev/null 2>&1 || {{
  echo 'Sign in with gh auth login on this Mac, then try again.'
  exit 1
}}
echo 'After the viewer code appears, refresh https://abhimanyusk13.github.io/kumar-handshake-demo/'
exec python -u backend/server.py {quote(str(lab))} --tunnel
"""
    if destination.is_symlink():
        raise SystemExit(f"Refusing to replace a link at {destination}")
    if destination.exists():
        if destination.read_text() != script:
            raise SystemExit(f"Choose a new --output path to preserve {destination}")
    else:
        with destination.open("x") as out:
            out.write(script)
    os.chmod(destination, 0o700)
    print(f"Created {destination}. No server is running from this installer.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("lab", type=Path)
    parser.add_argument("--output", type=Path,
                        default=Path.home() / "Desktop" / "Start Roadside Live.command")
    args = parser.parse_args()
    install(args.lab, args.output.expanduser())
