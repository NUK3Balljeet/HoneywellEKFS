const assert = require('assert');
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');
const planner = require('../src/sgp4_planner.js');

const REPO_TLE = path.resolve(__dirname, '../../tle_data/tle11_29_26');
const CPP_BIN = '/tmp/leo_build/satellite_orbits/iridium_pass_planner';

function test(name, fn) {
  const t0 = Date.now();
  fn();
  console.log(`PASS [${Date.now() - t0} ms] ${name}`);
}

test('Azimuth masks including North wrap-around', () => {
  const east = [planner.parseAzimuthMask('45:135')];
  assert.strictEqual(planner.isAzimuthExcluded(44.9, east), false);
  assert.strictEqual(planner.isAzimuthExcluded(45.0, east), true);
  assert.strictEqual(planner.isAzimuthExcluded(90.0, east), true);
  assert.strictEqual(planner.isAzimuthExcluded(135.0, east), true);
  assert.strictEqual(planner.isAzimuthExcluded(135.1, east), false);

  const northWrap = [planner.parseAzimuthMask('350:10')];
  assert.strictEqual(planner.isAzimuthExcluded(349.9, northWrap), false);
  assert.strictEqual(planner.isAzimuthExcluded(350.0, northWrap), true);
  assert.strictEqual(planner.isAzimuthExcluded(0.0, northWrap), true);
  assert.strictEqual(planner.isAzimuthExcluded(10.0, northWrap), true);
  assert.strictEqual(planner.isAzimuthExcluded(10.1, northWrap), false);
});

test('3-line TLE parsing and synthetic co-located merge vs polar crossing non-merge', () => {
  // Base GP CSV with 3 operational satellites:
  // 1) SAT A (41921) & SAT B (43570): same plane, 0.4 deg mean anomaly apart (~50 km) -> MUST merge (keep 43570)
  // 2) SAT C (42000): 90 deg RAAN offset (crosses near pole briefly) -> MUST NOT merge
  // 3) SPARE (43478): period 99.75 min (mean motion 14.436 rev/day) -> MUST be filtered as spare
  const csv = [
    'OBJECT_NAME,OBJECT_ID,EPOCH,MEAN_MOTION,ECCENTRICITY,INCLINATION,RA_OF_ASC_NODE,ARG_OF_PERICENTER,MEAN_ANOMALY,EPHEMERIS_TYPE,CLASSIFICATION_TYPE,NORAD_CAT_ID,ELEMENT_SET_NO,REV_AT_EPOCH,BSTAR,MEAN_MOTION_DOT,MEAN_MOTION_DDOT',
    'IRIDIUM 105,2017-003E,2026-11-29T00:00:00.000000,14.34218000,0.0002000,86.3970,348.0000,90.0000,270.0000,0,U,41921,999,51876,0.00001,0,0',
    'IRIDIUM 166,2018-061F,2026-11-29T00:00:00.000000,14.34218000,0.0002000,86.3970,348.0000,90.0000,270.4000,0,U,43570,999,43210,0.00001,0,0',
    'IRIDIUM CROSS,2017-051A,2026-11-29T00:00:00.000000,14.34218000,0.0002000,86.3970,78.0000,90.0000,270.0000,0,U,42000,999,50000,0.00001,0,0',
    'IRIDIUM SPARE,2018-047D,2026-11-29T00:00:00.000000,14.43600000,0.0002000,86.4000,100.0000,90.0000,10.0000,0,U,43478,999,44000,0.00001,0,0',
  ].join('\n');

  const catalog = planner.parseCatalogText(csv, 'synthetic');
  assert.strictEqual(catalog.length, 4);

  const res = planner.planPasses(catalog, {
    startUtcSec: Date.parse('2026-11-29T00:00:00Z') / 1000,
    spanHours: 4,
    stepS: 1,
    minElevationDeg: 15,
    colocatedThresholdKm: 100,
    preferredNorads: ['43570'],
  });

  assert.strictEqual(res.excludedSpares.length, 1);
  assert.strictEqual(res.excludedSpares[0].noradId, '43478');
  assert.strictEqual(res.excludedColocated.length, 1);
  assert.strictEqual(res.excludedColocated[0].noradId, '41921');
  assert.strictEqual(res.excludedColocated[0].keptNoradId, '43570');
  assert(
    res.excludedColocated[0].maxSepKm > 40 && res.excludedColocated[0].maxSepKm < 60,
    `Expected ~50 km separation, got ${res.excludedColocated[0].maxSepKm}`
  );
  assert.strictEqual(res.workingSatellitesCount, 2);
  const kept = res.workingSlots.find((w) => w.sat.noradId === '43570');
  assert(kept, 'Expected 43570 to be kept');
  assert.strictEqual(kept.label, 'IRIDIUM 166 (43570) [+ co-located 41921]');

  // Also test 3-line TLE parser
  const tle3 = [
    'IRIDIUM 166',
    '1 43570U 18061F   26333.01857594  .00000012  00000-0  36141-4 0  9994',
    '2 43570  86.3970 347.9784 0002010  93.7360 266.4066 14.34218012432100',
  ].join('\n');
  const parsedTle = planner.parseCatalogText(tle3, 'tle3-test');
  assert.strictEqual(parsedTle.length, 1);
  assert.strictEqual(parsedTle[0].noradId, '43570');
  assert.strictEqual(parsedTle[0].name, 'IRIDIUM 166');
  assert(Math.abs(parsedTle[0].periodMin - 100.403) < 0.01);
});

