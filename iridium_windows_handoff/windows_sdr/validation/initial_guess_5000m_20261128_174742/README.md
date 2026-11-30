# Initial guess change, November 28

Operator requested a 5000m initial displacement from the latest true site.
Changed only initial latitude/longitude in the site-specific
`stationary_windows_site_20261128.ini`; corrected its stale height comment.
True site remains44.9046103,-94.2744846. Operator's existing382m initial,
fixed and calibration heights are preserved. Initial guess is
44.8596177356238,-94.2744846, due south along the WGS84 ellipsoid.

Standalone C++ integrates WGS84 meridional curvature and bisects the latitude.
An independently denser2048-panel integration verifies surface distance
5000.0000000001m; failure tolerance0.001m. This defines surface geodesic distance,
not a5000m ECEF chord or an exact5000m arc at382m above the ellipsoid.

Position standard deviation remains1000m as previously configured. The user
requested displacement, not a covariance change; the new offset is therefore
5sigma in its direction. NIS25, Doppler sigma100Hz, oscillator P0/Q, known site,
height, calibration limits and3-satellite requirement are unchanged.

NIS in NavigationEKF.cpp is residual.transpose()*inverse(S)*residual, with
S=H*P*H.transpose()+R. A scalar Doppler update rejects NIS>25, equivalent to
absolute innovation>5*sqrt(S). It is not a25Hz gate. If predicted-state variance
is negligible and measurement sigma100Hz dominates, the threshold is500Hz.
Larger predicted-state uncertainty increases the threshold inHz. NIS applies
to navigation updates after the separate calibration phase.

Previous config and coordinate calculation output are preserved here. This is
a configuration/numerical-distance check, not a live convergence test. No new
recording, production build or shared algorithm modification was performed.
