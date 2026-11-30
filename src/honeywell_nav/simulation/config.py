"""Declared synthetic benchmark choices, NOT BNO055/DPS310/SDR calibration."""

from dataclasses import dataclass, asdict
import math


@dataclass(frozen=True)
class Parameters:
    duration_s: float = 180.0
    dt_s: float = 0.1
    raw_imu_hz: int = 100
    magnetic_hz: float = 2.0
    pressure_hz: float = 2.0
    doppler_hz: float = 1.0
    accel_density_mps2_per_sqrt_hz: float = .01
    gyro_density_radps_per_sqrt_hz: float = 1e-4
    accel_bias_rw_mps2_per_sqrt_s: float = 1e-4
    gyro_bias_rw_radps_per_sqrt_s: float = 2e-6
    magnetic_sigma_t: float = 0.5e-6
    pressure_sigma_pa: float = 2.0
    reference_sigma_pa: float = 10.0
    barometric_bias_sigma_m: float = 1.0
    barometric_bias_rw_m_per_sqrt_s: float = .01
    doppler_sigma_hz: float = 1.0
    synthetic_carrier_hz: float = 1e9
    transmitter_sigma_fractional: float = 2e-10
    oscillator_sigma_fractional: float = 2e-7
    oscillator_drift_sigma_per_s: float = 1e-9
    oscillator_rw_per_sqrt_s: float = 1e-10
    oscillator_drift_rw_per_s_per_sqrt_s: float = 1e-12
    horizontal_prior_sigma_m: float = 1000.0
    vertical_prior_sigma_m: float = 30.0
    velocity_prior_sigma_mps: float = .5
    accel_bias_prior_sigma_mps2: float = .03
    gyro_bias_prior_sigma_radps: float = .0003
    gate_probability: float = .99
    minimum_elevation_deg: float = 5.0

    def __post_init__(self):
        for name,value in asdict(self).items():
            if isinstance(value,bool) or not math.isfinite(value) or value <= 0:
                raise ValueError('finite positive synthetic parameter required: '+name)
        if not 0 < self.gate_probability < 1 or self.minimum_elevation_deg >= 90:
            raise ValueError('invalid probability/elevation')
        for rate in [self.raw_imu_hz,self.magnetic_hz,self.pressure_hz,self.doppler_hz]:
            ratio=(self.dt_s*rate if rate==self.raw_imu_hz else 1/(self.dt_s*rate))
            if abs(ratio-round(ratio))>1e-8 or ratio<1:
                raise ValueError('sampling/aggregation must use integral tick counts')
        if abs(self.duration_s/self.dt_s-round(self.duration_s/self.dt_s))>1e-8:
            raise ValueError('duration must be integral ticks')


PROFILES=('baseline','dropout','poor_geometry','clock_uncertainty',
          'transmitter_uncertainty','imu_mismatch','magnetic_interference')
CONFIGURATIONS=('imu','mag_baro','full')
OFFSETS_M=(100,500,1000,5000,20000)


def profile_values(parameters,profile):
    if profile not in PROFILES:raise ValueError('unknown synthetic profile')
    return {'imu_truth_multiplier':5.0 if profile=='imu_mismatch' else 1.0,
            'clock_sigma':5e-6 if profile=='clock_uncertainty' else parameters.oscillator_sigma_fractional,
            'clock_drift_sigma':2e-8 if profile=='clock_uncertainty' else parameters.oscillator_drift_sigma_per_s,
            'transmitter_sigma':1e-8 if profile=='transmitter_uncertainty' else parameters.transmitter_sigma_fractional}
