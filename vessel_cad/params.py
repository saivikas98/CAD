from dataclasses import asdict, dataclass
import json
import math
from typing import Literal


@dataclass(frozen=True)
class BottomMixerVesselParams:
    # Vessel (meters)
    T: float = 0.60
    H: float = 0.80
    bottom_type: Literal["elliptical", "flat"] = "elliptical"

    # Bottom-Mount Magnetic Mixer (meters / degrees)
    enable_mag: bool = True
    mag_radial_offset: float = 0.0
    mag_angle_deg: float = 0.0
    mag_D: float = 0.14
    mag_n_blades: int = 6
    mag_blade_angle_deg: float = 30.0
    mag_w_blade: float = 0.028
    mag_t_blade: float = 0.003
    mag_d_hub: float = 0.060
    mag_h_hub: float = 0.036
    mag_clearance: float = 0.015
    mag_base_d: float = 0.090
    mag_base_h: float = 0.012
    mag_rpm: float = 300.0

    # Bottom-Mount High-Shear Rotor-Stator Mixer (meters / degrees)
    enable_hs: bool = True
    hs_radial_offset: float = 0.16
    hs_angle_deg: float = 0.0
    hs_d_rotor: float = 0.070
    hs_h_rotor: float = 0.032
    hs_n_rotor_blades: int = 4
    hs_t_rotor_blade: float = 0.003
    hs_gap: float = 0.004
    hs_stator_thick: float = 0.005
    hs_n_stator_slots: int = 12
    hs_slot_ratio: float = 0.55
    hs_clearance: float = 0.018
    hs_base_d: float = 0.100
    hs_base_h: float = 0.014
    hs_rpm: float = 3000.0

    # Tessellation
    lin_tol: float = 2e-4
    ang_tol: float = 0.10

    @property
    def R(self) -> float:
        return self.T / 2.0

    @property
    def dish_depth(self) -> float:
        return (self.T / 4.0) if self.bottom_type == "elliptical" else 0.0

    def z_dish_at_r(self, r: float) -> float:
        if self.bottom_type == "flat":
            return 0.0
        ratio = min(abs(r) / self.R, 0.9999)
        return self.dish_depth * (1.0 - math.sqrt(max(0.0, 1.0 - ratio * ratio)))

    def liquid_volume_m3(self) -> float:
        return math.pi * (self.R ** 2) * (self.H - self.dish_depth / 3.0)

    def hs_stator_od(self) -> float:
        return self.hs_d_rotor + 2.0 * (self.hs_gap + self.hs_stator_thick)

    def validate(self) -> None:
        if self.T <= 0 or self.H <= 0:
            raise ValueError("Vessel T and H must be positive.")
        if self.H <= self.dish_depth + 0.10 * self.T:
            raise ValueError("Liquid height H must exceed bottom dish depth by at least 10% of T.")
        if not self.enable_mag and not self.enable_hs:
            raise ValueError("Enable at least one mixer (magnetic or high-shear).")

        if self.enable_mag:
            if self.mag_radial_offset + self.mag_D / 2.0 >= self.R - 0.015:
                raise ValueError("Magnetic mixer exceeds vessel wall clearance. Reduce offset or D.")
            if self.mag_d_hub >= 0.75 * self.mag_D:
                raise ValueError("Magnetic mixer hub diameter must be < 75% of impeller diameter.")

        if self.enable_hs:
            r_hs_out = self.hs_stator_od() / 2.0
            if self.hs_radial_offset + r_hs_out >= self.R - 0.015:
                raise ValueError("High-shear stator exceeds vessel wall clearance. Reduce offset or diameter.")
            if self.hs_gap < 0.0015:
                raise ValueError("High-shear rotor-stator gap must be >= 1.5 mm for snappyHexMesh MRF.")

        if self.enable_mag and self.enable_hs:
            mx = self.mag_radial_offset * math.cos(math.radians(self.mag_angle_deg))
            my = self.mag_radial_offset * math.sin(math.radians(self.mag_angle_deg))
            hx = self.hs_radial_offset * math.cos(math.radians(self.hs_angle_deg))
            hy = self.hs_radial_offset * math.sin(math.radians(self.hs_angle_deg))
            dist = math.hypot(mx - hx, my - hy)
            min_sep = (self.mag_D / 2.0) + (self.hs_stator_od() / 2.0) + 0.015
            if dist < min_sep:
                raise ValueError(
                    f"Magnetic and high-shear mixers are too close (center distance {dist*1000:.1f} mm "
                    f"< required {min_sep*1000:.1f} mm). Increase radial offset or angular separation."
                )

    def cache_key(self) -> str:
        return json.dumps(asdict(self), sort_keys=True)
