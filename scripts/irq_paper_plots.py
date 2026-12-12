"""Publication figures: keep the two timing definitions in separate panels."""
import csv
from pathlib import Path
import sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


def plots(analysis, out):
    rows = list(csv.DictReader((analysis/'summary.csv').open()))
    samples = list(csv.DictReader((analysis/'samples.csv').open()))
    plt.rcParams.update({'font.size': 10, 'svg.fonttype': 'none',
                         'axes.spines.top': False, 'axes.spines.right': False})
    labels = {'ree': 'REE: readiness to resume (host fixture included)',
              'tee': 'TEE: internal trigger to computation resume'}
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.4), layout='constrained')
    for mode, ax in zip(('ree', 'tee'), axes):
        data = sorted((r for r in rows if r['mode'] == mode and r['metric'] == 'total_us'),
                      key=lambda r: int(r['bytes']))
        for key, style in [('median', '-o'), ('p95', '--x')]:
            ax.plot([int(r['bytes']) for r in data], [float(r[key]) for r in data], style, label=key)
        ax.set(title=labels[mode], xlabel='Simulated payload (bytes)', ylabel='QEMU guest time (us)', ylim=(0, None))
        ax.grid(alpha=.2); ax.legend()
    fig.suptitle('Different measurement boundaries; 5 batches, 600 retained samples per configuration', fontsize=11)
    for ext in ('svg', 'png'): fig.savefig(out/f'latency.{ext}', dpi=180)
    plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.4), layout='constrained')
    for mode, ax in zip(('ree', 'tee'), axes):
        xs = sorted(float(r['total_us']) for r in samples
                    if r['mode'] == mode and r['bytes'] == '64' and r['warmup'] == '0')
        ax.step(xs, [(i+1)/len(xs) for i in range(len(xs))], where='post')
        ax.set(title=labels[mode], xlabel='QEMU guest time (us)', ylabel='Empirical cumulative fraction', ylim=(0, 1.02))
        ax.grid(alpha=.2)
    fig.suptitle('64-byte workload; all retained samples, including outliers', fontsize=11)
    for ext in ('svg', 'png'): fig.savefig(out/f'cdf.{ext}', dpi=180)
    plt.close(fig)


if __name__ == '__main__':
    plots(Path(sys.argv[1]), Path(sys.argv[2]))
