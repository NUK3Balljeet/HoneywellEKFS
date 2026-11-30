# Globe animation resources

`globe_template.html` is the offline canvas-based 3D plotting template used by
`../animate_orbits.py`. The generated pages contain all trajectory and coastline
data; no CDN, web server, browser extension or internet connection is required.

The satellite prediction operation (`../satellite_prediction/README.md`) now
uses this same template for its 24-hour, three-day and best-window globe pages.
It supplies new C++ ECEF trajectory exports, marks the scene as a catalog
forecast, and replaces decoded-packet ticks with predicted-overlap bars.
The original recorded-data mode remains available to `animate_orbits.py`.
Opening the template file directly is not a generated animation: `__DATA__`
must first be populated. Use the generated report's Globe links.

The camera uses an orthographic projection. Rendering uses a WGS-84 ellipsoid,
including ray/ellipsoid intersection to hide paths and markers behind Earth.
The coastlines use WGS-84 geodetic latitude/longitude for drawing. Surface lighting
is illustrative, not a Sun-position or day/night calculation. Neither the Earth
mesh nor displayed interpolation is a new navigation computation.

`ne_110m_coastline.geojson` is the unmodified Natural Earth 1:110m coastline,
downloaded 2026-11-17 from its maintainer's repository:

https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_110m_coastline.geojson

Natural Earth data is public domain:
https://www.naturalearthdata.com/about/terms-of-use/

SHA-256 of the downloaded coastline:
`851F581FF5FFB844DEED8AE1A9CE22E3C4BB3D74FA342CADB5D8E39B41AE7C3C`.

The coarse coastline is a geographic visual reference; it does not represent
receiver position accuracy, map survey accuracy, Earth orientation accuracy or
satellite orbit accuracy.

`verify_animation.html` is a local browser development harness for the retained
four recording variants. Its saved browser output is
`../results/review_20261117/animation_validation/verification_dom.html`.
It checks initialization, time seeking and exported states, pause/restart, speed
selection, zoom/reset and ellipsoid occlusion. Normal animation pages do not
require a harness or special browser flags.

`verify_animation_data.py REVIEW_ROOT` independently compares the embedded plot
data with the source C++ CSVs and writes `animation_validation/data_consistency.json`.
This checks that visualization did not drop states or change times/Doppler, and
that coordinate scaling is reversible to floating-point precision. It also checks
that the generated animation has no external script or fetch dependency.
