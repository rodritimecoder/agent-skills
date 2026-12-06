#!/usr/bin/env python3
"""h2o-serve — start the h2o-lightning v2 decision + box API.

v2.0 serves the stock `Q5_K_M` GGUF with the F16 vision projector through
h2oai's shim on the llama.cpp the vendor pins: 7e3eeee0 (build 11773). The box
question needs the shim, not llama.cpp's own `/v1/systemone` (which answers
choice, noul and score only). The shim needs two things this launcher
guarantees: a Python with Pillow — without it every box comes back
`confidence: 0.0` because the tightness readout is skipped — and a llama.cpp
backend at that pinned revision.

    h2o-serve                      # CPU backend, Q5_K_M, jevbench, box enabled
    h2o-serve --backend vulkan     # pinned Vulkan build (AMD), rev-scoped dirs
    h2o-serve --backend cuda --gpu 1
    h2o-serve --status | --stop
    h2o-serve --backend vulkan --prepare-only   # download + build, print proof

The Vulkan build is revision-scoped under the cache:
`backend-vulkan-source-7e3eeee04/llama.cpp` (clean checkout at the pin),
`backend-vulkan-7e3eeee04/` (the Ninja build) and
`backend-vulkan-7e3eeee04-receipt.json` (provenance.inspect_backend plus
source_revision, tracked_source_clean, mode="vulkan" and source_directory).
`package/serve.py` re-checks that receipt: the source must be at the pinned
commit with no changes, so the checked-out tree is asserted before the receipt
claims it clean. The v1 `backend-vulkan/` build is never reused.

Front API on :8761, private backend on :8621, both loopback.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = "h2oai/h2o-lightning-4b-gguf"
BOOTSTRAP_REVISION = "8a15e8470b3b98f10fa2aa3f9567f8db57bbe4fb"
BOOTSTRAP_SHA256 = "7705586566dd032170355e281188970a1428147ec732ab8144448f0a34a27225"
PACKAGE_REVISION = "c76cf6b36f4ac7cd2648b9226b8b74f7685e61eb"
SOURCE_MANIFEST_SHA256 = "e943f08b85f7e6760b4fd818850020718a92b379f462c45bab27ac30a9f6f362"
ARTIFACT_REVISION = "d8787d8be339849d1228f638cf8a6895f88f78e0"
PINNED_LLAMACPP = "7e3eeee0480902c90cbdff172f407dc063cf0770"
MODEL_FILE = "h2o-lightning-4b-stock-Q5_K_M.gguf"
MODEL_SHA256 = "84fa0afc3d27e1a390659bc16a2606f06e734fb1b867bb3573918d95ceef3753"
MODEL_BYTES = 3_074_987_072
PROJECTOR_FILE = "mmproj-lightning-f16.gguf"
PROJECTOR_SHA256 = "ff1270df723c5b4d5d47667749a3689fd3bcd15181388b42cc8bdf41b96b1298"
PROJECTOR_BYTES = 672_423_424
MODES = ("aa", "decision_index", "jevbench")
DEFAULT_MODE = "jevbench"
VARIANTS = ("BF16", "Q8_0", "Q5_K_M", "Q4_K_M", "IQ3_XXS", "mixed-IQ3_XXS")
DEFAULT_PORT = 8761
DEFAULT_BACKEND_PORT = 8621
DEFAULT_CACHE = Path.home() / ".cache" / "h2o_lightning_gguf"
VENV = Path(os.environ.get("H2O_VENV", Path.home() / ".local/share/h2o-lightning/venv"))
BOOTSTRAP = Path(os.environ.get("H2O_BOOTSTRAP", Path.home() / ".cache/h2o-lightning/bootstrap.py"))
SPIRV_HEADERS = Path(os.environ.get("H2O_SPIRV_HEADERS", "/run/media/rodri/AI/deps/spirv-headers"))


def health(port: int, timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=timeout) as response:
            return response.status == 200
    except (urllib.error.URLError, OSError):
        return False


def port_pids(port: int) -> list[int]:
    try:
        out = subprocess.run(["lsof", "-ti", f"tcp:{port}"], capture_output=True, text=True).stdout
    except FileNotFoundError:
        return []
    return [int(x) for x in out.split() if x.strip().isdigit()]


def stop(port: int, backend_port: int) -> None:
    killed = False
    for target in (port, backend_port):
        for pid in port_pids(target):
            try:
                os.kill(pid, signal.SIGTERM)
                killed = True
                print(f"stopped pid {pid} on :{target}")
            except ProcessLookupError:
                pass
    if not killed:
        print("nothing listening")


def python_ok(python: Path) -> bool:
    if not python.is_file():
        return False
    probe = subprocess.run([str(python), "-c", "import huggingface_hub, PIL"], capture_output=True)
    return probe.returncode == 0


def ensure_python() -> Path:
    python = VENV / "bin" / "python"
    if python_ok(python):
        return python
    print(f"preparing {VENV} (huggingface_hub + pillow)")
    VENV.parent.mkdir(parents=True, exist_ok=True)
    uv = shutil.which("uv")
    if uv:
        subprocess.run([uv, "venv", "--python", "3.14", str(VENV)], check=True)
        subprocess.run([uv, "pip", "install", "--python", str(python), "huggingface_hub", "pillow"], check=True, capture_output=True)
    else:
        subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)
        subprocess.run([str(python), "-m", "pip", "install", "--quiet", "huggingface_hub", "pillow"], check=True)
    if not python_ok(python):
        raise SystemExit("h2o-serve: could not build a Python with huggingface_hub + Pillow")
    return python


def ensure_bootstrap() -> Path:
    if BOOTSTRAP.is_file() and hashlib.sha256(BOOTSTRAP.read_bytes()).hexdigest() == BOOTSTRAP_SHA256:
        return BOOTSTRAP
    BOOTSTRAP.parent.mkdir(parents=True, exist_ok=True)
    url = f"https://huggingface.co/{REPO}/raw/{BOOTSTRAP_REVISION}/bootstrap.py"
    with urllib.request.urlopen(url, timeout=120) as response:
        blob = response.read()
    digest = hashlib.sha256(blob).hexdigest()
    if digest != BOOTSTRAP_SHA256:
        raise SystemExit(f"h2o-serve: bootstrap.py hash {digest} does not match the published pin")
    BOOTSTRAP.write_bytes(blob)
    return BOOTSTRAP


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def check_proof(proof: dict) -> None:
    expected = {
        "candidate_revision": PACKAGE_REVISION,
        "model_revision": ARTIFACT_REVISION,
        "source_manifest_sha256": SOURCE_MANIFEST_SHA256,
        "model_sha256": MODEL_SHA256,
    }
    for key, pin in expected.items():
        if proof.get(key) != pin:
            raise SystemExit(f"h2o-serve: v2 {key} {proof.get(key)!r} is not the published pin {pin}")
    model = Path(proof["model"])
    if model.stat().st_size != MODEL_BYTES or sha256(model) != MODEL_SHA256:
        raise SystemExit(f"h2o-serve: {model} is not the pinned {MODEL_FILE}")
    if proof.get("images"):
        pin = proof.get("projector_pin") or {}
        projector = Path(proof["projector"])
        if (pin.get("sha256"), pin.get("bytes")) != (PROJECTOR_SHA256, PROJECTOR_BYTES):
            raise SystemExit("h2o-serve: projector pin is not the published v2 F16 projector")
        if projector.stat().st_size != PROJECTOR_BYTES or sha256(projector) != PROJECTOR_SHA256:
            raise SystemExit(f"h2o-serve: {projector} is not the pinned {PROJECTOR_FILE}")


def prepare(python: Path, args) -> dict:
    """Download and verify the v2 bytes; the bootstrap builds only cpu|cuda, so Vulkan prepares as cpu and builds below."""
    command = [
        str(python), str(ensure_bootstrap()),
        "--backend", "cpu" if args.backend == "vulkan" else args.backend,
        "--variant", args.variant,
        "--cache", str(args.cache),
        "--prepare-only",
    ]
    if args.images:
        command.append("--images")
    if args.backend == "cuda":
        command += ["--gpu", args.gpu]
    run = subprocess.run(command, capture_output=True, text=True)
    if run.returncode != 0:
        sys.stderr.write(run.stderr[-2000:])
        raise SystemExit("h2o-serve: preparing the verified runtime failed")
    proof = json.loads(run.stdout[run.stdout.index("{"):])
    check_proof(proof)
    return proof


def vulkan_cmake_args() -> list[str]:
    """SPIRV-Headers for `cmake`'s Vulkan shader step, then the Vulkan SDK as a second source."""
    headers = SPIRV_HEADERS / "share" / "cmake" / "SPIRV-Headers"
    include = SPIRV_HEADERS / "include"
    if headers.is_dir() and include.is_dir():
        return [
            f"-DSPIRV-Headers_DIR={headers}",
            f"-DCMAKE_PREFIX_PATH={SPIRV_HEADERS}",
            f"-DGGML_VULKAN_SPIRV_INCLUDE_DIR={include}",
            f"-DCMAKE_CXX_FLAGS=-isystem {include}",
        ]
    bases = []
    if os.environ.get("VULKAN_SDK"):
        bases.append(Path(os.environ["VULKAN_SDK"]))
    for root in sorted(Path("/run/media").glob("*/*/VulkanSDK")):
        bases += sorted(root.iterdir(), reverse=True)
    for base in bases:
        headers = base / "Lib" / "cmake" / "SPIRV-Headers"
        include = base / "Include"
        if headers.is_dir() and include.is_dir():
            return [
                f"-DSPIRV-Headers_DIR={headers}",
                f"-DCMAKE_PREFIX_PATH={base}",
                f"-DCMAKE_C_FLAGS=-I{include}",
                f"-DCMAKE_CXX_FLAGS=-I{include}",
            ]
    return []


