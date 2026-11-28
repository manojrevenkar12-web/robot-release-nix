CC ?= cc
CFLAGS ?= -O2
CFLAGS += -std=c11 -Wall -Wextra -Werror -pedantic
PREFIX ?= /usr/local

all: rr-safety-check

rr-safety-check: src/safety_check.c
	$(CC) $(CFLAGS) -o $@ $< -lm

# Each case: expected exit code, config file.
check: rr-safety-check
	./rr-safety-check tests/good.conf
	./rr-safety-check tests/short_field.conf; test $$? -eq 1
	./rr-safety-check tests/malformed.conf; test $$? -eq 2
	./rr-safety-check tests/does-not-exist.conf; test $$? -eq 2
	@echo "rr-safety: all checks passed"

install: rr-safety-check
	install -Dm755 rr-safety-check $(DESTDIR)$(PREFIX)/bin/rr-safety-check

clean:
	rm -f rr-safety-check

.PHONY: all check install clean
