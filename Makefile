CXX = clang++
CXXFLAGS = -O3 -std=c++17 -Iengine -Wall -Wextra
SCENES = orbit windward

.PHONY: all test preview film score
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
	cd examples/windward/music && uv run --python 3.12.9 fetch.py && uv run --python 3.12.9 --with numpy==2.5.5 --with scipy==1.18.1 --with soundfile==0.14.0 score.py

film: build/windward
	./examples/windward/render.zsh film
