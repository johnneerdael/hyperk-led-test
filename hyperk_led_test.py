#!/usr/bin/env python3
"""Light HyperK LED ranges over DDP for strip layout testing."""

from __future__ import annotations

import argparse
import socket
import struct
import sys
import time
from dataclasses import dataclass


DDP_PORT = 4048
DDP_RGB_TYPE = 0x0B
DDP_DESTINATION_ID = 0x01
MAX_RGB_LEDS_PER_PACKET = 480

NAMED_COLORS = {
    "red": (255, 0, 0),
    "green": (0, 255, 0),
    "blue": (0, 0, 255),
    "white": (255, 255, 255),
    "warm": (255, 160, 64),
    "cyan": (0, 255, 255),
    "magenta": (255, 0, 255),
    "yellow": (255, 255, 0),
    "black": (0, 0, 0),
}


@dataclass(frozen=True)
class LedRange:
    offset: int
    length: int

    @property
    def end_exclusive(self) -> int:
        return self.offset + self.length

    def label(self) -> str:
        if self.length == 0:
            return "none"
        return f"{self.offset}-{self.end_exclusive - 1}"


class ArgumentError(ValueError):
    pass


def parse_color(value: str) -> tuple[int, int, int]:
    raw = value.strip().lower()
    if raw in NAMED_COLORS:
        return NAMED_COLORS[raw]

    if raw.startswith("#"):
        raw = raw[1:]

    if len(raw) == 6 and all(char in "0123456789abcdef" for char in raw):
        return tuple(int(raw[index : index + 2], 16) for index in (0, 2, 4))

    parts = raw.split(",")
    if len(parts) == 3:
        try:
            rgb = tuple(int(part.strip()) for part in parts)
        except ValueError as exc:
            raise ArgumentError(f"Invalid color '{value}'") from exc
        if all(0 <= channel <= 255 for channel in rgb):
            return rgb

    raise ArgumentError(
        f"Invalid color '{value}'. Use a name, #RRGGBB, or R,G,B."
    )


def validate_range(total_leds: int, offset: int, length: int) -> LedRange:
    if total_leds <= 0:
        raise ArgumentError("--count must be greater than 0")
    if offset < 0:
        raise ArgumentError("--offset must be 0 or greater")
    if length < 0:
        raise ArgumentError("--length must be 0 or greater")
    if offset >= total_leds and length > 0:
        raise ArgumentError("--offset must be smaller than --count")
    if offset + length > total_leds:
        raise ArgumentError("--offset + --length must not exceed --count")
    return LedRange(offset, length)


def build_frame(total_leds: int, led_range: LedRange, color: tuple[int, int, int]) -> bytes:
    frame = bytearray(total_leds * 3)
    start = led_range.offset * 3
    end = led_range.end_exclusive * 3
    for index in range(start, end, 3):
        frame[index : index + 3] = bytes(color)
    return bytes(frame)


def send_ddp_frame(
    sock: socket.socket,
    target: tuple[str, int],
    rgb_frame: bytes,
    sequence: int,
) -> None:
    max_payload = MAX_RGB_LEDS_PER_PACKET * 3
    offset = 0

    while offset < len(rgb_frame):
        payload = rgb_frame[offset : offset + max_payload]
        is_last = offset + len(payload) >= len(rgb_frame)
        flags = 0x41 if is_last else 0x40
        header = struct.pack(
            ">BBBBIH",
            flags,
            sequence & 0x0F,
            DDP_RGB_TYPE,
            DDP_DESTINATION_ID,
            offset,
            len(payload),
        )
        sock.sendto(header + payload, target)
        offset += len(payload)


def send_for_duration(
    sock: socket.socket,
    target: tuple[str, int],
    rgb_frame: bytes,
    duration: float,
    repeat_interval: float,
) -> None:
    sequence = 1
    end_at = time.monotonic() + max(duration, 0.0)

    while True:
        send_ddp_frame(sock, target, rgb_frame, sequence)
        sequence = (sequence % 15) + 1
        if time.monotonic() >= end_at:
            return
        time.sleep(min(repeat_interval, max(0.0, end_at - time.monotonic())))


