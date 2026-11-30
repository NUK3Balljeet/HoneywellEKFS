#include "PassPlanner.h"
#include "CoordinateTransforms.h"
#include "EarthModel.h"
#include "OrbitFrames.h"
#include "OrbitTime.h"
#include "csv.hpp"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <limits>
#include <map>
#include <numeric>
#include <set>
#include <sstream>
#include <stdexcept>

namespace leo::passplanner {
namespace {

namespace fs = std::filesystem;

double wrap360(double deg) {
    double r = std::fmod(deg, 360.0);
    if (r < 0.0) r += 360.0;
    if (r >= 360.0) r -= 360.0;
    return r;
}

std::string jsonEscape(const std::string& s) {
    std::string out = "\"";
    for (unsigned char c : s) {
        if (c == '\\' || c == '\"') {
            out += '\\';
            out += static_cast<char>(c);
        } else if (c == '\n') {
            out += "\\n";
        } else if (c == '\r') {
            out += "\\r";
        } else if (c == '\t') {
            out += "\\t";
        } else if (c < 32) {
            throw std::invalid_argument("Control character in string");
        } else {
            out += static_cast<char>(c);
        }
    }
    return out + '\"';
}

struct AzElAccumulator {
    bool active = false;
    double max_el = -90.0;
    double prev_az = 0.0;
    double unwrapped_az = 0.0;
    double min_unwrapped_az = 0.0;
    double max_unwrapped_az = 0.0;
    int visible_seconds = 0;

    void add(double el_deg, double az_deg, int step_s) {
        if (!active) {
            active = true;
            max_el = el_deg;
            prev_az = az_deg;
            unwrapped_az = az_deg;
            min_unwrapped_az = az_deg;
            max_unwrapped_az = az_deg;
            visible_seconds = step_s;
            return;
        }
        if (el_deg > max_el) max_el = el_deg;
        const double delta = std::remainder(az_deg - prev_az, 360.0);
        unwrapped_az += delta;
        if (unwrapped_az < min_unwrapped_az) min_unwrapped_az = unwrapped_az;
        if (unwrapped_az > max_unwrapped_az) max_unwrapped_az = unwrapped_az;
        prev_az = az_deg;
        visible_seconds += step_s;
    }

    double azStart() const {
        if (max_unwrapped_az - min_unwrapped_az >= 360.0) return 0.0;
        return wrap360(min_unwrapped_az);
    }

    double azEnd() const {
        if (max_unwrapped_az - min_unwrapped_az >= 360.0) return 360.0;
        return wrap360(max_unwrapped_az);
    }

    double azSpan() const {
        return std::min(360.0, max_unwrapped_az - min_unwrapped_az);
    }
};

struct WorkingSlot {
    const orbits::OrbitElement* element = nullptr;
    std::vector<std::string> colocated_norad_ids;
};

struct WindowTracker {
    int min_count = 3;
    bool open = false;
    double start_utc = 0.0;
    int peak_count = 0;
    int seconds_3plus = 0;
    std::vector<AzElAccumulator> sat_stats;

    void reset(std::size_t n_sats) {
        open = false;
        peak_count = 0;
        seconds_3plus = 0;
        sat_stats.assign(n_sats, AzElAccumulator{});
    }