def vulkan_source_dir(cache: Path) -> Path:
    return Path(cache) / f"backend-vulkan-source-{PINNED_LLAMACPP[:9]}" / "llama.cpp"


def vulkan_build_dir(cache: Path) -> Path:
    return Path(cache) / f"backend-vulkan-{PINNED_LLAMACPP[:9]}"


def vulkan_receipt_path(cache: Path) -> Path:
    return Path(cache) / f"backend-vulkan-{PINNED_LLAMACPP[:9]}-receipt.json"


def require_pinned_source(source: Path) -> None:
    head = subprocess.run(["git", "-C", str(source), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if head != PINNED_LLAMACPP:
        raise SystemExit(
            f"h2o-serve: {source} is at {head[:9] or 'an unknown commit'}, not the pinned {PINNED_LLAMACPP[:9]}; "
            "move it aside instead of reusing it"
        )
    dirty = subprocess.run(["git", "-C", str(source), "status", "--porcelain"], capture_output=True, text=True).stdout.strip()
    if dirty:
        raise SystemExit(f"h2o-serve: {source} has changes; the backend receipt must name a clean pinned checkout")


def receipt_revision(receipt: Path) -> str:
    try:
        return json.loads(receipt.read_text()).get("source_revision", "")
    except (OSError, ValueError):
        return ""


def vulkan_backend(package: Path, cache: Path) -> tuple[Path, Path]:
    source = vulkan_source_dir(cache)
    build = vulkan_build_dir(cache)
    binary = build / "bin" / "llama-server"
    receipt = vulkan_receipt_path(cache)
    if source.is_dir():
        require_pinned_source(source)
    else:
        source.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "--no-checkout", "https://github.com/ggml-org/llama.cpp.git", str(source)], check=True)
        subprocess.run(["git", "-C", str(source), "checkout", "--detach", PINNED_LLAMACPP], check=True)
        require_pinned_source(source)
    if not binary.is_file() or not receipt.is_file() or receipt_revision(receipt) != PINNED_LLAMACPP:
        print(f"building pinned llama.cpp {PINNED_LLAMACPP[:9]} with Vulkan in {build}", file=sys.stderr)
        subprocess.run([
            "cmake", "-S", str(source), "-B", str(build), "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
            "-DGGML_NATIVE=OFF", "-DGGML_AVX2=ON", "-DGGML_FMA=ON", "-DGGML_F16C=ON", "-DGGML_BMI2=ON",
            "-DGGML_VULKAN=ON", "-DLLAMA_CURL=OFF", "-DLLAMA_BUILD_TESTS=OFF", "-DLLAMA_BUILD_EXAMPLES=OFF",
            "-DLLAMA_BUILD_SERVER=ON", "-DGGML_CCACHE=OFF", "-DLLAMA_BUILD_UI=OFF", "-DLLAMA_USE_PREBUILT_UI=OFF",
            *vulkan_cmake_args(),
        ], check=True)
        subprocess.run(["cmake", "--build", str(build), "--target", "llama-server", "--parallel", "16"], check=True)
        require_pinned_source(source)
        sys.path.insert(0, str(package))
        from provenance import inspect_backend

        data = inspect_backend(binary)
        data.update(
            source_revision=PINNED_LLAMACPP,
            tracked_source_clean=True,
            mode="vulkan",
            source_directory=str(source),
        )
        receipt.write_text(json.dumps(data, indent=2) + "\n")
    return binary, receipt


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="h2o-lightning v2 decision + box API (shim)")
    p.add_argument("--backend", choices=["cpu", "vulkan", "cuda"], default="cpu")
    p.add_argument("--variant", choices=VARIANTS, default="Q5_K_M")
    p.add_argument("--mode", choices=MODES, default=DEFAULT_MODE, help="server default request mode")
    p.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    p.add_argument("--port", type=int, metavar="PORT", default=DEFAULT_PORT)
    p.add_argument("--backend-port", type=int, metavar="PORT", default=DEFAULT_BACKEND_PORT)
    p.add_argument("--context", type=int, metavar="N", default=40960)
    p.add_argument("--gpu-layers", type=int, metavar="N", default=99, help="vulkan/cuda offload; 0 keeps it on CPU")
    p.add_argument("--gpu", default="0", help="CUDA_VISIBLE_DEVICES for --backend cuda")
    p.add_argument("--no-images", dest="images", action="store_false", help="text decisions only")
    p.add_argument("--prepare-only", action="store_true", help="download + build the pinned runtime, print the proof, start nothing")
    p.add_argument("--restart", action="store_true", help="take the ports from whatever holds them")
    p.add_argument("--status", action="store_true")
    p.add_argument("--stop", action="store_true")
    return p