def iter_walk_ranges(total_range: LedRange, chunk_size: int) -> list[LedRange]:
    if chunk_size <= 0:
        raise ArgumentError("--walk must be greater than 0")

    ranges = []
    current = total_range.offset
    while current < total_range.end_exclusive:
        length = min(chunk_size, total_range.end_exclusive - current)
        ranges.append(LedRange(current, length))
        current += length
    return ranges


def add_common_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--host", required=True, help="HyperK IP address or hostname")
    parser.add_argument(
        "--port",
        type=int,
        default=DDP_PORT,
        help=f"DDP UDP port, default {DDP_PORT}",
    )
    parser.add_argument(
        "--count",
        type=int,
        required=True,
        help="Total LED count configured in HyperK",
    )
    parser.add_argument(
        "--offset",
        type=int,
        default=0,
        help="First LED index to light, default 0",
    )
    parser.add_argument(
        "--length",
        type=int,
        help="Number of LEDs to light, default is count - offset",
    )
    parser.add_argument(
        "--color",
        default="red",
        help="Color name, #RRGGBB, or R,G,B. Default: red",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=2.0,
        help="Seconds to keep each test range lit, default 2.0",
    )
    parser.add_argument(
        "--repeat-interval",
        type=float,
        default=0.25,
        help="Seconds between repeated DDP frames while lit, default 0.25",
    )
    parser.add_argument(
        "--walk",
        type=int,
        metavar="SIZE",
        help="Walk through the selected range in chunks of SIZE LEDs",
    )
    parser.add_argument(
        "--keep-on",
        action="store_true",
        help="Do not clear LEDs after the final test frame",
    )


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Light HyperK LED ranges over DDP to test physical strip order.",
        epilog=(
            "Examples:\n"
            "  hyperk_led_test.py --host 192.168.1.50 --count 150 --length 25\n"
            "  hyperk_led_test.py --host 192.168.1.50 --count 150 --offset 80 --length 70 --color blue\n"
            "  hyperk_led_test.py --host 192.168.1.50 --count 150 --walk 10 --duration 1"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    add_common_arguments(parser)
    parser.add_argument(
        "--off",
        action="store_true",
        help="Clear all LEDs and exit",
    )
    return parser.parse_args(argv)


def run(args: argparse.Namespace) -> int:
    try:
        length = args.length if args.length is not None else args.count - args.offset
        selected_range = validate_range(args.count, args.offset, length)
        color = parse_color(args.color)
    except ArgumentError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    target = (args.host, args.port)

    if args.repeat_interval <= 0:
        print("error: --repeat-interval must be greater than 0", file=sys.stderr)
        return 2

    clear_frame = bytes(args.count * 3)

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(2.0)
            send_ddp_frame(sock, target, clear_frame, 1)

            if args.off:
                print(f"Cleared {args.count} LEDs on {args.host}:{args.port}")
                return 0

            if args.walk is not None:
                ranges = iter_walk_ranges(selected_range, args.walk)
            else:
                ranges = [selected_range]

            for led_range in ranges:
                frame = build_frame(args.count, led_range, color)
                print(
                    f"Lighting LEDs {led_range.label()} "
                    f"of {args.count} on {args.host}:{args.port}"
                )
                send_for_duration(
                    sock,
                    target,
                    frame,
                    args.duration,
                    args.repeat_interval,
                )
                send_ddp_frame(sock, target, clear_frame, 1)
                time.sleep(0.1)

            if args.keep_on and ranges:
                final_frame = build_frame(args.count, ranges[-1], color)
                send_ddp_frame(sock, target, final_frame, 1)
            else:
                send_ddp_frame(sock, target, clear_frame, 1)

    except OSError as exc:
        print(f"error: failed to send DDP frame: {exc}", file=sys.stderr)
        return 1
    except ArgumentError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    return 0


def main() -> int:
    return run(parse_args(sys.argv[1:]))


if __name__ == "__main__":
    raise SystemExit(main())
