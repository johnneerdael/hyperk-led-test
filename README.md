# HyperK Scripts

## LED Range Test Utility

`hyperk_led_test.py` sends temporary DDP frames to a HyperK device. Use it to verify LED order, count LEDs on each physical strip section, and confirm where a multi-segment split starts.

The script does not change saved HyperK configuration. It streams live LED colors to UDP port `4048`, the same DDP path used by HyperHDR.

### Requirements

- macOS, Linux, or another system with Python 3
- HyperK device reachable on the local network
- Correct total LED count from the HyperK web UI

### Basic Usage

Clear all LEDs:

```bash
python3 scripts/hyperk_led_test.py --host 192.168.1.50 --count 150 --off
```

Light the first 25 LEDs red:

```bash
python3 scripts/hyperk_led_test.py --host 192.168.1.50 --count 150 --length 25
```

Light segment 2 blue when segment 2 starts at LED 80:

```bash
python3 scripts/hyperk_led_test.py --host 192.168.1.50 --count 150 --offset 80 --length 70 --color blue
```

Walk through the whole layout in chunks of 10 LEDs:

```bash
python3 scripts/hyperk_led_test.py --host 192.168.1.50 --count 150 --walk 10 --duration 1
```

### Counting Segment Lengths

1. Set `--count` to the total LED count configured in HyperK.
2. Use `--walk 10` or another chunk size to find where the lit section jumps to the next physical segment.
3. The first LED index of that jump is the HyperK `Segment Start` value for the next segment.

For example, if `--walk 10` lights LEDs `70-79` on the left strip and LEDs `80-89` on the right strip, configure the second HyperK segment with `Segment Start = 80`.

### Colors

`--color` accepts:

- Names: `red`, `green`, `blue`, `white`, `warm`, `cyan`, `magenta`, `yellow`, `black`
- Hex: `#ff8000`
- RGB triplet: `255,128,0`

### Notes

- The tool clears the LEDs before and after each test range by default.
- Use `--keep-on` to leave the final tested range lit.
- If LEDs do not update, check that the host IP is correct and that UDP port `4048` is reachable.
