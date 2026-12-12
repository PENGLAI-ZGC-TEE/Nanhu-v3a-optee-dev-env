"""Strict sample parsing with recovery for an appended Linux console record."""
import re


def quantile(xs, q):
    """Linear interpolation at (n-1)*q; retain all supplied observations."""
    if not xs or not 0 <= q <= 1:
        raise ValueError('Quantile needs samples and q within [0, 1]')
    xs = sorted(xs)
    position = (len(xs)-1)*q
    lo = int(position)
    return xs[lo] + (xs[min(lo+1, len(xs)-1)]-xs[lo])*(position-lo)

SAMPLE = re.compile(r'SAMPLE,(ree|tee),([0-9]+(?:,[0-9]+){9})')
KERNEL_SUFFIX = re.compile(r'\[\s*[0-9]+\.[0-9]+\]\s+[^\r\n]+')


def parse_sample(line, location):
    """Return (mode, values, console_suffix), without guessing missing digits.

    Only a complete ten-field sample followed by a timestamped console line
    is recoverable. Truncation, unknown suffixes and mid-record interleaving
    are rejected; the caller additionally checks count, sequence and values.
    """
    match = SAMPLE.match(line)
    if not match:
        raise ValueError(f'{location}: incomplete or malformed SAMPLE: {line!r}')
    suffix = line[match.end():]
    if suffix and not KERNEL_SUFFIX.fullmatch(suffix):
        raise ValueError(f'{location}: unexpected SAMPLE suffix: {suffix!r}')
    return match[1], list(map(int, match[2].split(','))), suffix
