"""Disable guest_errors for both arms of business timing; keep serial and qtest."""
from pathlib import Path
import run_irq_security as runner
source=Path(runner.__file__).read_text()
needle="'-d', 'guest_errors', "
assert source.count(needle)==1
exec(compile(source.replace(needle,''),runner.__file__,'exec'),runner.__dict__)
