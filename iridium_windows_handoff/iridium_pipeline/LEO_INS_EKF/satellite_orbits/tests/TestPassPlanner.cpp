#include "PassPlanner.h"
#include "CoordinateTransforms.h"
#include "EarthModel.h"
#include "OrbitCatalog.h"
#include "OrbitFrames.h"
#include "OrbitTime.h"
#include "TestSupport.h"
#include "csv.hpp"
#include "small_json.hpp"
#include <chrono>
#include <cmath>
#include <filesystem>
#include <set>

using namespace std;
using namespace leo;
using namespace leo::passplanner;
namespace fs = std::filesystem;

namespace {
fs::path tempFolder() {
    auto p = fs::path(PASS_PLANNER_TEST_OUTPUT) /
             to_string(chrono::high_resolution_clock::now().time_since_epoch().count());
    fs::create_directories(p);
    return p;
}
} // namespace

int main() {
    test::Suite suite;

    suite.run("azimuth mask parsing and exclusion including north wrap-around", [] {
        const auto east = parseAzimuthMask("45:135");
        test::check(!isAzimuthExcluded(44.9, {east}), "44.9 deg not excluded");
        test::check(isAzimuthExcluded(45.0, {east}), "45.0 deg excluded");
        test::check(isAzimuthExcluded(90.0, {east}), "90.0 deg excluded");
        test::check(isAzimuthExcluded(135.0, {east}), "135.0 deg excluded");
        test::check(!isAzimuthExcluded(135.1, {east}), "135.1 deg not excluded");

        const auto north_wrap = parseAzimuthMask("350:10");
        test::check(isAzimuthExcluded(355.0, {north_wrap}), "355 deg excluded in wrap mask");
        test::check(isAzimuthExcluded(0.0, {north_wrap}), "0 deg excluded in wrap mask");
        test::check(isAzimuthExcluded(10.0, {north_wrap}), "10 deg excluded in wrap mask");
        test::check(!isAzimuthExcluded(180.0, {north_wrap}), "180 deg not excluded in wrap mask");
        test::check(!isAzimuthExcluded(349.9, {north_wrap}), "349.9 deg not excluded in wrap mask");

        test::throws([] { (void)parseAzimuthMask("45-135"); }, "Reject invalid delimiter");
        test::throws([] { (void)parseAzimuthMask("-5:100"); }, "Reject negative angle");
        test::throws([] { (void)parseAzimuthMask("10:400"); }, "Reject >360 angle");
    });

    suite.run("operational period filtering excludes parked spares on real tle11_29_26", [] {
        const fs::path tle = fs::path(ORBIT_SOURCE) / "tle_data" / "tle11_29_26";
        const auto catalog = orbits::OrbitCatalog::load(tle);

        Config cfg;
        cfg.latitude_deg = 44.9;
        cfg.longitude_deg = -93.21;
        cfg.altitude_m = 300.0;
        cfg.start_utc_s = orbits::parseUtc("2026-11-30T03:25:00Z");
        cfg.span_hours = 1.0;
        cfg.step_s = 1;
        cfg.min_elevation_deg = 15.0;

        const auto res = planPasses(catalog, cfg);
        test::check(res.total_catalog_objects == catalog.elements().size(), "Catalog object count matches");
        test::check(res.working_satellites + res.excluded_satellites.size() == res.total_catalog_objects,
                    "Partition of working + excluded equals total");
        test::check(!res.elements_stale, "1-day old TLE should not trigger 3-day staleness warning");

        set<string> excluded_ids;
        for (const auto& ex : res.excluded_satellites) {
            excluded_ids.insert(ex.norad_id);
            test::check(abs(ex.period_min - 100.40) > 0.10, "Excluded satellite actually outside period band");
        }
        for (const string spare : {"43478", "43482", "43928"}) {
            test::check(excluded_ids.count(spare) == 1, "Parked spare NORAD " + spare + " excluded");
        }
        for (const string active : {"41917", "41919", "43479", "43480"}) {
            test::check(excluded_ids.count(active) == 0, "Working satellite NORAD " + active + " retained");
        }

        // Verify stale warning triggers when start_utc is > 3 days from epoch.
        Config stale_cfg = cfg;
        stale_cfg.start_utc_s = orbits::parseUtc("2026-12-05T00:00:00Z");
        stale_cfg.span_hours = 0.05;
        stale_cfg.step_s = 10;
        const auto stale_res = planPasses(catalog, stale_cfg);
        test::check(stale_res.elements_stale, "6-day old TLE must trigger staleness warning");
        test::check(stale_res.max_element_age_days > 3.0, "Stale max age > 3 days");
    });

    suite.run("geometry matches independent temeToEcef + ecefToNed and east mask filters eastern passes", [] {
        const fs::path tle = fs::path(ORBIT_SOURCE) / "tle_data" / "tle11_29_26";
        const auto catalog = orbits::OrbitCatalog::load(tle);

        Config cfg;
        cfg.latitude_deg = 44.971789;
        cfg.longitude_deg = -93.220045;
        cfg.altitude_m = 336.0;
        cfg.start_utc_s = orbits::parseUtc("2026-11-30T03:25:28Z"); // 21:25:28 CST
        cfg.span_hours = (2342.0) / 3600.0;                         // ~39 min matching 2026-11-29 run
        cfg.step_s = 1;
        cfg.min_elevation_deg = 15.0;

        const auto unmasked = planPasses(catalog, cfg);
        test::check(!unmasked.passes.empty(), "Unmasked 2026-11-29 run has working passes");

        // Verify max elevation on first pass against direct temeToEcef + ecefToNed.
        const auto& first_pass = unmasked.passes.front();
        const double lat_rad = cfg.latitude_deg * earth::Pi / 180.0;
        const double lon_rad = cfg.longitude_deg * earth::Pi / 180.0;
        const Vector3 rx = geodeticToEcef({lat_rad, lon_rad, cfg.altitude_m});
        orbits::FrameOptions f;
        f.approximate = true;
        double ref_max_el = -90.0;
        for (double t = first_pass.start_utc_s; t < first_pass.end_utc_s; t += 1.0) {
            const auto sat = orbits::temeToEcef(catalog.teme(first_pass.norad_id, t), f);
            const auto ned = ecefToNed(sat.position_m - rx, {lat_rad, lon_rad, cfg.altitude_m});
            const double el = atan2(-ned.z(), hypot(ned.x(), ned.y())) * 180.0 / earth::Pi;
            ref_max_el = max(ref_max_el, el);
        }
        test::near(first_pass.max_elevation_deg, ref_max_el, 1e-8,
                   "PassPlanner elevation matches independent temeToEcef + ecefToNed");

        // Verify east azimuth mask (45:135) reduces visibility of eastern passes (e.g. 43255 / 43257).
        Config masked_cfg = cfg;
        masked_cfg.excluded_azimuths.push_back(parseAzimuthMask("45:135"));
        const auto masked = planPasses(catalog, masked_cfg);

        int dur_43255_unmasked = 0, dur_43255_masked = 0;
        for (const auto& p : unmasked.passes) if (p.norad_id == "43255") dur_43255_unmasked += p.duration_s;
        for (const auto& p : masked.passes) if (p.norad_id == "43255") dur_43255_masked += p.duration_s;
        test::check(dur_43255_unmasked > 200, "Eastern sat 43255 visible unmasked");
        test::check(dur_43255_masked < dur_43255_unmasked, "East mask 45:135 reduces 43255 duration");

        // Verify CSV & JSON export round-trip.
        const auto out = tempFolder();
        writeOutputs(out, unmasked, cfg, tle.string());
        const auto summary = smalljson::read((out / "plan_summary.json").string());
        test::check(summary.find("working_satellites") != nullptr, "plan_summary.json has working_satellites");
        const auto excluded_rows = csv::read((out / "excluded_spares.csv").string());
        test::check(excluded_rows.size() == unmasked.excluded_satellites.size(), "excluded_spares.csv row count");
        const auto w2_rows = csv::read((out / "windows_2sat_raw.csv").string());
        test::check(w2_rows.size() == unmasked.windows_2sat.size(), "windows_2sat_raw.csv row count");
    });

    return suite.finish();
}
