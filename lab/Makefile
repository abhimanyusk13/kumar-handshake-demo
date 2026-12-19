CXX ?= c++
CXXFLAGS ?= -O3 -std=c++17 -Wall -Wextra -Wpedantic
PYTHON ?= python3
ifeq ($(shell uname -s),Darwin)
OPENSSL_PREFIX ?= $(shell brew --prefix openssl@3 2>/dev/null)
NTL_PREFIX ?= $(shell brew --prefix ntl 2>/dev/null)
GMP_PREFIX ?= $(shell brew --prefix gmp 2>/dev/null)
endif
ifneq ($(strip $(OPENSSL_PREFIX)),)
CPPFLAGS += -I$(OPENSSL_PREFIX)/include
LDFLAGS += -L$(OPENSSL_PREFIX)/lib
endif
ifneq ($(strip $(NTL_PREFIX)),)
NTL_LIB ?= $(NTL_PREFIX)/lib
NTL_FLAGS += -isystem $(NTL_PREFIX)/include -L$(NTL_LIB)
endif
ifneq ($(strip $(GMP_PREFIX)),)
NTL_FLAGS += -isystem $(GMP_PREFIX)/include -L$(GMP_PREFIX)/lib
endif
LIBS = -lcrypto
NTL_FLAGS += -DUSE_NTL
NTL_LIBS = -lntl -lgmp
BASE = $(CXX) $(CPPFLAGS) $(CXXFLAGS) $(LDFLAGS)
.PHONY: all test clean demo
all: bin/fig2 bin/fig2-ntl bin/identity-test bin/primitives bin/lab

bin:
	mkdir -p bin
bin/fig2: src/fig2.cpp src/fig2.hpp | bin
	$(BASE) $< $(LIBS) -o $@
bin/fig2-ntl: src/fig2.cpp src/fig2.hpp | bin
	$(BASE) $(NTL_FLAGS) $< $(NTL_LIBS) $(LIBS) -o $@
bin/identity-test: tests/identity_test.cpp src/identity.hpp | bin
	$(BASE) $< $(LIBS) -o $@
bin/primitives: src/primitives.cpp src/fig2.hpp | bin
	$(BASE) $(NTL_FLAGS) $< $(NTL_LIBS) $(LIBS) -o $@
bin/lab: src/lab.cpp src/fig2.hpp src/identity.hpp src/session.hpp | bin
	$(BASE) $(NTL_FLAGS) $< $(NTL_LIBS) $(LIBS) -o $@
test: all
	./bin/fig2 --test
	./bin/fig2-ntl --test
	$(PYTHON) tests/verify.py ./bin/fig2
	$(PYTHON) tests/verify.py ./bin/fig2-ntl
	./bin/identity-test
	./bin/lab --test
	CONTINUITY_WORKER=$(HANDOFF_BIN) $(PYTHON) -m unittest discover -s tests -p "test_*.py"
demo: all
	$(PYTHON) tools/run.py --out run
clean:
	rm -f bin/fig2 bin/fig2-ntl bin/primitives bin/identity-test bin/lab bin/ns3-replay bin/signing-costs bin/continuity bin/continuity-ntl
bin/ns3-replay: tools/ns3_replay.cpp | bin
	pkg-config --print-errors --exists ns3-internet ns3-point-to-point ns3-traffic-control
	$(CXX) -std=c++20 -O2 $< -o $@ $(LDFLAGS) $$(pkg-config --cflags --libs-only-L --libs-only-l ns3-internet ns3-point-to-point ns3-traffic-control)
.PHONY: ns3-check
ns3-check: bin/ns3-replay
	$(PYTHON) tests/ns3_check.py bin/ns3-replay
bin/signing-costs: src/signing.cpp src/fig2.hpp src/identity.hpp src/session.hpp | bin
	$(BASE) $(NTL_FLAGS) $< $(NTL_LIBS) $(LIBS) -o $@

# Standalone reference-arithmetic build; set HANDOFF_NTL=1 to select NTL.
HANDOFF_BIN = bin/continuity$(if $(filter 1,$(HANDOFF_NTL)),-ntl)
$(HANDOFF_BIN): src/continuity.cpp src/handoff_tls.hpp src/session.hpp src/identity.hpp src/fig2.hpp | bin
	$(BASE) $(if $(filter 1,$(HANDOFF_NTL)),$(NTL_FLAGS)) $< $(if $(filter 1,$(HANDOFF_NTL)),$(NTL_LIBS)) -lssl $(LIBS) -o $@

.PHONY: continuity continuity-test
continuity: $(HANDOFF_BIN)
	$(PYTHON) tools/continuity.py --worker $(HANDOFF_BIN) $(CONTINUITY_ARGS)
continuity-test: $(HANDOFF_BIN)
	CONTINUITY_WORKER=$(HANDOFF_BIN) $(PYTHON) -m unittest discover -s tests -p 'test_continuity.py'

test: $(HANDOFF_BIN)

# Keep outputs separate from source. Use RUN_ROOT=/new/path for another run.
RUN_ROOT ?= .
RESULTS = $(RUN_ROOT)/results
HANDOFF_RUNS = $(RESULTS)/continuity

.PHONY: continuity-suite reproduce
continuity-suite: continuity-test
	@test ! -e "$(HANDOFF_RUNS)" || { echo "Choose a new RUN_ROOT to preserve existing handoff measurements." >&2; exit 1; }
	$(PYTHON) tools/continuity.py --worker $(HANDOFF_BIN) --out "$(HANDOFF_RUNS)/corridor"
	$(PYTHON) tools/continuity.py --worker $(HANDOFF_BIN) --out "$(HANDOFF_RUNS)/platoon-25" --platoon --vehicles 250 --burst-size 25
	$(PYTHON) tools/continuity.py --worker $(HANDOFF_BIN) --out "$(HANDOFF_RUNS)/platoon-250" --platoon --vehicles 250 --burst-size 250
	$(PYTHON) tools/check_continuity.py "$(HANDOFF_RUNS)/corridor" "$(HANDOFF_RUNS)/platoon-25" "$(HANDOFF_RUNS)/platoon-250"

# Regenerate the complete inputs to the repository's tools/export_lab.py.
reproduce: test ns3-check
	@test ! -e "$(RESULTS)" && test ! -e "$(RUN_ROOT)/run200" || { echo "Choose a new RUN_ROOT to preserve existing measurements." >&2; exit 1; }
	mkdir -p "$(RUN_ROOT)"
	mkdir "$(RESULTS)" "$(RUN_ROOT)/run200"
	$(PYTHON) tools/run.py --out "$(RESULTS)/paired" --ns3
	$(PYTHON) tools/mobility.py --sumo --vehicles 200 --output "$(RESULTS)/corridor-200.csv"
	$(PYTHON) tools/run.py --out "$(RUN_ROOT)/run200" --trace "$(RESULTS)/corridor-200.csv" --ns3
	$(PYTHON) -c 'import json, pathlib, sys; p=pathlib.Path(sys.argv[1]); (p/"replay.txt").open("x").write(json.loads((p/"manifest.json").read_text())["replay"]+"\n")' "$(RUN_ROOT)/run200"
	$(PYTHON) tools/sweep.py --profile "$(RESULTS)/paired/profile.csv" --out "$(RESULTS)/sweep" --ns3
	$(PYTHON) tools/check_results.py "$(RESULTS)/paired" "$(RESULTS)/sweep"
	$(PYTHON) tools/check_results.py "$(RUN_ROOT)/run200" "$(RESULTS)/sweep"
	$(MAKE) continuity-suite
