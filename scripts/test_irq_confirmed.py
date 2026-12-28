import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from irqbench.confirmed import Confirmed
from irqbench import balanced


class Device:
    def __init__(self, folder):
        self.out = Path(folder)
        self.log = self.out / 'qemu.log'
        self.log.touch()
        self.records = []
        self.reply = 'PV2 45 1 1 1\n'

    def inject(self, source, sequence):
        self.records.append((source, sequence))
        with self.log.open('a') as stream:
            stream.write('other\n' + self.reply)

    def close(self):
        pass


class TestTrace(Confirmed, Device):
    pass


class TestConfirmation(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.trace = TestTrace(folder.name)
        self.addCleanup(self.trace.close)

    def test_order(self):
        self.trace.inject(45, 1)
        self.trace.inject(45, 2)
        for n in (2, 4):
            with self.assertRaises(ValueError):
                self.trace.inject(45, n)
        self.assertEqual(self.trace.records, [(45, 1), (45, 2)])

    def test_other_irq(self):
        self.trace.reply = 'PV2 44 1 1 1\n'
        with self.assertRaises(ValueError):
            self.trace.inject(45, 1)

    def test_no_ack_on_partial_record(self):
        self.trace.reply = 'PV2 45 0'
        with patch('irqbench.confirmed.time.monotonic', side_effect=[0, 0, 0, 2]):
            with self.assertRaises(TimeoutError):
                self.trace.inject(45, 1)
        with self.assertRaises(ValueError):
            self.trace.inject(45, 2)
        self.assertEqual(len(self.trace.records), 1)

    def test_mirrored(self):
        self.assertEqual(len(set(balanced.TARGETS)), 48)
        self.assertLessEqual(max(balanced.TARGETS), 150)
        for i in range(12):
            for _, order in balanced.schedule(i, 'hardened'):
                self.assertEqual(order, order[::-1])
                self.assertEqual(sorted(map(int, order[:6])), [0, 3, 6, 12, 24, 48])