def main() -> int:
    args = parser().parse_args()

    if args.status:
        up = health(args.port)
        print(f"h2o-lightning shim :{args.port} — {'UP' if up else 'DOWN'}")
        return 0 if up else 1
    if args.stop:
        stop(args.port, args.backend_port)
        return 0
    if args.prepare_only:
        python = ensure_python()
        proof = prepare(python, args)
        if args.backend == "vulkan":
            vulkan_backend(Path(proof["package"]), args.cache)
        print(json.dumps(proof, indent=2))
        return 0
    if health(args.port):
        print(f"⚠️  :{args.port} already answers; pass --restart to take it over")
        return 0
    if args.restart:
        stop(args.port, args.backend_port)
        import time

        time.sleep(2)

    python = ensure_python()
    proof = prepare(python, args)
    env = dict(os.environ, SHIM_LLAMA_BOX="1", PYTHONUNBUFFERED="1")
    os.makedirs(Path.home() / ".cache" / "h2o-lightning", exist_ok=True)
    os.chdir(Path.home() / ".cache" / "h2o-lightning")
    if args.backend == "vulkan":
        binary, receipt = vulkan_backend(Path(proof["package"]), args.cache)
        command = [
            str(python), str(Path(proof["package"]) / "serve.py"),
            "--model", proof["model"], "--llama-server", str(binary),
            "--backend-receipt", str(receipt), "--context", str(args.context),
            "--gpu-layers", str(args.gpu_layers),
            "--port", str(args.port), "--backend-port", str(args.backend_port),
            "--mode", args.mode,
        ]
    else:
        command = [
            str(python), str(ensure_bootstrap()),
            "--backend", args.backend, "--variant", args.variant,
            "--cache", str(args.cache), "--port", str(args.port), "--backend-port", str(args.backend_port),
            "--mode", args.mode,
        ]
        if args.backend == "cuda":
            command += ["--gpu", args.gpu]
        if args.images:
            command.append("--images")
    if args.backend == "vulkan" and args.images and proof.get("projector"):
        command += ["--mmproj", str(proof["projector"])]
    print(f"starting h2o-lightning v2 ({args.variant}, {args.backend}, {args.mode}) on http://127.0.0.1:{args.port}")
    print(f"box questions enabled; backend on :{args.backend_port}")
    os.execve(str(python), command, env)


if __name__ == "__main__":
    sys.exit(main())
