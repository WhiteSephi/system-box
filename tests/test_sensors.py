"""Tests for SensorManager, Linux sysfs/hwmon parsing, and graceful fallbacks."""

from __future__ import annotations

from pathlib import Path
import threading
from types import SimpleNamespace

import pytest

from src.sensors import nvidia_provider
from src.sensors.base import GpuProvider, SystemProvider
from src.sensors.linux_hwmon import LinuxDrmGpuProvider, read_linux_cpu_temp
from src.sensors.manager import SensorManager
from src.sensors.models import CpuSystemSample, GpuInfo, GpuSample


class _FakeSystemProvider(SystemProvider):
    def read_system(self) -> CpuSystemSample:
        return CpuSystemSample(cpu_percent=12.5, cpu_max_core_percent=42.0, ram_used_gb=8.0, ram_total_gb=32.0, ram_percent=25.0)


class _BrokenSystemProvider(SystemProvider):
    def read_system(self) -> CpuSystemSample:
        raise RuntimeError("sensor read failed")


class _FakeGpuProvider(GpuProvider):
    def __init__(self, gpus: list[GpuInfo], fail_read: bool = False) -> None:
        self._gpus = gpus
        self._fail_read = fail_read

    def is_available(self) -> bool:
        return len(self._gpus) > 0

    def list_gpus(self) -> list[GpuInfo]:
        return list(self._gpus)

    def read_gpu(self, local_index: int) -> GpuSample | None:
        if self._fail_read:
            raise OSError("gpu read failed")
        info = self._gpus[local_index]
        return GpuSample(index=local_index, name=info.name, vendor=info.vendor, available=True, util_percent=55.0)


def test_sensor_manager_multi_gpu_selection() -> None:
    p1 = _FakeGpuProvider([GpuInfo(index=0, name="Generic Test GPU A", vendor="nvidia", backend="nvml")])
    p2 = _FakeGpuProvider([GpuInfo(index=0, name="Generic Test GPU B", vendor="amd", backend="sysfs")])
    mgr = SensorManager(system_provider=_FakeSystemProvider(), gpu_providers=[p1, p2])

    assert len(mgr.list_gpus()) == 2
    snap0 = mgr.poll(selected_gpu_index=0)
    assert snap0.active_gpu.name == "Generic Test GPU A"
    snap1 = mgr.poll(selected_gpu_index=1)
    assert snap1.active_gpu.name == "Generic Test GPU B"
    assert snap1.active_gpu.index == 1


def test_sensor_manager_graceful_on_errors() -> None:
    p1 = _FakeGpuProvider([GpuInfo(index=0, name="Generic Test GPU A", vendor="amd", backend="sysfs")], fail_read=True)
    mgr = SensorManager(system_provider=_BrokenSystemProvider(), gpu_providers=[p1])
    snap = mgr.poll(selected_gpu_index=0)
    assert snap.cpu.cpu_percent == 0.0
    assert snap.active_gpu.available is False


def test_linux_sysfs_drm_and_hwmon(tmp_path: Path) -> None:
    drm = tmp_path / "drm"
    dev = drm / "card0" / "device"
    hw = dev / "hwmon" / "hwmon0"
    hw.mkdir(parents=True)
    (dev / "vendor").write_text("0x1002\n", encoding="utf-8")
    (dev / "gpu_busy_percent").write_text("42\n", encoding="utf-8")
    (dev / "mem_info_vram_total").write_text(str(8192 * 1024 * 1024), encoding="utf-8")
    (dev / "mem_info_vram_used").write_text(str(2048 * 1024 * 1024), encoding="utf-8")
    (hw / "temp1_input").write_text("61000\n", encoding="utf-8")
    (hw / "fan1_input").write_text("1500\n", encoding="utf-8")

    provider = LinuxDrmGpuProvider(drm_root=drm, skip_nvidia=True)
    assert provider.is_available()
    sample = provider.read_gpu(0)
    assert sample is not None
    assert sample.util_percent == 42.0
    assert sample.temp_c == 61.0
    assert sample.fan_rpm == 1500
    assert sample.vram_used_mb == 2048.0
    assert sample.vram_total_mb == 8192.0

    hw_root = tmp_path / "hwmon"
    k10 = hw_root / "hwmon1"
    k10.mkdir(parents=True)
    (k10 / "name").write_text("k10temp\n", encoding="utf-8")
    (k10 / "temp1_label").write_text("Tctl\n", encoding="utf-8")
    (k10 / "temp1_input").write_text("54500\n", encoding="utf-8")
    temp, src = read_linux_cpu_temp(hw_root)
    assert temp == 54.5
    assert src == "k10temp"


