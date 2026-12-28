#!/usr/bin/env python3
"""Full and differential OTA packages for frogger.

  package             after `m bacon target-files-package`: keep the build's files, and make the
                      differential from the current baseline
  verify INCR         apply the differential to the baseline's images and compare every partition
  release INCR TAG    write the Updater lists for GitHub release TAG, and make INCR the baseline
  baseline [INCR]     show or set the baseline (the build that the next differential starts from)
  diff BASE INCR OUT  make a differential between any two kept builds

A build is named by its ro.build.version.incremental. A differential only installs on a phone running
exactly the baseline build with unmodified partitions (no sideloaded GApps, no patched boot image).

Environment: LINEAGE_TOP (default ../lineage-23.2), FROGGER_OTA_DIR (default ../ota-baselines).
"""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
TOP = pathlib.Path(os.environ.get("LINEAGE_TOP", HERE.parent / "lineage-23.2")).resolve()
STORE = pathlib.Path(os.environ.get("FROGGER_OTA_DIR", HERE.parent / "ota-baselines")).resolve()
LISTS = HERE / "ota"
PRODUCT_OUT = TOP / "out/target/product/frogger"
TARGET_FILES = PRODUCT_OUT / "obj/PACKAGING/target_files_intermediates/lineage_frogger-target_files.zip"
HOST = TOP / "out/host/linux-x86"
KEY = "vendor/lineage-priv/keys/releasekey"
RELEASES = "https://github.com/justjoshin78/frogger-lineage/releases/download"
GITHUB_LIMIT = 2 * 1024**3


def die(message):
    sys.exit(f"frogger_ota: {message}")


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def run(args):
    STORE.mkdir(exist_ok=True)
    # Target files unpack to about 10 GB each, too much for a tmpfs /tmp.
    with tempfile.TemporaryDirectory(dir=STORE, prefix="tmp-") as tmp:
        env = {
            "HOME": os.environ["HOME"], "LANG": "C.UTF-8", "TMPDIR": tmp,
            "PATH": f"{HOST}/bin:{TOP}/prebuilts/jdk/jdk21/linux-x86/bin:/usr/bin:/bin",
        }
        subprocess.run([str(a) for a in args], cwd=TOP, env=env, check=True)


def metadata(ota):
    with zipfile.ZipFile(ota) as z:
        text = z.read("META-INF/com/android/metadata").decode()
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)


def target_files(incr):
    for name in ("target_files.zip", "target_files"):
        if (STORE / incr / name).exists():
            return STORE / incr / name
    die(f"no target files kept for build {incr}")


def read_target(path, name):
    if path.is_dir():
        return (path / name).read_bytes()
    with zipfile.ZipFile(path) as z:
        return z.read(name)


def props(path, name):
    lines = read_target(path, name).decode().splitlines()
    return dict(l.split("=", 1) for l in lines if "=" in l and not l.startswith("#"))


def get_baseline():
    f = STORE / "baseline"
    return f.read_text().strip() if f.exists() else None


def set_baseline(incr):
    target_files(incr)
    (STORE / "baseline").write_text(incr + "\n")
    print(f"Baseline is now {incr}")


def copy(src, dst):
    # Real copies: the build rewrites its own outputs in place.
    part = dst.with_name(dst.name + ".part")
    shutil.copyfile(src, part)
    part.rename(dst)


def make_diff(base, incr, out):
    old, new = target_files(base), target_files(incr)
    if int(base) >= int(incr):
        die(f"baseline {base} isn't older than {incr}")
    part = out.with_name(out.name + ".part")
    run([HOST / "bin/ota_from_target_files", "--path", HOST, "-k", KEY, "-i", old, new, part])
    m = metadata(part)
    if (m.get("pre-build-incremental"), m.get("post-build-incremental")) != (base, incr):
        die(f"unexpected builds in {part}: {m}")
    part.rename(out)
    size = out.stat().st_size
    print(f"Differential {base} -> {incr}: {size / 1024**2:.0f} MiB, {out}")
    if size >= GITHUB_LIMIT:
        print("WARNING: over GitHub's 2 GiB limit, so the Updater can't use it")


def package():
    zips = sorted(PRODUCT_OUT.glob("lineage-23.2-*.zip"), key=lambda p: p.stat().st_mtime)
    if not zips or not TARGET_FILES.exists():
        die("build bacon and target-files-package first")
    # All zips in out/ are hardlinks to one file, so take the name from the build itself.
    incr = metadata(zips[-1])["post-build-incremental"]
    if props(TARGET_FILES, "SYSTEM/build.prop")["ro.build.version.incremental"] != incr:
        die("the zip and the target files are from different builds")
    version = props(TARGET_FILES, "PRODUCT/etc/build.prop")["ro.lineage.version"]
    build = STORE / incr
    build.mkdir(parents=True, exist_ok=True)
    copy(TARGET_FILES, build / "target_files.zip")
    copy(zips[-1], build / f"lineage-{version}.zip")
    # Not out/'s recovery.img: that differs from the one the OTA installs, and a differential refuses to
    # install over a recovery partition it doesn't recognise.
    (build / "recovery.img").write_bytes(read_target(TARGET_FILES, "IMAGES/recovery.img"))
    print(f"Kept build {incr} in {build}")
    base = get_baseline()
    if base is None:
        set_baseline(incr)
    elif base != incr:
        make_diff(base, incr, build / f"lineage-{version}-from-{base}.zip")
    sums = [f"{sha256(f)}  {f.name}" for f in sorted(build.glob("*"))
            if f.name.startswith("lineage-") or f.name == "recovery.img"]
    (build / "SHA256SUMS").write_text("\n".join(sums) + "\n")


