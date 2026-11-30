from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, Optional


@dataclass
class MarkerPoint:
    """A numbered circular marker representing a screen coordinate."""

    id: int
    name: str
    x: int = 0
    y: int = 0
    is_set: bool = False


@dataclass
class RoiBox:
    """A rectangular region of interest (ROI) for price/slot OCR."""

    key: str
    name: str
    x: int = 0
    y: int = 0
    w: int = 0
    h: int = 0
    color: str = "#00E5FF"
    is_set: bool = False


@dataclass
class TimingConfig:
    """Timing delays in milliseconds."""

    hover_delay_ms: int = 90
    popup_wait_ms: int = 240
    set_price_delay_ms: int = 75
    close_delay_ms: int = 160
    loop_jitter_ms: int = 120
    use_smart_popup_wait: bool = True
    popup_timeout_ms: int = 1200
    max_duration_min: int = 30  # 1..30 minutes
    min_delay_s: int = 3
    max_delay_s: int = 7


@dataclass
class AppProfile:
    """Complete saved profile for FC Online TTCN sniping."""

    profile_name: str = "default"
    mode: str = "buy"  # "buy" | "sell"
    input_mode: str = "background"  # "background" | "foreground"
    target_window_title: str = ""
    markers: Dict[str, MarkerPoint] = field(default_factory=dict)
    rois: Dict[str, RoiBox] = field(default_factory=dict)
    timing: TimingConfig = field(default_factory=TimingConfig)

    @classmethod
    def create_default(cls) -> "AppProfile":
        markers = {
            "1": MarkerPoint(1, "1. Đăng ký lại", 0, 0, False),
            "2": MarkerPoint(2, "2. Mua cầu thủ", 0, 0, False),
            "3": MarkerPoint(3, "3. Nút hủy", 0, 0, False),
        }
        rois = {
            "current_price": RoiBox("current_price", "K1: Giá đặt", 0, 0, 0, 0, "#FFD600", False),
            "minmax_price": RoiBox("minmax_price", "K2: Giá Max", 0, 0, 0, 0, "#00E676", False),
            "slot_price": RoiBox("slot_price", "K3: Vị trí slot", 0, 0, 0, 0, "#FF5252", False),
        }
        return cls(
            profile_name="default",
            mode="buy",
            markers=markers,
            rois=rois,
            timing=TimingConfig(),
        )

    def to_dict(self) -> dict:
        return {
            "profile_name": self.profile_name,
            "mode": self.mode,
            "input_mode": self.input_mode,
            "target_window_title": self.target_window_title,
            "markers": {k: asdict(v) for k, v in self.markers.items()},
            "rois": {k: asdict(v) for k, v in self.rois.items()},
            "timing": asdict(self.timing),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AppProfile":
        default = cls.create_default()
        markers = {}
        raw_markers = data.get("markers", {})
        for k, m_def in default.markers.items():
            if k in raw_markers and "is_set" in raw_markers[k]:
                rm = raw_markers[k]
                markers[k] = MarkerPoint(
                    id=m_def.id,
                    name=m_def.name,
                    x=int(rm.get("x", 0)),
                    y=int(rm.get("y", 0)),
                    is_set=bool(rm.get("is_set", False)),
                )
            else:
                markers[k] = m_def

        rois = {}
        raw_rois = data.get("rois", {})
        for k, r_def in default.rois.items():
            if k in raw_rois and "is_set" in raw_rois[k]:
                rr = raw_rois[k]
                rois[k] = RoiBox(
                    key=r_def.key,
                    name=r_def.name,
                    x=int(rr.get("x", 0)),
                    y=int(rr.get("y", 0)),
                    w=int(rr.get("w", 0)),
                    h=int(rr.get("h", 0)),
                    color=r_def.color,
                    is_set=bool(rr.get("is_set", False)),
                )
            else:
                rois[k] = r_def

        raw_timing = data.get("timing", {})
        valid_timing = {k: v for k, v in raw_timing.items() if k in TimingConfig.__dataclass_fields__}
        timing = TimingConfig(**valid_timing)
        return cls(
            profile_name=data.get("profile_name", "default"),
            mode=data.get("mode", "buy"),
            input_mode=data.get("input_mode", "background"),
            target_window_title=data.get("target_window_title", ""),
            markers=markers,
            rois=rois,
            timing=timing,
        )


class ProfileManager:
    """Manages saving and loading app configuration in %APPDATA%\\TCCN-FCO\\config.json."""

    def __init__(self, base_dir: Optional[Path] = None) -> None:
        if base_dir is None:
            appdata = os.environ.get("APPDATA")
            root = Path(appdata) if appdata else (Path.home() / "AppData" / "Roaming")
            base_dir = root / "TCCN-FCO"
        self.base_dir = base_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _config_path(self, name: str) -> Path:
        if name == "default":
            return self.base_dir / "config.json"
        return self.base_dir / f"{name}.json"

    def list_profiles(self) -> list[str]:
        return ["default"]

    def save(self, profile: AppProfile) -> Path:
        path = self._config_path(profile.profile_name)
        path.write_text(json.dumps(profile.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        return path

    def load(self, name: str) -> AppProfile:
        path = self._config_path(name)
        if not path.exists():
            profile = AppProfile.create_default()
            profile.profile_name = name
            return profile
        data = json.loads(path.read_text(encoding="utf-8"))
        return AppProfile.from_dict(data)