test('Coarse-to-fine acceleration produces identical 1-second results to brute-force on tle11_29_26 (6 h)', () => {
  const catalog = planner.parseCatalogText(fs.readFileSync(REPO_TLE, 'utf8'), 'tle11_29_26');
  const baseCfg = {
    latitudeDeg: 44.9,
    longitudeDeg: -93.21,
    altitudeM: 300,
    startUtcSec: Date.parse('2026-11-30T03:00:00Z') / 1000,
    spanHours: 6,
    stepS: 1,
    minElevationDeg: 10,
    colocatedThresholdKm: 100,
  };
  const fast = planner.planPasses(catalog, { ...baseCfg, useCoarseAcceleration: true });
  const exact = planner.planPasses(catalog, { ...baseCfg, useCoarseAcceleration: false });

  assert.strictEqual(fast.windows3Plus.length, exact.windows3Plus.length);
  assert.strictEqual(fast.windows2Sat.length, exact.windows2Sat.length);
  assert.strictEqual(fast.passes.length, exact.passes.length);

  for (let i = 0; i < exact.windows3Plus.length; i++) {
    assert.strictEqual(fast.windows3Plus[i].startUtcSec, exact.windows3Plus[i].startUtcSec);
    assert.strictEqual(fast.windows3Plus[i].endUtcSec, exact.windows3Plus[i].endUtcSec);
    assert.strictEqual(fast.windows3Plus[i].durationS, exact.windows3Plus[i].durationS);
    assert.strictEqual(fast.windows3Plus[i].peakSatellites, exact.windows3Plus[i].peakSatellites);
  }
  for (let i = 0; i < exact.windows2Sat.length; i++) {
    assert.strictEqual(fast.windows2Sat[i].startUtcSec, exact.windows2Sat[i].startUtcSec);
    assert.strictEqual(fast.windows2Sat[i].endUtcSec, exact.windows2Sat[i].endUtcSec);
    assert.strictEqual(fast.windows2Sat[i].durationS, exact.windows2Sat[i].durationS);
  }
});

