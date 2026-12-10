from dataclasses import asdict, dataclass
import json
import math
from typing import Literal


@dataclass(frozen=True)
class VesselParams:
    # Vessel (meters)
    T: float = 0.30
    H: float = 0.30
    bottom_type: Literal["elliptical", "flat"] = "elliptical"

    # Impeller (meters / degrees)
    impeller_type: Literal["PBT", "Rushton", "FBT"] = "PBT"
    D: float = 0.10
    C: float = 0.10
    n_blades: int = 4
    blade_angle_deg: float = 45.0
    w_blade: float = 0.020
    t_blade: float = 0.003
    d_hub: float = 0.025
    h_hub: float = 0.020

    # Shaft
    shaft_mount: Literal["top", "bottom", "none"] = "top"
    d_shaft: float = 0.016

    # Baffles
    use_baffles: bool = True
    n_baffles: int = 4
    baffle_width: float = 0.030
    baffle_thick: float = 0.004
    baffle_wall_gap: float = 0.006

    # Rotating zone (MRF / AMI)
    auto_mrf: bool = True
    mrf_radius: float = 0.082
    mrf_z_min: float = 0.075
    mrf_z_max: float = 0.125

    # Tessellation
    lin_tol: float = 2e-4
    ang_tol: float = 0.10

    @property
    def R(self) -> float:
        return self.T / 2.0

    @property
    def dish_depth(self) -> float:
        return (self.T / 4.0) if self.bottom_type == "elliptical" else 0.0

    def liquid_volume_m3(self) -> float:
        """Analytical fluid volume (cylinder + optional 2:1 semi-ellipsoidal head)."""
        return math.pi * (self.R ** 2) * (self.H - self.dish_depth / 3.0)

    def dimensionless_ratios(self) -> dict[str, float]:
        return {
            "D/T": self.D / self.T,
            "H/T": self.H / self.T,
            "C/T": self.C / self.T,
            "C/D": self.C / self.D,
            "W/D": self.w_blade / self.D,
            "B/T": (self.baffle_width / self.T) if self.use_baffles else 0.0,
        }

    def effective_blade_height(self) -> float:
        if self.impeller_type == "PBT":
            rad = math.radians(self.blade_angle_deg)
            return self.w_blade * math.cos(rad) + self.t_blade * math.sin(rad)
        return self.w_blade

    def validate(self) -> None:
        if self.T <= 0 or self.H <= 0 or self.D <= 0:
            raise ValueError("T, H, and D must be strictly positive.")
        if self.H <= self.dish_depth + 0.05 * self.T:
            raise ValueError(
                f"Liquid height H ({self.H:.4f} m) must exceed bottom dish depth "
                f"({self.dish_depth:.4f} m) by at least 5% of T."
            )
        if self.D >= 0.92 * self.T:
            raise ValueError("Impeller diameter D is too close to vessel diameter T.")
        if self.d_hub >= 0.70 * self.D:
            raise ValueError("Hub diameter must be smaller than 70% of impeller diameter D.")
        if self.shaft_mount != "none" and self.d_shaft > self.d_hub:
            raise ValueError("Shaft diameter cannot exceed hub diameter.")
        if self.use_baffles:
            r_baffle_in = self.R - self.baffle_wall_gap - self.baffle_width
            if r_baffle_in <= self.D / 2.0 + 0.004:
                raise ValueError(
                    "Baffles collide with or are too close to the impeller tip. "
                    "Reduce D or baffle width."
                )

    def cache_key(self) -> str:
        return json.dumps(asdict(self), sort_keys=True)