class _FakePynvml:
    NVML_CLOCK_GRAPHICS = 0
    NVML_CLOCK_MEM = 2
    NVML_TEMPERATURE_GPU = 0

    def __init__(self, driver_version: str = "560.00") -> None:
        self.driver_version = driver_version
        self.gpu_name = "Generic Test GPU"
        self.init_calls = 0
        self.shutdown_calls = 0
        self.fail_metrics = False
        self.fail_init = False
        self.require_library_reset = False
        self.util_gpu = 23
        self.temp_c = 52
        self.vram_used_mb = 2048
        self.vram_total_mb = 8192
        self.libLoadLock = threading.Lock()
        self.nvmlLib: object | None = SimpleNamespace(_handle=0)
        self._nvmlGetFunctionPointer_cache: dict[str, object] = {"nvmlInitWithFlags": object()}
        self._nvmlLib_refcount = 0

    def nvmlInit(self) -> None:
        self.init_calls += 1
        if self.fail_init:
            raise RuntimeError("NVML init failed")
        if self.nvmlLib is None:
            self.nvmlLib = SimpleNamespace(_handle=0)
            self.require_library_reset = False
        self._nvmlLib_refcount += 1

    def nvmlShutdown(self) -> None:
        self.shutdown_calls += 1
        if self._nvmlLib_refcount > 0:
            self._nvmlLib_refcount -= 1

    def nvmlSystemGetDriverVersion(self) -> str:
        return self.driver_version

    def nvmlDeviceGetCount(self) -> int:
        return 1

    def nvmlDeviceGetHandleByIndex(self, idx: int) -> object:
        return {"index": idx}

    def nvmlDeviceGetName(self, _handle: object) -> str:
        return self.gpu_name

    def _check_metrics(self) -> None:
        if self.fail_metrics or self.require_library_reset:
            raise RuntimeError("stale NVML handle")

    def nvmlDeviceGetUtilizationRates(self, _handle: object) -> SimpleNamespace:
        self._check_metrics()
        return SimpleNamespace(gpu=self.util_gpu)

    def nvmlDeviceGetClockInfo(self, _handle: object, clock_type: int) -> int:
        self._check_metrics()
        return 1800 if clock_type == self.NVML_CLOCK_GRAPHICS else 7000

    def nvmlDeviceGetTemperature(self, _handle: object, _sensor: int) -> int:
        self._check_metrics()
        return self.temp_c

    def nvmlDeviceGetFanSpeed(self, _handle: object) -> int:
        self._check_metrics()
        return 40

    def nvmlDeviceGetMemoryInfo(self, _handle: object) -> SimpleNamespace:
        if self.fail_metrics or self.require_library_reset:
            raise RuntimeError("stale NVML handle")
        return SimpleNamespace(
            used=self.vram_used_mb * 1024 * 1024,
            total=self.vram_total_mb * 1024 * 1024,
        )

    def nvmlDeviceGetPowerUsage(self, _handle: object) -> int:
        self._check_metrics()
        return 95000

    def nvmlDeviceGetEnforcedPowerLimit(self, _handle: object) -> int:
        self._check_metrics()
        return 250000

    def nvmlDeviceGetCurrentClocksThrottleReasons(self, _handle: object) -> int:
        self._check_metrics()
        return 0


