from irqbench import balanced as b
from pathlib import Path
import sys
R=Path(__file__).resolve().parent
b.PINS=[50,51,52]
b.configure()
out=R/sys.argv[1]
b.capture(R/'load',out)
b.analyze(out)
