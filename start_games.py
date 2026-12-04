"""Start the two studio games in a GitHub Codespace. Uses only Python's standard library."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener


PORTS = {"hiddenword": 8765, "territory": 8770}
STORE = Path(__file__).resolve().parent / ".studio-runtime"
# SHA256SUMS from the release whose territory rules use 40% and 85%.
MANIFEST_SHA = "4ed377ad1ba0a0b58e5e4ed10123754b58fd002144b349ef8e129e588b1791a4"
LEGACY_MANIFEST_SHA = "f680c49f0eb2b62eadb6184b21c322a5119a415d27a74e8f866e589c398dca52"
PATCH_SHA = "ea49f65876cda8beb86fb95004eaafa8b1669c04c8c293505b22be7d8b8e3e19"
PATCHED_FILES = ("game.py", "static/board.js", "static/index.html", "static/rules.html")
VENDOR = "vendor/hiddenword_engine_0_6_8/"


def runtime_file(name):
    if name.startswith(("games/hiddenword/", "games/territory/")):
        return not name.endswith(("/export_feedback.py", "/build_basic.py"))
    if name.startswith(VENDOR):
        relative = name[len(VENDOR):]
        return "/" not in relative or relative.startswith("data/")
    return False


def manifest_from(archive):
    member = archive.next()
    if not member or member.name != "SHA256SUMS" or not member.isfile() or member.size > 100_000:
        raise ValueError("배포본에서 SHA256SUMS를 찾을 수 없습니다.")
    with archive.extractfile(member) as source:
        manifest = source.read()
    checksum = hashlib.sha256(manifest).hexdigest()
    if checksum not in (MANIFEST_SHA, LEGACY_MANIFEST_SHA):
        raise ValueError("이 런처가 지원하는 SeoulGames.tar.gz를 업로드해 주세요.")
    # Only paths from this exact, trusted release manifest may be written.
    return checksum, {name: digest for digest, name in (s.split("  ", 1) for s in manifest.decode().splitlines())}


def extract_runtime(archive, expected, destination):
    seen = set()
    total = 0
    while (member := archive.next()) is not None:
        name = member.name
        total += member.size
        if (not member.isfile() or name not in expected or name in seen or
                not 0 <= member.size <= 128 * 1024**2 or total > 1200 * 1024**2):
            raise ValueError(f"예상하지 않은 배포 파일: {name!r}")
        seen.add(name)
        if not runtime_file(name):
            continue
        output = destination / name
        output.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        with archive.extractfile(member) as source, output.open("xb") as stream:
            while chunk := source.read(1024 * 1024):
                digest.update(chunk)
                stream.write(chunk)
        if digest.hexdigest() != expected[name]:
            raise ValueError(f"배포 파일 검증 실패: {name}")
    if seen != expected.keys():
        raise ValueError("배포본에 파일이 누락되었습니다.")


def upgrade_legacy(staged, expected, patch_path):
    patch = patch_path.read_bytes()
    if hashlib.sha256(patch).hexdigest() != PATCH_SHA:
        raise ValueError("단어영토전 40%·85% 업데이트 파일 검증에 실패했습니다.")
    # Apply only to the staged release, even though it is now inside the checkout.
    git_env = {**os.environ, "GIT_CEILING_DIRECTORIES": str(staged.parent.resolve())}
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        git_env.pop(key, None)
    result = subprocess.run(
        ["git", "-c", "core.autocrlf=false", "apply", "--whitespace=nowarn", "-"],
        input=patch, cwd=staged, capture_output=True, env=git_env,
    )
    if result.returncode:
        raise ValueError("이전 배포본에 단어영토전 업데이트를 적용하지 못했습니다.")
    updated = expected.copy()
    for filename in PATCHED_FILES:
        name = "games/territory/" + filename
        updated[name] = hashlib.sha256((staged / name).read_bytes()).hexdigest()
    manifest = "".join(f"{updated[name]}  {name}\n" for name in sorted(updated))
    if hashlib.sha256(manifest.encode()).hexdigest() != MANIFEST_SHA:
        raise ValueError("업데이트한 파일이 40%·85% 배포본과 일치하지 않습니다.")


def install(store, archive_path):
    release = store / ("release-" + MANIFEST_SHA[:16])
    if release.is_dir() and archive_path is None:
        return release
    if archive_path is None:
        archive_path = Path("SeoulGames.tar.gz")
    if not archive_path.is_file():
        raise ValueError("처음 실행할 때 SeoulGames.tar.gz를 업로드한 뒤 파일 경로를 전달해 주세요.")
    with tarfile.open(archive_path, "r|gz") as archive:
        checksum, expected = manifest_from(archive)
        if release.is_dir():
            return release
        print("게임 파일을 검사하고 설치합니다.", flush=True)
        with tempfile.TemporaryDirectory(dir=store) as temporary:
            staged = Path(temporary) / "release"
            staged.mkdir()
            extract_runtime(archive, expected, staged)
            if checksum == LEGACY_MANIFEST_SHA:
                upgrade_legacy(staged, expected, Path(__file__).with_name("territory-40-85.patch"))
            for game in PORTS:
                (staged / "games" / game / "vendor").symlink_to("../../vendor", target_is_directory=True)
            staged.rename(release)
    return release


def public_origin(game):
    name = os.environ.get("CODESPACE_NAME", "")
    domain = os.environ.get("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN", "")
    label = r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?"
    if not re.fullmatch(label, name) or not re.fullmatch(rf"{label}(?:\.{label})+", domain):
        raise ValueError("GitHub Codespaces 터미널에서 실행해 주세요.")
    return f"https://{name}-{PORTS[game]}.{domain}"


def run_worker(game):
    origin = public_origin(game)
    path = STORE / ("release-" + MANIFEST_SHA[:16]) / "games" / game
    sys.path.insert(0, str(path))
    import server

    class ForwardedHandler(server.Handler):
        def _input(self):
            # A forwarding proxy can replace Host with localhost. Match the configured
            # public origin, keeping the game's normal JSON and cross-site checks.
            origin_header = self.headers.get("Origin")
            if origin_header:
                if origin_header != origin or len(self.headers.get_all("Host", [])) != 1:
                    raise server.ApiError("다른 출처의 요청은 허용하지 않습니다.", 403)
                self.headers.replace_header("Host", origin.removeprefix("https://"))
            return super()._input()

    server.Handler = ForwardedHandler
    os.environ[game.upper() + "_PUBLIC_ORIGIN"] = origin
    database = STORE / "data" / (game + ".sqlite3")
    sys.argv = [str(path / "server.py"), "--host", "127.0.0.1", "--port", str(PORTS[game]), "--data", str(database)]
    server.main()


def supervise():
    processes = {}
    pending = set(PORTS)
    stop = False

    def request_stop(*_):
        nonlocal stop
        stop = True

    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, request_stop)
    opener = build_opener(ProxyHandler({}))
    environment = {k: os.environ[k] for k in ("HOME", "PATH", "LANG", "CODESPACE_NAME",
                   "GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN") if k in os.environ}
    try:
        for game in PORTS:
            processes[game] = subprocess.Popen(
                [sys.executable, "-I", "-B", "-u", str(Path(__file__).resolve()), "--worker", game],
                env=environment,
            )
        deadline = time.monotonic() + 300
        while not stop:
            for game, process in processes.items():
                if process.poll() is not None:
                    raise RuntimeError(f"{game} 서버가 종료되었습니다 (exit {process.returncode}).")
            for game in tuple(pending):
                try:
                    with opener.open(f"http://127.0.0.1:{PORTS[game]}/sitemap.xml", timeout=1) as response:
                        if (public_origin(game) + "/").encode() not in response.read(32768):
                            raise RuntimeError(f"{PORTS[game]} 포트가 다른 서비스에 사용 중입니다.")
                except (URLError, TimeoutError):
                    if time.monotonic() > deadline:
                        raise RuntimeError(f"{game} 서버 시작 시간이 초과되었습니다.")
                    continue
                pending.remove(game)
                if not pending:
                    print("두 게임 서버가 준비되었습니다. 포트를 Public으로 설정하면 친구도 입장할 수 있습니다.", flush=True)
                    for name in PORTS:
                        print(f"{name}: {public_origin(name)}/", flush=True)
            time.sleep(0.5)
    finally:
        for process in processes.values():
            if process.poll() is None:
                process.terminate()
        for process in processes.values():
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def main():
    parser = argparse.ArgumentParser(description="혼란방지스튜디오 게임 서버")
    parser.add_argument("archive", nargs="?", type=Path, help="최초 설치용 SeoulGames.tar.gz")
    parser.add_argument("--worker", choices=PORTS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        run_worker(args.worker)
        return
    public_origin("hiddenword")
    import fcntl  # The Codespaces runtime is Linux.

    os.umask(0o077)
    STORE.mkdir(exist_ok=True)
    with (STORE / "running.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("두 게임 서버가 이미 실행 중입니다.") from None
        install(STORE, args.archive)
        (STORE / "data").mkdir(exist_ok=True)
        supervise()


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, tarfile.TarError, RuntimeError) as error:
        sys.exit(str(error))
