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

## Refresh the data

The public project includes the exported data, tests and conversion scripts. Regeneration requires the separate extracted extended lab, the native dependencies listed above and its compiled `bin/lab` and `bin/ns3-replay`. Set `LAB` to the absolute path of that working copy. Use a fresh directory for the new run. The commands below write to `$LAB/run200`. Rerunning the native experiment changes CPU measurements.

```sh
python3 tools/export_tracks.py "$LAB" 100
python3 tools/export_tracks.py "$LAB" 200
(
  cd "$LAB" || exit 1
  set -e
  bin/lab --test
  bin/lab --trace run200/events.csv >run200/profile.csv 2>run200/replay.txt
  python3 tools/queues.py --trace run200/events.csv --profile run200/profile.csv --output run200/policies.csv --seed 7
  for mode in baseline signed; do
    bin/ns3-replay run200/events.csv "$mode" >"run200/${mode}_transport.csv"
    bin/ns3-replay run200/events.csv "$mode" run200/profile.csv >"run200/${mode}_paired.csv"
  done
  python3 -c 'from tools.run import summarize,Path; p=Path("run200"); summarize(p,p/"events.csv",p/"profile.csv",True)'
)
python3 tools/export_lab.py "$LAB"
node tests/traffic.cjs
node tests/check.cjs
```

## GitHub Pages

In repository **Settings → Pages**, choose **Deploy from a branch**, branch **main**, folder **/docs**, and save. Once GitHub reports the deployment complete, open the site link in that panel.

## Reproduction scope

The browser evaluates the reconstructed Figure 2 message flow and Section IV.H key derivation with n = 512, q = 7,557,773 and beta = 3.192. Public sampling and byte encoding follow our lab reference. Step 13 of Figure 2 repeats the vehicle pseudonym in message 3, which the prose in Section IV.D omits. The demo uses the figure's format. The SHA3-256 message and key digests for three deterministic trials were compared with the lab's C++ and independent Python implementations. These are lab test vectors. The paper supplies no author-generated vectors for this comparison.

The enrollment stage illustrates pre-enrolled pseudonyms. The calculated checks verify matching tags and a shared key. They do not validate a physical fingerprint or prove binding to the long-term enrollment credential. Post-session signatures, revocation and ledger-assisted handoff are described as paper context. The separate lab's signed and TLS handoff extensions are outside the browser simulation. All trial data are public teaching examples; playback speed has no relation to measured CPU or network latency.

## Checks and dependencies

Run `node tests/check.cjs` from the repository root. The browser and test runner use the same JavaScript implementation. SHA3-256 and SHAKE256 use js-sha3 v0.9.3 by Chen, Yi-Cyuan under the MIT license in `docs/vendor/LICENSE.txt`. The road scene is an original schematic.