def find_diff(incr):
    diffs = list((STORE / incr).glob("lineage-*-from-*.zip"))
    if len(diffs) != 1:
        die(f"expected one differential for {incr}, found {len(diffs)}")
    return diffs[0], metadata(diffs[0])["pre-build-incremental"]


def extract_image(source, part, out):
    """Write partition `part` of some target files to `out` as a raw image."""
    for folder in ("IMAGES", "RADIO"):
        name = f"{folder}/{part}.img"
        if source.is_dir():
            if not (source / name).exists():
                continue
            shutil.copyfile(source / name, out)
        else:
            with zipfile.ZipFile(source) as z:
                if name not in z.namelist():
                    continue
                with z.open(name) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
        with open(out, "rb") as f:
            sparse = f.read(4) == b"\x3a\xff\x26\xed"
        if sparse:
            raw = out.with_suffix(".raw")
            subprocess.run([HOST / "bin/simg2img", out, raw], check=True)
            raw.replace(out)
        return
    die(f"{source} has no image for {part}")


def same(a, b):
    """Equal contents, allowing zero padding at the end of the longer file."""
    with open(a, "rb") as x, open(b, "rb") as y:
        while True:
            p, q = x.read(1 << 22), y.read(1 << 22)
            if not p and not q:
                return True
            n = min(len(p), len(q))
            if p[:n] != q[:n] or any(p[n:]) or any(q[n:]):
                return False


def verify(incr, diff=None):
    diff, base = (diff, metadata(diff)["pre-build-incremental"]) if diff else find_diff(incr)
    old, new = target_files(base), target_files(incr)
    parts = read_target(new, "META/ab_partitions.txt").decode().split()
    if not parts:
        die("no partitions listed")
    files = dict(e.split(":", 1) for e in metadata(diff)["ota-property-files"].strip().split(","))
    offset = files["payload.bin"].split(":")[0]
    bad = []
    with tempfile.TemporaryDirectory(dir=STORE, prefix="tmp-verify-") as tmp:
        tmp = pathlib.Path(tmp)
        for part in parts:
            work = tmp / part
            (work / "in").mkdir(parents=True)
            (work / "out").mkdir()
            extract_image(old, part, work / "in" / f"{part}.img")
            subprocess.run([HOST / "bin/ota_extractor", f"--payload={diff}", f"--payload_offset={offset}",
                            f"--input_dir={work / 'in'}", f"--output_dir={work / 'out'}",
                            f"--partitions={part}"], check=True, stderr=subprocess.DEVNULL)
            extract_image(new, part, work / "want.img")
            ok = same(work / "out" / f"{part}.img", work / "want.img")
            print(f"{'ok      ' if ok else 'MISMATCH'} {part}", flush=True)
            bad += [] if ok else [part]
            shutil.rmtree(work)
    if bad:
        die(f"the differential doesn't rebuild: {', '.join(bad)}")
    print(f"All {len(parts)} partitions match build {incr}")


def entry(ota, tag, target):
    m = metadata(ota)
    p = props(target, "PRODUCT/etc/build.prop")
    return {
        "datetime": int(m["post-timestamp"]),
        "files": [{
            "filename": ota.name,
            "os_patch_level": m["post-security-patch-level"],
            "os_sdk_level": int(m["post-sdk-level"]),
            "ota_property_files": m["ota-property-files"],
            "sha256": sha256(ota),
            "size": ota.stat().st_size,
            "url": f"{RELEASES}/{tag}/{ota.name}",
        }],
        "type": p["ro.lineage.releasetype"],
        "version": p["ro.lineage.build.version"],
    }


def write_list(incr, entries):
    LISTS.mkdir(exist_ok=True)
    (LISTS / f"{incr}.json").write_text(json.dumps(entries, indent=2) + "\n")
    print(f"Wrote {LISTS / incr}.json")


def release(incr, tag):
    base = get_baseline()
    if base != incr:
        diff, start = find_diff(incr)
        if start != base:
            die(f"the differential starts from {start}, but the baseline is {base}")
        if diff.stat().st_size >= GITHUB_LIMIT:
            die("the differential is over GitHub's 2 GiB limit")
        write_list(base, [entry(diff, tag, target_files(incr))])
        print(f"Upload {diff} to release {tag} before pushing the lists")
    # An empty list means "up to date"; a missing one is an error in the Updater.
    write_list(incr, [])
    set_baseline(incr)


def main(args):
    match args:
        case ["package"]:
            package()
        case ["verify", incr]:
            verify(incr)
        case ["verify", incr, diff]:
            verify(incr, pathlib.Path(diff).resolve())
        case ["release", incr, tag]:
            release(incr, tag)
        case ["baseline"]:
            print(get_baseline() or "No baseline yet")
        case ["baseline", incr]:
            set_baseline(incr)
        case ["diff", base, incr, out]:
            make_diff(base, incr, pathlib.Path(out).resolve())
        case _:
            sys.exit(__doc__)


main(sys.argv[1:])