def test_nvidia_provider_auto_recovers_after_stale_handle(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakePynvml(driver_version="560.00")
    monkeypatch.setattr(nvidia_provider, "pynvml", fake)
    clock = [100.0]
    monkeypatch.setattr(nvidia_provider.time, "monotonic", lambda: clock[0])

    provider = nvidia_provider.NvidiaGpuProvider(reinit_cooldown_s=5.0)
    first = provider.read_gpu(0)
    assert first is not None and first.available is True
    assert first.driver_version == "560.00"
    assert first.util_percent == 23.0

    # Simulate stale handle after live driver update: next read fails,
    # re-init succeeds with new driver version and live metrics.
    fake.fail_metrics = True
    fake.driver_version = "565.00"
    fake.util_gpu = 37
    original_init = fake.nvmlInit

    def _recovering_init() -> None:
        fake.fail_metrics = False
        original_init()

    fake.nvmlInit = _recovering_init  # type: ignore[method-assign]

    recovered = provider.read_gpu(0)
    assert recovered is not None
    assert recovered.available is True
    assert recovered.driver_version == "565.00"
    assert recovered.util_percent == 37.0
    assert fake.shutdown_calls >= 1
    assert fake.init_calls >= 2


def test_nvidia_provider_cooldown_and_delayed_recovery(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakePynvml(driver_version="560.00")
    monkeypatch.setattr(nvidia_provider, "pynvml", fake)
    clock = [100.0]
    monkeypatch.setattr(nvidia_provider.time, "monotonic", lambda: clock[0])

    provider = nvidia_provider.NvidiaGpuProvider(reinit_cooldown_s=5.0)
    assert provider.read_gpu(0) is not None

    # Driver disappears temporarily during update.
    fake.fail_metrics = True
    fake.fail_init = True
    sample1 = provider.read_gpu(0)
    assert sample1 is not None
    assert sample1.available is False
    assert sample1.name == "Generic Test GPU"
    attempts_after_first = fake.init_calls

    # Within cooldown window: no additional reinit attempts.
    clock[0] = 102.0
    sample2 = provider.read_gpu(0)
    assert sample2 is not None and sample2.available is False
    assert fake.init_calls == attempts_after_first

    # After cooldown expires: driver is back and provider recovers.
    clock[0] = 106.0
    fake.fail_init = False
    fake.fail_metrics = False
    fake.driver_version = "565.00"
    sample3 = provider.read_gpu(0)
    assert sample3 is not None
    assert sample3.available is True
    assert sample3.driver_version == "565.00"


def test_nvidia_provider_hard_library_reload_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakePynvml(driver_version="560.00")
    monkeypatch.setattr(nvidia_provider, "pynvml", fake)
    monkeypatch.setattr(nvidia_provider.sys, "platform", "win32")
    clock = [100.0]
    monkeypatch.setattr(nvidia_provider.time, "monotonic", lambda: clock[0])

    provider = nvidia_provider.NvidiaGpuProvider(reinit_cooldown_s=5.0)
    assert provider.read_gpu(0) is not None

    # Soft re-init keeps failing because old cached nvmlLib stays loaded.
    # Only clearing nvmlLib and function pointer cache allows recovery.
    fake.require_library_reset = True
    fake.driver_version = "565.00"
    recovered = provider.read_gpu(0)
    assert recovered is not None
    assert recovered.available is True
    assert recovered.driver_version == "565.00"
    assert len(fake._nvmlGetFunctionPointer_cache) == 0


def test_sensor_manager_preserves_name_on_none_and_updates_driver_version() -> None:
    class _DynamicGpuProvider(GpuProvider):
        def __init__(self) -> None:
            self.driver_version = "560.00"
            self.return_none = False

        def is_available(self) -> bool:
            return True

        def list_gpus(self) -> list[GpuInfo]:
            return [
                GpuInfo(
                    index=0,
                    name="Generic Test GPU",
                    vendor="nvidia",
                    backend="nvml",
                    driver_version=self.driver_version,
                )
            ]

        def read_gpu(self, local_index: int) -> GpuSample | None:
            if self.return_none:
                return None
            return GpuSample(
                index=local_index,
                name="Generic Test GPU",
                vendor="nvidia",
                available=True,
                util_percent=42.0,
                driver_version=self.driver_version,
            )

    provider = _DynamicGpuProvider()
    mgr = SensorManager(system_provider=_FakeSystemProvider(), gpu_providers=[provider])

    provider.return_none = True
    snap_missing = mgr.poll(selected_gpu_index=0)
    assert snap_missing.active_gpu.available is False
    assert snap_missing.active_gpu.name == "Generic Test GPU"
    assert snap_missing.active_gpu.driver_version == "560.00"

    provider.return_none = False
    provider.driver_version = "565.00"
    snap_updated = mgr.poll(selected_gpu_index=0)
    assert snap_updated.active_gpu.available is True
    assert snap_updated.active_gpu.driver_version == "565.00"
    assert mgr.list_gpus()[0].driver_version == "565.00"
