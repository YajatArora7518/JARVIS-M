from types import SimpleNamespace
from unittest.mock import Mock

from core import local_stt


def test_frozen_app_finds_wheels_in_matching_windows_python_install(tmp_path, monkeypatch):
    system = SimpleNamespace(platform="win32", frozen=True, prefix=str(tmp_path / "frozen"),
                             version_info=SimpleNamespace(major=3, minor=14))
    monkeypatch.setattr(local_stt, "sys", system)
    monkeypatch.setattr(local_stt.site, "getsitepackages", lambda: [system.prefix])
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("CUDA_PATH", raising=False)
    root = tmp_path / "Python" / "pythoncore-3.14-64" / "Lib" / "site-packages" / "nvidia"
    blas, dnn = root / "cublas" / "bin", root / "cudnn" / "bin"
    blas.mkdir(parents=True)
    dnn.mkdir(parents=True)
    (blas / "cublas64_12.dll").touch()
    (dnn / "cudnn64_9.dll").touch()
    assert local_stt._windows_cuda_dirs() == ()
    (blas / "cublasLt64_12.dll").touch()
    assert local_stt._windows_cuda_dirs() == (blas, dnn)


def test_cuda_search_handles_live_for_inference_and_register_once(tmp_path, monkeypatch):
    path = tmp_path / "cuda"
    handle = object()
    add = Mock(return_value=handle)
    monkeypatch.setattr(local_stt, "_windows_cuda_dirs", lambda: (path,))
    monkeypatch.setattr(local_stt, "_DLL_HANDLES", {})
    monkeypatch.setattr(local_stt.os, "add_dll_directory", add, raising=False)
    monkeypatch.setenv("PATH", "existing")
    local_stt._register_windows_cuda_dirs()
    local_stt._register_windows_cuda_dirs()
    add.assert_called_once_with(str(path))
    assert local_stt._DLL_HANDLES[str(path)] is handle
    assert local_stt.os.environ["PATH"].split(local_stt.os.pathsep) == [str(path), "existing"]
