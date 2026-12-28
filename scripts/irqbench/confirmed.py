"""Separate host-side pacing for timed runs. Leave free-running stress intact."""
import time
from pathlib import Path


class Confirmed:
    """Wait for the existing observer's return record. No extra guest MMIO."""
    def inject(self, source, sequence=1):
        if source != 45 or sequence != getattr(self, '_confirmed', 0) + 1:
            raise ValueError('unmatched IRQ45 sequence')
        if not hasattr(self, '_observer'):
            self._observer = (Path(self.out) / 'qemu.log').open()
        super().inject(source, sequence)
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            pos = self._observer.tell()
            line = self._observer.readline()
            if not line.endswith('\n'):
                self._observer.seek(pos)
                time.sleep(.00005)
                continue
            if line.startswith('PV2 '):
                if not line.startswith('PV2 45 '):
                    raise ValueError('unexpected return record')
                self._confirmed = sequence
                return
        raise TimeoutError(f'no IRQ45 return for sequence {sequence}')

    def close(self):
        if hasattr(self, '_observer'):
            self._observer.close()
        super().close()
