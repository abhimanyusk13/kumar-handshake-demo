# The roadside handshake

An interactive browser reconstruction of Figure 2 in B. S. Kumar et al., “Post-Quantum Secure Lattice-Based Authentication Framework for Smart Vehicular Edge Networks in Consumer IoT,” IEEE Transactions on Consumer Electronics, 2026. [Paper DOI](https://doi.org/10.1109/TCE.2026.3718168).

## Present the demo

Open `docs/index.html` in a browser. Press **Play exchange**, or select a stage to explain it. **New trial** generates different public synthetic inputs and recomputes the messages. **Paper framework** shows how enrollment, signatures, the edge ledger and handoff relate to the three-message exchange. The app has no backend, telemetry, external fonts or runtime dependencies.

## GitHub Pages

In repository **Settings → Pages**, choose **Deploy from a branch**, branch **main**, folder **/docs**, and save. Once GitHub reports the deployment complete, open the site link in that panel.

## Reproduction scope

The browser evaluates the reconstructed Figure 2 message flow and Section IV.H key derivation with n = 512, q = 7,557,773 and beta = 3.192. Public sampling and byte encoding follow our lab reference. Step 13 of Figure 2 repeats the vehicle pseudonym in message 3, which the prose in Section IV.D omits. The demo uses the figure's format. The SHA3-256 message and key digests for three deterministic trials were compared with the lab's C++ and independent Python implementations. These are lab test vectors. The paper supplies no author-generated vectors for this comparison.

The enrollment stage illustrates pre-enrolled pseudonyms. The calculated checks verify matching tags and a shared key. They do not validate a physical fingerprint or prove binding to the long-term enrollment credential. Post-session signatures, revocation and ledger-assisted handoff are described as paper context. The separate lab's signed and TLS handoff extensions are outside the browser simulation. All trial data are public teaching examples; playback speed has no relation to measured CPU or network latency.

## Checks and dependencies

Run `node tests/check.cjs` from the repository root. The browser and test runner use the same JavaScript implementation. SHA3-256 and SHAKE256 use js-sha3 v0.9.3 by Chen, Yi-Cyuan under the MIT license in `docs/vendor/LICENSE.txt`. The road scene is an original schematic.
