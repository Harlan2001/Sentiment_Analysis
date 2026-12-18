"""Keep the Windows demo process tree inside the launching terminal's lifetime."""
from __future__ import annotations

import ctypes
import os
import threading
from ctypes import wintypes


def bind_to_parent_terminal(owner_pid: int):
    """Fail closed if containment cannot be established, before starting services.

    The non-inheritable job handle stays in the supervisor. Windows closes it on
    supervisor termination, killing all descendants, including hidden children.
    Watching the parent also covers closing a PowerShell tab without console events.
    """
    if os.name != "nt":
        return

    class BasicLimits(ctypes.Structure):
        _fields_ = [
            ("ProcessTime", ctypes.c_longlong), ("JobTime", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD), ("MinWorkingSet", ctypes.c_size_t),
            ("MaxWorkingSet", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class IOCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in (
            "ReadOperations", "WriteOperations", "OtherOperations",
            "ReadBytes", "WriteBytes", "OtherBytes",
        )]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("Basic", BasicLimits), ("IO", IOCounters),
            ("ProcessMemory", ctypes.c_size_t), ("JobMemory", ctypes.c_size_t),
            ("PeakProcessMemory", ctypes.c_size_t), ("PeakJobMemory", ctypes.c_size_t),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    signatures = {
        "CreateJobObjectW": ([ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE),
        "SetInformationJobObject": (
            [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD], wintypes.BOOL),
        "AssignProcessToJobObject": ([wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
        "GetCurrentProcess": ([], wintypes.HANDLE),
        "OpenProcess": ([wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
        "WaitForSingleObject": ([wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD),
        "CloseHandle": ([wintypes.HANDLE], wintypes.BOOL),
    }
    for name, (arguments, result) in signatures.items():
        function = getattr(kernel, name)
        function.argtypes, function.restype = arguments, result

    parent = kernel.OpenProcess(0x00100000, False, owner_pid)  # SYNCHRONIZE only
    if not parent:
        raise RuntimeError("无法监测演示启动终端，未启动服务")
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        kernel.CloseHandle(parent)
        raise RuntimeError("无法创建演示进程组，未启动服务")
    limits = ExtendedLimits()
    limits.Basic.LimitFlags = 0x00002000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        kernel.CloseHandle(job)
        kernel.CloseHandle(parent)
        raise RuntimeError("无法配置演示进程组退出清理，未启动服务")
    if not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()):
        kernel.CloseHandle(job)
        kernel.CloseHandle(parent)
        raise RuntimeError("无法绑定演示进程组，未启动服务")

    def watch_parent():
        # Exit on parent termination or wait failure; never leave unowned services.
        kernel.WaitForSingleObject(parent, 0xFFFFFFFF)
        os._exit(0)

    # Do not close the job manually: it contains this process as well as children.
    # Its handle is released by Windows when this supervisor exits for any reason.
    threading.Thread(target=watch_parent, name="demo-terminal-lifetime", daemon=True).start()