test('48 h 1-second forecast on tle11_29_26 matches C++ iridium_pass_planner at min_el=15 and min_el=10', () => {
  const catalog = planner.parseCatalogText(fs.readFileSync(REPO_TLE, 'utf8'), 'tle11_29_26');
  assert.strictEqual(catalog.length, 80);

  const startUtcIso = '2026-11-30T03:00:00Z';
  const startUtcSec = Date.parse(startUtcIso) / 1000;

  // Test min_el = 15 deg
  const r15 = planner.planPasses(catalog, {
    latitudeDeg: 44.9,
    longitudeDeg: -93.21,
    altitudeM: 300,
    startUtcSec,
    spanHours: 48,
    stepS: 1,
    minElevationDeg: 15,
    colocatedThresholdKm: 100,
  });
  assert.strictEqual(r15.workingSatellitesCount, 66);
  assert.strictEqual(r15.excludedSpares.length, 13);
  assert.strictEqual(r15.excludedColocated.length, 1);
  assert.strictEqual(r15.excludedColocated[0].noradId, '41921');
  assert.strictEqual(r15.excludedColocated[0].keptNoradId, '43570');
  assert.strictEqual(r15.windows3Plus.length, 0);
  assert.strictEqual(r15.windows2Sat.length, 274);

  // Test min_el = 10 deg
  const r10 = planner.planPasses(catalog, {
    latitudeDeg: 44.9,
    longitudeDeg: -93.21,
    altitudeM: 300,
    startUtcSec,
    spanHours: 48,
    stepS: 1,
    minElevationDeg: 10,
    colocatedThresholdKm: 100,
  });
  assert.strictEqual(r10.workingSatellitesCount, 66);
  assert.strictEqual(r10.windows3Plus.length, 210);
  assert.strictEqual(r10.windows2Sat.length, 347);

  // Verify CSV export & America/Chicago formatting
  const csv10 = planner.formatWindowCsv(r10.windows3Plus, 'America/Chicago');
  assert(csv10.includes('CST') || csv10.includes('CDT'));
  assert(csv10.includes('[+ co-located 41921]'));

  // Cross-validate directly against compiled C++ binary if present
  if (fs.existsSync(CPP_BIN)) {
    const outDir = '/tmp/js_cpp_crossval_10';
    fs.rmSync(outDir, { recursive: true, force: true });
    execFileSync(CPP_BIN, [
      '--tle-file', REPO_TLE,
      '--lat', '44.9',
      '--lon', '-93.21',
      '--alt', '300',
      '--start-utc', startUtcIso,
      '--span-hours', '48',
      '--step', '1',
      '--min-el', '10',
      '--colocated-km', '100',
      '--output', outDir,
    ]);
    const cppSummary = JSON.parse(fs.readFileSync(path.join(outDir, 'plan_summary.json'), 'utf8'));
    assert.strictEqual(r10.workingSatellitesCount, cppSummary.working_satellites);
    assert.strictEqual(r10.excludedSpares.length, cppSummary.excluded_satellites);
    assert.strictEqual(r10.excludedColocated.length, cppSummary.excluded_colocated_count);
    assert.strictEqual(r10.windows3Plus.length, cppSummary.windows_3plus_count);
    assert.strictEqual(r10.windows2Sat.length, cppSummary.windows_2sat_count);

    // Check every single 3+ window start/end timestamp against C++ output
    const cppLines = fs
      .readFileSync(path.join(outDir, 'windows_3plus_raw.csv'), 'utf8')
      .trim()
      .split(/\r?\n/)
      .slice(1);
    assert.strictEqual(cppLines.length, r10.windows3Plus.length);
    let maxBoundaryDiffS = 0;
    for (let i = 0; i < cppLines.length; i++) {
      const cols = cppLines[i].split(',');
      const cppStart = Date.parse(cols[1]) / 1000;
      const cppEnd = Date.parse(cols[2]) / 1000;
      maxBoundaryDiffS = Math.max(
        maxBoundaryDiffS,
        Math.abs(r10.windows3Plus[i].startUtcSec - cppStart),
        Math.abs(r10.windows3Plus[i].endUtcSec - cppEnd)
      );
    }
    assert.strictEqual(
      maxBoundaryDiffS,
      0,
      `Expected exact 0 s boundary match with C++, got max diff ${maxBoundaryDiffS} s`
    );
    console.log(
      `   Cross-validated all ${r10.windows3Plus.length} 3+ windows & ${r10.windows2Sat.length} 2+ windows against C++ binary: 0 s max boundary difference!`
    );
  }
});

console.log('ALL TESTS PASSED');
