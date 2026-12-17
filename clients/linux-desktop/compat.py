# SPDX-License-Identifier: GPL-3.0-only
"""Optional user-local X11 build for older GNU/Linux systems. Never replace libc."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tarfile
import tempfile

REV = "8fc22dd0255aebf05d1aa777dd2920ebdcdd472a"
SOURCE = f"https://github.com/walidboulanouar/freefall/archive/{REV}.tar.gz"
# AMD64 digest published by rust-lang/docker-rust (stable/debian/12).
RUSTUP = "https://static.rust-lang.org/rustup/archive/1.29.3/x86_64-unknown-linux-gnu/rustup-init"
RUSTUP_SHA = "b1c8cb14e30889e7e2999e6b69e62d9e9b9ffc0f4df8180564d306d9680e6c55"
TOOLCHAIN = "1.98.1"  # upstream v0.3.0 release workflow
SOURCES = json.loads(Path(__file__).with_name("client-sources.json").read_text())


def older_glibc():
    version = os.confstr("CS_GNU_LIBC_VERSION") or ""
    m = re.search(r"glibc (\d+)\.(\d+)", version)
    return bool(m and tuple(map(int, m.groups())) < (2, 39))


def wayland():
    return bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "wayland")


def launcher(root):
    return root / "x11-0.3.0-r5" / "AppRun"


def previous(root):
    for name in ("x11-0.3.0-r4", "x11-0.3.0-r3", "x11-0.3.0-r2"):
        if (root / name / "AppRun").is_file():
            return root / name / "AppRun"
    return root / "x11-0.3.0" / "AppRun"


def update_available(engine):
    return engine.is_file() and not wayland() and not launcher(engine.parent.parent).is_file()


def client_for(root, private):
    if wayland():
        return None
    if launcher(root).is_file():
        return launcher(root)
    if not private and previous(root).is_file():
        return previous(root)
    return None


def needed(engine, private=False):
    return (update_available(engine)
            and (private or (older_glibc() and not previous(engine.parent.parent).is_file())))


def extract(archive, work, check):
    """Write only manifest paths. Validate the exact Git blob ID and length."""
    missing = set(SOURCES)
    with tarfile.open(archive, "r|gz") as tar:
        for item in tar:
            check()
            rel = item.name.partition("/")[2]
            if rel not in missing:
                continue
            sha, size = SOURCES[rel]
            if not item.isfile() or item.size != size:
                raise RuntimeError("Unexpected source file: " + rel)
            data = tar.extractfile(item).read()
            digest = hashlib.sha1(f"blob {size}\0".encode()+data).hexdigest()
            if sha != digest:
                raise RuntimeError("Source checksum mismatch: " + rel)
            path = work / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            missing.remove(rel)
    if missing:
        raise RuntimeError("Source archive incomplete: " + min(missing))


def download(job, url, path):
    job.command(["curl", "-q", "-fsSL", "--proto", "=https", "--retry", "2",
                 "--max-filesize", "80000000", "-o", str(path), url])


def toolchain(job, work):
    # Keep a temporary toolchain and its registry outside the user's normal
    # rustup state. Only reuse installed tools if they already meet the pin.
    env = {k: os.environ[k] for k in ("HOME","LANG","PATH","HTTPS_PROXY","https_proxy",
           "NO_PROXY","no_proxy","SSL_CERT_FILE","SSL_CERT_DIR") if k in os.environ}
    env["PATH"] = str(Path.home()/".cargo/bin") + os.pathsep + env.get("PATH", os.defpath)
    if not shutil.which("cc", path=env["PATH"]):
        raise RuntimeError("Missing linker. Install gcc and libc6-dev with your package manager.")
    def run(args, timeout=60):
        return job.command(args, timeout=timeout, cwd=work, env=env)

    try:
        versions = [run([exe, "--version"]) for exe in ("rustc","cargo")]
        if all(tuple(map(int, v.split()[1].split(".")[:2])) >= (1,98) for v in versions):
            return env
    except (OSError, RuntimeError, ValueError, IndexError):
        job.check()

    job.notify("status", "Preparing a temporary Rust compiler…")
    init = work/"rustup-init"
    download(job, RUSTUP, init)
    if hashlib.sha256(init.read_bytes()).hexdigest() != RUSTUP_SHA:
        raise RuntimeError("Rust installer checksum failed. Installation cancelled.")
    init.chmod(0o700)
    env.update(RUSTUP_HOME=str(work/"rustup"), CARGO_HOME=str(work/"cargo"),
               RUSTUP_INIT_SKIP_PATH_CHECK="yes")
    env["PATH"] = str(work/"cargo/bin") + os.pathsep + env["PATH"]
    run([str(init), "-y", "--no-modify-path", "--profile", "minimal",
         "--default-toolchain", TOOLCHAIN], 1200)
    return env


# The patched MIT sources come with this package. Archive extraction still
# checks every upstream file against the pinned Git manifest first.
OVERLAYS = {'session.rs': 'f9cf2705278f4cd1c75d6c1d4063c7a73bf7535588456a01d37eadb422ade1f7', 'runner.rs': '0cb807fcb2680b47d556e333d25d0ce00a6d0a19e995fdd788f3008ba936521a'}


def overlay(work):
    src = Path(__file__).resolve().parent / "capture-src"
    if not src.is_dir():
        src = src.parent.parent / "core/src"
    for name, expected in OVERLAYS.items():
        data = (src / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise RuntimeError("Capture update checksum failed. Reinstall the desktop package.")
        dest = work / "clients/core/src" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)


def build(job, root, engine, test):
    if wayland():
        raise RuntimeError("This repair requires an X11 session. Choose X11 at login and retry.")
    if not engine.is_file():
        raise RuntimeError("Install Freefall first.")
    # Separate panel instances and command-line repairs share this directory.
    # The kernel releases its lock even if the updater is terminated.
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("An X11 client update is already running. Wait for it to finish.") from None
        return _build_locked(job, root, engine, test)
    finally:
        os.close(fd)


def _build_locked(job, root, engine, test):
    dest = launcher(root)
    if dest.is_file():
        return test(dest)
    if shutil.disk_usage(root).free < 2500 * 1024**2:
        raise RuntimeError("Free at least 2.5 GB for the temporary compiler and build files.")
    with tempfile.TemporaryDirectory(dir=root, prefix="client-build-") as tmp:
        work = Path(tmp)
        job.notify("status","Downloading the Freefall 0.3.0 sources…")
        archive = work/"client.tar.gz"
        download(job, SOURCE, archive)
        extract(archive, work, job.check)
        overlay(work)
        env = toolchain(job, work)
        env.update(CARGO_TARGET_DIR=str(work/"target"), CARGO_PROFILE_RELEASE_LTO="false",
                   CARGO_PROFILE_RELEASE_CODEGEN_UNITS="16", CARGO_PROFILE_RELEASE_OPT_LEVEL="1")
        job.notify("status","Building the X11 client. This can take several minutes.")
        job.command(["cargo","build","--locked","--release","--jobs","3",
                     "--manifest-path",str(work/"clients/Cargo.toml"),"-p","freefall-linux"],
                    cwd=work, timeout=1800, env=env)
        job.check()
        job.notify("status","Testing app capture and text review…")
        for pattern in ("initial_private_frame", "private_display_follows", "desktop_review_requires_exact_field_command",
                        "closing_answer_reads_only_done_lines",
                        "desktop_request_names_what_the_app_can_do"):
            result = job.command(["cargo","test","--locked","--release","--jobs","3",
                                  "--manifest-path",str(work/"clients/Cargo.toml"),
                                  "-p","freefall-client-core","--lib",pattern],
                                 cwd=work, timeout=900, env=env)
            if "1 passed" not in result:
                raise RuntimeError("Client self-test did not run. Previous client retained.")
        stage = work/"candidate"
        binary = stage/"usr/bin/freefall-linux"
        binary.parent.mkdir(parents=True)
        shutil.copyfile(work/"target/release/freefall-linux", binary)
        binary.chmod(0o700)
        # Use the release's unmodified owner handshake, consent and cleanup.
        # No PipeWire marker for this X11-only build.
        app = stage/"AppRun"
        shutil.copyfile(work/"clients/linux/packaging/AppRun", app)
        app.chmod(0o700)
        (stage/"python").symlink_to(engine.parent/"python", target_is_directory=True)
        job.notify("status","Testing the candidate on a simulated screen…")
        result = test(app)
        job.check()
        stage.rename(dest.parent)
    return result
