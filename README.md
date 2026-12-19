# The roadside handshake

An interactive browser reconstruction of Figure 2 in B. S. Kumar et al., “Post-Quantum Secure Lattice-Based Authentication Framework for Smart Vehicular Edge Networks in Consumer IoT,” IEEE Transactions on Consumer Electronics, 2026. [Paper DOI](https://doi.org/10.1109/TCE.2026.3718168).

## Present the demo

[Open Roadside Lab](https://abhimanyusk13.github.io/kumar-handshake-demo/). Replay runs in the browser. Live connects to a manually enabled Mac session. You can also serve `docs` locally with `python3 -m http.server --directory docs`.

* **SUMO map** starts with the 200-car experiment. Use the selector to switch to the archive’s 100-car run. Drag the clock, change speed or press End to see the totals. Choose a moving dot or a car in the fleet grid to inspect both contacts. The CSV button exports the complete selected run.
* **Handshake** computes the three public messages from Figure 2 step by step. Select New trial to change the inputs.
* **Load tests** shows transport delivery and report queueing in separate experiments. **Handoffs** compares repeating the signed exchange with the lab’s TLS-based resumption experiment. Both pages use saved data from the extended lab.
* **Paper guide** explains the actors and what the reconstruction can demonstrate.

## Optional live presentation

Follow [Mac setup](MAC_SETUP.md) once. Replay is the default. Live stays disabled when the server is offline. Launch the desktop command on the Mac, refresh the site, select **Live** and enter the temporary viewer code. One presenter and any other viewers share one run. Only the SUMO map and its measurements switch to live data. The other tabs remain independent.

The Mac runs the synthetic 200-car corridor at a target of one simulated second per wall second. Every join and handoff triggers a native baseline handshake and the lab’s signed extension, a verified report and two audit entries. The ns-3 program consumes fresh CPU profiles for simultaneous contacts in each 500 ms step. The engine stops if a batch overlaps the next step or a check fails. Completion times include simulated wired transport and queueing. Host clock lag measures how far the stream has fallen behind target time. The live CSV contains only measured contacts received so far. A disconnected stream freezes with its last measurements until the viewer returns to Replay.

## Where the replay numbers come from

The road is the lab's synthetic 1 km, two-lane SUMO corridor (seed 7). Vehicles enter over time and hand off once at 500 m. Station icons indicate service regions. The map interpolates between 0.5 s samples. The original 100-car positions were regenerated with SUMO 1.26.0 and all 200 contact times matched the archived trace. The new 200-car run uses the same scenario and has 400 contacts. Vehicles that exit stay visible in the fleet grid.

The browser recomputes counts, means and nearest-rank percentiles for contacts through the current timestamp. Contact times group reports and audit records with their exchanges. The native lab verified one report and two audit records per signed session. Browser trials separately calculate baseline tag consistency and key agreement with synthetic pseudonyms for each vehicle and station. The trial index is the zero-based contact index. Browser timing measures wall time for this JavaScript calculation and depends on the device. Seeking reuses finished browser trials. Restart runs them again.

| Linux replay | 100 cars from archive | New 200-car run |
| --- | ---: | ---: |
| Delivered per mode | 200/200 | 400/400 |
| Baseline completion p95 | 4.374 ms | 4.904 ms |
| Signed completion p95 | 8.473 ms | 9.729 ms |

The new native run used Linux x86-64, NTL 11.5.1, OpenSSL 3.5.10, GCC 14.2 and ns-3 3.44. CPU times include both cryptographic endpoints. The ns-3 paired replay adds simulated transport and queues on two 100 Mb/s wired links. The transport-only replay omits CPU. Signed exchanges use the lab's ML-DSA-44 extension. The separate Mac mini table transcribes the supplied NTL 11.6.0 summary. Hardware and individual samples differ across runs. These results describe synthetic experiments and cannot predict wireless road performance.

## How to reproduce the implementation

The [native source](lab/), [synthetic SUMO corridor](lab/scenarios/corridor.csv) and [experiment scripts](experiments/) are included. Everything below works locally without running a public server. Use a clean checkout or [download the source ZIP](https://github.com/abhimanyusk13/kumar-handshake-demo/archive/refs/heads/main.zip). Run commands from the repository root. Keep generated data outside the repository.

### Reconstruct the three messages

1. The vehicle sends a fresh lattice share and a test pseudonym to the roadside unit (RSU). The first message occupies 1,504 bytes.
2. The RSU returns its share, reconciliation hint, tag and pseudonym in 1,600 bytes. The vehicle uses its own secret input and the hint to check the tag.
3. The vehicle returns its pseudonym and confirmation tag in 64 bytes. The RSU checks the tag. The lab checks the two locally derived keys for equality. No key is sent over the simulated link.

[Figure 2 arithmetic](lab/src/fig2.hpp) and [browser arithmetic](docs/protocol.js) implement this flow. [Native sessions](lab/src/session.hpp) also implement a separate test variant with ML-DSA-44 signatures on messages two and three. A signed report follows a successful exchange. The in-process log records the authentication and the report. [Identity code](lab/src/identity.hpp) models noisy device readings in software.

### Check saved data without native dependencies

Use a current Node.js release and Python 3.12. The JavaScript tests use the bundled browser implementation. The Python queue tests need only the standard library.

```sh
node tests/check.cjs
node tests/traffic.cjs
node tests/live_ui.cjs
python3 -B -m unittest discover -s tests -p 'test_*.py'
```

### Reproduce the handoff experiment

Kumar et al. §IV.F(d) describes reusing authentication state. This lab tests one concrete interpretation. Two RSU processes share an SQLite event log. Both arms start with a signed join. At R1 one arm repeats that exchange, while the other uses an OpenSSL TLS 1.3 external PSK and X25519MLKEM768. Each endpoint derives the PSK from an earlier session. The trusted transfer between stations is modeled in memory. The experiment checks revocation, expiry and session state before committing a new session. It does not implement distributed consensus.

The independent [matched-load study](experiments/matched_load.py) asks how long R1 can spend retrieving prior session metadata before a fresh signed exchange has lower p95 latency. It requires Make, C++17, Python 3.12 and OpenSSL 3.5+ with ML-DSA and the hybrid TLS group. It uses reference polynomial arithmetic. No NTL, SUMO, ns-3, tunnel or Mac is needed for this study.

```sh
make -C lab continuity-test
OUT="$(mktemp -d)"
python3 experiments/matched_load.py --collect "$OUT/pilot" --csv "$OUT/summary.csv"
python3 experiments/matched_load.py --read "$OUT/pilot"
```

Five seeds (7 through 11) each supply paired host service times for 250 vehicles. Every tenth vehicle is revoked. The analysis replays the same per-car timings and decisions as ten groups of 25 and one group of 250. The vehicles in a group arrive over 25 ms. Groups are 2 s apart. The 30 s trip time is synthetic. These are separate from the 200-car SUMO demonstration.

The extra metadata read costs 0, 1, 2, 5 or 10 ms. Every arrival in the resumption arm incurs that cost, including a subsequent denial. The blocking case starts the read when the station is free. Other cases start reads as slots become available, with 1, 2, 4 or 8 slots. A single station processes requests in the original arrival order. A completed lookup cannot grant access. Denials consume service but are excluded from the latency and deadline denominators. For each seed the two goals are lower p95 than fresh authentication and at least as many accepted vehicles finishing within the illustrative 100 ms target. Reported medians are across the five independent run summaries. The model holds admission outcomes and CPU demands fixed. It does not measure a real context server, radio or consensus network. Host service timings vary by machine and run.

An additional sensitivity check uses a different assumption. [handoff_budget.py](experiments/handoff_budget.py) adds a cost only to successful resumptions. It compares blocking with ideal unlimited overlap on three traces. Run it separately to avoid mixing the two models.

```sh
OUT="$(mktemp -d)"
make -C lab continuity-suite RUN_ROOT="$OUT"
python3 experiments/handoff_budget.py --lab "$OUT"
```

### Build the traffic experiments

Add NTL, GMP, a C++20 compiler, pkg-config and an installed ns-3 (tested with 3.44) providing internet, point-to-point and traffic-control. Install Python dependencies from [backend/requirements.txt](backend/requirements.txt) inside an activated virtual environment. Use a fresh output directory. The complete run executes the native checks, generates the 100- and 200-car measurements, runs the load sweep and tests the handoff implementation. Simulation needs no GitHub authentication.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
OUT="$(mktemp -d)"
make -C lab reproduce RUN_ROOT="$OUT"
bash backend/build-worker.sh "$PWD/lab" "$PWD/lab/bin/live-worker"
python tests/live_backend.py
python backend/selftest.py "$PWD/lab"
```

The [SUMO generator](lab/tools/mobility.py) creates the mobility trace. [ns-3 replay](lab/tools/ns3_replay.cpp) injects measured costs at four stages in each exchange. [Report queues](lab/tools/queues.py) compare verification at the RSU, at the edge and under a queue threshold. [The live engine](backend/engine.py) instead runs SUMO in-process and processes new contacts at each step. Browser exports in `docs/` are unchanged by these commands. Regenerating browser data with `tools/export_lab.py` and `tools/export_tracks.py` is a separate publishing step.

## GitHub Pages

In repository **Settings → Pages**, choose **Deploy from a branch**, branch **main**, folder **/docs**, and save. Once GitHub reports the deployment complete, open the site link in that panel.

## Reproduction scope

The browser evaluates the reconstructed Figure 2 message flow and Section IV.H key derivation with n = 512, q = 7,557,773 and beta = 3.192. Public sampling and byte encoding follow our lab reference. Step 13 of Figure 2 repeats the vehicle pseudonym in message 3, which the prose in Section IV.D omits. The demo uses the figure's format. The SHA3-256 message and key digests for three deterministic trials were compared with the lab's C++ and independent Python implementations. These are lab test vectors. The paper supplies no author-generated vectors for this comparison.

The enrollment stage illustrates pre-enrolled pseudonyms. The calculated checks verify matching tags and a shared key. They do not validate a physical fingerprint or prove binding to the long-term enrollment credential. Post-session signatures, revocation and ledger-assisted handoff are described as paper context. The separate lab's signed and TLS handoff extensions are outside the browser simulation. All trial data are public teaching examples. Playback speed has no relation to measured CPU or network latency.

## Checks and dependencies

Run `node tests/check.cjs` from the repository root. The browser and test runner use the same JavaScript implementation. SHA3-256 and SHAKE256 use js-sha3 v0.9.3 by Chen, Yi-Cyuan under the MIT license in `docs/vendor/LICENSE.txt`. The road scene is an original schematic.

