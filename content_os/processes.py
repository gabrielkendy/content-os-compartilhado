"""Cross-platform subprocess groups and fail-closed tree termination."""

from __future__ import annotations

import os
import signal
import subprocess
import time
from typing import Any

_JOB_ATTRIBUTE = "_content_os_job_handle"


def group_kwargs() -> dict[str, Any]:
    """Arguments that put a child in a process group owned by the caller."""
    if os.name == "nt":
        return {
            "creationflags": (
                getattr(subprocess, "CREATE_NO_WINDOW", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            )
        }
    return {"start_new_session": True}


if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
    JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION = 1
    JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
    CREATE_SUSPENDED = 0x00000004

    class _BasicLimitInformation(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _IoCounters(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_ulonglong),
            ("WriteOperationCount", ctypes.c_ulonglong),
            ("OtherOperationCount", ctypes.c_ulonglong),
            ("ReadTransferCount", ctypes.c_ulonglong),
            ("WriteTransferCount", ctypes.c_ulonglong),
            ("OtherTransferCount", ctypes.c_ulonglong),
        ]

    class _ExtendedLimitInformation(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _BasicLimitInformation),
            ("IoInfo", _IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    class _BasicAccountingInformation(ctypes.Structure):
        _fields_ = [
            ("TotalUserTime", ctypes.c_longlong),
            ("TotalKernelTime", ctypes.c_longlong),
            ("ThisPeriodTotalUserTime", ctypes.c_longlong),
            ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
            ("TotalPageFaultCount", wintypes.DWORD),
            ("TotalProcesses", wintypes.DWORD),
            ("ActiveProcesses", wintypes.DWORD),
            ("TotalTerminatedProcesses", wintypes.DWORD),
        ]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _ntdll = ctypes.WinDLL("ntdll", use_last_error=True)
    _kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _kernel32.SetInformationJobObject.restype = wintypes.BOOL
    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    _kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.TerminateJobObject.restype = wintypes.BOOL
    _kernel32.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
    _kernel32.QueryInformationJobObject.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
    _ntdll.NtResumeProcess.restype = ctypes.c_long

    def _windows_error(message: str) -> OSError:
        return OSError(ctypes.get_last_error(), message)

    def _create_job() -> int:
        job = _kernel32.CreateJobObjectW(None, None)
        if not job:
            raise _windows_error("Não foi possível criar o Job Object")
        info = _ExtendedLimitInformation()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not _kernel32.SetInformationJobObject(
            job,
            JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
            ctypes.byref(info),
            ctypes.sizeof(info),
        ):
            error = _windows_error("Não foi possível configurar o Job Object")
            _kernel32.CloseHandle(job)
            raise error
        return int(job)

    def _active_processes(job: int) -> int:
        info = _BasicAccountingInformation()
        if not _kernel32.QueryInformationJobObject(
            wintypes.HANDLE(job),
            JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION,
            ctypes.byref(info),
            ctypes.sizeof(info),
            None,
        ):
            raise _windows_error("Não foi possível consultar o Job Object")
        return int(info.ActiveProcesses)


def spawn(*popenargs: Any, **kwargs: Any) -> subprocess.Popen:
    """Start a process whose descendants can be terminated as one verified tree."""
    if os.name != "nt":
        merged = dict(kwargs)
        merged.update(group_kwargs())
        return subprocess.Popen(*popenargs, **merged)

    supplied_flags = int(kwargs.pop("creationflags", 0))
    default_flags = (
        getattr(subprocess, "CREATE_NO_WINDOW", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    )
    kwargs["creationflags"] = supplied_flags | default_flags | CREATE_SUSPENDED
    proc = subprocess.Popen(*popenargs, **kwargs)
    job: int | None = None
    try:
        job = _create_job()
        process_handle = wintypes.HANDLE(int(proc._handle))  # type: ignore[attr-defined]
        if not _kernel32.AssignProcessToJobObject(wintypes.HANDLE(job), process_handle):
            raise _windows_error("Não foi possível atribuir o processo ao Job Object")
        setattr(proc, _JOB_ATTRIBUTE, job)
        status = int(_ntdll.NtResumeProcess(process_handle))
        if status != 0:
            raise OSError(status, "Não foi possível retomar o processo suspenso")
        return proc
    except Exception:
        if job:
            _kernel32.TerminateJobObject(wintypes.HANDLE(job), 1)
            _kernel32.CloseHandle(wintypes.HANDLE(job))
        try:
            proc.kill()
            proc.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass
        raise


def close_job(proc: subprocess.Popen) -> None:
    """Close a Windows job; KILL_ON_CLOSE removes unexpected remaining descendants."""
    job = getattr(proc, "__dict__", {}).get(_JOB_ATTRIBUTE)
    if os.name == "nt" and job:
        setattr(proc, _JOB_ATTRIBUTE, None)
        if not _kernel32.CloseHandle(wintypes.HANDLE(job)):
            raise _windows_error("Não foi possível fechar o Job Object")


def terminate_tree(proc: subprocess.Popen, wait_seconds: int = 10) -> None:
    """Terminate a child tree and raise unless termination can be confirmed."""
    if os.name == "nt":
        job = getattr(proc, "__dict__", {}).get(_JOB_ATTRIBUTE)
        if job:
            try:
                if not _kernel32.TerminateJobObject(wintypes.HANDLE(job), 1):
                    raise _windows_error("Não foi possível encerrar o Job Object")
                deadline = time.monotonic() + wait_seconds
                while _active_processes(job) != 0 and time.monotonic() < deadline:
                    time.sleep(0.05)
                if _active_processes(job) != 0:
                    raise RuntimeError("O Job Object ainda possui processos ativos")
                if proc.poll() is None:
                    proc.wait(timeout=max(1, wait_seconds))
            finally:
                close_job(proc)
            return

        if proc.poll() is not None:
            raise RuntimeError("Processo sem Job Object terminou; descendentes não podem ser confirmados")
        try:
            result = subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            try:
                proc.kill()
                proc.wait(timeout=wait_seconds)
            except (OSError, subprocess.TimeoutExpired):
                pass
            raise RuntimeError("Não foi possível confirmar o encerramento da árvore de processos") from exc
        if result.returncode != 0:
            try:
                proc.kill()
                proc.wait(timeout=wait_seconds)
            except (OSError, subprocess.TimeoutExpired):
                pass
            raise RuntimeError("Não foi possível confirmar o encerramento da árvore de processos")
        try:
            proc.wait(timeout=wait_seconds)
        except subprocess.TimeoutExpired as exc:
            proc.kill()
            proc.wait(timeout=wait_seconds)
            raise RuntimeError("A árvore de processos não encerrou após taskkill") from exc
        return

    process_group = proc.pid
    try:
        os.killpg(process_group, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=wait_seconds)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process_group, getattr(signal, "SIGKILL", 9))
        except ProcessLookupError:
            pass
        proc.wait(timeout=wait_seconds)

    try:
        os.killpg(process_group, 0)
    except ProcessLookupError:
        return
    except PermissionError as exc:
        raise RuntimeError("Sem permissão para confirmar o encerramento do grupo de processos") from exc

    try:
        os.killpg(process_group, getattr(signal, "SIGKILL", 9))
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=wait_seconds)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("O grupo de processos permaneceu ativo após SIGKILL") from exc
    deadline = time.monotonic() + max(0.1, wait_seconds)
    while True:
        try:
            os.killpg(process_group, 0)
        except ProcessLookupError:
            return
        except PermissionError as exc:
            raise RuntimeError("Sem permissão para confirmar o encerramento do grupo de processos") from exc
        if time.monotonic() >= deadline:
            raise RuntimeError("Não foi possível confirmar o encerramento do grupo de processos")
        time.sleep(0.05)
