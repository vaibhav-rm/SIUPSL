CC=gcc
CFLAGS=-O2 -Wall -Wextra -std=c11
LDFLAGS=

all: ov7670_capture

ov7670_capture: ov7670_capture.c
	$(CC) $(CFLAGS) -o $@ $< $(LDFLAGS)

clean:
	rm -f ov7670_capture
