/**
 * Pure-JavaScript Vallado WGS72 SGP4 propagator & Iridium working-satellite pass planner.
 * Matches PassPlanner.cpp / OrbitCatalog.cpp / OrbitFrames.cpp in HoneywellEKFS.
 * Works identically in Node.js, Electron, Web Workers, and standalone browsers (zero dependencies).
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.IridiumPassPlanner = factory();
  }
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const PI = Math.PI;
  const TWO_PI = 2.0 * PI;
  const DEG2RAD = PI / 180.0;
  const RAD2DEG = 180.0 / PI;
  const X2O3 = 2.0 / 3.0;

  // WGS-72 gravity constants (identical to Vallado SGP4.cpp getgravconst(wgs72))
  const MU_WGS72 = 398600.8; // km^3 / s^2
  const RE_WGS72 = 6378.135; // km
  const XKE_WGS72 = 60.0 / Math.sqrt((RE_WGS72 * RE_WGS72 * RE_WGS72) / MU_WGS72);
  const TUMIN_WGS72 = 1.0 / XKE_WGS72;
  const J2_WGS72 = 0.001082616;
  const J3_WGS72 = -0.00000253881;
  const J4_WGS72 = -0.00000165597;
  const J3OJ2_WGS72 = J3_WGS72 / J2_WGS72;

  // WGS-84 ellipsoid constants (identical to CoordinateTransforms.h geodeticToEcef)
  const WGS84_A = 6378137.0;
  const WGS84_F = 1.0 / 298.257223563;
  const WGS84_E2 = WGS84_F * (2.0 - WGS84_F);

  function wrap360(deg) {
    let r = deg % 360.0;
    if (r < 0.0) r += 360.0;
    if (r >= 360.0) r -= 360.0;
    return r;
  }

  function remainder360(delta) {
    // Matches std::remainder(delta, 360.0) into [-180, 180]
    let r = ((delta + 180.0) % 360.0 + 360.0) % 360.0 - 180.0;
    if (r === -180.0 && delta > 0) r = 180.0;
    return r;
  }

  function isLeapYear(y) {
    return (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0;
  }

  function parseIsoUtcSeconds(str) {
    const s = String(str).trim();
    if (!s) throw new Error('Empty UTC timestamp');
    const normalized = /[zZ]|[+-]\d{2}:?\d{2}$/.test(s) ? s : s + 'Z';
    const ms = Date.parse(normalized);
    if (!Number.isFinite(ms)) {
      throw new Error('Malformed UTC timestamp: ' + s);
    }
    return ms / 1000.0;
  }

  function formatUtcIso(utcSec) {
    const d = new Date(Math.round(utcSec * 1000));
    return d.toISOString().replace(/\.\d{3}Z$/, 'Z');
  }

  function formatLocalTime(utcSec, timeZone) {
    const tz = timeZone || 'America/Chicago';
    const d = new Date(Math.round(utcSec * 1000));
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone: tz,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
      timeZoneName: 'short',
    }).formatToParts(d);
    const map = {};
    for (const p of parts) map[p.type] = p.value;
    const hr = map.hour === '24' ? '00' : map.hour;
    return `${map.year}-${map.month}-${map.day} ${hr}:${map.minute}:${map.second} ${map.timeZoneName || ''}`.trim();
  }

  function formatLocalShort(utcSec, timeZone) {
    const tz = timeZone || 'America/Chicago';
    const d = new Date(Math.round(utcSec * 1000));
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone: tz,
      month: 'short',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
    }).formatToParts(d);
    const map = {};
    for (const p of parts) map[p.type] = p.value;
    const hr = map.hour === '24' ? '00' : map.hour;
    return `${map.month} ${map.day} ${hr}:${map.minute}:${map.second}`;
  }

  function formatDuration(seconds) {
    const s = Math.max(0, Math.round(seconds));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const rem = s % 60;
    if (h > 0) return `${h}h ${String(m).padStart(2, '0')}m ${String(rem).padStart(2, '0')}s`;
    if (m > 0) return `${m}m ${String(rem).padStart(2, '0')}s`;
    return `${rem}s`;
  }

  // GMST82 angle matching OrbitFrames.cpp (split arithmetic to keep full double precision)
  function gmst82Rad(utcSec) {
    const daysSinceJ2000 = utcSec / 86400.0 - 10957.5; // 2440587.5 - 2451545.0 = -10957.5
    const t = daysSinceJ2000 / 36525.0;
    // (876600*3600)*t = 86400 * daysSinceJ2000; keep fractional day cleanly modulo 86400 s
    const wholeSec = ((utcSec % 86400.0) + 86400.0) % 86400.0 - 43200.0;
    const sec =
      67310.54841 +
      wholeSec +
      8640184.812866 * t +
      0.093104 * t * t -
      0.0000062 * t * t * t;
    let theta = (sec * (PI / 43200.0)) % TWO_PI;
    if (theta < 0.0) theta += TWO_PI;
    return theta;
  }

  function geodeticToEcef(latDeg, lonDeg, altM) {
    const lat = latDeg * DEG2RAD;
    const lon = lonDeg * DEG2RAD;
    const sLat = Math.sin(lat);
    const cLat = Math.cos(lat);
    const sLon = Math.sin(lon);
    const cLon = Math.cos(lon);
    const N = WGS84_A / Math.sqrt(1.0 - WGS84_E2 * sLat * sLat);
    return {
      rx: (N + altM) * cLat * cLon,
      ry: (N + altM) * cLat * sLon,
      rz: (N * (1.0 - WGS84_E2) + altM) * sLat,
      upX: cLat * cLon,
      upY: cLat * sLon,
      upZ: sLat,
      eastX: -sLon,
      eastY: cLon,
      eastZ: 0.0,
      northX: -sLat * cLon,
      northY: -sLat * sLon,
      northZ: cLat,
    };
  }

  // Vallado SGP4 near-earth initialization (WGS-72, improved mode 'i')
  function sgp4Init(params) {
    const {
      noradId,
      name,
      epochUtcSec,
      meanMotionRevPerDay,
      ecc,
      inclDeg,
      raanDeg,
      argpDeg,
      meanAnomDeg,
      bstar,
    } = params;

    if (!(meanMotionRevPerDay > 0) || ecc < 0 || ecc >= 1 || inclDeg < 0 || inclDeg > 180) {
      throw new Error(`Invalid orbital elements for NORAD ${noradId}`);
    }

    const no_kozai = (meanMotionRevPerDay * PI) / 720.0; // rad/min
    const ecco = ecc;
    const inclo = inclDeg * DEG2RAD;
    const nodeo = raanDeg * DEG2RAD;
    const argpo = argpDeg * DEG2RAD;
    const mo = meanAnomDeg * DEG2RAD;

    const ss = 78.0 / RE_WGS72 + 1.0;
    const qzms2ttemp = (120.0 - 78.0) / RE_WGS72;
    const qzms2t = qzms2ttemp * qzms2ttemp * qzms2ttemp * qzms2ttemp;

    // initl
    const eccsq = ecco * ecco;
    const omeosq = 1.0 - eccsq;
    const rteosq = Math.sqrt(omeosq);
    const cosio = Math.cos(inclo);
    const cosio2 = cosio * cosio;

    const ak = Math.pow(XKE_WGS72 / no_kozai, X2O3);
    const d1 = (0.75 * J2_WGS72 * (3.0 * cosio2 - 1.0)) / (rteosq * omeosq);
    let del = d1 / (ak * ak);
    const adel = ak * (1.0 - del * del - del * (1.0 / 3.0 + (134.0 * del * del) / 81.0));
    del = d1 / (adel * adel);
    const no_unkozai = no_kozai / (1.0 + del);

    const ao = Math.pow(XKE_WGS72 / no_unkozai, X2O3);
    const sinio = Math.sin(inclo);
    const po = ao * omeosq;
    const con42 = 1.0 - 5.0 * cosio2;
    const con41 = -con42 - cosio2 - cosio2;
    const posq = po * po;
    const rp = ao * (1.0 - ecco);

    const periodMin = TWO_PI / no_kozai;
    const isDeepSpace = TWO_PI / no_unkozai >= 225.0;

    let isimp = 0;
    if (rp < 220.0 / RE_WGS72 + 1.0 || isDeepSpace) {
      isimp = 1;
    }

    let sfour = ss;
    let qzms24 = qzms2t;
    const perige = (rp - 1.0) * RE_WGS72;
    if (perige < 156.0) {
      sfour = perige - 78.0;
      if (perige < 98.0) sfour = 20.0;
      const qzms24temp = (120.0 - sfour) / RE_WGS72;
      qzms24 = qzms24temp * qzms24temp * qzms24temp * qzms24temp;
      sfour = sfour / RE_WGS72 + 1.0;
    }

    const pinvsq = 1.0 / posq;
    const tsi = 1.0 / (ao - sfour);
    const eta = ao * ecco * tsi;
    const etasq = eta * eta;
    const eeta = ecco * eta;
    const psisq = Math.abs(1.0 - etasq);
    const coef = qzms24 * Math.pow(tsi, 4.0);
    const coef1 = coef / Math.pow(psisq, 3.5);
    const cc2 =
      coef1 *
      no_unkozai *
      (ao * (1.0 + 1.5 * etasq + eeta * (4.0 + etasq)) +
        ((0.375 * J2_WGS72 * tsi) / psisq) * con41 * (8.0 + 3.0 * etasq * (8.0 + etasq)));
    const cc1 = bstar * cc2;
    let cc3 = 0.0;
    if (ecco > 1.0e-4) {
      cc3 = (-2.0 * coef * tsi * J3OJ2_WGS72 * no_unkozai * sinio) / ecco;
    }
    const x1mth2 = 1.0 - cosio2;
    const cc4 =
      2.0 *
      no_unkozai *
      coef1 *
      ao *
      omeosq *
      (eta * (2.0 + 0.5 * etasq) +
        ecco * (0.5 + 2.0 * etasq) -
        ((J2_WGS72 * tsi) / (ao * psisq)) *
          (-3.0 * con41 * (1.0 - 2.0 * eeta + etasq * (1.5 - 0.5 * eeta)) +
            0.75 * x1mth2 * (2.0 * etasq - eeta * (1.0 + etasq)) * Math.cos(2.0 * argpo)));
    const cc5 = 2.0 * coef1 * ao * omeosq * (1.0 + 2.75 * (etasq + eeta) + eeta * etasq);

    const cosio4 = cosio2 * cosio2;
    const temp1 = 1.5 * J2_WGS72 * pinvsq * no_unkozai;
    const temp2 = 0.5 * temp1 * J2_WGS72 * pinvsq;
    const temp3 = -0.46875 * J4_WGS72 * pinvsq * pinvsq * no_unkozai;

    const mdot =
      no_unkozai +
      0.5 * temp1 * rteosq * con41 +
      0.0625 * temp2 * rteosq * (13.0 - 78.0 * cosio2 + 137.0 * cosio4);
    const argpdot =
      -0.5 * temp1 * con42 +
      0.0625 * temp2 * (7.0 - 114.0 * cosio2 + 395.0 * cosio4) +
      temp3 * (3.0 - 36.0 * cosio2 + 49.0 * cosio4);
    const xhdot1 = -temp1 * cosio;
    const nodedot =
      xhdot1 + (0.5 * temp2 * (4.0 - 19.0 * cosio2) + 2.0 * temp3 * (3.0 - 7.0 * cosio2)) * cosio;

    const omgcof = bstar * cc3 * Math.cos(argpo);
    let xmcof = 0.0;
    if (ecco > 1.0e-4) {
      xmcof = (-X2O3 * coef * bstar) / eeta;
    }
    const nodecf = 3.5 * omeosq * xhdot1 * cc1;
    const t2cof = 1.5 * cc1;
    const xlcof =
      Math.abs(cosio + 1.0) > 1.5e-12
        ? (-0.25 * J3OJ2_WGS72 * sinio * (3.0 + 5.0 * cosio)) / (1.0 + cosio)
        : (-0.25 * J3OJ2_WGS72 * sinio * (3.0 + 5.0 * cosio)) / 1.5e-12;
    const aycof = -0.5 * J3OJ2_WGS72 * sinio;
    const delmotemp = 1.0 + eta * Math.cos(mo);
    const delmo = delmotemp * delmotemp * delmotemp;
    const sinmao = Math.sin(mo);
    const x7thm1 = 7.0 * cosio2 - 1.0;

    let d2 = 0.0,
      d3 = 0.0,
      d4 = 0.0,
      t3cof = 0.0,
      t4cof = 0.0,
      t5cof = 0.0;
    if (isimp !== 1) {
      const cc1sq = cc1 * cc1;
      d2 = 4.0 * ao * tsi * cc1sq;
      const temp = (d2 * tsi * cc1) / 3.0;
      d3 = (17.0 * ao + sfour) * temp;
      d4 = 0.5 * temp * ao * tsi * (221.0 * ao + 31.0 * sfour) * cc1;
      t3cof = d2 + 2.0 * cc1sq;
      t4cof = 0.25 * (3.0 * d3 + cc1 * (12.0 * d2 + 10.0 * cc1sq));
      t5cof =
        0.2 * (3.0 * d4 + 12.0 * cc1 * d3 + 6.0 * d2 * d2 + 15.0 * cc1sq * (2.0 * d2 + cc1sq));
    }

    // Precompute constant inclination sin/cos for near-earth propagation
    return {
      noradId: String(noradId),
      name: String(name || 'NORAD ' + noradId).trim(),
      epochUtcSec,
      periodMin,
      inclDeg,
      no_kozai,
      no_unkozai,
      ecco,
      inclo,
      sinio,
      cosio,
      nodeo,
      argpo,
      mo,
      bstar,
      isimp,
      isDeepSpace,
      eta,
      cc1,
      cc4,
      cc5,
      mdot,
      argpdot,
      nodedot,
      omgcof,
      xmcof,
      nodecf,
      t2cof,
      t3cof,
      t4cof,
      t5cof,
      d2,
      d3,
      d4,
      xlcof,
      aycof,
      delmo,
      sinmao,
      con41,
      x1mth2,
      x7thm1,
      amBase: Math.pow(XKE_WGS72 / no_unkozai, X2O3),
    };
  }

  // Propagate near-earth SGP4 position (in meters, TEME) into out[0..2].
  // Returns true on success, false if decayed/error.
  function sgp4PositionMeters(sat, tsinceMin, out) {
    const xmdf = sat.mo + sat.mdot * tsinceMin;
    const argpdf = sat.argpo + sat.argpdot * tsinceMin;
    const nodedf = sat.nodeo + sat.nodedot * tsinceMin;
    let argpm = argpdf;
    let mm = xmdf;
    const t2 = tsinceMin * tsinceMin;
    let nodem = nodedf + sat.nodecf * t2;
    let tempa = 1.0 - sat.cc1 * tsinceMin;
    let tempe = sat.bstar * sat.cc4 * tsinceMin;
    let templ = sat.t2cof * t2;

    if (sat.isimp !== 1) {
      const delomg = sat.omgcof * tsinceMin;
      const delmtemp = 1.0 + sat.eta * Math.cos(xmdf);
      const delm = sat.xmcof * (delmtemp * delmtemp * delmtemp - sat.delmo);
      const temp = delomg + delm;
      mm = xmdf + temp;
      argpm = argpdf - temp;
      const t3 = t2 * tsinceMin;
      const t4 = t3 * tsinceMin;
      tempa = tempa - sat.d2 * t2 - sat.d3 * t3 - sat.d4 * t4;
      tempe = tempe + sat.bstar * sat.cc5 * (Math.sin(mm) - sat.sinmao);
      templ = templ + sat.t3cof * t3 + t4 * (sat.t4cof + tsinceMin * sat.t5cof);
    }

    const am = sat.amBase * tempa * tempa;
    let em = sat.ecco - tempe;
    if (em >= 1.0 || em < -0.001) return false;
    if (em < 1.0e-6) em = 1.0e-6;

    mm = mm + sat.no_unkozai * templ;
    const xlm = (mm + argpm + nodem) % TWO_PI;
    nodem = nodem % TWO_PI;
    argpm = argpm % TWO_PI;
    mm = (xlm - argpm - nodem) % TWO_PI;

    const ep = em;
    const xincp = sat.inclo;
    const argpp = argpm;
    const nodep = nodem;
    const mp = mm;
    const sinip = sat.sinio;
    const cosip = sat.cosio;

    const axnl = ep * Math.cos(argpp);
    const invPl0 = 1.0 / (am * (1.0 - ep * ep));
    const aynl = ep * Math.sin(argpp) + invPl0 * sat.aycof;
    const xl = mp + argpp + nodep + invPl0 * sat.xlcof * axnl;

    const u = (xl - nodep) % TWO_PI;
    let eo1 = u;
    let sineo1 = 0.0;
    let coseo1 = 0.0;
    for (let ktr = 0; ktr < 10; ktr++) {
      sineo1 = Math.sin(eo1);
      coseo1 = Math.cos(eo1);
      let tem5 = 1.0 - coseo1 * axnl - sineo1 * aynl;
      tem5 = (u - aynl * coseo1 + axnl * sineo1 - eo1) / tem5;
      if (tem5 >= 0.95) tem5 = 0.95;
      else if (tem5 <= -0.95) tem5 = -0.95;
      eo1 += tem5;
      if (Math.abs(tem5) < 1.0e-12) break;
    }

    const ecose = axnl * coseo1 + aynl * sineo1;
    const esine = axnl * sineo1 - aynl * coseo1;
    const el2 = axnl * axnl + aynl * aynl;
    const pl = am * (1.0 - el2);
    if (pl < 0.0) return false;

    const rl = am * (1.0 - ecose);
    const betal = Math.sqrt(1.0 - el2);
    const temp = esine / (1.0 + betal);
    const amOverRl = am / rl;
    const sinu = amOverRl * (sineo1 - aynl - axnl * temp);
    const cosu = amOverRl * (coseo1 - axnl + aynl * temp);
    let su = Math.atan2(sinu, cosu);
    const sin2u = (cosu + cosu) * sinu;
    const cos2u = 1.0 - 2.0 * sinu * sinu;
    const invPl = 1.0 / pl;
    const temp1 = 0.5 * J2_WGS72 * invPl;
    const temp2 = temp1 * invPl;

    const mrt =
      rl * (1.0 - 1.5 * temp2 * betal * sat.con41) + 0.5 * temp1 * sat.x1mth2 * cos2u;
    if (mrt < 1.0) return false;

    su = su - 0.25 * temp2 * sat.x7thm1 * sin2u;
    const xnode = nodep + 1.5 * temp2 * cosip * sin2u;
    const xinc = xincp + 1.5 * temp2 * cosip * sinip * cos2u;

    const sinsu = Math.sin(su);
    const cossu = Math.cos(su);
    const snod = Math.sin(xnode);
    const cnod = Math.cos(xnode);
    const sini = Math.sin(xinc);
    const cosi = Math.cos(xinc);
    const xmx = -snod * cosi;
    const xmy = cnod * cosi;
    const ux = xmx * sinsu + cnod * cossu;
    const uy = xmy * sinsu + snod * cossu;
    const uz = sini * sinsu;

    const scale = mrt * RE_WGS72 * 1000.0; // meters
    out[0] = scale * ux;
    out[1] = scale * uy;
    out[2] = scale * uz;
    return true;
  }

  // CSV row splitter supporting RFC-4180 quotes
  function splitCsvLine(line) {
    const out = [];
    let cur = '';
    let inQuotes = false;
    for (let i = 0; i < line.length; i++) {
      const ch = line[i];
      if (inQuotes) {
        if (ch === '"') {
          if (i + 1 < line.length && line[i + 1] === '"') {
            cur += '"';
            i++;
          } else {
            inQuotes = false;
          }
        } else {
          cur += ch;
        }
      } else if (ch === '"') {
        inQuotes = true;
      } else if (ch === ',') {
        out.push(cur);
        cur = '';
      } else {
        cur += ch;
      }
    }
    out.push(cur);
    return out;
  }

  function parseImpliedExponent(field) {
    const s = String(field);
    if (s.length !== 8) throw new Error('Malformed TLE exponent field: ' + s);
    const sign = s[0] === '-' ? -1.0 : 1.0;
    const mant = Number('0.' + s.slice(1, 6).trim());
    const exp = Number(s.slice(6, 8));
    if (!Number.isFinite(mant) || !Number.isFinite(exp)) {
      throw new Error('Malformed TLE exponent numeric value: ' + s);
    }
    return sign * mant * Math.pow(10.0, exp);
  }

  function parseCatalogText(rawText, sourceName) {
    if (!rawText || typeof rawText !== 'string') {
      throw new Error('Empty orbital element payload');
    }
    let text = rawText.replace(/^\uFEFF/, '').trim();
    if (!text) throw new Error('Empty orbital element payload');
    const lowerHead = text.slice(0, 200).toLowerCase();
    if (lowerHead.includes('<!doctype') || lowerHead.includes('<html')) {
      throw new Error('Received HTML instead of TLE/GP data (server may be returning an error page)');
    }

    const satellites = [];
    const seen = new Set();
    const pushSat = (rec) => {
      if (seen.has(rec.noradId)) return;
      seen.add(rec.noradId);
      rec.source = sourceName || 'uploaded';
      satellites.push(rec);
    };

    // Format 1: GP JSON
    if (text[0] === '[') {
      const arr = JSON.parse(text);
      if (!Array.isArray(arr) || arr.length === 0) {
        throw new Error('Empty GP JSON catalog');
      }
      for (const obj of arr) {
        const noradId = String(parseInt(obj.NORAD_CAT_ID, 10));
        pushSat(
          sgp4Init({
            noradId,
            name: obj.OBJECT_NAME || 'NORAD ' + noradId,
            epochUtcSec: parseIsoUtcSeconds(obj.EPOCH),
            meanMotionRevPerDay: Number(obj.MEAN_MOTION),
            ecc: Number(obj.ECCENTRICITY),
            inclDeg: Number(obj.INCLINATION),
            raanDeg: Number(obj.RA_OF_ASC_NODE),
            argpDeg: Number(obj.ARG_OF_PERICENTER),
            meanAnomDeg: Number(obj.MEAN_ANOMALY),
            bstar: Number(obj.BSTAR || 0),
          })
        );
      }
      return satellites;
    }

    const lines = text
      .split(/\r?\n/)
      .map((l) => l.replace(/\r$/, ''))
      .filter((l) => l.trim().length > 0);

    if (lines.length === 0) throw new Error('Orbital file has no data lines');

    // Format 2: CelesTrak GP CSV
    if (lines[0].includes('NORAD_CAT_ID')) {
      const header = splitCsvLine(lines[0]).map((h) => h.trim());
      const idx = {};
      header.forEach((h, i) => {
        idx[h] = i;
      });
      const required = [
        'NORAD_CAT_ID',
        'EPOCH',
        'MEAN_MOTION',
        'ECCENTRICITY',
        'INCLINATION',
        'RA_OF_ASC_NODE',
        'ARG_OF_PERICENTER',
        'MEAN_ANOMALY',
      ];
      for (const col of required) {
        if (idx[col] === undefined) throw new Error('Missing GP CSV column: ' + col);
      }
      for (let r = 1; r < lines.length; r++) {
        const fields = splitCsvLine(lines[r]);
        if (fields.length < header.length) continue;
        const val = (k) => (idx[k] !== undefined ? fields[idx[k]].trim() : '');
        const noradId = String(parseInt(val('NORAD_CAT_ID'), 10));
        pushSat(
          sgp4Init({
            noradId,
            name: val('OBJECT_NAME') || 'NORAD ' + noradId,
            epochUtcSec: parseIsoUtcSeconds(val('EPOCH')),
            meanMotionRevPerDay: Number(val('MEAN_MOTION')),
            ecc: Number(val('ECCENTRICITY')),
            inclDeg: Number(val('INCLINATION')),
            raanDeg: Number(val('RA_OF_ASC_NODE')),
            argpDeg: Number(val('ARG_OF_PERICENTER')),
            meanAnomDeg: Number(val('MEAN_ANOMALY')),
            bstar: Number(val('BSTAR') || 0),
          })
        );
      }
      if (satellites.length === 0) throw new Error('GP CSV contained no valid satellites');
      return satellites;
    }

    // Format 3: 3-line or 2-line TLE
    let pendingName = '';
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      if (line.startsWith('#')) continue;
      if (!line.startsWith('1 ')) {
        if (line.startsWith('2 ')) throw new Error('Unpaired TLE line 2 at line ' + (i + 1));
        pendingName = (line.startsWith('0 ') ? line.slice(2) : line).trim();
        continue;
      }
      if (i + 1 >= lines.length || !lines[i + 1].startsWith('2 ')) {
        throw new Error('Unpaired TLE line 1 at line ' + (i + 1));
      }
      const l1 = line;
      const l2 = lines[++i];
      if (l1.length < 68 || l2.length < 68) {
        throw new Error('Truncated TLE lines near line ' + i);
      }
      const noradId = String(parseInt(l1.slice(2, 7).trim(), 10));
      const noradId2 = String(parseInt(l2.slice(2, 7).trim(), 10));
      if (noradId !== noradId2) {
        throw new Error(`TLE NORAD mismatch: ${noradId} vs ${noradId2}`);
      }
      const yy = parseInt(l1.slice(18, 20).trim(), 10);
      const year = yy < 57 ? 2000 + yy : 1900 + yy;
      const epochDay = Number(l1.slice(20, 32).trim());
      const maxDay = 366 + (isLeapYear(year) ? 1 : 0);
      if (!Number.isFinite(epochDay) || epochDay < 1 || epochDay >= maxDay) {
        throw new Error('Invalid TLE epoch day for NORAD ' + noradId);
      }
      const jan1UtcSec = Date.UTC(year, 0, 1, 0, 0, 0) / 1000.0;
      const epochUtcSec = jan1UtcSec + (epochDay - 1.0) * 86400.0;

      const inclDeg = Number(l2.slice(8, 16).trim());
      const raanDeg = Number(l2.slice(17, 25).trim());
      const ecc = Number('0.' + l2.slice(26, 33).trim());
      const argpDeg = Number(l2.slice(34, 42).trim());
      const meanAnomDeg = Number(l2.slice(43, 51).trim());
      const meanMotion = Number(l2.slice(52, 63).trim());
      const bstar = parseImpliedExponent(l1.slice(53, 61));

      pushSat(
        sgp4Init({
          noradId,
          name: pendingName || 'NORAD ' + noradId,
          epochUtcSec,
          meanMotionRevPerDay: meanMotion,
          ecc,
          inclDeg,
          raanDeg,
          argpDeg,
          meanAnomDeg,
          bstar,
        })
      );
      pendingName = '';
    }

    if (satellites.length === 0) {
      throw new Error('No valid TLE or GP CSV records found');
    }
    return satellites;
  }

  function parseAzimuthMask(spec) {
    const s = String(spec).trim();
    const parts = s.split(/[:\-]/);
    if (parts.length !== 2) {
      throw new Error(`Invalid azimuth mask "${spec}" — use START:END (e.g. 45:135)`);
    }
    const a = Number(parts[0].trim());
    const b = Number(parts[1].trim());
    if (!Number.isFinite(a) || !Number.isFinite(b) || a < 0 || a > 360 || b < 0 || b > 360) {
      throw new Error(`Azimuth mask bounds must be in [0, 360]: "${spec}"`);
    }
    if (Math.abs(b - a - 360.0) < 1e-9) {
      return { startDeg: 0.0, endDeg: 360.0, fullCircle: true };
    }
    return {
      startDeg: wrap360(a),
      endDeg: Math.abs(b - 360.0) < 1e-9 ? 360.0 : wrap360(b),
      fullCircle: false,
    };
  }

  function isAzimuthExcluded(azDeg, masks) {
    if (!masks || masks.length === 0) return false;
    const az = wrap360(azDeg);
    for (let i = 0; i < masks.length; i++) {
      const m = masks[i];
      if (m.fullCircle) return true;
      if (m.startDeg <= m.endDeg) {
        if (az >= m.startDeg && az <= m.endDeg) return true;
      } else {
        if (az >= m.startDeg || az <= m.endDeg) return true;
      }
    }
    return false;
  }

  function makeAzElAcc() {
    return {
      active: false,
      maxEl: -90.0,
      prevAz: 0.0,
      unwrappedAz: 0.0,
      minUnwrappedAz: 0.0,
      maxUnwrappedAz: 0.0,
      visibleSeconds: 0,
    };
  }

  function addAzEl(acc, elDeg, azDeg, stepS) {
    if (!acc.active) {
      acc.active = true;
      acc.maxEl = elDeg;
      acc.prevAz = azDeg;
      acc.unwrappedAz = azDeg;
      acc.minUnwrappedAz = azDeg;
      acc.maxUnwrappedAz = azDeg;
      acc.visibleSeconds = stepS;
      return;
    }
    if (elDeg > acc.maxEl) acc.maxEl = elDeg;
    const delta = remainder360(azDeg - acc.prevAz);
    acc.unwrappedAz += delta;
    if (acc.unwrappedAz < acc.minUnwrappedAz) acc.minUnwrappedAz = acc.unwrappedAz;
    if (acc.unwrappedAz > acc.maxUnwrappedAz) acc.maxUnwrappedAz = acc.unwrappedAz;
    acc.prevAz = azDeg;
    acc.visibleSeconds += stepS;
  }

  function finalizeAzEl(acc) {
    const span = acc.maxUnwrappedAz - acc.minUnwrappedAz;
    return {
      maxElevationDeg: acc.maxEl,
      azStartDeg: span >= 360.0 ? 0.0 : wrap360(acc.minUnwrappedAz),
      azEndDeg: span >= 360.0 ? 360.0 : wrap360(acc.maxUnwrappedAz),
      azSpanDeg: Math.min(360.0, span),
      visibleSeconds: acc.visibleSeconds,
    };
  }

  function noradNum(id) {
    const n = Number(id);
    return Number.isFinite(n) ? n : Number.MAX_SAFE_INTEGER;
  }

  function formatSlotLabel(name, noradId, colocatedIds) {
    let label = `${name} (${noradId})`;
    if (colocatedIds && colocatedIds.length > 0) {
      label += ` [+ co-located ${colocatedIds.join(', ')}]`;
    }
    return label;
  }

  function defaultConfig() {
    return {
      latitudeDeg: 44.9,
      longitudeDeg: -93.21,
      altitudeM: 300.0,
      startUtcSec: Math.floor(Date.now() / 1000),
      spanHours: 48.0,
      stepS: 1,
      minElevationDeg: 15.0,
      periodCenterMin: 100.4,
      periodToleranceMin: 0.1,
      includeSpares: false,
      staleWarningDays: 3.0,
      colocatedThresholdKm: 100.0,
      preferredNorads: ['43570'],
      excludedNorads: [],
      excludedAzimuths: [], // array of {startDeg, endDeg, fullCircle} or "45:135" strings
      timeZone: 'America/Chicago',
      useCoarseAcceleration: true,
    };
  }

  function normalizeConfig(userCfg) {
    const cfg = Object.assign(defaultConfig(), userCfg || {});
    if (!Number.isFinite(cfg.latitudeDeg) || Math.abs(cfg.latitudeDeg) > 90) {
      throw new Error('Latitude must be in [-90, 90]');
    }
    if (!Number.isFinite(cfg.longitudeDeg) || Math.abs(cfg.longitudeDeg) > 180) {
      throw new Error('Longitude must be in [-180, 180]');
    }
    if (!Number.isFinite(cfg.altitudeM) || cfg.altitudeM < -1000 || cfg.altitudeM > 100000) {
      throw new Error('Altitude must be in [-1000, 100000] m');
    }
    if (!Number.isFinite(cfg.spanHours) || cfg.spanHours <= 0 || cfg.spanHours > 336) {
      throw new Error('Span must be in (0, 336] hours');
    }
    cfg.stepS = Math.max(1, Math.min(600, Math.round(cfg.stepS || 1)));
    if (!Number.isFinite(cfg.minElevationDeg) || cfg.minElevationDeg < -10 || cfg.minElevationDeg >= 90) {
      throw new Error('Min elevation must be in [-10, 90) deg');
    }
    if (!Number.isFinite(cfg.colocatedThresholdKm) || cfg.colocatedThresholdKm < 0) {
      throw new Error('Co-located threshold must be >= 0 km');
    }
    cfg.excludedAzimuths = (cfg.excludedAzimuths || []).map((m) =>
      typeof m === 'string' ? parseAzimuthMask(m) : m
    );
    cfg.preferredNorads = (cfg.preferredNorads || ['43570']).map((x) => String(x).trim()).filter(Boolean);
    cfg.excludedNorads = (cfg.excludedNorads || []).map((x) => String(x).trim()).filter(Boolean);
    return cfg;
  }

  // Compute satellite elevation (deg) and azimuth (deg) at utcSec for site
  function satElAz(sat, utcSec, cs, sn, site, tmp) {
    const tsinceMin = (utcSec - sat.epochUtcSec) / 60.0;
    if (!sgp4PositionMeters(sat, tsinceMin, tmp)) return null;
    const px = cs * tmp[0] + sn * tmp[1];
    const py = -sn * tmp[0] + cs * tmp[1];
    const pz = tmp[2];
    const dx = px - site.rx;
    const dy = py - site.ry;
    const dz = pz - site.rz;
    const range = Math.sqrt(dx * dx + dy * dy + dz * dz);
    if (!Number.isFinite(range) || range <= 1.0) return null;
    const invR = 1.0 / range;
    const ux = dx * invR;
    const uy = dy * invR;
    const uz = dz * invR;
    const upDot = Math.max(-1.0, Math.min(1.0, site.upX * ux + site.upY * uy + site.upZ * uz));
    const elDeg = Math.asin(upDot) * RAD2DEG;
    const eastDot = site.eastX * ux + site.eastY * uy + site.eastZ * uz;
    const northDot = site.northX * ux + site.northY * uy + site.northZ * uz;
    let azDeg = Math.atan2(eastDot, northDot) * RAD2DEG;
    if (azDeg < 0.0) azDeg += 360.0;
    return { elDeg, azDeg, rangeKm: range / 1000.0 };
  }

  function planPasses(catalog, userCfg, onProgress) {
    const cfg = normalizeConfig(userCfg);
    const totalSteps = Math.round((cfg.spanHours * 3600.0) / cfg.stepS);
    const startUtc = cfg.startUtcSec;
    const endUtc = startUtc + totalSteps * cfg.stepS;

    const manualSet = new Set(cfg.excludedNorads);
    const excludedSpares = [];
    const excludedManual = [];
    const candidates = [];

    for (const sat of catalog) {
      if (
        !cfg.includeSpares &&
        Math.abs(sat.periodMin - cfg.periodCenterMin) > cfg.periodToleranceMin
      ) {
        excludedSpares.push({
          noradId: sat.noradId,
          name: sat.name,
          periodMin: sat.periodMin,
          inclinationDeg: sat.inclDeg,
          epochUtc: formatUtcIso(sat.epochUtcSec),
          reason: `non_operational_or_parked_spare (period=${sat.periodMin.toFixed(4)} min outside ${cfg.periodCenterMin.toFixed(2)}+/-${cfg.periodToleranceMin.toFixed(2)} min)`,
        });
        continue;
      }
      if (manualSet.has(sat.noradId)) {
        excludedManual.push({
          noradId: sat.noradId,
          name: sat.name,
          periodMin: sat.periodMin,
          inclinationDeg: sat.inclDeg,
          epochUtc: formatUtcIso(sat.epochUtcSec),
          reason: 'manual_exclude_norad',
        });
        continue;
      }
      candidates.push(sat);
    }

    // Co-located slot merge across full forecast span (sampled every <= 60s including endpoints)
    const excludedColocated = [];
    const working = [];
    const nCand = candidates.length;
    const tmp = new Float64Array(3);

    if (nCand > 1 && cfg.colocatedThresholdKm > 0.0) {
      const spanS = endUtc - startUtc;
      const checkStep = Math.min(60.0, Math.max(1.0, spanS / 10.0));
      const checkTimes = [];
      for (let t = startUtc; t < endUtc - 1e-6; t += checkStep) {
        checkTimes.push(t);
      }
      checkTimes.push(endUtc);

      const minSep = new Float64Array(nCand * nCand);
      minSep.fill(Infinity);
      const maxSep = new Float64Array(nCand * nCand);
      const posX = new Float64Array(nCand);
      const posY = new Float64Array(nCand);
      const posZ = new Float64Array(nCand);

      for (let ti = 0; ti < checkTimes.length; ti++) {
        const t = checkTimes[ti];
        const theta = gmst82Rad(t);
        const cs = Math.cos(theta);
        const sn = Math.sin(theta);
        for (let i = 0; i < nCand; i++) {
          const sat = candidates[i];
          if (sgp4PositionMeters(sat, (t - sat.epochUtcSec) / 60.0, tmp)) {
            posX[i] = cs * tmp[0] + sn * tmp[1];
            posY[i] = -sn * tmp[0] + cs * tmp[1];
            posZ[i] = tmp[2];
          } else {
            posX[i] = NaN;
            posY[i] = NaN;
            posZ[i] = NaN;
          }
        }
        for (let i = 0; i < nCand; i++) {
          const xi = posX[i],
            yi = posY[i],
            zi = posZ[i];
          for (let j = i + 1; j < nCand; j++) {
            const dx = xi - posX[j];
            const dy = yi - posY[j];
            const dz = zi - posZ[j];
            const sepKm = Math.sqrt(dx * dx + dy * dy + dz * dz) / 1000.0;
            const idx = i * nCand + j;
            if (sepKm < minSep[idx]) minSep[idx] = sepKm;
            if (sepKm > maxSep[idx]) maxSep[idx] = sepKm;
          }
        }
      }

      const parent = new Int32Array(nCand);
      for (let i = 0; i < nCand; i++) parent[i] = i;
      const findRoot = (x) => {
        while (parent[x] !== x) {
          parent[x] = parent[parent[x]];
          x = parent[x];
        }
        return x;
      };
      const unite = (a, b) => {
        a = findRoot(a);
        b = findRoot(b);
        if (a !== b) parent[b] = a;
      };

      for (let i = 0; i < nCand; i++) {
        for (let j = i + 1; j < nCand; j++) {
          if (maxSep[i * nCand + j] < cfg.colocatedThresholdKm) {
            unite(i, j);
          }
        }
      }

      const groups = new Map();
      for (let i = 0; i < nCand; i++) {
        const r = findRoot(i);
        if (!groups.has(r)) groups.set(r, []);
        groups.get(r).push(i);
      }

      const prefRank = new Map();
      cfg.preferredNorads.forEach((id, rank) => {
        if (!prefRank.has(id)) prefRank.set(id, rank);
      });

      const isBetter = (a, b) => {
        const idA = candidates[a].noradId;
        const idB = candidates[b].noradId;
        const hasA = prefRank.has(idA);
        const hasB = prefRank.has(idB);
        if (hasA !== hasB) return hasA;
        if (hasA && hasB && prefRank.get(idA) !== prefRank.get(idB)) {
          return prefRank.get(idA) < prefRank.get(idB);
        }
        const nA = noradNum(idA);
        const nB = noradNum(idB);
        if (nA !== nB) return nA < nB;
        return idA < idB;
      };

      for (const members of groups.values()) {
        let best = members[0];
        for (const m of members) {
          if (isBetter(m, best)) best = m;
        }
        const colocatedIds = [];
        for (const m of members) {
          if (m === best) continue;
          const lo = Math.min(m, best);
          const hi = Math.max(m, best);
          const pairMin = minSep[lo * nCand + hi];
          const pairMax = maxSep[lo * nCand + hi];
          colocatedIds.push(candidates[m].noradId);
          excludedColocated.push({
            noradId: candidates[m].noradId,
            name: candidates[m].name,
            keptNoradId: candidates[best].noradId,
            keptName: candidates[best].name,
            minSepKm: pairMin,
            maxSepKm: pairMax,
            reason: `colocated_slot (sep=${pairMin.toFixed(1)}-${pairMax.toFixed(1)} km < ${cfg.colocatedThresholdKm.toFixed(1)} km over full span; merged into ${candidates[best].noradId})`,
          });
        }
        colocatedIds.sort((a, b) => noradNum(a) - noradNum(b));
        working.push({
          sat: candidates[best],
          colocatedNoradIds: colocatedIds,
          label: formatSlotLabel(candidates[best].name, candidates[best].noradId, colocatedIds),
        });
      }
    } else {
      for (const sat of candidates) {
        working.push({
          sat,
          colocatedNoradIds: [],
          label: formatSlotLabel(sat.name, sat.noradId, []),
        });
      }
    }

    let minAgeDays = Infinity;
    let maxAgeDays = 0.0;
    for (const w of working) {
      const age = Math.abs(startUtc - w.sat.epochUtcSec) / 86400.0;
      if (age < minAgeDays) minAgeDays = age;
      if (age > maxAgeDays) maxAgeDays = age;
    }
    if (working.length === 0) minAgeDays = 0.0;

    const elementsStale = working.length > 0 && maxAgeDays > cfg.staleWarningDays;

    if (onProgress) onProgress(0.1, 'Propagating SGP4 orbits...');

    const site = geodeticToEcef(cfg.latitudeDeg, cfg.longitudeDeg, cfg.altitudeM);
    const nWork = working.length;

    // Pre-allocate trackers
    const makeWindowTracker = (minCount) => ({
      minCount,
      open: false,
      startUtc: 0,
      peakCount: 0,
      seconds3Plus: 0,
      satStats: Array.from({ length: nWork }, makeAzElAcc),
    });

    const closeWindow = (tr, closeUtc, outList) => {
      if (!tr.open) return;
      const sats = [];
      for (let i = 0; i < nWork; i++) {
        if (!tr.satStats[i].active) continue;
        const st = finalizeAzEl(tr.satStats[i]);
        sats.push({
          noradId: working[i].sat.noradId,
          name: working[i].sat.name,
          label: working[i].label,
          colocatedNoradIds: working[i].colocatedNoradIds.slice(),
          maxElevationDeg: st.maxElevationDeg,
          azStartDeg: st.azStartDeg,
          azEndDeg: st.azEndDeg,
          azSpanDeg: st.azSpanDeg,
          visibleSeconds: st.visibleSeconds,
        });
      }
      outList.push({
        windowId: outList.length + 1,
        startUtcSec: tr.startUtc,
        endUtcSec: closeUtc,
        durationS: Math.round(closeUtc - tr.startUtc),
        peakSatellites: tr.peakCount,
        seconds3Plus: tr.seconds3Plus,
        satellites: sats,
      });
      tr.open = false;
      tr.peakCount = 0;
      tr.seconds3Plus = 0;
      for (let i = 0; i < nWork; i++) {
        tr.satStats[i] = makeAzElAcc();
      }
    };

    const tracker3 = makeWindowTracker(3);
    const tracker2 = makeWindowTracker(2);
    const windows3Plus = [];
    const windows2Sat = [];
    const passes = [];

    const passTrackers = Array.from({ length: nWork }, () => ({
      open: false,
      startUtc: 0,
      stats: makeAzElAcc(),
    }));

    // Timeline bins (1 bin = 60 seconds) for ultra-fast interactive chart rendering
    const timelineBinS = 60;
    const numBins = Math.max(1, Math.ceil((totalSteps * cfg.stepS) / timelineBinS));
    const timelineMaxCount = new Uint8Array(numBins);

    const visFlag = new Uint8Array(nWork);
    const curEl = new Float64Array(nWork);
    const curAz = new Float64Array(nWork);

    // Coarse-to-fine exact 1-second propagation:
    // Every 20s block checks if any satellite is within 15 deg of min_el at either endpoint.
    // Max possible Iridium LEO elevation shift in 10s (half a 20s block) is < 5.5 deg,
    // so 15 deg margin guarantees 0 missed visibility seconds while skipping ~85% of below-horizon calls.
    const coarseBlockSteps = cfg.useCoarseAcceleration && cfg.stepS === 1 ? 20 : 1;
    const marginEl = cfg.minElevationDeg - 15.0;

    // Precompute coarse endpoint elevations if accelerating
    const activeInBlock = new Uint8Array(nWork);
    const prevCoarseEl = new Float64Array(nWork);
    const nextCoarseEl = new Float64Array(nWork);

    const evalCoarseSlice = (tUtc, outEl) => {
      const theta = gmst82Rad(tUtc);
      const cs = Math.cos(theta);
      const sn = Math.sin(theta);
      for (let s = 0; s < nWork; s++) {
        const sat = working[s].sat;
        if (!sgp4PositionMeters(sat, (tUtc - sat.epochUtcSec) / 60.0, tmp)) {
          outEl[s] = -90.0;
          continue;
        }
        const px = cs * tmp[0] + sn * tmp[1];
        const py = -sn * tmp[0] + cs * tmp[1];
        const pz = tmp[2];
        const dx = px - site.rx;
        const dy = py - site.ry;
        const dz = pz - site.rz;
        const invR = 1.0 / Math.sqrt(dx * dx + dy * dy + dz * dz);
        const upDot = Math.max(
          -1.0,
          Math.min(1.0, (site.upX * dx + site.upY * dy + site.upZ * dz) * invR)
        );
        outEl[s] = Math.asin(upDot) * RAD2DEG;
      }
    };

    if (coarseBlockSteps > 1 && totalSteps > 0) {
      evalCoarseSlice(startUtc, prevCoarseEl);
    }

    const activeIndices = [];
    const progressChunk = Math.max(1, Math.floor(totalSteps / 20));
    let nextProgressStep = progressChunk;

    for (let blockStart = 0; blockStart < totalSteps; blockStart += coarseBlockSteps) {
      const blockEnd = Math.min(totalSteps, blockStart + coarseBlockSteps);

      activeIndices.length = 0;
      if (coarseBlockSteps > 1) {
        evalCoarseSlice(startUtc + blockEnd * cfg.stepS, nextCoarseEl);
        for (let s = 0; s < nWork; s++) {
          const near = prevCoarseEl[s] >= marginEl || nextCoarseEl[s] >= marginEl;
          activeInBlock[s] = near ? 1 : 0;
          if (near) activeIndices.push(s);
          prevCoarseEl[s] = nextCoarseEl[s];
        }
      } else {
        for (let s = 0; s < nWork; s++) {
          activeInBlock[s] = 1;
          activeIndices.push(s);
        }
      }

      // Close any open pass trackers for satellites that are definitely below horizon in this block
      if (coarseBlockSteps > 1) {
        const tFirst = startUtc + blockStart * cfg.stepS;
        for (let s = 0; s < nWork; s++) {
          if (!activeInBlock[s] && passTrackers[s].open) {
            const st = finalizeAzEl(passTrackers[s].stats);
            passes.push({
              noradId: working[s].sat.noradId,
              name: working[s].sat.name,
              label: working[s].label,
              colocatedNoradIds: working[s].colocatedNoradIds.slice(),
              startUtcSec: passTrackers[s].startUtc,
              endUtcSec: tFirst,
              durationS: Math.round(tFirst - passTrackers[s].startUtc),
              maxElevationDeg: st.maxElevationDeg,
              azStartDeg: st.azStartDeg,
              azEndDeg: st.azEndDeg,
              azSpanDeg: st.azSpanDeg,
            });
            passTrackers[s].open = false;
          }
        }
      }

      // Fast path: if 0 satellites can be visible during the entire block, close open windows at blockStart
      if (activeIndices.length === 0) {
        const tFirst = startUtc + blockStart * cfg.stepS;
        if (tracker3.open) closeWindow(tracker3, tFirst, windows3Plus);
        if (tracker2.open) closeWindow(tracker2, tFirst, windows2Sat);
        continue;
      }

      const nActive = activeIndices.length;
      for (let step = blockStart; step < blockEnd; step++) {
        const t = startUtc + step * cfg.stepS;
        const theta = gmst82Rad(t);
        const cs = Math.cos(theta);
        const sn = Math.sin(theta);

        let visCount = 0;
        for (let ai = 0; ai < nActive; ai++) {
          const s = activeIndices[ai];
          const sat = working[s].sat;
          let vis = false;
          let elDeg = -90.0;
          let azDeg = 0.0;

          if (sgp4PositionMeters(sat, (t - sat.epochUtcSec) / 60.0, tmp)) {
            const px = cs * tmp[0] + sn * tmp[1];
            const py = -sn * tmp[0] + cs * tmp[1];
            const pz = tmp[2];
            const dx = px - site.rx;
            const dy = py - site.ry;
            const dz = pz - site.rz;
            const invR = 1.0 / Math.sqrt(dx * dx + dy * dy + dz * dz);
            const ux = dx * invR;
            const uy = dy * invR;
            const uz = dz * invR;
            const upDot = Math.max(
              -1.0,
              Math.min(1.0, site.upX * ux + site.upY * uy + site.upZ * uz)
            );
            elDeg = Math.asin(upDot) * RAD2DEG;
            if (elDeg >= cfg.minElevationDeg) {
              const eastDot = site.eastX * ux + site.eastY * uy + site.eastZ * uz;
              const northDot = site.northX * ux + site.northY * uy + site.northZ * uz;
              azDeg = Math.atan2(eastDot, northDot) * RAD2DEG;
              if (azDeg < 0.0) azDeg += 360.0;
              vis = !isAzimuthExcluded(azDeg, cfg.excludedAzimuths);
            }
          }

          visFlag[s] = vis ? 1 : 0;
          curEl[s] = elDeg;
          curAz[s] = azDeg;

          if (vis) {
            visCount++;
            if (!passTrackers[s].open) {
              passTrackers[s].open = true;
              passTrackers[s].startUtc = t;
              passTrackers[s].stats = makeAzElAcc();
            }
            addAzEl(passTrackers[s].stats, elDeg, azDeg, cfg.stepS);
          } else if (passTrackers[s].open) {
            const st = finalizeAzEl(passTrackers[s].stats);
            passes.push({
              noradId: sat.noradId,
              name: sat.name,
              label: working[s].label,
              colocatedNoradIds: working[s].colocatedNoradIds.slice(),
              startUtcSec: passTrackers[s].startUtc,
              endUtcSec: t,
              durationS: Math.round(t - passTrackers[s].startUtc),
              maxElevationDeg: st.maxElevationDeg,
              azStartDeg: st.azStartDeg,
              azEndDeg: st.azEndDeg,
              azSpanDeg: st.azSpanDeg,
            });
            passTrackers[s].open = false;
          }
        }

        const binIdx = Math.min(numBins - 1, Math.floor((step * cfg.stepS) / timelineBinS));
        if (visCount > timelineMaxCount[binIdx]) timelineMaxCount[binIdx] = visCount;

        // Update 3+ tracker
        if (visCount >= 3) {
          if (!tracker3.open) {
            tracker3.open = true;
            tracker3.startUtc = t;
            tracker3.peakCount = visCount;
            tracker3.seconds3Plus = 0;
          }
          if (visCount > tracker3.peakCount) tracker3.peakCount = visCount;
          tracker3.seconds3Plus += cfg.stepS;
          for (let ai = 0; ai < nActive; ai++) {
            const s = activeIndices[ai];
            if (visFlag[s]) addAzEl(tracker3.satStats[s], curEl[s], curAz[s], cfg.stepS);
          }
        } else if (tracker3.open) {
          closeWindow(tracker3, t, windows3Plus);
        }

        // Update 2+ tracker
        if (visCount >= 2) {
          if (!tracker2.open) {
            tracker2.open = true;
            tracker2.startUtc = t;
            tracker2.peakCount = visCount;
            tracker2.seconds3Plus = 0;
          }
          if (visCount > tracker2.peakCount) tracker2.peakCount = visCount;
          if (visCount >= 3) tracker2.seconds3Plus += cfg.stepS;
          for (let ai = 0; ai < nActive; ai++) {
            const s = activeIndices[ai];
            if (visFlag[s]) addAzEl(tracker2.satStats[s], curEl[s], curAz[s], cfg.stepS);
          }
        } else if (tracker2.open) {
          closeWindow(tracker2, t, windows2Sat);
        }

        // Clear visFlag for active indices
        for (let ai = 0; ai < nActive; ai++) {
          visFlag[activeIndices[ai]] = 0;
        }
      }

      if (onProgress && blockEnd >= nextProgressStep) {
        nextProgressStep += progressChunk;
        onProgress(0.1 + 0.88 * (blockEnd / totalSteps), 'Propagating SGP4 orbits...');
      }
    }

    closeWindow(tracker3, endUtc, windows3Plus);
    closeWindow(tracker2, endUtc, windows2Sat);

    for (let s = 0; s < nWork; s++) {
      if (!passTrackers[s].open) continue;
      const st = finalizeAzEl(passTrackers[s].stats);
      passes.push({
        noradId: working[s].sat.noradId,
        name: working[s].sat.name,
        label: working[s].label,
        colocatedNoradIds: working[s].colocatedNoradIds.slice(),
        startUtcSec: passTrackers[s].startUtc,
        endUtcSec: endUtc,
        durationS: Math.round(endUtc - passTrackers[s].startUtc),
        maxElevationDeg: st.maxElevationDeg,
        azStartDeg: st.azStartDeg,
        azEndDeg: st.azEndDeg,
        azSpanDeg: st.azSpanDeg,
      });
    }

    passes.sort((a, b) => a.startUtcSec - b.startUtcSec || a.noradId.localeCompare(b.noradId));

    if (onProgress) onProgress(1.0, 'Done');

    return {
      config: cfg,
      startUtcSec: startUtc,
      endUtcSec: endUtc,
      totalCatalogObjects: catalog.length,
      workingSatellitesCount: working.length,
      workingSlots: working,
      excludedSpares,
      excludedManual,
      excludedColocated,
      minElementAgeDays: minAgeDays,
      maxElementAgeDays: maxAgeDays,
      elementsStale,
      windows3Plus,
      windows2Sat,
      passes,
      timelineBinS,
      timelineMaxCount: Array.from(timelineMaxCount),
    };
  }

  // Compute live sky snapshot at any UTC timestamp for the Polar Sky Plot
  function computeSkySnapshot(workingSlots, cfg, utcSec) {
    const site = geodeticToEcef(cfg.latitudeDeg, cfg.longitudeDeg, cfg.altitudeM);
    const theta = gmst82Rad(utcSec);
    const cs = Math.cos(theta);
    const sn = Math.sin(theta);
    const tmp = new Float64Array(3);
    const visible = [];
    const aboveHorizon = [];

    for (let i = 0; i < workingSlots.length; i++) {
      const slot = workingSlots[i];
      const pt = satElAz(slot.sat, utcSec, cs, sn, site, tmp);
      if (!pt || pt.elDeg < 0.0) continue;
      const azBlocked = isAzimuthExcluded(pt.azDeg, cfg.excludedAzimuths);
      const meetsMinEl = pt.elDeg >= cfg.minElevationDeg;
      const isVisible = meetsMinEl && !azBlocked;
      const item = {
        noradId: slot.sat.noradId,
        name: slot.sat.name,
        label: slot.label,
        colocatedNoradIds: slot.colocatedNoradIds,
        elDeg: pt.elDeg,
        azDeg: pt.azDeg,
        rangeKm: pt.rangeKm,
        isVisible,
        azBlocked,
        meetsMinEl,
      };
      aboveHorizon.push(item);
      if (isVisible) visible.push(item);
    }

    aboveHorizon.sort((a, b) => b.elDeg - a.elDeg);
    visible.sort((a, b) => b.elDeg - a.elDeg);
    return { utcSec, visible, aboveHorizon };
  }

  // Compute sky tracks across a time interval [tStart, tEnd] for satellites active in a window or moment
  function computeSkyTracks(workingSlots, cfg, tStartUtc, tEndUtc, noradFilterSet) {
    const site = geodeticToEcef(cfg.latitudeDeg, cfg.longitudeDeg, cfg.altitudeM);
    const tmp = new Float64Array(3);
    const span = Math.max(1, tEndUtc - tStartUtc);
    const trackStep = Math.max(2, Math.min(10, Math.round(span / 80)));

    const selectedSlots = noradFilterSet
      ? workingSlots.filter((w) => noradFilterSet.has(w.sat.noradId))
      : workingSlots;

    const tracks = selectedSlots.map((slot) => ({
      noradId: slot.sat.noradId,
      name: slot.sat.name,
      label: slot.label,
      points: [],
    }));

    for (let t = tStartUtc; t <= tEndUtc + 1e-6; t += trackStep) {
      const clampedT = Math.min(t, tEndUtc);
      const theta = gmst82Rad(clampedT);
      const cs = Math.cos(theta);
      const sn = Math.sin(theta);
      for (let i = 0; i < selectedSlots.length; i++) {
        const pt = satElAz(selectedSlots[i].sat, clampedT, cs, sn, site, tmp);
        if (pt && pt.elDeg >= 0.0) {
          tracks[i].points.push({
            utcSec: clampedT,
            elDeg: pt.elDeg,
            azDeg: pt.azDeg,
            isVisible:
              pt.elDeg >= cfg.minElevationDeg &&
              !isAzimuthExcluded(pt.azDeg, cfg.excludedAzimuths),
          });
        }
      }
      if (clampedT >= tEndUtc) break;
    }

    return tracks.filter((tr) => tr.points.length > 0);
  }

  function csvEscape(v) {
    const s = String(v == null ? '' : v);
    if (/[",\r\n]/.test(s)) {
      return '"' + s.replace(/"/g, '""') + '"';
    }
    return s;
  }

  function toCsv(headers, rows) {
    const lines = [headers.map(csvEscape).join(',')];
    for (const row of rows) {
      lines.push(row.map(csvEscape).join(','));
    }
    return lines.join('\r\n') + '\r\n';
  }

  function formatWindowCsv(windows, timeZone) {
    const tz = timeZone || 'America/Chicago';
    const headers = [
      'window_id',
      'start_local',
      'end_local',
      'start_utc',
      'end_utc_exclusive',
      'duration_s',
      'duration_hms',
      'peak_satellites',
      'seconds_3plus',
      'satellites',
      'satellite_details',
    ];
    const rows = windows.map((w) => {
      const satSummary = w.satellites.map((s) => s.label).join('; ');
      const satDetails = w.satellites
        .map(
          (s) =>
            `${s.label}: max_el=${s.maxElevationDeg.toFixed(1)}deg az=${s.azStartDeg.toFixed(1)}-${s.azEndDeg.toFixed(1)}deg`
        )
        .join('; ');
      return [
        w.windowId,
        formatLocalTime(w.startUtcSec, tz),
        formatLocalTime(w.endUtcSec, tz),
        formatUtcIso(w.startUtcSec),
        formatUtcIso(w.endUtcSec),
        w.durationS,
        formatDuration(w.durationS),
        w.peakSatellites,
        w.seconds3Plus,
        satSummary,
        satDetails,
      ];
    });
    return toCsv(headers, rows);
  }

  function formatSparesCsv(excludedSpares) {
    return toCsv(
      ['norad_id', 'name', 'period_min', 'inclination_deg', 'epoch_utc', 'reason'],
      excludedSpares.map((e) => [
        e.noradId,
        e.name,
        e.periodMin.toFixed(6),
        e.inclinationDeg.toFixed(4),
        e.epochUtc,
        e.reason,
      ])
    );
  }

  function formatColocatedCsv(excludedColocated) {
    return toCsv(
      ['norad_id', 'name', 'kept_norad_id', 'min_sep_km', 'max_sep_km', 'reason'],
      excludedColocated.map((e) => [
        e.noradId,
        e.name,
        e.keptNoradId,
        e.minSepKm.toFixed(3),
        e.maxSepKm.toFixed(3),
        e.reason,
      ])
    );
  }

  return {
    parseCatalogText,
    parseAzimuthMask,
    isAzimuthExcluded,
    defaultConfig,
    normalizeConfig,
    planPasses,
    computeSkySnapshot,
    computeSkyTracks,
    formatUtcIso,
    formatLocalTime,
    formatLocalShort,
    formatDuration,
    formatWindowCsv,
    formatSparesCsv,
    formatColocatedCsv,
    gmst82Rad,
    geodeticToEcef,
    sgp4Init,
    sgp4PositionMeters,
  };
});
