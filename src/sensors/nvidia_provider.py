"""NVIDIA GPU sensor provider via NVML (pynvml / nvidia-ml-py), no admin required."""

from __future__ import annotations

import ctypes
import logging
import sys
import time

from src.sensors.base import GpuProvider
from src.sensors.models import GpuInfo, GpuSample

try:
    import pynvml  # type: ignore[import-untyped]
except Exception:  # pragma: no cover - optional runtime dependency
    pynvml = None

logger = logging.getLogger("systembox.sensors.nvidia")


class NvidiaGpuProvider(GpuProvider):
    """Queries NVIDIA GPUs through NVML on Windows and Linux."""

    def __init__(self, reinit_cooldown_s: float = 5.0) -> None:
        self._initialized = False
        self._gpus: list[GpuInfo] = []
        self._reinit_cooldown_s = max(0.5, float(reinit_cooldown_s))
        self._last_reinit_attempt: float = 0.0
        self._consecutive_failures: int = 0
        self._last_known_gpus: list[GpuInfo] = []
        self._init_nvml()

    def _init_nvml(self) -> None:
        self._gpus = []
        if pynvml is None:
            return
        try:
            pynvml.nvmlInit()
            self._initialized = True
            driver_version: str | None = None
            try:
                raw_drv = pynvml.nvmlSystemGetDriverVersion()
                driver_version = raw_drv.decode("utf-8", errors="replace") if isinstance(raw_drv, bytes) else str(raw_drv)
            except Exception:
                pass
            count = int(pynvml.nvmlDeviceGetCount())
            for idx in range(count):
                handle = pynvml.nvmlDeviceGetHandleByIndex(idx)
                raw_name = pynvml.nvmlDeviceGetName(handle)
                name = raw_name.decode("utf-8", errors="replace") if isinstance(raw_name, bytes) else str(raw_name)
                vram_total_mb: float | None = None
                try:
                    mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
                    vram_total_mb = round(mem.total / (1024.0 * 1024.0), 0)
                except Exception:
                    pass
                self._gpus.append(
                    GpuInfo(
                        index=idx,
                        name=name,
                        vendor="nvidia",
                        backend="nvml",
                        vram_total_mb=vram_total_mb,
                        driver_version=driver_version,
                    )
                )
            if self._gpus:
                self._last_known_gpus = list(self._gpus)
        except Exception:
            self._initialized = False
            self._gpus = []

    def _reset_nvml_library(self) -> None:
        """Shut down NVML and unload the cached Windows nvml.dll handle so a new driver can load."""
        if pynvml is not None:
            try:
                pynvml.nvmlShutdown()
            except Exception:
                pass
        self._initialized = False

        if sys.platform != "win32" or pynvml is None:
            return

        lock = getattr(pynvml, "libLoadLock", None)
        acquired = False
        try:
            if lock is not None:
                lock.acquire()
                acquired = True

            lib = getattr(pynvml, "nvmlLib", None)
            if lib is not None:
                handle = getattr(lib, "_handle", None)
                if isinstance(handle, int) and handle:
                    try:
                        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                        kernel32.FreeLibrary.argtypes = [ctypes.c_void_p]
                        kernel32.FreeLibrary.restype = ctypes.c_int
                        kernel32.FreeLibrary(ctypes.c_void_p(handle))
                    except Exception:
                        pass

            pynvml.nvmlLib = None
            cache = getattr(pynvml, "_nvmlGetFunctionPointer_cache", None)
            if isinstance(cache, dict):
                cache.clear()
            if hasattr(pynvml, "_nvmlLib_refcount"):
                pynvml._nvmlLib_refcount = 0
        finally:
            if acquired and lock is not None:
                lock.release()

    def is_available(self) -> bool:
        return self._initialized and len(self._gpus) > 0

    def list_gpus(self) -> list[GpuInfo]:
        return list(self._gpus)

    @staticmethod
    def _decode_throttle_reasons(mask: int) -> list[str]:
        if pynvml is None or mask == 0:
            return []
        reasons: list[str] = []
        checks = (
            ("nvmlClocksThrottleReasonHwThermalSlowdown", "Thermal"),
            ("nvmlClocksThrottleReasonSwThermalSlowdown", "Thermal"),
            ("nvmlClocksThrottleReasonSwPowerCap", "PowerCap"),
            ("nvmlClocksThrottleReasonHwSlowdown", "HW-Slowdown"),
            ("nvmlClocksEventReasonHwThermalSlowdown", "Thermal"),
            ("nvmlClocksEventReasonSwPowerCap", "PowerCap"),
        )
        for attr, label in checks:
            flag = getattr(pynvml, attr, 0)
            if flag and (mask & flag) and label not in reasons:
                reasons.append(label)
        return reasons

    def _read_gpu_once(self, local_index: int) -> tuple[GpuSample | None, bool]:
        if not self.is_available() or local_index < 0 or local_index >= len(self._gpus):
            return None, False
        info = self._gpus[local_index]
        try:
            handle = pynvml.nvmlDeviceGetHandleByIndex(local_index)
        except Exception:
            return None, False

        util_percent: float | None = None
        try:
            util = pynvml.nvmlDeviceGetUtilizationRates(handle)
            util_percent = float(util.gpu)
        except Exception:
            pass

        clock_mhz: int | None = None
        try:
            clock_mhz = int(pynvml.nvmlDeviceGetClockInfo(handle, pynvml.NVML_CLOCK_GRAPHICS))
        except Exception:
            pass

        mem_clock_mhz: int | None = None
        try:
            mem_clock_mhz = int(pynvml.nvmlDeviceGetClockInfo(handle, pynvml.NVML_CLOCK_MEM))
        except Exception:
            pass

        temp_c: float | None = None
        try:
            temp_c = float(pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU))
        except Exception:
            pass

        fan_percent: int | None = None
        try:
            fan_percent = int(pynvml.nvmlDeviceGetFanSpeed(handle))
        except Exception:
            pass

        fan_rpm: int | None = None
        rpm_fn = getattr(pynvml, "nvmlDeviceGetFanSpeedRPM", None)
        if rpm_fn is not None:
            try:
                fan_rpm = int(rpm_fn(handle))
            except Exception:
                pass

        vram_used_mb: float | None = None
        vram_total_mb = info.vram_total_mb
        try:
            mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
            vram_used_mb = round(mem.used / (1024.0 * 1024.0), 0)
            vram_total_mb = round(mem.total / (1024.0 * 1024.0), 0)
        except Exception:
            pass

        power_watts: float | None = None
        try:
            power_mw = pynvml.nvmlDeviceGetPowerUsage(handle)
            power_watts = round(power_mw / 1000.0, 1)
        except Exception:
            pass

        power_limit_watts: float | None = None
        try:
            limit_mw = pynvml.nvmlDeviceGetEnforcedPowerLimit(handle)
            power_limit_watts = round(limit_mw / 1000.0, 0)
        except Exception:
            pass

        throttle_reasons: list[str] = []
        try:
            mask = int(pynvml.nvmlDeviceGetCurrentClocksThrottleReasons(handle))
            throttle_reasons = self._decode_throttle_reasons(mask)
        except Exception:
            pass

        has_live_metrics = any(
            v is not None for v in (util_percent, temp_c, vram_used_mb, clock_mhz, power_watts)
        )
        if not has_live_metrics:
            return None, False

        return (
            GpuSample(
                index=local_index,
                name=info.name,
                vendor="nvidia",
                available=True,
                util_percent=util_percent,
                clock_mhz=clock_mhz,
                mem_clock_mhz=mem_clock_mhz,
                temp_c=temp_c,
                fan_rpm=fan_rpm,
                fan_percent=fan_percent,
                vram_used_mb=vram_used_mb,
                vram_total_mb=vram_total_mb,
                power_watts=power_watts,
                power_limit_watts=power_limit_watts,
                driver_version=info.driver_version,
                throttle_reasons=throttle_reasons,
            ),
            True,
        )

    def _probe_device_alive(self, local_index: int = 0) -> bool:
        _, ok = self._read_gpu_once(local_index)
        return ok

    def _unavailable_sample(self, local_index: int) -> GpuSample | None:
        source = self._gpus if local_index < len(self._gpus) else self._last_known_gpus
        if 0 <= local_index < len(source):
            info = source[local_index]
            return GpuSample(
                index=local_index,
                name=info.name,
                vendor="nvidia",
                available=False,
                driver_version=info.driver_version,
            )
        return None

    def reinitialize(self, force_library_reload: bool = False) -> bool:
        """Reinitialize NVML after a driver reset or live update (with DLL reload fallback)."""
        if pynvml is None:
            return False

        now = time.monotonic()
        if self._last_reinit_attempt > 0.0 and (now - self._last_reinit_attempt) < self._reinit_cooldown_s:
            return False
        self._last_reinit_attempt = now

        if not force_library_reload:
            try:
                pynvml.nvmlShutdown()
            except Exception:
                pass
            self._initialized = False
            self._init_nvml()
            if self.is_available() and self._probe_device_alive(0):
                self._consecutive_failures = 0
                logger.info(
                    "NVML-Session nach Treiber-Reset neu initialisiert (Treiber: %s)",
                    self._gpus[0].driver_version or "unbekannt",
                )
                return True

        self._reset_nvml_library()
        self._init_nvml()
        if self.is_available() and self._probe_device_alive(0):
            self._consecutive_failures = 0
            logger.info(
                "NVML-Bibliothek nach Treiber-Update neu geladen (Treiber: %s)",
                self._gpus[0].driver_version or "unbekannt",
            )
            return True

        logger.warning("NVML-Neuinitialisierung fehlgeschlagen (Grafiktreiber möglicherweise noch im Neustart)")
        return False

    def read_gpu(self, local_index: int) -> GpuSample | None:
        if self.is_available() and 0 <= local_index < len(self._gpus):
            sample, ok = self._read_gpu_once(local_index)
            if ok and sample is not None:
                self._consecutive_failures = 0
                return sample

        self._consecutive_failures += 1
        if self._consecutive_failures == 1:
            logger.warning("NVIDIA-NVML-Auslesung unterbrochen – versuche automatische Neuinitialisierung")

        if self.reinitialize() and 0 <= local_index < len(self._gpus):
            sample, ok = self._read_gpu_once(local_index)
            if ok and sample is not None:
                self._consecutive_failures = 0
                return sample

        return self._unavailable_sample(local_index)

    def close(self) -> None:
        if self._initialized and pynvml is not None:
            try:
                pynvml.nvmlShutdown()
            except Exception:
                pass
            self._initialized = False
