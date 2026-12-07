#!/usr/bin/env python3
"""
Group M tests: runtime venv creation, deps install, server endpoint tests, engine bootstrap.

Run from project root with system Python (creates temp venv, installs requirements).
Usage: python tests/test_group_m.py
"""
import os
import sys
import subprocess
import tempfile
import shutil
import time
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
REQUIREMENTS = PROJECT_ROOT / "requirements.txt"
MAIN_PY = PROJECT_ROOT / "app" / "main.py"


def run(cmd, cwd=None, env=None, check=True, capture=True, timeout=300):
    """Run command and return (returncode, stdout, stderr)."""
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    try:
        r = subprocess.run(cmd, cwd=cwd or PROJECT_ROOT, env=merged_env,
                           capture_output=capture, text=True, timeout=timeout, shell=False)
        if check and r.returncode != 0:
            raise RuntimeError(f"Command failed: {cmd}\nstdout: {r.stdout}\nstderr: {r.stderr}")
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(f"Command timed out: {cmd}") from e


def create_venv(venv_dir):
    """Create virtual environment."""
    print(f"[M] Creating venv at {venv_dir}")
    run([sys.executable, "-m", "venv", str(venv_dir)])
    python = venv_dir / "Scripts" / "python.exe" if os.name == "nt" else venv_dir / "bin" / "python"
    # Use python -m pip to avoid Windows pip self-upgrade issues
    run([str(python), "-m", "pip", "install", "--upgrade", "pip", "wheel", "setuptools"])
    return python


def install_deps(python):
    """Install requirements.txt."""
    print("[M] Installing dependencies from requirements.txt")
    run([str(python), "-m", "pip", "install", "-r", str(REQUIREMENTS)])


def start_server(venv_dir, port=18765):
    """Start uvicorn server in background, return process and base_url."""
    python = venv_dir / "Scripts" / "python.exe" if os.name == "nt" else venv_dir / "bin" / "python"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(PROJECT_ROOT)
    # Minimal config for testing
    config_dir = Path(tempfile.mkdtemp(prefix="h3test_config_"))
    (config_dir / "config.json").write_text(json.dumps({
        "paths": {
            "output_dir": str(config_dir / "outputs"),
            "temp_download_dir": str(config_dir / "temp"),
            "input_staging_dir": str(config_dir / "inputs")
        },
        "network": {"port": port, "api_key": ""},
        "model_assets": {},
        "setup_completed": True
    }))
    env["MINIMAX_CONFIG"] = str(config_dir / "config.json")
    cmd = [str(python), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)]
    print(f"[M] Starting server on port {port}")
    proc = subprocess.Popen(cmd, cwd=PROJECT_ROOT, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    # Wait for server to be ready
    import urllib.request
    base = f"http://127.0.0.1:{port}"
    for _ in range(30):
        try:
            with urllib.request.urlopen(f"{base}/health", timeout=1) as r:
                if r.status == 200:
                    print("[M] Server ready")
                    return proc, base, config_dir
        except Exception:
            time.sleep(0.5)
    # If not ready, capture output and fail
    stdout, stderr = proc.communicate(timeout=5)
    raise RuntimeError(f"Server failed to start\nstdout: {stdout.decode()}\nstderr: {stderr.decode()}")


def stop_server(proc, config_dir):
    """Stop server and cleanup."""
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    shutil.rmtree(config_dir, ignore_errors=True)
    print("[M] Server stopped")


def test_health(base):
    """Test /health endpoint."""
    import urllib.request, json
    print("[M] Testing /health")
    with urllib.request.urlopen(f"{base}/health", timeout=5) as r:
        assert r.status == 200
        data = json.load(r)
        assert data.get("status") == "ok"
        print("  OK:", data)


def test_config(base):
    """Test /api/v1/config GET and PATCH."""
    import urllib.request, json
    print("[M] Testing /api/v1/config")
    # GET
    req = urllib.request.Request(f"{base}/api/v1/config")
    with urllib.request.urlopen(req, timeout=5) as r:
        assert r.status == 200
        cfg = json.load(r)
        assert "paths" in cfg
        print("  GET OK")
    # PATCH
    patch = {"network": {"api_key": "test-key-123"}}
    req = urllib.request.Request(f"{base}/api/v1/config",
                                 data=json.dumps(patch).encode(),
                                 headers={"Content-Type": "application/json"},
                                 method="PATCH")
    with urllib.request.urlopen(req, timeout=5) as r:
        assert r.status == 200
        updated = json.load(r)
        assert updated["network"]["api_key"] == "test-key-123"
        print("  PATCH OK")


def test_models_assets(base):
    """Test /api/v1/models/assets GET."""
    import urllib.request, json
    print("[M] Testing /api/v1/models/assets")
    req = urllib.request.Request(f"{base}/api/v1/models/assets", headers={"X-API-Key": "test-key-123"})
    with urllib.request.urlopen(req, timeout=5) as r:
        assert r.status == 200
        assets = json.load(r)
        assert isinstance(assets, dict)
        # At least unet_model slot should be present (from default config)
        print("  OK, slots:", list(assets.keys()))


def test_fs_browse(base):
    """Test /api/v1/fs/browse."""
    import urllib.request, json, urllib.parse
    print("[M] Testing /api/v1/fs/browse")
    # Browse C:\ (or / on unix)
    root = "C:\\" if os.name == "nt" else "/"
    req = urllib.request.Request(f"{base}/api/v1/fs/browse?path={urllib.parse.quote(root)}", headers={"X-API-Key": "test-key-123"})
    with urllib.request.urlopen(req, timeout=5) as r:
        assert r.status == 200
        data = json.load(r)
        assert "entries" in data
        assert isinstance(data["entries"], list)
        print(f"  OK, {len(data['entries'])} entries at {root}")


def test_engine_bootstrap(venv_dir):
    """Test engine bootstrap check_engine / install_mini_comfy_engine (dry-run)."""
    print("[M] Testing engine bootstrap (check_engine)")
    python = venv_dir / "Scripts" / "python.exe" if os.name == "nt" else venv_dir / "bin" / "python"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(PROJECT_ROOT)
    # Run bootstrap_engine.check_engine (should return False without ComfyUI)
    cmd = [str(python), "-c", "from app.bootstrap_engine import check_engine; print(check_engine())"]
    code, out, err = run(cmd, env=env, check=False)
    print(f"  check_engine returned: {out.strip()} (code={code})")
    # Should not crash; returns False if not installed
    assert code == 0 or "not installed" in out.lower() or "false" in out.lower()


def main():
    print("=" * 60)
    print("GROUP M TESTS: venv, deps, endpoints, engine bootstrap")
    print("=" * 60)
    venv_dir = Path(tempfile.mkdtemp(prefix="h3test_venv_"))
    config_dir = None
    proc = None
    try:
        python = create_venv(venv_dir)
        install_deps(python)
        proc, base, config_dir = start_server(venv_dir)
        test_health(base)
        test_config(base)
        test_models_assets(base)
        test_fs_browse(base)
        test_engine_bootstrap(venv_dir)
        print("\n[M] ALL TESTS PASSED")
        return 0
    except Exception as e:
        print(f"\n[M] TEST FAILED: {e}")
        return 1
    finally:
        if proc:
            stop_server(proc, config_dir)
        shutil.rmtree(venv_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())