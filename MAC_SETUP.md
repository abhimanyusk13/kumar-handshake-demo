# Run Roadside Lab from a Mac mini

**One-time setup for Codex CLI.** Build the private dependencies, verify the real engine locally and create a manual launcher. Finish with the server and tunnel stopped. Do not start a public tunnel, write to GitHub or install any service during setup.

## Prepare a local working area

1. Use a fresh private directory such as `~/RoadsideLive`. Use the main branch of [kumar-handshake-demo](https://github.com/abhimanyusk13/kumar-handshake-demo). A [ZIP of main](https://github.com/abhimanyusk13/kumar-handshake-demo/archive/refs/heads/main.zip) works if local Git lacks SHA-256 repository support. Run the commands below in its extracted project root.
2. Look in the current lab folder and Downloads for `Kumar-Vehicular-Lab-Extended.zip` or an extracted lab with `src/session.hpp`, `tools/mobility.py`, `tools/ns3_replay.cpp`, `tests/ns3_check.py` and the Makefile. Copy the source to a separate, stable local directory outside the public project. Preserve existing results. Use this working copy's absolute path as `LAB`. If the original lab lacks the required files, ask for the extended archive. Keep the lab private.
3. Check the Apple command line tools, Homebrew, Python 3.12, OpenSSL 3.5+ with ML-DSA, NTL, GMP, pkg-config, GitHub CLI and cloudflared. Install missing dependencies only. Homebrew formulae include `python@3.12 openssl@3 ntl gmp pkgconf gh cloudflared`. Use an isolated Python environment. No global pip changes, login items, launchd, cron, network port forwarding or DNS changes.
4. Check `pkg-config --exists ns3-internet ns3-point-to-point ns3-traffic-control`. Reuse a compatible native ns-3 if available. Otherwise build [ns-3.44](https://www.nsnam.org/releases/ns-3-44/) in a separate user-writable prefix with CMake and C++20. Enable internet, point-to-point and traffic-control with their dependencies. Disable tests and examples for this build. Use its installed pkg-config directory on `PKG_CONFIG_PATH`. Set the executable's library rpath to the local install if required, so it also works from a new Terminal. Keep the build native to Apple Silicon.

## Build and verify

Set `LAB` in the current shell before continuing. Use a new virtual environment and a clean lab working copy. The pinned packages target CPython 3.12 on Apple Silicon.

```sh
set -e
unset SUMO_HOME PYTHONPATH PYTHONHOME
"$(brew --prefix python@3.12)/bin/python3.12" -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
python -m pip check
netconvert --version
make -B -C "$LAB" bin/ns3-replay
python "$LAB/tests/ns3_check.py" "$LAB/bin/ns3-replay"
bash backend/build-worker.sh "$LAB" "$LAB/bin/live-worker"
python tests/live_backend.py -v
python backend/selftest.py "$LAB"
python backend/install-launcher.py "$LAB"
bash -n "$HOME/Desktop/Start Roadside Live.command"
```

The backend tests use loopback and mocked announcements. The unpaced engine test opens no server. Require 200 vehicles, 400 contacts in each mode, 400 verified reports and 800 audit entries. Resolve local build or runtime issues and rerun failed tests. Never replace a failed live measurement with a saved row.

Check `gh auth status --hostname github.com` privately. The operator needs repository contents write access for the launcher. If sign-in is missing, have the operator complete the normal GitHub CLI sign-in. Never print or store a token in project files or the launcher. Check the existing discovery record with the read-only command below. Leave both branches unchanged during setup.

```sh
gh api --hostname github.com 'repos/abhimanyusk13/kumar-handshake-demo/contents/session.json?ref=live-status' --jq .path
```

Report the test counts, the launcher path and any pending sign-in. Leave everything stopped.

## Present one run

1. Double-click **Start Roadside Live.command** on the Desktop. Leave Terminal open. The launcher creates a temporary Cloudflare Quick Tunnel to the local WebSocket server and verifies connectivity.
2. When the viewer code appears, refresh [Roadside Lab](https://abhimanyusk13.github.io/kumar-handshake-demo/) or press the circular arrow. Select **Live** and enter the private code. Share the code privately with anyone joining this run. It stays out of the URL, repository and browser storage.
3. The first authenticated viewer starts a fresh run. Additional viewers share it. Export the live CSV before returning to Replay. Press **Ctrl+C** to end early. A run also stops at completion, about five seconds after the last viewer disconnects, or after 30 minutes including waiting time. Launch again for a new run and code.

## Availability and privacy

The public `live-status` branch contains a small `session.json`. The launcher publishes the temporary tunnel hostname and expiry and clears the record on shutdown. The hostname remains in Git history. The client requires an unexpired record and a successful availability check. A failed check leaves Live disabled. A page refresh rechecks availability without starting a simulation. Only a valid code can start the workload. The public site never receives GitHub credentials, lab files, private keys or remote machine controls.

If a tunnel fails to start, check connectivity and any existing cloudflared configuration. Preserve unrelated configuration and services. For an optional local-only UI check, serve `docs` with `python -m http.server 8080 --bind 127.0.0.1 --directory docs` and run `python backend/server.py "$LAB"` without `--tunnel` in a second activated shell. Use exactly `http://127.0.0.1:8080/`. Stop both processes when done.
