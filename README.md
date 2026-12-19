# Kumar vehicular lab · Mac mini experiment

[Download the source ZIP](https://github.com/abhimanyusk13/kumar-handshake-demo/archive/refs/heads/mac-mini-lab.zip) · [View the interactive demo](https://abhimanyusk13.github.io/kumar-handshake-demo/) · [Return to main](https://github.com/abhimanyusk13/kumar-handshake-demo/tree/main)

This branch preserves the original build file, C++ and Python sources, tests and synthetic traffic input from `Kumar-Vehicular-Lab.zip`. The 22 files are unchanged. The README and ignore rules are specific to this branch. The archive leaves out saved measurements and generates new results on the machine that runs it.

The experiment reconstructs Figure 2 of [Kumar et al.](https://doi.org/10.1109/TCE.2026.3718168) and compares it with a separate signed extension. This is an independent research prototype. The extended handoff experiments and web interface are on [main](https://github.com/abhimanyusk13/kumar-handshake-demo/tree/main).

## Reproduce the paired run on macOS

Extract the source ZIP and open Terminal in the folder containing `Makefile`. The build needs the Xcode command line tools, Homebrew, Python 3.9 or later and OpenSSL 3.5 or later with ML-DSA support.

```sh
brew install openssl@3 ntl gmp
make test
make demo
python3 tools/check_results.py run
cmp scenarios/corridor.csv run/events.csv
```

The demo reuses a synthetic SUMO trace of **100 vehicles**. Each joins at one roadside unit and hands off to the next. That gives **200 exchanges per mode**. The demo performs fresh baseline and signed exchanges against the same events. The interactive site's 200-vehicle scenario is a separate experiment.

The optional SUMO tests can skip if simulator tools are unavailable. The bundled trace works offline without SUMO or ns-3. The final command exits silently on matching traces.

## Read the results

- `run/summary.csv` reports CPU timing in milliseconds for each mode. The handshake totals cover both endpoints and exclude network delay.
- `run/profile.csv` records individual contacts. `run/manifest.json` identifies the input and execution environment.
- For a second run, use `python3 tools/run.py --out run-2` and `python3 tools/check_results.py run-2`. Timings vary with the host and its load.
