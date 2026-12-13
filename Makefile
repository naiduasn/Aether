CXX = clang++
CXXFLAGS = -O3 -std=c++17 -Iengine -Wall -Wextra
SCENES = orbit windward

AUDIO = uv run --frozen --project "$(CURDIR)/resonance" python

.PHONY: all test preview film score lantern
all: $(addprefix build/,$(SCENES))

build/windward: examples/windward/flock.h
build/%: examples/%/main.cpp engine/aether.mm engine/aether.hpp
	mkdir -p build
	$(CXX) $(CXXFLAGS) -fobjc-arc engine/aether.mm $< -framework Metal -framework Foundation -o $@

test: all
	python3 tests/smoke.py

preview: build/windward
	./examples/windward/render.zsh preview

score:
	cd examples/windward/music && $(AUDIO) fetch.py && $(AUDIO) score.py

lantern:
	cd examples/windward/music && $(AUDIO) fetch.py
	cd examples/lantern && $(AUDIO) cue.py

film: build/windward
	./examples/windward/render.zsh film

# Opt-in linear renderer. Keep the preview build independent.
build/core: engine/core.mm Makefile
	mkdir -p build
	$(CXX) $(CXXFLAGS) -fobjc-arc -DCORE_FLAGS='"$(CXXFLAGS) -fobjc-arc"' $< -framework Metal -framework Foundation -o $@
