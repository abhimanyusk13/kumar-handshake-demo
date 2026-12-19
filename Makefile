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
	$(PYTHON) -m unittest discover -s tests -p "test_*.py"
demo: all
	$(PYTHON) tools/run.py --out run
clean:
	rm -f bin/fig2 bin/fig2-ntl bin/primitives bin/identity-test bin/lab bin/ns3-replay bin/signing-costs
bin/ns3-replay: tools/ns3_replay.cpp | bin
	$(CXX) -std=c++20 -O2 $< -o $@ $$(pkg-config --cflags --libs-only-L --libs-only-l ns3-internet ns3-point-to-point ns3-traffic-control)
bin/signing-costs: src/signing.cpp src/fig2.hpp src/identity.hpp src/session.hpp | bin
	$(BASE) $(NTL_FLAGS) $< $(NTL_LIBS) $(LIBS) -o $@