    void close(double end_utc,
               const std::vector<WorkingSlot>& working,
               std::vector<OverlapWindow>& out) {
        if (!open) return;
        OverlapWindow w;
        w.start_utc_s = start_utc;
        w.end_utc_s = end_utc;
        w.duration_s = static_cast<int>(std::llround(end_utc - start_utc));
        w.peak_satellites = peak_count;
        w.seconds_3plus = seconds_3plus;
        for (std::size_t i = 0; i < working.size(); ++i) {
            if (!sat_stats[i].active) continue;
            WindowSatelliteStats s;
            s.norad_id = working[i].element->norad_id;
            s.name = working[i].element->name;
            s.max_elevation_deg = sat_stats[i].max_el;
            s.az_start_deg = sat_stats[i].azStart();
            s.az_end_deg = sat_stats[i].azEnd();
            s.az_span_deg = sat_stats[i].azSpan();
            s.visible_seconds = sat_stats[i].visible_seconds;
            s.colocated_norad_ids = working[i].colocated_norad_ids;
            w.satellites.push_back(std::move(s));
        }
        out.push_back(std::move(w));
        reset(working.size());
    }
};

std::string formatFixed(double v, int digits) {
    std::ostringstream oss;
    oss << std::fixed << std::setprecision(digits) << v;
    return oss.str();
}

std::string joinStrings(const std::vector<std::string>& items, const std::string& sep) {
    std::string out;
    for (std::size_t i = 0; i < items.size(); ++i) {
        if (i) out += sep;
        out += items[i];
    }
    return out;
}

std::string formatSlotLabel(const std::string& name,
                            const std::string& norad_id,
                            const std::vector<std::string>& colocated) {
    std::string label = name + " (" + norad_id + ")";
    if (!colocated.empty()) {
        label += " [+ co-located " + joinStrings(colocated, ", ") + "]";
    }
    return label;
}

std::string formatSatelliteSummary(const std::vector<WindowSatelliteStats>& sats) {
    std::ostringstream oss;
    for (std::size_t i = 0; i < sats.size(); ++i) {
        if (i) oss << "; ";
        oss << formatSlotLabel(sats[i].name, sats[i].norad_id, sats[i].colocated_norad_ids);
    }
    return oss.str();
}

std::string formatSatelliteDetails(const std::vector<WindowSatelliteStats>& sats) {
    std::ostringstream oss;
    for (std::size_t i = 0; i < sats.size(); ++i) {
        if (i) oss << "; ";
        oss << formatSlotLabel(sats[i].name, sats[i].norad_id, sats[i].colocated_norad_ids)
            << ": max_el=" << formatFixed(sats[i].max_elevation_deg, 1) << "deg az="
            << formatFixed(sats[i].az_start_deg, 1) << "-"
            << formatFixed(sats[i].az_end_deg, 1) << "deg";
    }
    return oss.str();
}

void writeWindowCsvs(const fs::path& window_csv,
                     const fs::path& detail_csv,
                     const std::vector<OverlapWindow>& windows) {
    std::ofstream wf(window_csv), df(detail_csv);
    if (!wf || !df) throw std::runtime_error("Cannot write window CSV outputs");
    csv::write(wf, {"window_id", "start_utc", "end_utc_exclusive", "duration_s",
                    "peak_satellites", "seconds_3plus", "satellites", "satellite_details"});
    csv::write(df, {"window_id", "norad_id", "name", "max_elevation_deg",
                    "az_start_deg", "az_end_deg", "az_span_deg", "visible_seconds",
                    "colocated_norad_ids"});
    for (std::size_t i = 0; i < windows.size(); ++i) {
        const auto& w = windows[i];
        const std::string wid = std::to_string(i + 1);
        csv::write(wf, {wid, orbits::formatUtc(w.start_utc_s), orbits::formatUtc(w.end_utc_s),
                        std::to_string(w.duration_s), std::to_string(w.peak_satellites),
                        std::to_string(w.seconds_3plus), formatSatelliteSummary(w.satellites),
                        formatSatelliteDetails(w.satellites)});
        for (const auto& s : w.satellites) {
            csv::write(df, {wid, s.norad_id, s.name, csv::number(s.max_elevation_deg),
                            csv::number(s.az_start_deg), csv::number(s.az_end_deg),
                            csv::number(s.az_span_deg), std::to_string(s.visible_seconds),
                            joinStrings(s.colocated_norad_ids, ";")});
        }
    }
    if (!wf || !df) throw std::runtime_error("Failed writing window CSV outputs");
}

long long noradSortKey(const std::string& id) {
    try {
        std::size_t used = 0;
        const long long v = std::stoll(id, &used);
        if (used == id.size()) return v;
    } catch (const std::exception&) {
    }
    return std::numeric_limits<long long>::max();
}

} // namespace

double orbitalPeriodMinutes(const orbits::OrbitElement& element) {
    const double n_rad_per_min = element.initialized.no_kozai;
    if (!std::isfinite(n_rad_per_min) || n_rad_per_min <= 0.0) {
        throw std::invalid_argument("Invalid SGP4 mean motion for NORAD " + element.norad_id);
    }
    return (2.0 * earth::Pi) / n_rad_per_min;
}

double inclinationDegrees(const orbits::OrbitElement& element) {
    return element.initialized.inclo * (180.0 / earth::Pi);
}

AzimuthMask parseAzimuthMask(const std::string& spec) {
    const auto sep = spec.find(':');
    if (sep == std::string::npos) {
        throw std::invalid_argument("Azimuth mask must be START:END in degrees (e.g. 45:135), got: " + spec);
    }
    const std::string a_str = spec.substr(0, sep);
    const std::string b_str = spec.substr(sep + 1);
    std::size_t pos_a = 0, pos_b = 0;
    const double a = std::stod(a_str, &pos_a);
    const double b = std::stod(b_str, &pos_b);
    if (pos_a != a_str.size() || pos_b != b_str.size() || !std::isfinite(a) || !std::isfinite(b)) {
        throw std::invalid_argument("Invalid azimuth mask bounds: " + spec);
    }
    if (a < 0.0 || a > 360.0 || b < 0.0 || b > 360.0) {
        throw std::invalid_argument("Azimuth mask bounds must be in [0, 360]: " + spec);
    }
    AzimuthMask m;
    if (std::abs((b - a) - 360.0) < 1e-9) {
        m.start_deg = 0.0;
        m.end_deg = 360.0;
        m.full_circle = true;
        return m;
    }
    m.start_deg = wrap360(a);
    m.end_deg = (std::abs(b - 360.0) < 1e-9) ? 360.0 : wrap360(b);
    return m;
}

bool isAzimuthExcluded(double azimuth_deg, const std::vector<AzimuthMask>& masks) {
    if (masks.empty()) return false;
    const double az = wrap360(azimuth_deg);
    for (const auto& m : masks) {
        if (m.full_circle) return true;
        if (m.start_deg <= m.end_deg) {
            if (az >= m.start_deg && az <= m.end_deg) return true;
        } else {
            if (az >= m.start_deg || az <= m.end_deg) return true;
        }
    }
    return false;
}

void validateConfig(const Config& c) {
    if (!std::isfinite(c.latitude_deg) || std::abs(c.latitude_deg) > 90.0) {
        throw std::invalid_argument("latitude_deg must be in [-90, 90]");
    }
    if (!std::isfinite(c.longitude_deg) || std::abs(c.longitude_deg) > 180.0) {
        throw std::invalid_argument("longitude_deg must be in [-180, 180]");
    }
    if (!std::isfinite(c.altitude_m) || c.altitude_m < -1000.0 || c.altitude_m > 100000.0) {
        throw std::invalid_argument("altitude_m must be in [-1000, 100000]");
    }
    if (!std::isfinite(c.start_utc_s)) {
        throw std::invalid_argument("Invalid start_utc_s");
    }
    if (!std::isfinite(c.span_hours) || c.span_hours <= 0.0 || c.span_hours > 24.0 * 14.0) {
        throw std::invalid_argument("span_hours must be in (0, 336]");
    }
    if (c.step_s < 1 || c.step_s > 600) {
        throw std::invalid_argument("step_s must be in [1, 600]");
    }
    if (!std::isfinite(c.min_elevation_deg) || c.min_elevation_deg < -10.0 || c.min_elevation_deg >= 90.0) {
        throw std::invalid_argument("min_elevation_deg must be in [-10, 90)");
    }
    if (!std::isfinite(c.period_center_min) || c.period_center_min <= 0.0 ||
        !std::isfinite(c.period_tolerance_min) || c.period_tolerance_min < 0.0) {
        throw std::invalid_argument("Invalid operational orbital period filter");
    }
    if (!std::isfinite(c.stale_warning_days) || c.stale_warning_days < 0.0) {
        throw std::invalid_argument("Invalid stale_warning_days");
    }
    if (!std::isfinite(c.colocated_threshold_km) || c.colocated_threshold_km < 0.0) {
        throw std::invalid_argument("colocated_threshold_km must be finite and >= 0");
    }
}

PlanResult planPasses(const orbits::OrbitCatalog& catalog, const Config& config) {
    validateConfig(config);
    PlanResult result;
    const auto& all_elements = catalog.elements();
    result.total_catalog_objects = all_elements.size();

    const std::set<std::string> manual_exclude(config.excluded_norads.begin(),
                                               config.excluded_norads.end());

    std::vector<const orbits::OrbitElement*> candidates;
    candidates.reserve(all_elements.size());

    for (const auto& e : all_elements) {
        const double period_min = orbitalPeriodMinutes(e);
        const double inc_deg = inclinationDegrees(e);
        if (!config.include_spares &&
            std::abs(period_min - config.period_center_min) > config.period_tolerance_min) {
            ExcludedSatellite ex;
            ex.norad_id = e.norad_id;
            ex.name = e.name;
            ex.period_min = period_min;
            ex.inclination_deg = inc_deg;
            ex.epoch_utc_s = e.epoch_utc_s;
            std::ostringstream reason;
            reason << std::fixed << std::setprecision(4)
                   << "non_operational_or_parked_spare (period=" << period_min
                   << " min outside " << std::setprecision(2) << config.period_center_min
                   << "+/-" << config.period_tolerance_min << " min)";
            ex.reason = reason.str();
            result.excluded_satellites.push_back(std::move(ex));
            continue;
        }
        if (manual_exclude.count(e.norad_id)) {
            ExcludedSatellite ex;
            ex.norad_id = e.norad_id;
            ex.name = e.name;
            ex.period_min = period_min;
            ex.inclination_deg = inc_deg;
            ex.epoch_utc_s = e.epoch_utc_s;
            ex.reason = "manual_exclude_norad";
            result.excluded_manual.push_back(std::move(ex));
            continue;
        }
        candidates.push_back(&e);
    }

    orbits::FrameOptions frame;
    frame.approximate = true;

    const std::size_t total_steps =
        static_cast<std::size_t>(std::llround((config.span_hours * 3600.0) / config.step_s));
    const double end_utc = config.start_utc_s + static_cast<double>(total_steps) * config.step_s;

    // Co-located slot merge: require ECEF separation < colocated_threshold_km
    // across the ENTIRE forecast span (sampled at <=60s intervals, endpoints included).
    // Brief polar crossings diverge by thousands of km across the span and are never merged.
    std::vector<WorkingSlot> working;
    const std::size_t n_cand = candidates.size();
    if (n_cand > 1 && config.colocated_threshold_km > 0.0) {
        const double span_s = end_utc - config.start_utc_s;
        const double check_step = std::min(60.0, std::max(1.0, span_s / 10.0));
        std::vector<double> check_times;
        for (double t = config.start_utc_s; t < end_utc - 1e-6; t += check_step) {
            check_times.push_back(t);
        }
        check_times.push_back(end_utc);

        std::vector<double> min_sep(n_cand * n_cand, std::numeric_limits<double>::infinity());
        std::vector<double> max_sep(n_cand * n_cand, 0.0);
        std::vector<Vector3> pos(n_cand);

        for (double t : check_times) {
            const Eigen::Matrix<double, 6, 6> J = orbits::temeToEcefJacobian(t, frame);
            const Matrix3 R = J.topLeftCorner<3, 3>();
            for (std::size_t i = 0; i < n_cand; ++i) {
                const auto& elem = *candidates[i];
                const auto teme = catalog.temeMinutes(elem, (t - elem.epoch_utc_s) / 60.0);
                pos[i] = R * teme.position_m;
            }
            for (std::size_t i = 0; i < n_cand; ++i) {
                for (std::size_t j = i + 1; j < n_cand; ++j) {
                    const double sep_km = (pos[i] - pos[j]).norm() / 1000.0;
                    const std::size_t idx = i * n_cand + j;
                    if (sep_km < min_sep[idx]) min_sep[idx] = sep_km;
                    if (sep_km > max_sep[idx]) max_sep[idx] = sep_km;
                }
            }
        }

        std::vector<std::size_t> parent(n_cand);
        std::iota(parent.begin(), parent.end(), 0);
        auto findRoot = [&](std::size_t x) {
            while (parent[x] != x) {
                parent[x] = parent[parent[x]];
                x = parent[x];
            }
            return x;
        };
        auto unite = [&](std::size_t a, std::size_t b) {
            a = findRoot(a);
            b = findRoot(b);
            if (a != b) parent[b] = a;
        };

        for (std::size_t i = 0; i < n_cand; ++i) {
            for (std::size_t j = i + 1; j < n_cand; ++j) {
                const std::size_t idx = i * n_cand + j;
                if (max_sep[idx] < config.colocated_threshold_km) {
                    unite(i, j);
                }
            }
        }

        std::map<std::size_t, std::vector<std::size_t>> groups;
        for (std::size_t i = 0; i < n_cand; ++i) {
            groups[findRoot(i)].push_back(i);
        }

        std::map<std::string, std::size_t> pref_rank;
        for (std::size_t i = 0; i < config.preferred_norads.size(); ++i) {
            pref_rank.emplace(config.preferred_norads[i], i);
        }

        working.reserve(groups.size());
        for (const auto& [root, members] : groups) {
            (void)root;
            // Pick representative: earliest in preferred_norads, else lowest NORAD ID.
            std::size_t best = members.front();
            auto better = [&](std::size_t a, std::size_t b) {
                const auto& id_a = candidates[a]->norad_id;
                const auto& id_b = candidates[b]->norad_id;
                const auto it_a = pref_rank.find(id_a);
                const auto it_b = pref_rank.find(id_b);
                const bool pa = (it_a != pref_rank.end());
                const bool pb = (it_b != pref_rank.end());
                if (pa != pb) return pa;
                if (pa && pb && it_a->second != it_b->second) return it_a->second < it_b->second;
                const long long ka = noradSortKey(id_a), kb = noradSortKey(id_b);
                if (ka != kb) return ka < kb;
                return id_a < id_b;
            };
            for (std::size_t idx : members) {
                if (better(idx, best)) best = idx;
            }

            WorkingSlot slot;
            slot.element = candidates[best];
            for (std::size_t idx : members) {
                if (idx == best) continue;
                const std::size_t lo = std::min(idx, best);
                const std::size_t hi = std::max(idx, best);
                const double pair_min = min_sep[lo * n_cand + hi];
                const double pair_max = max_sep[lo * n_cand + hi];
                slot.colocated_norad_ids.push_back(candidates[idx]->norad_id);

                ColocatedExclusion ex;
                ex.norad_id = candidates[idx]->norad_id;
                ex.name = candidates[idx]->name;
                ex.kept_norad_id = candidates[best]->norad_id;
                ex.min_sep_km = pair_min;
                ex.max_sep_km = pair_max;
                std::ostringstream reason;
                reason << std::fixed << std::setprecision(1)
                       << "colocated_slot (sep=" << pair_min << "-" << pair_max
                       << " km < " << config.colocated_threshold_km
                       << " km over full span; merged into " << ex.kept_norad_id << ")";
                ex.reason = reason.str();
                result.excluded_colocated.push_back(std::move(ex));
            }
            std::sort(slot.colocated_norad_ids.begin(), slot.colocated_norad_ids.end(),
                      [](const std::string& a, const std::string& b) {
                          const long long ka = noradSortKey(a), kb = noradSortKey(b);
                          return ka != kb ? ka < kb : a < b;
                      });
            working.push_back(std::move(slot));
        }
    } else {
        working.reserve(n_cand);
        for (const auto* e : candidates) {
            working.push_back(WorkingSlot{e, {}});
        }
    }

    double min_age = std::numeric_limits<double>::infinity();
    double max_age = 0.0;
    for (const auto& slot : working) {
        const double age_days = std::abs(config.start_utc_s - slot.element->epoch_utc_s) / 86400.0;
        min_age = std::min(min_age, age_days);
        max_age = std::max(max_age, age_days);
    }

    result.working_satellites = working.size();
    result.min_element_age_days = working.empty() ? 0.0 : min_age;
    result.max_element_age_days = working.empty() ? 0.0 : max_age;
    result.elements_stale = (!working.empty() && max_age > config.stale_warning_days);

    if (working.empty()) {
        return result;
    }

    const double lat_rad = config.latitude_deg * (earth::Pi / 180.0);
    const double lon_rad = config.longitude_deg * (earth::Pi / 180.0);
    const Vector3 receiver = geodeticToEcef({lat_rad, lon_rad, config.altitude_m});
    const Vector3 up(std::cos(lat_rad) * std::cos(lon_rad),
                     std::cos(lat_rad) * std::sin(lon_rad),
                     std::sin(lat_rad));
    const Vector3 east(-std::sin(lon_rad), std::cos(lon_rad), 0.0);
    const Vector3 north(-std::sin(lat_rad) * std::cos(lon_rad),
                        -std::sin(lat_rad) * std::sin(lon_rad),
                        std::cos(lat_rad));

    WindowTracker tracker3;
    tracker3.min_count = 3;
    tracker3.reset(working.size());

    WindowTracker tracker2;
    tracker2.min_count = 2;
    tracker2.reset(working.size());

    struct PassTracker {
        bool open = false;
        double start_utc = 0.0;
        AzElAccumulator stats;
    };
    std::vector<PassTracker> pass_trackers(working.size());

    std::vector<std::uint8_t> visible_flag(working.size(), 0);
    std::vector<double> cur_el(working.size(), -90.0);
    std::vector<double> cur_az(working.size(), 0.0);

    for (std::size_t step = 0; step < total_steps; ++step) {
        const double t = config.start_utc_s + static_cast<double>(step) * config.step_s;
        const Eigen::Matrix<double, 6, 6> J = orbits::temeToEcefJacobian(t, frame);
        const Matrix3 R = J.topLeftCorner<3, 3>();

        int vis_count = 0;
        for (std::size_t s = 0; s < working.size(); ++s) {
            const auto& elem = *working[s].element;
            const auto teme = catalog.temeMinutes(elem, (t - elem.epoch_utc_s) / 60.0);
            const Vector3 pos_ecef = R * teme.position_m;
            const Vector3 diff = pos_ecef - receiver;
            const double range = diff.norm();
            if (!std::isfinite(range) || range <= 1.0) {
                throw std::runtime_error("Invalid predicted satellite range for NORAD " + elem.norad_id);
            }
            const Vector3 unit = diff / range;
            const double el_deg = std::asin(std::clamp(up.dot(unit), -1.0, 1.0)) * (180.0 / earth::Pi);
            double az_deg = std::atan2(east.dot(unit), north.dot(unit)) * (180.0 / earth::Pi);
            if (az_deg < 0.0) az_deg += 360.0;

            const bool vis = (el_deg >= config.min_elevation_deg) &&
                             !isAzimuthExcluded(az_deg, config.excluded_azimuths);
            visible_flag[s] = vis ? 1 : 0;
            cur_el[s] = el_deg;
            cur_az[s] = az_deg;

            if (vis) {
                ++vis_count;
                if (!pass_trackers[s].open) {
                    pass_trackers[s].open = true;
                    pass_trackers[s].start_utc = t;
                    pass_trackers[s].stats = AzElAccumulator{};
                }
                pass_trackers[s].stats.add(el_deg, az_deg, config.step_s);
            } else if (pass_trackers[s].open) {
                SatellitePass p;
                p.norad_id = elem.norad_id;
                p.name = elem.name;
                p.start_utc_s = pass_trackers[s].start_utc;
                p.end_utc_s = t;
                p.duration_s = static_cast<int>(std::llround(t - pass_trackers[s].start_utc));
                p.max_elevation_deg = pass_trackers[s].stats.max_el;
                p.az_start_deg = pass_trackers[s].stats.azStart();
                p.az_end_deg = pass_trackers[s].stats.azEnd();
                p.az_span_deg = pass_trackers[s].stats.azSpan();
                p.colocated_norad_ids = working[s].colocated_norad_ids;
                result.passes.push_back(std::move(p));
                pass_trackers[s].open = false;
            }
        }

        auto updateTracker = [&](WindowTracker& tr, std::vector<OverlapWindow>& out) {
            if (vis_count >= tr.min_count) {
                if (!tr.open) {
                    tr.open = true;
                    tr.start_utc = t;
                    tr.peak_count = vis_count;
                    tr.seconds_3plus = 0;
                    tr.sat_stats.assign(working.size(), AzElAccumulator{});
                }
                if (vis_count > tr.peak_count) tr.peak_count = vis_count;
                if (vis_count >= 3) tr.seconds_3plus += config.step_s;
                for (std::size_t s = 0; s < working.size(); ++s) {
                    if (visible_flag[s]) {
                        tr.sat_stats[s].add(cur_el[s], cur_az[s], config.step_s);
                    }
                }
            } else if (tr.open) {
                tr.close(t, working, out);
            }
        };

        updateTracker(tracker3, result.windows_3plus);
        updateTracker(tracker2, result.windows_2sat);
    }

    tracker3.close(end_utc, working, result.windows_3plus);
    tracker2.close(end_utc, working, result.windows_2sat);

    for (std::size_t s = 0; s < working.size(); ++s) {
        if (!pass_trackers[s].open) continue;
        SatellitePass p;
        p.norad_id = working[s].element->norad_id;
        p.name = working[s].element->name;
        p.start_utc_s = pass_trackers[s].start_utc;
        p.end_utc_s = end_utc;
        p.duration_s = static_cast<int>(std::llround(end_utc - pass_trackers[s].start_utc));
        p.max_elevation_deg = pass_trackers[s].stats.max_el;
        p.az_start_deg = pass_trackers[s].stats.azStart();
        p.az_end_deg = pass_trackers[s].stats.azEnd();
        p.az_span_deg = pass_trackers[s].stats.azSpan();
        p.colocated_norad_ids = working[s].colocated_norad_ids;
        result.passes.push_back(std::move(p));
    }

    std::sort(result.passes.begin(), result.passes.end(), [](const SatellitePass& a, const SatellitePass& b) {
        if (a.start_utc_s != b.start_utc_s) return a.start_utc_s < b.start_utc_s;
        return a.norad_id < b.norad_id;
    });

    return result;
}

void writeOutputs(const fs::path& output_dir,
                  const PlanResult& result,
                  const Config& config,
                  const std::string& tle_source) {
    fs::create_directories(output_dir);

    writeWindowCsvs(output_dir / "windows_3plus_raw.csv",
                    output_dir / "windows_3plus_satellites.csv",
                    result.windows_3plus);
    writeWindowCsvs(output_dir / "windows_2sat_raw.csv",
                    output_dir / "windows_2sat_satellites.csv",
                    result.windows_2sat);

    {
        std::ofstream pf(output_dir / "satellite_passes_raw.csv");
        if (!pf) throw std::runtime_error("Cannot write satellite_passes_raw.csv");
        csv::write(pf, {"norad_id", "name", "start_utc", "end_utc_exclusive", "duration_s",
                        "max_elevation_deg", "az_start_deg", "az_end_deg", "az_span_deg",
                        "colocated_norad_ids"});
        for (const auto& p : result.passes) {
            csv::write(pf, {p.norad_id, p.name, orbits::formatUtc(p.start_utc_s),
                            orbits::formatUtc(p.end_utc_s), std::to_string(p.duration_s),
                            csv::number(p.max_elevation_deg), csv::number(p.az_start_deg),
                            csv::number(p.az_end_deg), csv::number(p.az_span_deg),
                            joinStrings(p.colocated_norad_ids, ";")});
        }
        if (!pf) throw std::runtime_error("Failed writing satellite_passes_raw.csv");
    }

    {
        std::ofstream ef(output_dir / "excluded_spares.csv");
        if (!ef) throw std::runtime_error("Cannot write excluded_spares.csv");
        csv::write(ef, {"norad_id", "name", "period_min", "inclination_deg", "epoch_utc", "reason"});
        for (const auto& ex : result.excluded_satellites) {
            csv::write(ef, {ex.norad_id, ex.name, csv::number(ex.period_min),
                            csv::number(ex.inclination_deg), orbits::formatUtc(ex.epoch_utc_s), ex.reason});
        }
        if (!ef) throw std::runtime_error("Failed writing excluded_spares.csv");
    }

    {
        std::ofstream cf(output_dir / "excluded_colocated.csv");
        if (!cf) throw std::runtime_error("Cannot write excluded_colocated.csv");
        csv::write(cf, {"norad_id", "name", "kept_norad_id", "min_sep_km", "max_sep_km", "reason"});
        for (const auto& ex : result.excluded_colocated) {
            csv::write(cf, {ex.norad_id, ex.name, ex.kept_norad_id,
                            csv::number(ex.min_sep_km), csv::number(ex.max_sep_km), ex.reason});
        }
        if (!cf) throw std::runtime_error("Failed writing excluded_colocated.csv");
    }

    {
        std::ofstream jf(output_dir / "plan_summary.json");
        if (!jf) throw std::runtime_error("Cannot write plan_summary.json");
        jf << std::setprecision(17) << "{\n"
           << "  \"tle_source\": " << jsonEscape(tle_source) << ",\n"
           << "  \"latitude_deg\": " << config.latitude_deg << ",\n"
           << "  \"longitude_deg\": " << config.longitude_deg << ",\n"
           << "  \"altitude_m\": " << config.altitude_m << ",\n"
           << "  \"start_utc\": " << jsonEscape(orbits::formatUtc(config.start_utc_s)) << ",\n"
           << "  \"span_hours\": " << config.span_hours << ",\n"
           << "  \"step_s\": " << config.step_s << ",\n"
           << "  \"min_elevation_deg\": " << config.min_elevation_deg << ",\n"
           << "  \"period_center_min\": " << config.period_center_min << ",\n"
           << "  \"period_tolerance_min\": " << config.period_tolerance_min << ",\n"
           << "  \"include_spares\": " << (config.include_spares ? "true" : "false") << ",\n"
           << "  \"colocated_threshold_km\": " << config.colocated_threshold_km << ",\n"
           << "  \"stale_warning_days\": " << config.stale_warning_days << ",\n"
           << "  \"total_catalog_objects\": " << result.total_catalog_objects << ",\n"
           << "  \"working_satellites\": " << result.working_satellites << ",\n"
           << "  \"excluded_satellites\": " << result.excluded_satellites.size() << ",\n"
           << "  \"excluded_manual_count\": " << result.excluded_manual.size() << ",\n"
           << "  \"excluded_colocated_count\": " << result.excluded_colocated.size() << ",\n"
           << "  \"min_element_age_days\": " << result.min_element_age_days << ",\n"
           << "  \"max_element_age_days\": " << result.max_element_age_days << ",\n"
           << "  \"elements_stale\": " << (result.elements_stale ? "true" : "false") << ",\n"
           << "  \"windows_3plus_count\": " << result.windows_3plus.size() << ",\n"
           << "  \"windows_2sat_count\": " << result.windows_2sat.size() << ",\n"
           << "  \"excluded_azimuths\": [";
        for (std::size_t i = 0; i < config.excluded_azimuths.size(); ++i) {
            if (i) jf << ", ";
            jf << "{\"start_deg\": " << config.excluded_azimuths[i].start_deg
               << ", \"end_deg\": " << config.excluded_azimuths[i].end_deg << "}";
        }
        jf << "],\n  \"excluded_manual\": [";
        for (std::size_t i = 0; i < result.excluded_manual.size(); ++i) {
            if (i) jf << ", ";
            jf << "{\"norad_id\": " << jsonEscape(result.excluded_manual[i].norad_id)
               << ", \"name\": " << jsonEscape(result.excluded_manual[i].name)
               << ", \"reason\": " << jsonEscape(result.excluded_manual[i].reason) << "}";
        }
        jf << "],\n  \"excluded_colocated\": [";
        for (std::size_t i = 0; i < result.excluded_colocated.size(); ++i) {
            if (i) jf << ", ";
            const auto& ex = result.excluded_colocated[i];
            jf << "{\"norad_id\": " << jsonEscape(ex.norad_id)
               << ", \"name\": " << jsonEscape(ex.name)
               << ", \"kept_norad_id\": " << jsonEscape(ex.kept_norad_id)
               << ", \"min_sep_km\": " << ex.min_sep_km
               << ", \"max_sep_km\": " << ex.max_sep_km
               << ", \"reason\": " << jsonEscape(ex.reason) << "}";
        }
        jf << "]\n}\n";
        if (!jf) throw std::runtime_error("Failed writing plan_summary.json");
    }
}

} // namespace leo::passplanner
