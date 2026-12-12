"""Local evidence provenance and immutable boot-input snapshots."""
import datetime as dt
import hashlib
import json
import platform
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    'Makefile', 'config/nanhu-v3a.dts', 'config/plat-nanhu/main.c',
    'opensbi/lib/utils/irqchip/fdt_irqchip_plic.c',
    'opensbi/lib/utils/mpxy/fdt_mpxy_opteed.c',
    'optee_os/core/arch/riscv/kernel/thread_optee_abi_rv.S',
    'optee_os/core/drivers/plic.c', 'optee_os/core/pta/nanhu_irq_demo.c',
    'optee_os/core/pta/nanhu_irq_security.c',
    'optee_os/lib/libutee/include/pta_nanhu_irq_demo.h',
    'optee_os/lib/libutee/include/pta_nanhu_irq_security.h',
    'linux/drivers/irqchip/irq-sifive-plic.c',
    'linux/drivers/misc/nanhu_irq_attack.c',
    'linux/include/uapi/linux/nanhu_irq_attack.h',
)


def sha256(path):
    with Path(path).open('rb') as stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def timestamps():
    now = dt.datetime.now(dt.timezone.utc)
    return {'utc': now.isoformat(),
            'cst': now.astimezone(dt.timezone(dt.timedelta(hours=8))).isoformat()}


def provenance():
    revisions = {}
    for name in ('.', 'opensbi', 'optee_os', 'linux', 'qemu'):
        def git(*args):
            return subprocess.check_output(['git', '-C', str(ROOT/name), *args],
                                           text=True).strip()
        try:
            status = git('status', '--porcelain', '--untracked-files=normal')
            revisions[name] = {'revision': git('rev-parse', 'HEAD'),
                               'dirty': bool(status), 'status': status}
        except subprocess.CalledProcessError as exc:
            revisions[name] = {'error': str(exc)}
    paths = set(SOURCES)
    paths.update(str(p.relative_to(ROOT)) for p in (ROOT/'scripts').glob('*.py'))
    paths.update(str(p.relative_to(ROOT)) for p in (ROOT/'host/nanhu_irq_demo').glob('*') if p.is_file())
    return {'timestamps': timestamps(), 'host': platform.platform(),
            'git': revisions,
            'source_sha256': {p: sha256(ROOT/p) for p in sorted(paths) if (ROOT/p).is_file()}}


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n')


def fresh_directory(path):
    """Do not silently mix, truncate, or overwrite evidence from another run."""
    path = Path(path).resolve()
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise ValueError(f'Output directory must be absent or empty: {path}')
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_images(inputs, out, metadata):
    directory = Path(out)/'images'
    directory.mkdir(parents=True, exist_ok=False)
    manifest = dict(metadata, images={})
    for key, source in inputs.items():
        source = Path(source).resolve()
        dest = directory/key
        shutil.copy2(source, dest)
        # Copies, never hardlinks: later builds cannot mutate old evidence.
        dest.chmod(dest.stat().st_mode & ~0o222)
        manifest['images'][key] = {'path': str(dest.resolve()), 'sha256': sha256(dest)}
    write_json(Path(out)/'manifest.json', manifest)
    return manifest


def snapshot_manifest(manifest_path, out_dir):
    manifest_path = Path(manifest_path).resolve()
    manifest = json.loads(manifest_path.read_text())
    images = manifest.get('images', {})
    if set(images) != {'qemu', 'firmware', 'tee', 'linux', 'dtb'}:
        raise ValueError('Manifest must describe exactly all five boot inputs')
    inputs = {}
    for key, artifact in images.items():
        source = ROOT/artifact['path']
        if sha256(source) != artifact['sha256']:
            raise ValueError('Boot image checksum mismatch: '+key)
        inputs[key] = source
    # The runner owns manifest.json; this helper writes input_manifest.json.
    target = Path(out_dir)/'boot'
    target.mkdir(parents=True, exist_ok=False)
    copy = save_images(inputs, target, {
        **manifest, 'input_manifest': str(manifest_path),
        'input_manifest_sha256': sha256(manifest_path)})
    write_json(Path(out_dir)/'input_manifest.json', copy)
    return copy
