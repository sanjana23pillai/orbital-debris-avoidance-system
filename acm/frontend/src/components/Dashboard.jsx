import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useSnapshotPolling } from '../hooks/useSnapshotPolling';
import { apiFetchJson } from '../lib/api';
import GlobeMap from './GlobeMap';

const STATUS_COLORS = {
  NOMINAL: '#06B6D4',
  EVADING: '#F59E0B',
  RECOVERING: '#3B82F6',
  GRAVEYARD: '#A78BFA',
  EOL: '#475569',
};

const RISK_COLORS = {
  SAFE: '#10B981',
  WARNING: '#F59E0B',
  CRITICAL: '#EF4444',
};

const COASTLINES = [
  [[-168, 72], [-140, 70], [-125, 50], [-117, 33], [-100, 30], [-82, 25], [-67, 45], [-60, 52], [-90, 72], [-140, 75], [-168, 72]],
  [[-82, 12], [-75, 6], [-68, 2], [-54, -3], [-44, -14], [-50, -29], [-58, -38], [-70, -54], [-80, -10], [-82, 12]],
  [[-10, 36], [8, 44], [18, 60], [30, 70], [56, 56], [78, 58], [110, 50], [145, 45], [170, 62], [60, 72], [0, 58], [-10, 36]],
  [[-17, 15], [-5, 35], [10, 37], [32, 31], [44, 12], [36, -16], [28, -34], [12, -34], [-5, 5], [-17, 15]],
  [[68, 24], [74, 16], [78, 8], [88, 22], [92, 20], [82, 28], [72, 30], [68, 24]],
  [[112, -12], [132, -12], [154, -28], [147, -39], [115, -35], [112, -12]],
  [[130, 31], [139, 35], [145, 44]],
];

const OCEANS = [
  ['PACIFIC', -145, 8],
  ['ATLANTIC', -30, 12],
  ['INDIAN', 78, -8],
];

const SPEED_OPTIONS = [1, 10, 100];
const STEP_OPTIONS = [60, 300, 900];
const TRACK_WINDOWS = [45, 90, 180];
const DEMO_PRESETS = [
  ['critical_conjunction', 'Critical Conjunction'],
  ['blackout_no_los', 'Blackout / No LOS'],
  ['recovery_to_slot', 'Recovery to Slot'],
  ['low_fuel_graveyard', 'Low Fuel / Graveyard'],
];

function pad(value, digits = 2) {
  return String(value).padStart(digits, '0');
}

function formatCount(value) {
  if (value >= 1000) return `${Math.round(value / 1000)}K`;
  return String(value || 0);
}

function formatIsoTime(timestamp) {
  if (!timestamp) return '--:--:--';
  return new Date(timestamp).toISOString().slice(11, 19);
}

function formatIsoDate(timestamp) {
  if (!timestamp) return '---- -- --';
  return new Date(timestamp).toISOString().slice(0, 10);
}

function formatCountdown(timestamp, nowTimestamp) {
  if (!timestamp || !nowTimestamp) return '--';
  const deltaMs = new Date(timestamp).getTime() - new Date(nowTimestamp).getTime();
  const minutes = Math.round(deltaMs / 60000);
  if (minutes <= 0) return 'NOW';
  if (minutes < 120) return `T-${minutes}min`;
  return formatIsoTime(timestamp);
}

function formatDurationMinutes(minutes) {
  if (!Number.isFinite(minutes)) return '--';
  if (minutes < 60) return `${minutes.toFixed(0)} min`;
  return `${(minutes / 60).toFixed(1)} h`;
}

function fuelTone(value) {
  if (value >= 75) return '#0D9488';
  if (value >= 50) return '#10B981';
  if (value >= 25) return '#F59E0B';
  if (value >= 10) return '#F97316';
  if (value >= 5) return '#EF4444';
  return '#991B1B';
}

function statusColor(status) {
  return STATUS_COLORS[status] || STATUS_COLORS.EOL;
}

function riskColor(level) {
  return RISK_COLORS[level] || '#10B981';
}

function formatDecimal(value, digits = 2) {
  return Number.isFinite(value) ? value.toFixed(digits) : '--';
}

function timestampMs(value) {
  return value ? new Date(value).getTime() : null;
}

function interpolateTrackPoint(trackBundle, displayTimestamp, fallbackLat, fallbackLon) {
  const target = timestampMs(displayTimestamp);
  if (!trackBundle || !target) {
    return { lat: fallbackLat, lon: fallbackLon };
  }

  const samples = [...(trackBundle.history || []), ...(trackBundle.predicted || [])]
    .filter((point) => point.timestamp)
    .sort((a, b) => timestampMs(a.timestamp) - timestampMs(b.timestamp));

  if (samples.length === 0) {
    return { lat: fallbackLat, lon: fallbackLon };
  }

  if (target <= timestampMs(samples[0].timestamp)) {
    return { lat: samples[0].lat, lon: samples[0].lon };
  }
  if (target >= timestampMs(samples[samples.length - 1].timestamp)) {
    const last = samples[samples.length - 1];
    return { lat: last.lat, lon: last.lon };
  }

  for (let index = 1; index < samples.length; index += 1) {
    const previous = samples[index - 1];
    const next = samples[index];
    const previousMs = timestampMs(previous.timestamp);
    const nextMs = timestampMs(next.timestamp);
    if (previousMs == null || nextMs == null || target < previousMs || target > nextMs) continue;
    const span = Math.max(1, nextMs - previousMs);
    const ratio = (target - previousMs) / span;
    const lonDeltaRaw = next.lon - previous.lon;
    const lonDelta = Math.abs(lonDeltaRaw) > 180 ? lonDeltaRaw - Math.sign(lonDeltaRaw) * 360 : lonDeltaRaw;
    let lon = previous.lon + lonDelta * ratio;
    if (lon > 180) lon -= 360;
    if (lon < -180) lon += 360;
    return {
      lat: previous.lat + (next.lat - previous.lat) * ratio,
      lon,
    };
  }

  return { lat: fallbackLat, lon: fallbackLon };
}

function useLiveClock(timestamp, isPlaying, speed) {
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 100);
    return () => window.clearInterval(timer);
  }, []);

  const anchor = useMemo(() => {
    if (!timestamp) return null;
    return {
      realMs: Date.now(),
      simMs: new Date(timestamp).getTime(),
    };
  }, [timestamp, isPlaying, speed]);

  return useMemo(() => {
    if (!anchor) return null;
    if (!isPlaying) return new Date(anchor.simMs);
    const elapsed = now - anchor.realMs;
    return new Date(anchor.simMs + elapsed * Math.max(speed, 1));
  }, [anchor, isPlaying, speed, now]);
}

function useEstimatedFps() {
  const [fps, setFps] = useState(60);

  useEffect(() => {
    let frame = 0;
    let raf = 0;
    let last = performance.now();
    let start = last;

    const tick = (now) => {
      frame += 1;
      const elapsed = now - start;
      if (elapsed >= 1000) {
        setFps(Math.round((frame * 1000) / elapsed));
        frame = 0;
        start = now;
      }
      last = now;
      raf = window.requestAnimationFrame(tick);
    };

    raf = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(raf);
  }, []);

  return fps;
}

function computeSubsolarPoint(timestamp) {
  if (!timestamp) return { lat: 0, lon: 0 };
  const date = new Date(timestamp);
  const start = Date.UTC(date.getUTCFullYear(), 0, 0);
  const day = (date.getTime() - start) / 86400000;
  const utcHours = date.getUTCHours() + date.getUTCMinutes() / 60 + date.getUTCSeconds() / 3600;
  const decl = 23.44 * Math.sin(((360 / 365) * (day - 81) * Math.PI) / 180);
  const lon = ((12 - utcHours) * 15 + 540) % 360 - 180;
  return { lat: decl, lon };
}

function terminatorPoints(timestamp) {
  const sun = computeSubsolarPoint(timestamp);
  const declRad = (sun.lat * Math.PI) / 180;
  const epsilon = Math.abs(Math.tan(declRad)) < 1e-6 ? 1e-6 : Math.tan(declRad);
  const points = [];
  for (let lon = -180; lon <= 180; lon += 2) {
    const hourAngle = ((lon - sun.lon) * Math.PI) / 180;
    const lat = Math.atan(-Math.cos(hourAngle) / epsilon) * (180 / Math.PI);
    points.push([lon, Math.max(-89, Math.min(89, lat))]);
  }
  return points;
}

function coverageRadiusDeg(minElevDeg) {
  return 18 - Math.min(minElevDeg, 15) * 0.35;
}

function trackPointWindow(points, minutes, kind) {
  const count = Math.max(2, Math.floor(minutes / 5) + 1);
  if (!Array.isArray(points) || points.length === 0) return [];
  return kind === 'history' ? points.slice(-count) : points.slice(0, count);
}

function projectGlobePoint(lat, lon, centerLonDeg, centerLatDeg, radius, cx, cy) {
  const latRad = (lat * Math.PI) / 180;
  const lonRad = ((lon - centerLonDeg) * Math.PI) / 180;
  const centerLatRad = (centerLatDeg * Math.PI) / 180;
  const x = radius * Math.cos(latRad) * Math.sin(lonRad);
  const y = radius * (
    Math.sin(latRad) * Math.cos(centerLatRad)
    - Math.cos(latRad) * Math.cos(lonRad) * Math.sin(centerLatRad)
  );
  const z = (
    Math.sin(centerLatRad) * Math.sin(latRad)
    + Math.cos(centerLatRad) * Math.cos(latRad) * Math.cos(lonRad)
  );
  return {
    x: cx + x,
    y: cy - y,
    z,
    visible: z >= 0,
  };
}

function connectionLabel(state) {
  if (state === 'live') return 'LIVE';
  if (state === 'reconnecting') return 'RECONNECTING';
  if (state === 'backend unavailable') return 'BACKEND UNAVAILABLE';
  return 'CONNECTING';
}

function SectionHeader({ eyebrow, title, description, aside }) {
  return (
    <div className="section-header">
      <div>
        <div className="section-header__eyebrow">{eyebrow}</div>
        <h2>{title}</h2>
        <p>{description}</p>
      </div>
      {aside ? <div className="section-header__aside">{aside}</div> : null}
    </div>
  );
}

function PanelHeader({ title, subtitle, meta }) {
  return (
    <div className="panel-header">
      <div>
        <div className="panel-label">{title}</div>
        {subtitle ? <p className="panel-header__subtitle">{subtitle}</p> : null}
      </div>
      {meta ? <div className="panel-header__meta">{meta}</div> : null}
    </div>
  );
}

function OverviewBand({ snapshot, selectedSatellite, detail }) {
  const primaryThreat = snapshot?.active_cdm_warnings?.[0];
  const selectedThreat = (snapshot?.active_cdm_warnings || []).find((item) => item.satellite_id === selectedSatellite?.id);
  const selectedQueue = detail?.queued_maneuvers?.[0];

  return (
    <section className="overview-band">
      <div className="overview-card overview-card--threat">
        <span className="overview-card__eyebrow">Threat Focus</span>
        <strong>
          {primaryThreat
            ? `${primaryThreat.satellite_id} vs ${primaryThreat.debris_id}`
            : 'No critical conjunction'}
        </strong>
        <p>
          {primaryThreat
            ? `${formatDecimal(primaryThreat.miss_distance_km, 3)} km miss at ${formatIsoTime(primaryThreat.tca)} with ${formatDecimal(primaryThreat.relative_velocity_km_s, 2)} km/s relative velocity.`
            : 'The ACM is currently in a nominal monitoring posture with no dangerous miss distance active.'}
        </p>
      </div>
      <div className="overview-card">
        <span className="overview-card__eyebrow">Selected Satellite</span>
        <strong>{selectedSatellite?.id || 'Awaiting selection'}</strong>
        <p>
          {selectedSatellite
            ? `${selectedSatellite.status} | ${selectedSatellite.maneuver_stage.replace(/_/g, ' ')} | ${formatDecimal(selectedSatellite.alt_km, 1)} km altitude | ${formatDecimal(selectedSatellite.speed_km_s, 3)} km/s.`
            : 'Click any satellite on the map, globe, table, or ledger to open a fully explained deep-dive.'}
        </p>
      </div>
      <div className="overview-card">
        <span className="overview-card__eyebrow">Operational Posture</span>
        <strong>{selectedSatellite?.contact_state || snapshot?.mission_phase || 'Monitoring'}</strong>
        <p>
          {selectedSatellite
            ? `${selectedSatellite.current_contact_station || 'BLACKOUT'} contact, ${formatDecimal(selectedSatellite.uptime_pct, 1)}% uptime, ${formatDecimal(selectedSatellite.drift_km, 2)} km slot drift.`
            : 'Ground contact, blackout state, and station-keeping drift are tracked continuously for every spacecraft.'}
        </p>
      </div>
      <div className="overview-card">
        <span className="overview-card__eyebrow">Next Autonomous Action</span>
        <strong>{selectedQueue?.burn_id || selectedThreat?.action_status || 'Nominal monitoring'}</strong>
        <p>
          {selectedQueue
            ? `${formatIsoTime(selectedQueue.burn_time)} | ${formatDecimal(selectedQueue.dv_km_s, 4)} km/s | ${selectedQueue.reason || 'Autonomous mission action'}.`
            : selectedThreat
              ? `${selectedThreat.action_status}. ${selectedThreat.maneuver_rationale || 'The ACM is evaluating whether intervention is required.'}`
              : 'No queued burn is pending for the currently selected spacecraft.'}
        </p>
      </div>
    </section>
  );
}

function TopBar({
  snapshot,
  controlState,
  connectionState,
  isPlaying,
  speed,
  stepSize,
  resetting,
  onPause,
  onResume,
  onStep,
  onSpeed,
  onResetDemo,
}) {
  const clock = useLiveClock(snapshot?.timestamp, isPlaying, speed);
  const pills = [
    ['SAT', snapshot?.stats?.n_satellites || 0, 'neutral'],
    ['DEB', snapshot?.stats?.n_debris || 0, 'neutral'],
    ['WARN', snapshot?.stats?.n_cdm_warnings || 0, (snapshot?.stats?.n_cdm_warnings || 0) > 0 ? 'warning' : 'neutral'],
    ['CRIT', snapshot?.stats?.n_critical || 0, (snapshot?.stats?.n_critical || 0) > 0 ? 'critical' : 'neutral'],
    ['COLLIDE', snapshot?.stats?.n_collisions || 0, (snapshot?.stats?.n_collisions || 0) > 0 ? 'critical' : 'ok'],
    ['BURNS', snapshot?.stats?.n_maneuvers_executed || 0, 'neutral'],
  ];

  return (
    <header className="telemetry-strip">
      <div className="telemetry-strip__identity">
        <div className="telemetry-strip__logo">ACM</div>
        <div>
          <div className="telemetry-strip__title">Autonomous Constellation Manager</div>
          <div className="telemetry-strip__sub">NSH 2026 | IIT Delhi | ISRO</div>
        </div>
      </div>

      <div className="telemetry-strip__clock">
        <div className="telemetry-strip__date">{formatIsoDate(clock?.toISOString?.() || snapshot?.timestamp)}</div>
        <div className="telemetry-strip__time">
          {clock ? `${pad(clock.getUTCHours())}:${pad(clock.getUTCMinutes())}:${pad(clock.getUTCSeconds())}.${pad(Math.floor(clock.getUTCMilliseconds() / 10), 2)} UTC` : '--:--:--.-- UTC'}
        </div>
        {controlState?.paused ? <div className="telemetry-strip__badge">PAUSED</div> : null}
        <div className={`telemetry-connection telemetry-connection--${connectionState.replace(/\s+/g, '-')}`}>
          {connectionLabel(connectionState)}
        </div>
      </div>

      <div className="telemetry-strip__pills">
        {pills.map(([label, value, tone]) => (
          <div key={label} className={`telemetry-pill telemetry-pill--${tone}`}>
            <span>{formatCount(value)}</span>
            <small>{label}</small>
          </div>
        ))}
        <div className="telemetry-pill telemetry-pill--fuel">
          <span>{formatDecimal(snapshot?.stats?.avg_fuel_pct || 0, 0)}%</span>
          <small>FUEL</small>
          <div className="telemetry-pill__bar">
            <div style={{ width: `${snapshot?.stats?.avg_fuel_pct || 0}%` }} />
          </div>
        </div>
      </div>

      <div className="telemetry-strip__controls">
        <button type="button" onClick={isPlaying ? onPause : onResume}>{isPlaying ? 'Pause' : 'Play'}</button>
        <button type="button" onClick={onStep}>Step +{stepSize >= 60 ? `${stepSize / 60}m` : `${stepSize}s`}</button>
        <button type="button" onClick={onSpeed}>{speed}x</button>
        <button type="button" className="telemetry-strip__reset" onClick={onResetDemo} disabled={resetting}>
          {resetting ? 'Resetting...' : 'Reset Demo'}
        </button>
      </div>
    </header>
  );
}

function CollisionBanner({ visible }) {
  if (!visible) return null;
  return <div className="collision-banner">COLLISION DETECTED</div>;
}

function MissionControlDeck({
  speed,
  stepSize,
  pathMode,
  trackWindowMinutes,
  activePreset,
  presetLoading,
  benchmarkLoading,
  onSetStepSize,
  onSetPathMode,
  onSetTrackWindow,
  onLoadPreset,
  onRunBenchmark,
}) {
  return (
    <section className="mission-deck">
      <div className="mission-deck__group">
        <span className="mission-deck__label">Step Size</span>
        <div className="mission-segment">
          {STEP_OPTIONS.map((option) => (
            <button key={option} type="button" className={stepSize === option ? 'is-active' : ''} onClick={() => onSetStepSize(option)}>
              {option >= 60 ? `${option / 60} min` : `${option}s`}
            </button>
          ))}
        </div>
      </div>
      <div className="mission-deck__group">
        <span className="mission-deck__label">Path View</span>
        <div className="mission-segment">
          {['ALL', 'FOCUS'].map((option) => (
            <button key={option} type="button" className={pathMode === option ? 'is-active' : ''} onClick={() => onSetPathMode(option)}>
              {option === 'ALL' ? 'All Tracks' : 'Focus Track'}
            </button>
          ))}
        </div>
      </div>
      <div className="mission-deck__group">
        <span className="mission-deck__label">Trail Window</span>
        <div className="mission-segment">
          {TRACK_WINDOWS.map((option) => (
            <button key={option} type="button" className={trackWindowMinutes === option ? 'is-active' : ''} onClick={() => onSetTrackWindow(option)}>
              {option} min
            </button>
          ))}
        </div>
      </div>
      <div className="mission-deck__group mission-deck__group--wide">
        <span className="mission-deck__label">Demo Presets</span>
        <div className="mission-segment">
          {DEMO_PRESETS.map(([id, label]) => (
            <button key={id} type="button" className={activePreset === id ? 'is-active' : ''} onClick={() => onLoadPreset(id)} disabled={presetLoading}>
              {label}
            </button>
          ))}
        </div>
      </div>
      <div className="mission-deck__group">
        <span className="mission-deck__label">Benchmarks</span>
        <div className="mission-segment">
          <button type="button" onClick={onRunBenchmark} disabled={benchmarkLoading}>
            {benchmarkLoading ? 'Running...' : 'Run Benchmarks'}
          </button>
        </div>
      </div>
    </section>
  );
}

function MissionStoryRibbon({ scenario, story }) {
  const steps = story?.steps || [];
  return (
    <section className="story-ribbon panel-surface">
      <div className="story-ribbon__intro">
        <div className="panel-label">Mission Story</div>
        <h2>{scenario?.title || 'Critical Conjunction'}</h2>
        <p>{scenario?.description || 'The ACM is actively detecting threats, planning maneuvers, and preserving constellation uptime.'}</p>
      </div>
      <div className="story-ribbon__steps">
        {steps.map((step) => (
          <div key={step.id} className={`story-step ${step.done ? 'story-step--done' : ''}`}>
            <div className="story-step__dot" />
            <strong>{step.label}</strong>
            <span>{step.description}</span>
          </div>
        ))}
      </div>
    </section>
  );
}

function OutcomeBand({ story }) {
  const outcome = story?.outcome || {};
  return (
    <section className="outcome-band">
      <div className="outcome-pill">
        <span>Risk Before</span>
        <strong>{formatDecimal(outcome.collision_risk_before_km, 3)} km</strong>
      </div>
      <div className="outcome-pill">
        <span>Risk After</span>
        <strong>{formatDecimal(outcome.collision_risk_after_km, 3)} km</strong>
      </div>
      <div className="outcome-pill">
        <span>Delta-v Spent</span>
        <strong>{formatDecimal(outcome.delta_v_spent_km_s, 4)} km/s</strong>
      </div>
      <div className="outcome-pill">
        <span>Slot Drift</span>
        <strong>{formatDecimal(outcome.slot_drift_km, 3)} km</strong>
      </div>
      <div className="outcome-pill">
        <span>Time To Recovery</span>
        <strong>{formatDecimal(outcome.time_to_recovery_min, 1)} min</strong>
      </div>
    </section>
  );
}

function TechnicalProofPanel({ benchmarkSummary, validationSummary, fps }) {
  const benchmarkRows = benchmarkSummary?.results || [];
  return (
    <div className="proof-grid">
      <div className="proof-card">
        <h3>Validation</h3>
        <div className="proof-list">
          {validationSummary.map((item) => (
            <div key={item.label} className="proof-list__row">
              <strong>{item.label}: {item.value}</strong>
              <span>{item.explanation}</span>
            </div>
          ))}
        </div>
      </div>
      <div className="proof-card">
        <h3>Benchmark Snapshot</h3>
        <div className="proof-stats">
          <span>Estimated UI FPS</span>
          <strong>{fps} fps</strong>
        </div>
        <div className="proof-bench">
          {benchmarkRows.length === 0 ? (
            <div className="proof-list__row">
              <strong>No benchmark captured yet</strong>
              <span>Run the benchmark control to populate deterministic scan and simulation timings.</span>
            </div>
          ) : benchmarkRows.map((row) => (
            <div key={row.scenario} className="proof-list__row">
              <strong>{row.scenario}</strong>
              <span>{row.conjunction_scan_ms} ms scan | {row.simulation_step_ms} ms step | {row.warnings_detected} warnings</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function GroundTrackMap({ snapshot, selectedId, onSelect, pathMode, trackWindowMinutes, displayTimestamp }) {
  const canvasRef = useRef(null);
  const offscreenRef = useRef(null);
  const previousDebrisRef = useRef(new Map());
  const [hover, setHover] = useState(null);

  const debrisLookup = useMemo(() => new Map((snapshot?.debris_cloud || []).map((item) => [item[0], item])), [snapshot]);
  const satelliteMap = useMemo(() => new Map((snapshot?.satellites || []).map((sat) => [sat.id, sat])), [snapshot]);
  const liveSatellitePositions = useMemo(() => {
    const positions = new Map();
    for (const satellite of snapshot?.satellites || []) {
      positions.set(
        satellite.id,
        interpolateTrackPoint(snapshot?.ground_tracks?.[satellite.id], displayTimestamp, satellite.lat, satellite.lon),
      );
    }
    return positions;
  }, [snapshot, displayTimestamp]);
  const liveDebrisPositions = useMemo(() => {
    const positions = new Map();
    for (const item of snapshot?.debris_cloud || []) {
      const [debrisId, lat, lon] = item;
      positions.set(
        debrisId,
        interpolateTrackPoint(snapshot?.debris_tracks?.[debrisId], displayTimestamp, lat, lon),
      );
    }
    return positions;
  }, [snapshot, displayTimestamp]);
  const previousDebrisPositions = previousDebrisRef.current;
  const trackSatelliteIds = useMemo(() => {
    if (pathMode === 'FOCUS' && selectedId) return new Set([selectedId]);
    return new Set((snapshot?.satellites || []).map((sat) => sat.id));
  }, [pathMode, selectedId, snapshot]);

  useEffect(() => {
    const canvas = offscreenRef.current || document.createElement('canvas');
    offscreenRef.current = canvas;
    const context = canvas.getContext('2d');
    const width = 1800;
    const height = 780;
    canvas.width = width;
    canvas.height = height;
    context.clearRect(0, 0, width, height);
    const xOf = (lon) => ((lon + 180) / 360) * width;
    const yOf = (lat) => ((90 - lat) / 180) * height;
    const trackedDebrisIds = new Set(Object.keys(snapshot?.debris_tracks || {}));
    for (const item of snapshot?.debris_cloud || []) {
      const [debrisId, lat, lon] = item;
      const emphasized = trackedDebrisIds.has(debrisId);
      const previous = previousDebrisPositions.get(debrisId);
      if (previous && emphasized) {
        context.beginPath();
        context.moveTo(xOf(previous.lon), yOf(previous.lat));
        context.lineTo(xOf(lon), yOf(lat));
        context.strokeStyle = 'rgba(245,158,11,0.22)';
        context.lineWidth = 0.9;
        context.stroke();
      }
      context.fillStyle = emphasized ? 'rgba(245,158,11,0.48)' : 'rgba(148,163,184,0.28)';
      context.fillRect(xOf(lon), yOf(lat), emphasized ? 2 : 1.5, emphasized ? 2 : 1.5);
    }
  }, [snapshot?.debris_cloud, snapshot?.debris_tracks]);

  useEffect(() => {
    previousDebrisRef.current = new Map(
      (snapshot?.debris_cloud || []).map((item) => [item[0], { lat: item[1], lon: item[2] }]),
    );
  }, [snapshot?.timestamp]);

  useEffect(() => {
    let frame = 0;
    const canvas = canvasRef.current;
    if (!canvas || !snapshot) return undefined;
    const context = canvas.getContext('2d');
    const terminator = terminatorPoints(snapshot.timestamp);
    const subsolar = computeSubsolarPoint(snapshot.timestamp);

    const draw = (time) => {
      const bounds = canvas.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      if (canvas.width !== Math.floor(bounds.width * dpr) || canvas.height !== Math.floor(bounds.height * dpr)) {
        canvas.width = Math.floor(bounds.width * dpr);
        canvas.height = Math.floor(bounds.height * dpr);
      }
      context.setTransform(dpr, 0, 0, dpr, 0, 0);

      const width = bounds.width;
      const height = bounds.height;
      const xOf = (lon) => ((lon + 180) / 360) * width;
      const yOf = (lat) => ((90 - lat) / 180) * height;

      context.clearRect(0, 0, width, height);
      context.fillStyle = '#030712';
      context.fillRect(0, 0, width, height);

      context.strokeStyle = 'rgba(255,255,255,0.04)';
      context.lineWidth = 0.3;
      for (let lat = -60; lat <= 60; lat += 30) {
        context.beginPath();
        context.moveTo(0, yOf(lat));
        context.lineTo(width, yOf(lat));
        context.stroke();
      }
      for (let lon = -150; lon <= 150; lon += 30) {
        context.beginPath();
        context.moveTo(xOf(lon), 0);
        context.lineTo(xOf(lon), height);
        context.stroke();
      }

      context.fillStyle = 'rgba(255,255,255,0.12)';
      context.font = '9px "IBM Plex Mono", monospace';
      context.fillText('0 deg', 10, yOf(0) - 4);
      context.fillText('23.5 deg N', 10, yOf(23.5) - 4);
      context.fillText('23.5 deg S', 10, yOf(-23.5) - 4);
      context.fillText('66.5 deg N', 10, yOf(66.5) - 4);
      context.fillText('66.5 deg S', 10, yOf(-66.5) - 4);

      for (const [label, lon, lat] of OCEANS) {
        context.fillStyle = 'rgba(255,255,255,0.05)';
        context.font = '8px "Space Grotesk", sans-serif';
        context.fillText(label, xOf(lon), yOf(lat));
      }

      COASTLINES.forEach((path) => {
        context.beginPath();
        path.forEach(([lon, lat], index) => {
          if (index === 0) context.moveTo(xOf(lon), yOf(lat));
          else context.lineTo(xOf(lon), yOf(lat));
        });
        context.closePath();
        context.fillStyle = 'rgba(20,30,50,0.25)';
        context.fill();
        context.strokeStyle = 'rgba(100,150,200,0.15)';
        context.lineWidth = 0.8;
        context.stroke();
      });

      const washX = xOf(((subsolar.lon + 180) % 360) - 180);
      const nightGradient = context.createLinearGradient(washX - width * 0.4, 0, washX + width * 0.4, 0);
      nightGradient.addColorStop(0, 'rgba(0,0,0,0.35)');
      nightGradient.addColorStop(0.5, 'rgba(0,0,0,0.05)');
      nightGradient.addColorStop(1, 'rgba(0,0,0,0.35)');
      context.fillStyle = nightGradient;
      context.fillRect(0, 0, width, height);

      context.beginPath();
      terminator.forEach(([lon, lat], index) => {
        if (index === 0) context.moveTo(xOf(lon), yOf(lat));
        else context.lineTo(xOf(lon), yOf(lat));
      });
      context.strokeStyle = 'rgba(255,255,255,0.16)';
      context.lineWidth = 1;
      context.stroke();

      for (const station of snapshot.ground_stations || []) {
        const x = xOf(station.lon);
        const y = yOf(station.lat);
        const radius = Math.max(22, coverageRadiusDeg(station.min_elev_deg) * (width / 360));
        context.beginPath();
        context.arc(x, y, radius, 0, Math.PI * 2);
        context.fillStyle = 'rgba(6,182,212,0.04)';
        context.fill();
        context.strokeStyle = 'rgba(6,182,212,0.08)';
        context.lineWidth = 0.5;
        context.stroke();

        context.save();
        context.translate(x, y);
        context.rotate(Math.PI / 4);
        context.strokeStyle = '#E5EEF9';
        context.lineWidth = 1;
        context.strokeRect(-3, -3, 6, 6);
        context.restore();

        context.fillStyle = 'rgba(255,255,255,0.65)';
        context.font = '9px "Space Grotesk", sans-serif';
        context.fillText(station.name.toUpperCase().replace(' SAT STATION', '').replace(' GROUND NODE', '').replace(/_/g, ' '), x + 8, y - 8);
      }

      if (offscreenRef.current) {
        context.drawImage(offscreenRef.current, 0, 0, width, height);
      }

      for (const [debrisId, tracks] of Object.entries(snapshot.debris_tracks || {})) {
        const isCritical = (snapshot.active_cdm_warnings || []).some(
          (warning) => warning.debris_id === debrisId && warning.risk_level === 'CRITICAL',
        );
        const historyPoints = trackPointWindow(tracks.history, Math.min(trackWindowMinutes, 90), 'history');
        const predictedPoints = trackPointWindow(tracks.predicted, Math.min(trackWindowMinutes, 90), 'predicted');
        context.save();
        context.strokeStyle = isCritical ? 'rgba(239,68,68,0.62)' : 'rgba(245,158,11,0.42)';
        context.lineWidth = isCritical ? 1.2 : 0.9;
        context.beginPath();
        historyPoints.forEach((point, index) => {
          if (index === 0) context.moveTo(xOf(point.lon), yOf(point.lat));
          else context.lineTo(xOf(point.lon), yOf(point.lat));
        });
        context.globalAlpha = isCritical ? 0.72 : 0.4;
        context.stroke();
        context.setLineDash([3, 5]);
        context.beginPath();
        predictedPoints.forEach((point, index) => {
          if (index === 0) context.moveTo(xOf(point.lon), yOf(point.lat));
          else context.lineTo(xOf(point.lon), yOf(point.lat));
        });
        context.globalAlpha = isCritical ? 0.42 : 0.24;
        context.stroke();
        context.restore();
      }

      for (const satellite of snapshot.satellites || []) {
        if (!trackSatelliteIds.has(satellite.id)) continue;
        const tracks = snapshot.ground_tracks?.[satellite.id];
        if (!tracks) continue;
        const historyPoints = trackPointWindow(tracks.history, trackWindowMinutes, 'history');
        const predictedPoints = trackPointWindow(tracks.predicted, trackWindowMinutes, 'predicted');
        context.save();
        context.strokeStyle = statusColor(satellite.status);
        context.lineWidth = satellite.id === selectedId ? 2.2 : 1.35;
        context.beginPath();
        historyPoints.forEach((point, index) => {
          if (index === 0) context.moveTo(xOf(point.lon), yOf(point.lat));
          else context.lineTo(xOf(point.lon), yOf(point.lat));
        });
        context.globalAlpha = satellite.id === selectedId ? 0.75 : 0.28;
        context.stroke();

        context.setLineDash([4, 4]);
        context.lineWidth = 1;
        context.beginPath();
        predictedPoints.forEach((point, index) => {
          if (index === 0) context.moveTo(xOf(point.lon), yOf(point.lat));
          else context.lineTo(xOf(point.lon), yOf(point.lat));
        });
        context.globalAlpha = satellite.id === selectedId ? 0.42 : 0.18;
        context.stroke();
        context.restore();
      }

      for (const warning of snapshot.active_cdm_warnings || []) {
        if (warning.risk_level !== 'CRITICAL') continue;
        const sat = satelliteMap.get(warning.satellite_id);
        const debris = debrisLookup.get(warning.debris_id);
        if (!sat || !debris) continue;
        const satPoint = liveSatellitePositions.get(sat.id) || sat;
        const x1 = xOf(satPoint.lon);
        const y1 = yOf(satPoint.lat);
        const debrisPoint = liveDebrisPositions.get(debris[0]) || { lat: debris[1], lon: debris[2] };
        const x2 = xOf(debrisPoint.lon);
        const y2 = yOf(debrisPoint.lat);
        context.save();
        context.setLineDash([5, 5]);
        context.strokeStyle = 'rgba(239,68,68,0.8)';
        context.lineWidth = 1;
        context.beginPath();
        context.moveTo(x1, y1);
        context.lineTo(x2, y2);
        context.stroke();
        context.restore();
        context.fillStyle = '#EF4444';
        context.font = '12px "Space Grotesk", sans-serif';
        context.fillText('!', (x1 + x2) / 2, (y1 + y2) / 2);
      }

      for (const satellite of snapshot.satellites || []) {
        const livePoint = liveSatellitePositions.get(satellite.id) || satellite;
        const x = xOf(livePoint.lon);
        const y = yOf(livePoint.lat);
        const color = statusColor(satellite.status);
        const critical = satellite.active_threat_count > 0 && (snapshot.stats?.n_critical || 0) > 0;
        const dimmed = pathMode === 'FOCUS' && selectedId && satellite.id !== selectedId;
        const radius = critical ? 8 : satellite.status === 'EVADING' ? 7 : 6;

        if (critical) {
          context.beginPath();
          context.arc(x, y, radius + 6 + Math.sin(time * 0.004) * 4, 0, Math.PI * 2);
          context.strokeStyle = 'rgba(239,68,68,0.22)';
          context.lineWidth = 1.5;
          context.stroke();
        }

        context.beginPath();
        context.arc(x, y, radius, 0, Math.PI * 2);
        context.fillStyle = color;
        context.shadowColor = color;
        context.globalAlpha = dimmed ? 0.3 : 1;
        context.shadowBlur = satellite.status === 'EOL' || dimmed ? 0 : 8;
        context.fill();
        context.globalAlpha = 1;
        context.shadowBlur = 0;

        if (satellite.id === selectedId) {
          context.beginPath();
          context.arc(x, y, radius + 4, 0, Math.PI * 2);
          context.strokeStyle = '#FFFFFF';
          context.lineWidth = 1.2;
          context.stroke();
        }
      }

      context.fillStyle = 'rgba(255,255,255,0.45)';
      context.font = '10px "Space Grotesk", sans-serif';
      context.fillText('GROUND TRACK - MERCATOR', 16, 18);
      context.fillText(`${snapshot.satellites.length} SAT | ${snapshot.debris_cloud.length.toLocaleString()} DEB`, 16, height - 16);
      if (hover) {
        context.fillText(`${hover.lat.toFixed(1)} deg, ${hover.lon.toFixed(1)} deg`, width - 142, height - 16);
      }
      context.strokeStyle = 'rgba(255,255,255,0.06)';
      context.strokeRect(0.5, 0.5, width - 1, height - 1);

      frame = window.requestAnimationFrame(draw);
    };

    frame = window.requestAnimationFrame(draw);
    return () => window.cancelAnimationFrame(frame);
  }, [snapshot, selectedId, satelliteMap, debrisLookup, hover, pathMode, trackWindowMinutes, trackSatelliteIds, displayTimestamp, liveSatellitePositions, liveDebrisPositions]);

  const handleMove = (event) => {
    const bounds = event.currentTarget.getBoundingClientRect();
    const x = event.clientX - bounds.left;
    const y = event.clientY - bounds.top;
    const lon = (x / bounds.width) * 360 - 180;
    const lat = 90 - (y / bounds.height) * 180;
    let hovered = null;
    let best = 16;
    for (const sat of snapshot.satellites || []) {
      const livePoint = liveSatellitePositions.get(sat.id) || sat;
      const sx = ((livePoint.lon + 180) / 360) * bounds.width;
      const sy = ((90 - livePoint.lat) / 180) * bounds.height;
      const dist = Math.hypot(sx - x, sy - y);
      if (dist < best) {
        hovered = { ...sat, lat: livePoint.lat, lon: livePoint.lon };
        best = dist;
      }
    }
    setHover(hovered ? { ...hovered, x, y, lat, lon } : { x, y, lat, lon });
  };

  const handleClick = (event) => {
    const bounds = event.currentTarget.getBoundingClientRect();
    const x = event.clientX - bounds.left;
    const y = event.clientY - bounds.top;
    let candidate = null;
    let best = 18;
    for (const sat of snapshot.satellites || []) {
      const livePoint = liveSatellitePositions.get(sat.id) || sat;
      const sx = ((livePoint.lon + 180) / 360) * bounds.width;
      const sy = ((90 - livePoint.lat) / 180) * bounds.height;
      const dist = Math.hypot(sx - x, sy - y);
      if (dist < best) {
        candidate = sat.id;
        best = dist;
      }
    }
    if (candidate) onSelect(candidate);
  };

  return (
    <div className="hero-map">
      <canvas ref={canvasRef} className="hero-map__canvas" onMouseMove={handleMove} onClick={handleClick} />
      {hover?.id ? (
        <div className="map-tooltip" style={{ left: Math.min(hover.x + 16, 560), top: Math.max(hover.y - 12, 14) }}>
          <strong>{hover.id}</strong>
          <span>Status: {hover.status}</span>
          <span>Alt: {formatDecimal(hover.alt_km, 1)} km</span>
          <span>Inc: {formatDecimal(hover.inclination_deg, 1)} deg</span>
          <span>Fuel: {formatDecimal(hover.fuel_pct, 1)}%</span>
          <span>Drift: {formatDecimal(hover.drift_km, 2)} km</span>
          <span>Next burn: {hover.next_burn_time ? formatIsoTime(hover.next_burn_time) : '--'}</span>
        </div>
      ) : null}
    </div>
  );
}

function GlobeView({ snapshot, previousSnapshot, selectedId, onSelect, pathMode, trackWindowMinutes, displayTimestamp }) {
  const canvasRef = useRef(null);
  const selectedSatellite = useMemo(
    () => (snapshot?.satellites || []).find((sat) => sat.id === selectedId) || null,
    [snapshot, selectedId],
  );
  const liveSatellitePositions = useMemo(() => {
    const positions = new Map();
    for (const satellite of snapshot?.satellites || []) {
      positions.set(
        satellite.id,
        interpolateTrackPoint(snapshot?.ground_tracks?.[satellite.id], displayTimestamp, satellite.lat, satellite.lon),
      );
    }
    return positions;
  }, [snapshot, displayTimestamp]);
  const liveDebrisPositions = useMemo(() => {
    const positions = new Map();
    for (const item of snapshot?.debris_cloud || []) {
      const [debrisId, lat, lon] = item;
      positions.set(
        debrisId,
        interpolateTrackPoint(snapshot?.debris_tracks?.[debrisId], displayTimestamp, lat, lon),
      );
    }
    return positions;
  }, [snapshot, displayTimestamp]);
  const previousDebrisPositions = useMemo(
    () => new Map((previousSnapshot?.debris_cloud || []).map((item) => [item[0], { lat: item[1], lon: item[2] }])),
    [previousSnapshot],
  );

  useEffect(() => {
    let frame = 0;
    const canvas = canvasRef.current;
    if (!canvas || !snapshot) return undefined;
    const context = canvas.getContext('2d');
    const centerLat = 18;

    const draw = (time) => {
      const bounds = canvas.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      if (canvas.width !== Math.floor(bounds.width * dpr) || canvas.height !== Math.floor(bounds.height * dpr)) {
        canvas.width = Math.floor(bounds.width * dpr);
        canvas.height = Math.floor(bounds.height * dpr);
      }
      context.setTransform(dpr, 0, 0, dpr, 0, 0);

      const width = bounds.width;
      const height = bounds.height;
      const radius = Math.min(width, height) * 0.33;
      const cx = width * 0.5;
      const cy = height * 0.52;
      const rotationLon = ((new Date(snapshot.timestamp).getTime() / 24000) + time * 0.003) % 360 - 180;

      context.clearRect(0, 0, width, height);
      context.fillStyle = '#020712';
      context.fillRect(0, 0, width, height);

      for (let index = 0; index < 120; index += 1) {
        const x = ((index * 53) % 97) / 97 * width;
        const y = ((index * 37) % 89) / 89 * height;
        context.fillStyle = 'rgba(226,232,240,0.18)';
        context.fillRect(x, y, 1.1, 1.1);
      }

      const aura = context.createRadialGradient(cx, cy, radius * 0.12, cx, cy, radius * 1.6);
      aura.addColorStop(0, 'rgba(6,182,212,0.18)');
      aura.addColorStop(0.5, 'rgba(14,116,144,0.08)');
      aura.addColorStop(1, 'rgba(0,0,0,0)');
      context.fillStyle = aura;
      context.fillRect(0, 0, width, height);

      const planetFill = context.createRadialGradient(cx - radius * 0.3, cy - radius * 0.35, radius * 0.25, cx, cy, radius);
      planetFill.addColorStop(0, '#19476A');
      planetFill.addColorStop(0.55, '#0A1A33');
      planetFill.addColorStop(1, '#050B16');
      context.beginPath();
      context.arc(cx, cy, radius, 0, Math.PI * 2);
      context.fillStyle = planetFill;
      context.fill();

      context.strokeStyle = 'rgba(148,163,184,0.18)';
      context.lineWidth = 1;
      context.stroke();

      context.strokeStyle = 'rgba(148,163,184,0.1)';
      context.lineWidth = 0.8;
      for (let lat = -60; lat <= 60; lat += 30) {
        context.beginPath();
        let started = false;
        for (let lon = -180; lon <= 180; lon += 4) {
          const point = projectGlobePoint(lat, lon, rotationLon, centerLat, radius, cx, cy);
          if (!point.visible) {
            started = false;
            continue;
          }
          if (!started) {
            context.moveTo(point.x, point.y);
            started = true;
          } else {
            context.lineTo(point.x, point.y);
          }
        }
        context.stroke();
      }

      for (let lon = -150; lon <= 180; lon += 30) {
        context.beginPath();
        let started = false;
        for (let lat = -88; lat <= 88; lat += 3) {
          const point = projectGlobePoint(lat, lon, rotationLon, centerLat, radius, cx, cy);
          if (!point.visible) {
            started = false;
            continue;
          }
          if (!started) {
            context.moveTo(point.x, point.y);
            started = true;
          } else {
            context.lineTo(point.x, point.y);
          }
        }
        context.stroke();
      }

      COASTLINES.forEach((path) => {
        context.beginPath();
        let started = false;
        path.forEach(([lon, lat]) => {
          const point = projectGlobePoint(lat, lon, rotationLon, centerLat, radius, cx, cy);
          if (!point.visible) {
            started = false;
            return;
          }
          if (!started) {
            context.moveTo(point.x, point.y);
            started = true;
          } else {
            context.lineTo(point.x, point.y);
          }
        });
        context.strokeStyle = 'rgba(155,196,225,0.22)';
        context.lineWidth = 1;
        context.stroke();
      });

      const debrisSample = (snapshot.debris_cloud || []).filter((_, index) => index % 6 === 0);
      debrisSample.forEach((item) => {
        const [debrisId, lat, lon] = item;
        const livePoint = liveDebrisPositions.get(debrisId) || { lat, lon };
        const point = projectGlobePoint(livePoint.lat, livePoint.lon, rotationLon, centerLat, radius * 1.02, cx, cy);
        if (!point.visible) return;
        const previous = previousDebrisPositions.get(debrisId);
        if (previous) {
          const previousPoint = projectGlobePoint(previous.lat, previous.lon, rotationLon, centerLat, radius * 1.01, cx, cy);
          if (previousPoint.visible) {
            context.beginPath();
            context.moveTo(previousPoint.x, previousPoint.y);
            context.lineTo(point.x, point.y);
            context.strokeStyle = 'rgba(148,163,184,0.12)';
            context.lineWidth = 0.7;
            context.stroke();
          }
        }
        context.fillStyle = 'rgba(148,163,184,0.16)';
        context.fillRect(point.x, point.y, 1.2, 1.2);
      });

      for (const satellite of snapshot.satellites || []) {
        const dimmed = pathMode === 'FOCUS' && selectedId && satellite.id !== selectedId;
        if (pathMode === 'FOCUS' && selectedId && satellite.id !== selectedId && satellite.active_threat_count === 0) {
          continue;
        }
        const livePoint = liveSatellitePositions.get(satellite.id) || satellite;
        const point = projectGlobePoint(livePoint.lat, livePoint.lon, rotationLon, centerLat, radius * 1.03, cx, cy);
        if (!point.visible) continue;

        const tracks = snapshot.ground_tracks?.[satellite.id];
        if (tracks) {
          const historyPoints = trackPointWindow(tracks.history, trackWindowMinutes, 'history');
          context.save();
          context.beginPath();
          let started = false;
          historyPoints.forEach((trackPoint) => {
            const projected = projectGlobePoint(trackPoint.lat, trackPoint.lon, rotationLon, centerLat, radius * 1.01, cx, cy);
            if (!projected.visible) {
              started = false;
              return;
            }
            if (!started) {
              context.moveTo(projected.x, projected.y);
              started = true;
            } else {
              context.lineTo(projected.x, projected.y);
            }
          });
          context.strokeStyle = statusColor(satellite.status);
          context.globalAlpha = satellite.id === selectedId ? 0.78 : dimmed ? 0.14 : 0.3;
          context.lineWidth = satellite.id === selectedId ? 2 : 1.2;
          context.stroke();
          context.restore();
        }

        if (satellite.id === selectedId) {
          context.beginPath();
          context.arc(point.x, point.y, 12 + Math.sin(time * 0.004) * 2, 0, Math.PI * 2);
          context.strokeStyle = 'rgba(6,182,212,0.25)';
          context.lineWidth = 1.4;
          context.stroke();
        }

        context.beginPath();
        context.arc(point.x, point.y, satellite.id === selectedId ? 4.6 : 2.8, 0, Math.PI * 2);
        context.fillStyle = statusColor(satellite.status);
        context.shadowColor = statusColor(satellite.status);
        context.shadowBlur = dimmed ? 0 : 12;
        context.fill();
        context.shadowBlur = 0;
      }

      for (const [debrisId, tracks] of Object.entries(snapshot.debris_tracks || {})) {
        const critical = (snapshot.active_cdm_warnings || []).some(
          (warning) => warning.debris_id === debrisId && warning.risk_level === 'CRITICAL',
        );
        const predictedPoints = trackPointWindow(tracks.predicted, 45, 'predicted');
        context.save();
        context.beginPath();
        let started = false;
        predictedPoints.forEach((trackPoint) => {
          const projected = projectGlobePoint(trackPoint.lat, trackPoint.lon, rotationLon, centerLat, radius * 1.015, cx, cy);
          if (!projected.visible) {
            started = false;
            return;
          }
          if (!started) {
            context.moveTo(projected.x, projected.y);
            started = true;
          } else {
            context.lineTo(projected.x, projected.y);
          }
        });
        context.strokeStyle = critical ? 'rgba(239,68,68,0.48)' : 'rgba(245,158,11,0.24)';
        context.lineWidth = critical ? 1.1 : 0.8;
        context.stroke();
        context.restore();
      }

      if (selectedSatellite) {
        context.fillStyle = '#E5EEF9';
        context.font = '600 12px "Space Grotesk", sans-serif';
        context.fillText(selectedSatellite.id, 18, 24);
        context.font = '10px "IBM Plex Mono", monospace';
        context.fillStyle = 'rgba(191,219,254,0.86)';
        context.fillText(`${formatDecimal(selectedSatellite.alt_km, 1)} km | ${selectedSatellite.status} | ${formatDecimal(selectedSatellite.speed_km_s, 3)} km/s`, 18, 42);
      }

      context.fillStyle = 'rgba(255,255,255,0.38)';
      context.font = '10px "Space Grotesk", sans-serif';
      context.fillText('ORTHOGRAPHIC GLOBE', 18, height - 18);

      frame = window.requestAnimationFrame(draw);
    };

    frame = window.requestAnimationFrame(draw);
    return () => window.cancelAnimationFrame(frame);
  }, [snapshot, previousSnapshot, selectedId, pathMode, trackWindowMinutes, selectedSatellite, displayTimestamp, liveSatellitePositions, liveDebrisPositions, previousDebrisPositions]);

  const handleClick = (event) => {
    const bounds = event.currentTarget.getBoundingClientRect();
    const x = event.clientX - bounds.left;
    const y = event.clientY - bounds.top;
    let candidate = null;
    let best = 18;
    for (const satellite of snapshot?.satellites || []) {
      const dx = bounds.width * 0.5;
      const dy = bounds.height * 0.52;
      const radius = Math.min(bounds.width, bounds.height) * 0.33;
      const livePoint = liveSatellitePositions.get(satellite.id) || satellite;
      const point = projectGlobePoint(livePoint.lat, livePoint.lon, ((new Date(snapshot.timestamp).getTime() / 24000) % 360) - 180, 18, radius * 1.03, dx, dy);
      if (!point.visible) continue;
      const dist = Math.hypot(point.x - x, point.y - y);
      if (dist < best) {
        candidate = satellite.id;
        best = dist;
      }
    }
    if (candidate) onSelect(candidate);
  };

  return (
    <div className="globe-panel">
      <canvas ref={canvasRef} className="globe-panel__canvas" onClick={handleClick} />
    </div>
  );
}

function BullseyePlot({ items, selectedSatellite }) {
  const threats = (items || []).filter((item) => item.satellite_id === selectedSatellite?.id);
  const rings = [1, 5, 12, 24];

  return (
    <div className="bullseye">
      <div className="panel-label">Bullseye - TCA Proximity</div>
      <svg viewBox="0 0 280 280" className="bullseye__svg">
        <circle cx="140" cy="140" r="110" fill="rgba(255,255,255,0.01)" stroke="rgba(148,163,184,0.1)" />
        {rings.map((ring, index) => (
          <g key={ring}>
            <circle cx="140" cy="140" r={((index + 1) / rings.length) * 110} fill="none" stroke="rgba(148,163,184,0.1)" />
            <text x="252" y={140 - (((index + 1) / rings.length) * 110) + 4} className="bullseye__label">{ring}h</text>
          </g>
        ))}
        <text x="140" y="142" textAnchor="middle" className="bullseye__center">{selectedSatellite?.id || 'SELECT'}</text>
        <text x="140" y="18" textAnchor="middle" className="bullseye__axis">PROGRADE</text>
        <text x="258" y="145" textAnchor="end" className="bullseye__axis">RADIAL</text>
        <text x="140" y="270" textAnchor="middle" className="bullseye__axis">RETROGRADE</text>
        <text x="22" y="145" className="bullseye__axis">ANTI-RAD</text>
        {threats.map((item, index) => {
          const hours = Math.max(0, Math.min(24, item.time_to_tca_min / 60));
          const radius = (hours / 24) * 110;
          const angleMap = { PROGRADE: -90, RADIAL: 0, RETROGRADE: 90, 'ANTI-RAD': 180, 'NORMAL+': 45, 'NORMAL-': 225 };
          const angle = ((angleMap[item.approach_direction] ?? index * 35) * Math.PI) / 180;
          const x = 140 + Math.cos(angle) * radius;
          const y = 140 + Math.sin(angle) * radius;
          const size = item.risk_level === 'CRITICAL' ? 10 : item.risk_level === 'WARNING' ? 6 : 4;
          return <circle key={`${item.satellite_id}-${item.debris_id}`} cx={x} cy={y} r={size} fill={riskColor(item.risk_level)} className={item.risk_level === 'CRITICAL' ? 'bullseye__pulse' : ''} />;
        })}
      </svg>
      {!selectedSatellite ? <div className="bullseye__placeholder">Select a satellite</div> : null}
    </div>
  );
}

function ConjunctionTable({ items, nowTimestamp, onSelect }) {
  return (
    <div className="cdm-table">
      <div className="panel-label">Active Conjunctions</div>
      <div className="cdm-table__head">
        <span>TCA</span><span>SAT</span><span>DEBRIS</span><span>MISS</span><span>REL VEL</span><span>RISK</span><span>ACTION</span>
      </div>
      <div className="cdm-table__body">
        {items.map((item) => (
          <button
            key={`${item.satellite_id}-${item.debris_id}-${item.tca}`}
            type="button"
            className={`cdm-row cdm-row--${item.risk_level.toLowerCase()}`}
            onClick={() => onSelect(item.satellite_id)}
            title={item.maneuver_rationale || item.action_status}
          >
            <span>{item.time_to_tca_min < 120 ? formatCountdown(item.tca, nowTimestamp) : formatIsoTime(item.tca)}</span>
            <span>{item.satellite_id}</span>
            <span>{item.debris_id}</span>
            <span style={{ color: riskColor(item.risk_level) }}>{formatDecimal(item.miss_distance_km, 3)} km</span>
            <span>{formatDecimal(item.relative_velocity_km_s, 2)} km/s</span>
            <span className="cdm-risk"><i style={{ background: riskColor(item.risk_level) }} />{item.risk_level}</span>
            <span>{item.action_status}{item.verification_status ? ` | ${item.verification_status.replace(/_/g, ' ')}` : ''}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

function FleetStatus({ satellites, selectedId, onSelect }) {
  const ordered = useMemo(() => {
    const priority = { CRITICAL: 0, EVADING: 1, RECOVERING: 2, NOMINAL: 3, GRAVEYARD: 4, EOL: 5 };
    return [...satellites].sort((a, b) => {
      const pa = a.active_threat_count > 0 ? 0 : priority[a.status] ?? 4;
      const pb = b.active_threat_count > 0 ? 0 : priority[b.status] ?? 4;
      if (pa !== pb) return pa - pb;
      return a.fuel_pct - b.fuel_pct;
    });
  }, [satellites]);

  return (
    <div className="fleet-status">
      {ordered.map((sat) => (
        <button key={sat.id} type="button" className={`sat-card ${selectedId === sat.id ? 'sat-card--selected' : ''} ${sat.active_threat_count > 0 ? 'sat-card--critical' : ''}`} onClick={() => onSelect(sat.id)}>
          <div className="sat-card__header">
            <div>
              <div className="sat-card__title"><i style={{ background: statusColor(sat.status) }} />{sat.id}</div>
              <div className="sat-card__stage">{sat.maneuver_stage.replace(/_/g, ' ')}</div>
            </div>
            <span>{sat.status}</span>
          </div>
          <div className="sat-card__grid">
            <span>ALT {formatDecimal(sat.alt_km, 1)} km</span><span>INC {formatDecimal(sat.inclination_deg, 1)} deg</span>
            <span>PER {formatDecimal(sat.period_min, 1)} min</span><span>ECC {formatDecimal(sat.eccentricity, 4)}</span>
            <span>RAAN {formatDecimal(sat.raan_deg, 1)} deg</span><span>DRIFT {formatDecimal(sat.drift_km, 2)} km</span>
            <span>SPEED {formatDecimal(sat.speed_km_s, 3)} km/s</span><span>UPTIME {formatDecimal(sat.uptime_pct, 1)}%</span>
            <span>DV LEFT {formatDecimal(sat.available_dv_km_s, 3)} km/s</span><span>SLOT {sat.station_keeping_state}</span>
          </div>
          <div className="sat-card__fuel">
            <div className="sat-card__fuelbar"><div style={{ width: `${sat.fuel_pct}%`, background: fuelTone(sat.fuel_pct) }} /></div>
            <span>FUEL {formatDecimal(sat.fuel_pct, 1)}%</span>
          </div>
          <div className="sat-card__footer">
            <span>MASS {formatDecimal(sat.mass_kg, 1)} kg</span><span>DV USED {formatDecimal(sat.total_dv_km_s, 3)} km/s</span><span>BURNS {sat.burn_count}</span><span>THREATS {sat.active_threat_count}</span><span>{sat.contact_state} | {sat.current_contact_station}</span><span>BLACKOUT ETA {sat.blackout_eta_min == null ? '--' : `${formatDecimal(sat.blackout_eta_min, 1)} min`}</span><span>NEXT {sat.next_burn_time ? formatIsoTime(sat.next_burn_time) : '--'}</span>
          </div>
          <div className="sat-card__explain">{sat.maneuver_rationale || 'This satellite is inside its assigned orbit box and is being continuously monitored by the ACM.'}</div>
        </button>
      ))}
    </div>
  );
}

function SelectedSatelliteDetail({ detail }) {
  if (!detail) {
    return <div className="detail-empty">Select a satellite to inspect the live orbital state, fuel budget, and contact windows.</div>;
  }

  const sat = detail.satellite;
  const fuelSeries = detail.maneuver_history.map((item, index) => ({ x: index * 36, y: 44 - ((item.fuel_remaining_kg / 50) * 44) }));
  const path = fuelSeries.map((point, index) => `${index === 0 ? 'M' : 'L'} ${point.x} ${point.y}`).join(' ');

  return (
    <div className="sat-detail">
      <div className="sat-detail__hero">
        <div>
          <div className="sat-detail__id">{sat.id}</div>
          <div className="sat-detail__orbit">Orbit {formatDecimal(sat.alt_km, 1)} km | {formatDecimal(sat.inclination_deg, 1)} deg inc</div>
          <div className="sat-detail__slot">Assigned slot {formatDecimal(detail.assigned_slot.lat, 1)} deg, {formatDecimal(detail.assigned_slot.lon, 1)} deg</div>
          <div className="sat-detail__slot">Stage {sat.maneuver_stage.replace(/_/g, ' ')} | Contact {detail.contact_state.state}</div>
        </div>
        <div className="sat-detail__status" style={{ color: statusColor(sat.status) }}>{sat.status}</div>
      </div>

      <div className="sat-detail__summary">
        <div className="sat-detail__summary-card">
          <span>Threat posture</span>
          <strong>{detail.active_threats[0]?.risk_level || 'NOMINAL'}</strong>
          <p>{detail.active_threats[0] ? `${formatDecimal(detail.active_threats[0].miss_distance_km, 3)} km miss expected near ${formatIsoTime(detail.active_threats[0].tca)}. Verified post-burn target is ${formatDecimal(detail.active_threats[0].before_after_miss_km?.after, 3)} km.` : 'No active conjunction is currently driving autonomous action for this spacecraft.'}</p>
        </div>
        <div className="sat-detail__summary-card">
          <span>Recovery intent</span>
          <strong>{sat.station_keeping_state}</strong>
          <p>{formatDecimal(detail.station_keeping.drift_km, 2)} km drift relative to a {formatDecimal(detail.station_keeping.limit_km, 1)} km box. The ACM uses recovery burns to bring the satellite back inside its assigned mission slot.</p>
        </div>
        <div className="sat-detail__summary-card">
          <span>Resource posture</span>
          <strong>{formatDecimal(detail.fuel_budget.remaining_kg, 2)} kg fuel</strong>
          <p>{formatDecimal(detail.fuel_budget.available_dv_km_s, 4)} km/s maneuver authority remains, while {formatDecimal(detail.fuel_budget.eol_reserve_dv_km_s, 4)} km/s is protected as end-of-life reserve.</p>
        </div>
        <div className="sat-detail__summary-card">
          <span>Commandability</span>
          <strong>{detail.contact_state.station || 'BLACKOUT'}</strong>
          <p>{detail.contact_state.state === 'BLACKOUT' ? `No ground station currently has line of sight, so only pre-uploaded autonomy can act until contact returns in about ${detail.contact_state.contact_eta_min ?? '--'} minutes.` : `A ground station is currently in view, allowing verified uplink and maneuver supervision. Blackout is expected in about ${detail.contact_state.blackout_eta_min ?? '--'} minutes.`}</p>
        </div>
      </div>

      <div className="sat-detail__columns">
        <div className="detail-block">
          <div className="panel-label">Orbital State Vector</div>
          <div className="detail-grid">
            <span>X: {formatDecimal(detail.state_vector.x, 3)} km</span><span>Vx: {formatDecimal(detail.state_vector.vx, 4)} km/s</span>
            <span>Y: {formatDecimal(detail.state_vector.y, 3)} km</span><span>Vy: {formatDecimal(detail.state_vector.vy, 4)} km/s</span>
            <span>Z: {formatDecimal(detail.state_vector.z, 3)} km</span><span>Vz: {formatDecimal(detail.state_vector.vz, 4)} km/s</span>
            <span>|r|: {formatDecimal(detail.state_vector.radius_km, 2)} km</span><span>|v|: {formatDecimal(detail.state_vector.speed_km_s, 4)} km/s</span>
          </div>
        </div>

        <div className="detail-block">
          <div className="panel-label">Fuel & Mass Budget</div>
          <div className="detail-grid">
            <span>Initial: {formatDecimal(detail.fuel_budget.initial_kg, 2)} kg</span><span>Remaining: {formatDecimal(detail.fuel_budget.remaining_kg, 2)} kg</span>
            <span>Consumed: {formatDecimal(detail.fuel_budget.consumed_kg, 2)} kg</span><span>Wet: {formatDecimal(detail.fuel_budget.wet_mass_kg, 2)} kg</span>
            <span>Total dv: {formatDecimal(detail.fuel_budget.total_dv_km_s, 4)} km/s</span><span>Avail dv: {formatDecimal(detail.fuel_budget.available_dv_km_s, 4)} km/s</span>
            <span>EOL reserve: {formatDecimal(detail.fuel_budget.eol_reserve_dv_km_s, 4)} km/s</span>
          </div>
          <svg viewBox="0 0 180 44" className="detail-spark"><path d={path} fill="none" stroke="#06B6D4" strokeWidth="2" /></svg>
        </div>

        <div className="detail-block">
          <div className="panel-label">Orbital Elements & Mission Meaning</div>
          <div className="detail-grid">
            <span>Inclination: {formatDecimal(sat.inclination_deg, 2)} deg</span><span>How tilted the orbit is relative to Earth.</span>
            <span>RAAN: {formatDecimal(sat.raan_deg, 2)} deg</span><span>Where the orbital plane is oriented around Earth.</span>
            <span>Eccentricity: {formatDecimal(sat.eccentricity, 5)}</span><span>How circular the orbit is. Near zero means almost circular.</span>
            <span>Period: {formatDecimal(sat.period_min, 2)} min</span><span>Time taken to complete one orbit around Earth.</span>
          </div>
        </div>

        <div className="detail-block">
          <div className="panel-label">Station Keeping</div>
          <div className="detail-grid">
            <span>Drift: {formatDecimal(detail.station_keeping.drift_km, 2)} km</span><span>Limit: {formatDecimal(detail.station_keeping.limit_km, 1)} km</span>
            <span>Status: {detail.station_keeping.status}</span><span>Uptime: {formatDecimal(detail.station_keeping.uptime_pct, 1)}%</span>
            <span>Blackout total: {formatDecimal(detail.station_keeping.blackout_elapsed_min, 1)} min</span><span>Last outage: {formatDecimal(detail.station_keeping.last_blackout_duration_min, 1)} min</span>
            <span>RTN slot error</span><span>R {formatDecimal(sat.slot_error_vector_rtn.radial_km, 2)} | T {formatDecimal(sat.slot_error_vector_rtn.transverse_km, 2)} | N {formatDecimal(sat.slot_error_vector_rtn.normal_km, 2)} km</span>
          </div>
        </div>

        <div className="detail-block">
          <div className="panel-label">Live Contact & Queue</div>
          <div className="detail-grid">
            <span>Contact state: {detail.contact_state.state}</span><span>Station: {detail.contact_state.station || 'BLACKOUT'}</span>
            <span>Queued burns: {detail.queued_maneuvers.length}</span><span>Next action: {detail.queued_maneuvers[0]?.burn_id || 'NONE'}</span>
            <span>Queue reason</span><span>{detail.queued_maneuvers[0]?.reason || 'Nominal monitoring'}</span>
            <span>Visibility horizon</span><span>{detail.contact_state.state === 'BLACKOUT' ? `Contact in ${detail.contact_state.contact_eta_min ?? '--'} min` : `Blackout in ${detail.contact_state.blackout_eta_min ?? '--'} min`}</span>
          </div>
        </div>

        <div className="detail-block">
          <div className="panel-label">Queued Maneuvers</div>
          <div className="detail-list">
            {detail.queued_maneuvers.length === 0 ? (
              <div className="detail-list__row">
                <span>No queued burns</span>
                <span>Monitoring</span>
                <span>The ACM is observing but not currently commanding a maneuver.</span>
              </div>
            ) : detail.queued_maneuvers.map((item) => (
              <div key={`${item.burn_id}-${item.burn_time}`} className="detail-list__row detail-list__row--wide">
                <span>{item.burn_id} | {formatIsoTime(item.burn_time)}</span>
                <span>{formatDecimal(item.dv_km_s, 4)} km/s</span>
                <span>{item.reason || item.action_status || 'Autonomous mission action'}{item.outcome_verified ? ' | verified' : ''}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="detail-block">
          <div className="panel-label">Ground Contact Windows</div>
          <div className="detail-list">
            {detail.visibility_windows.map((window) => (
              <div key={`${window.station}-${window.start_iso}`} className="detail-list__row">
                <span>{formatIsoTime(window.start_iso)} - {formatIsoTime(window.end_iso)}</span>
                <span>{window.station}</span>
                <span>{formatDurationMinutes(window.duration_min)}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="detail-block">
          <div className="panel-label">Active Threats</div>
          <div className="detail-list">
            {detail.active_threats.length === 0 ? (
              <div className="detail-list__row">
                <span>No active conjunctions</span>
                <span>NOMINAL</span>
                <span>--</span>
              </div>
            ) : detail.active_threats.map((threat) => (
              <div key={`${threat.debris_id}-${threat.tca}`} className="detail-list__row">
                <span>{threat.debris_id} | {formatIsoTime(threat.tca)}</span>
                <span style={{ color: riskColor(threat.risk_level) }}>{formatDecimal(threat.miss_distance_km, 3)} km</span>
                <span>{threat.action_status} | {threat.approach_direction} | after {formatDecimal(threat.before_after_miss_km?.after, 3)} km</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="detail-block">
        <div className="panel-label">Maneuver History</div>
        <div className="detail-table">
          {detail.maneuver_history.map((item, index) => (
            <div key={`${item.timestamp}-${index}`} className="detail-table__row">
              <span>{index + 1}</span><span>{formatIsoTime(item.timestamp)}</span><span>{item.burn_id}</span>
              <span>{formatDecimal(item.dv_km_s, 4)} km/s</span><span>{formatDecimal(item.fuel_remaining_kg, 2)} kg</span><span>{item.reason || 'Scheduled'} | {item.outcome_verified ? 'verified' : 'pending verification'}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function FuelMatrix({ satellites, stats, metrics, selectedId, onSelect }) {
  const lowest = [...satellites].sort((a, b) => a.fuel_pct - b.fuel_pct)[0];

  return (
    <div className="fuel-matrix">
      <div className="fuel-matrix__grid">
        {satellites.map((sat) => (
          <button key={sat.id} type="button" className={`fuel-cell ${selectedId === sat.id ? 'fuel-cell--selected' : ''}`} style={{ background: fuelTone(sat.fuel_pct) }} onClick={() => onSelect(sat.id)} title={`${sat.id}: ${formatDecimal(sat.fuel_pct, 1)}% (${formatDecimal(sat.fuel_kg, 1)} kg)`}>
            {sat.fuel_pct < 5 ? 'x' : ''}
          </button>
        ))}
      </div>
      <div className="fuel-matrix__stats">
        <span>Fleet avg: {formatDecimal(stats?.avg_fuel_pct || 0, 1)}%</span>
        <span>Lowest: {lowest?.id || '--'} ({formatDecimal(lowest?.fuel_pct || 0, 1)}%)</span>
        <span>EOL: {satellites.filter((sat) => sat.fuel_pct < 5).length}</span>
        <span>Critical: {stats?.n_critical || 0}</span>
        <span>Total dv: {formatDecimal(metrics?.fleet_total_dv_km_s || 0, 3)} km/s</span>
        <span>Efficiency: {formatDecimal(metrics?.efficiency_ratio || 0, 2)} avoided/km/s</span>
      </div>
    </div>
  );
}

function ManeuverTimeline({ snapshot, satellites }) {
  const width = 620;
  const hours = 6;
  const current = snapshot?.timestamp ? new Date(snapshot.timestamp).getTime() : Date.now();
  const satMap = new Map(satellites.map((sat) => [sat.id, sat]));
  const rows = useMemo(() => {
    const ids = new Set();
    for (const log of snapshot?.maneuver_log || []) ids.add(log.satellite_id);
    for (const burn of snapshot?.queued_maneuvers || []) ids.add(burn.satellite_id);
    return [...ids].slice(0, 8);
  }, [snapshot]);

  const toX = (timestamp) => ((new Date(timestamp).getTime() - current) / 3600000 + hours) / (hours * 2) * width;

  return (
    <div className="maneuver-timeline">
      <svg viewBox={`0 0 ${width + 140} ${rows.length * 44 + 60}`} className="maneuver-timeline__svg">
        {Array.from({ length: hours * 2 + 1 }).map((_, index) => {
          const x = (index / (hours * 2)) * width + 120;
          return (
            <g key={index}>
              <line x1={x} y1="20" x2={x} y2={rows.length * 44 + 40} stroke="rgba(148,163,184,0.12)" />
              <text x={x} y="14" textAnchor="middle" className="timeline-text">
                {pad((new Date(current + ((index - hours) * 3600000))).getUTCHours())}:00
              </text>
            </g>
          );
        })}
        <line x1={120 + width / 2} y1="20" x2={120 + width / 2} y2={rows.length * 44 + 40} stroke="#06B6D4" strokeWidth="2" />

        {rows.map((satId, rowIndex) => {
          const y = 48 + rowIndex * 44;
          const sat = satMap.get(satId);
          return (
            <g key={satId}>
              <text x="8" y={y + 4} className="timeline-text timeline-text--label">{satId}</text>
              {sat?.current_contact_station === 'BLACKOUT' ? <rect x="120" y={y - 14} width={width} height="24" fill="rgba(0,0,0,0.18)" /> : null}
              {(snapshot?.maneuver_log || []).filter((log) => log.satellite_id === satId).map((log, index) => {
                const x = 120 + toX(log.timestamp);
                const color = log.burn_id.includes('EVASION') ? '#EF4444' : log.burn_id.includes('RECOVERY') ? '#06B6D4' : '#A78BFA';
                return (
                  <g key={`${satId}-${index}`}>
                    <rect x={x} y={y - 12} width={Math.max(12, log.dv_km_s * 800)} height="16" rx="4" fill={color} />
                    <text x={x + 4} y={y} className="timeline-text timeline-text--block">
                      {log.burn_id.replace('_BURN', '').slice(0, 3)}
                    </text>
                  </g>
                );
              })}
              {(snapshot?.queued_maneuvers || []).filter((item) => item.satellite_id === satId).map((item, index) => {
                const x = 120 + toX(item.burnTime);
                return <rect key={`${satId}-q-${index}`} x={x} y={y - 12} width="18" height="16" rx="4" fill="rgba(245,158,11,0.85)" />;
              })}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function ExplainabilityPanel({ snapshot, selectedSatellite, detail }) {
  const threats = useMemo(
    () => (snapshot?.active_cdm_warnings || []).filter((item) => item.satellite_id === selectedSatellite?.id),
    [snapshot, selectedSatellite],
  );
  const queued = useMemo(
    () => (snapshot?.queued_maneuvers || []).filter((item) => item.satellite_id === selectedSatellite?.id),
    [snapshot, selectedSatellite],
  );
  const primaryThreat = threats[0];

  return (
    <div className="explain-grid">
      <div className="explain-card">
        <h3>Current Autonomy Decision</h3>
        <p>
          {selectedSatellite
            ? `${selectedSatellite.id} is currently ${selectedSatellite.status} with stage ${selectedSatellite.maneuver_stage.replace(/_/g, ' ')}.`
            : 'Select a satellite to inspect the current autonomy decision.'}
        </p>
        <div className="explain-metrics">
          <span>Primary action</span>
          <strong>{primaryThreat?.action_status || 'Nominal monitoring'}</strong>
          <span>Threat geometry</span>
          <strong>
            {primaryThreat
              ? `${formatDecimal(primaryThreat.miss_distance_km, 3)} km miss | ${formatDecimal(primaryThreat.relative_velocity_km_s, 2)} km/s`
              : 'No active conjunction'}
          </strong>
          <span>Approach vector</span>
          <strong>{primaryThreat?.approach_direction || '--'}</strong>
          <span>Plain meaning</span>
          <strong>{primaryThreat ? 'The ACM has identified a debris approach and is either monitoring it or preparing a corrective burn.' : 'No dangerous debris approach is active for this satellite right now.'}</strong>
        </div>
      </div>

      <div className="explain-card">
        <h3>Resource Posture</h3>
        <div className="explain-metrics">
          <span>Fuel remaining</span>
          <strong>{selectedSatellite ? `${formatDecimal(selectedSatellite.fuel_kg, 2)} kg | ${formatDecimal(selectedSatellite.fuel_pct, 1)}%` : '--'}</strong>
          <span>Delta-v available</span>
          <strong>{selectedSatellite ? `${formatDecimal(selectedSatellite.available_dv_km_s, 4)} km/s` : '--'}</strong>
          <span>Reserve protection</span>
          <strong>{selectedSatellite ? `${formatDecimal(selectedSatellite.reserve_dv_km_s, 4)} km/s` : '--'}</strong>
          <span>Current contact</span>
          <strong>{selectedSatellite?.current_contact_station || 'BLACKOUT'}</strong>
          <span>What blackout means</span>
          <strong>No ground station can currently see the spacecraft, so new commands cannot be uplinked until contact returns.</strong>
        </div>
      </div>

      <div className="explain-card">
        <h3>Slot Integrity</h3>
        <div className="explain-metrics">
          <span>Drift from slot</span>
          <strong>{selectedSatellite ? `${formatDecimal(selectedSatellite.drift_km, 3)} km` : '--'}</strong>
          <span>Station-keeping</span>
          <strong>{selectedSatellite?.station_keeping_state || '--'}</strong>
          <span>Uptime</span>
          <strong>{selectedSatellite ? `${formatDecimal(selectedSatellite.uptime_pct, 2)}%` : '--'}</strong>
          <span>Burn queue</span>
          <strong>{queued.length ? `${queued.length} scheduled` : 'No pending burns'}</strong>
          <span>Why slot keeping matters</span>
          <strong>Even after avoiding debris, the satellite must return to its assigned orbital box to preserve constellation uptime.</strong>
        </div>
      </div>

      <div className="explain-card">
        <h3>Audit Trail</h3>
        <div className="explain-metrics">
          <span>Total warnings</span>
          <strong>{snapshot?.stats?.n_cdm_warnings || 0}</strong>
          <span>Critical warnings</span>
          <strong>{snapshot?.stats?.n_critical || 0}</strong>
          <span>Fleet efficiency</span>
          <strong>{formatDecimal(snapshot?.metrics?.fleet_totals?.efficiency_ratio || 0, 2)} avoided/km/s</strong>
          <span>Recent execution</span>
          <strong>{detail?.maneuver_history?.[detail.maneuver_history.length - 1]?.burn_id || 'No burn history yet'}</strong>
          <span>How to read this dashboard</span>
          <strong>Map and globe show live motion, threat tables show risk, and the detail panel explains the physical reason behind each decision.</strong>
        </div>
      </div>
    </div>
  );
}

function SatelliteLedger({ satellites, selectedId, onSelect }) {
  return (
    <div className="ledger-table">
      <div className="ledger-table__head">
        <span>ID</span><span>Status</span><span>Stage</span><span>Alt</span><span>Speed</span><span>Inc</span><span>Ecc</span><span>RAAN</span><span>Fuel</span><span>Mass</span><span>Drift</span><span>Uptime</span><span>DV Used</span><span>DV Left</span><span>Burns</span><span>Last</span><span>Next</span><span>Threats</span><span>Contact</span><span>Why</span>
      </div>
      <div className="ledger-table__body">
        {satellites.map((sat) => (
          <button
            key={sat.id}
            type="button"
            className={`ledger-row ${selectedId === sat.id ? 'ledger-row--selected' : ''}`}
            onClick={() => onSelect(sat.id)}
          >
            <span>{sat.id}</span>
            <span style={{ color: statusColor(sat.status) }}>{sat.status}</span>
            <span>{sat.maneuver_stage.replace(/_/g, ' ')}</span>
            <span>{formatDecimal(sat.alt_km, 1)} km</span>
            <span>{formatDecimal(sat.speed_km_s, 3)} km/s</span>
            <span>{formatDecimal(sat.inclination_deg, 2)} deg</span>
            <span>{formatDecimal(sat.eccentricity, 5)}</span>
            <span>{formatDecimal(sat.raan_deg, 2)} deg</span>
            <span>{formatDecimal(sat.fuel_kg, 2)} kg | {formatDecimal(sat.fuel_pct, 1)}%</span>
            <span>{formatDecimal(sat.mass_kg, 2)} kg</span>
            <span>{formatDecimal(sat.drift_km, 3)} km</span>
            <span>{formatDecimal(sat.uptime_pct, 2)}%</span>
            <span>{formatDecimal(sat.total_dv_km_s, 4)} km/s</span>
            <span>{formatDecimal(sat.available_dv_km_s, 4)} km/s</span>
            <span>{sat.burn_count}</span>
            <span>{formatIsoTime(sat.last_burn_time)}</span>
            <span>{formatIsoTime(sat.next_burn_time)}</span>
            <span>{sat.active_threat_count}</span>
            <span>{sat.contact_state} | {sat.current_contact_station}</span>
            <span>{sat.maneuver_rationale || 'Nominal monitoring'}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

export default function Dashboard() {
  const { data: snapshot, loading, error, refresh, connectionState } = useSnapshotPolling(900);
  const previousSnapshotRef = useRef(null);
  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [playing, setPlaying] = useState(true);
  const [speed, setSpeed] = useState(1);
  const [stepSize, setStepSize] = useState(60);
  const [pathMode, setPathMode] = useState('ALL');
  const [trackWindowMinutes, setTrackWindowMinutes] = useState(90);
  const [collisionFlash, setCollisionFlash] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [presetLoading, setPresetLoading] = useState(false);
  const [benchmarkLoading, setBenchmarkLoading] = useState(false);
  const [benchmarkData, setBenchmarkData] = useState(null);
  const prevCollisions = useRef(0);
  const controlBusyRef = useRef(false);
  const fps = useEstimatedFps();

  useEffect(() => {
    if (snapshot) {
      previousSnapshotRef.current = snapshot;
    }
  }, [snapshot?.timestamp]);

  useEffect(() => {
    if (snapshot?.benchmark_summary?.results?.length) {
      setBenchmarkData(snapshot.benchmark_summary);
    }
  }, [snapshot?.benchmark_summary]);

  useEffect(() => {
    if (!snapshot?.satellites?.length) return;
    if (snapshot.control_state) {
      setPlaying(!snapshot.control_state.paused);
      setSpeed(snapshot.control_state.speed || 1);
    }
    if (!selectedId || !snapshot.satellites.find((sat) => sat.id === selectedId)) {
      const critical = snapshot.active_cdm_warnings?.[0]?.satellite_id;
      setSelectedId(critical || snapshot.satellites[0].id);
    }
  }, [snapshot, selectedId]);

  useEffect(() => {
    if (!selectedId) return;
    apiFetchJson(`/api/satellite/${selectedId}/detail`).then(setDetail).catch(() => setDetail(null));
  }, [selectedId, snapshot?.timestamp]);

  useEffect(() => {
    const collisions = snapshot?.stats?.n_collisions || 0;
    if (collisions > prevCollisions.current) {
      setCollisionFlash(true);
      window.setTimeout(() => setCollisionFlash(false), 2000);
    }
    prevCollisions.current = collisions;
  }, [snapshot?.stats?.n_collisions]);

  const liveClock = useLiveClock(snapshot?.timestamp, playing, speed);
  const displayTimestamp = liveClock?.toISOString?.() || snapshot?.timestamp;
  const selectedSatellite = useMemo(() => snapshot?.satellites?.find((sat) => sat.id === selectedId) || null, [snapshot, selectedId]);

  const liveSatellitePositions = useMemo(() => {
    const positions = new Map();
    for (const satellite of snapshot?.satellites || []) {
      positions.set(
        satellite.id,
        interpolateTrackPoint(snapshot?.ground_tracks?.[satellite.id], displayTimestamp, satellite.lat, satellite.lon),
      );
    }
    return positions;
  }, [snapshot, displayTimestamp]);

  const liveDebrisPositions = useMemo(() => {
    const positions = new Map();
    for (const item of snapshot?.debris_cloud || []) {
      const [debrisId, lat, lon] = item;
      positions.set(
        debrisId,
        interpolateTrackPoint(snapshot?.debris_tracks?.[debrisId], displayTimestamp, lat, lon),
      );
    }
    return positions;
  }, [snapshot, displayTimestamp]);

  const postControl = async (payload) => {
    if (controlBusyRef.current) return;
    controlBusyRef.current = true;
    try {
      await apiFetchJson('/api/simulate/control', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      await refresh();
    } finally {
      controlBusyRef.current = false;
    }
  };

  const onPause = async () => {
    await postControl({ action: 'pause' });
    setPlaying(false);
  };
  const onResume = async () => {
    await postControl({ action: 'resume', speed });
    setPlaying(true);
  };
  const onStep = async () => {
    await postControl({ action: 'step', step_seconds: stepSize * speed });
  };
  const onSpeed = async () => {
    const next = SPEED_OPTIONS[(SPEED_OPTIONS.indexOf(speed) + 1) % SPEED_OPTIONS.length];
    await postControl({ action: 'speed', speed: next });
    setSpeed(next);
  };
  const onResetDemo = async () => {
    if (resetting) return;
    setResetting(true);
    try {
      await apiFetchJson('/api/demo/reset', { method: 'POST' });
      setDetail(null);
      setSelectedId(null);
      setPlaying(true);
      setSpeed(1);
      await refresh();
    } finally {
      setResetting(false);
    }
  };
  const onLoadPreset = async (presetName) => {
    if (presetLoading) return;
    setPresetLoading(true);
    try {
      await apiFetchJson(`/api/demo/preset/${presetName}`, { method: 'POST' });
      setDetail(null);
      setSelectedId(null);
      setPlaying(true);
      await refresh();
    } finally {
      setPresetLoading(false);
    }
  };
  const onRunBenchmark = async () => {
    if (benchmarkLoading) return;
    setBenchmarkLoading(true);
    try {
      const result = await apiFetchJson('/api/metrics/benchmark');
      setBenchmarkData(result);
      await refresh();
    } finally {
      setBenchmarkLoading(false);
    }
  };

  const isInitialLoading = loading && !snapshot;
  const isInitialError = error && !snapshot;
  const isDataReady = !isInitialLoading && !isInitialError;

  return (
    <div className="mission-shell mission-shell--3d">
      <CollisionBanner visible={collisionFlash} />
      
      {/* 3D Background Globe ALWAYS renders */}
      <GlobeMap 
        snapshot={snapshot}
        selectedId={selectedId}
        onSelect={setSelectedId}
        liveSatellitePositions={liveSatellitePositions}
        liveDebrisPositions={liveDebrisPositions}
      />

      {isInitialLoading && (
        <div className="hud-overlay" style={{ pointerEvents: 'auto', backgroundColor: 'rgba(2,7,18,0.7)', alignItems: 'center', justifyContent: 'center' }}>
          <div className="mission-loading">
            <div className="mission-loading__orbit" />
            <div className="mission-loading__copy">
              <strong>ESTABLISHING TELEMETRY LINK...</strong>
              <span>Initializing physics engine</span>
              <span>Loading constellation data</span>
              <span>Building spatial index</span>
            </div>
          </div>
        </div>
      )}

        {isInitialError && (
          <div className="hud-overlay" style={{ pointerEvents: 'auto', backgroundColor: 'rgba(2,7,18,0.7)', alignItems: 'center', justifyContent: 'center' }}>
            <div className="mission-error__card glass-panel">
              <strong>{connectionLabel(connectionState)}</strong>
              <span style={{ marginBottom: '12px', display: 'block' }}>
                Unable to load ACM mission telemetry from port 8000. The official judge path is <code>http://localhost:8000</code>.
              </span>
              <div style={{ display: 'flex', gap: '10px', justifyContent: 'center', flexWrap: 'wrap' }}>
                <button type="button" onClick={() => refresh().catch(() => {})}>Retry Link</button>
                <a
                  href="http://localhost:8000"
                  target="_blank"
                  rel="noreferrer"
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    minHeight: '44px',
                    padding: '0 16px',
                    borderRadius: '14px',
                    textDecoration: 'none',
                    color: 'var(--text)',
                    background: 'rgba(255,255,255,0.06)',
                    border: '1px solid rgba(255,255,255,0.08)',
                  }}
                >
                  Open Official App
                </a>
              </div>
            </div>
          </div>
        )}

      {/* Glassmorphic HUD Overlays */}
      {isDataReady && (
      <div className="hud-overlay">
        <TopBar
          snapshot={snapshot}
          controlState={snapshot?.control_state}
          connectionState={connectionState}
          isPlaying={playing}
          speed={speed}
          stepSize={stepSize}
          resetting={resetting}
          onPause={onPause}
          onResume={onResume}
          onStep={onStep}
          onSpeed={onSpeed}
          onResetDemo={onResetDemo}
        />
      {connectionState === 'backend unavailable' ? (
        <div className="connection-alert connection-alert--backend-unavailable">
          Backend unavailable. Start the ACM service on port 8000 or use Reset Demo once it is back online.
        </div>
      ) : null}

        <OverviewBand snapshot={snapshot} selectedSatellite={selectedSatellite} detail={detail} />

        <div className="hud-side-panels">
          <div className="hud-left">
            <div className="panel-surface glass-panel">
              <PanelHeader
                title="Threat Assessment"
                subtitle="Live conjunctions and highest-risk encounters."
                meta={<span>{snapshot?.stats?.n_critical || 0} critical</span>}
              />
              <ConjunctionTable items={snapshot?.active_cdm_warnings || []} nowTimestamp={displayTimestamp} onSelect={setSelectedId} />
              <BullseyePlot items={snapshot?.active_cdm_warnings || []} selectedSatellite={selectedSatellite} />
            </div>
            
            <div className="panel-surface glass-panel">
               <PanelHeader title="Fleet Status" meta={<span>{snapshot?.satellites?.length || 0} tracked</span>} />
               <FleetStatus satellites={snapshot?.satellites || []} selectedId={selectedId} onSelect={setSelectedId} />
            </div>
          </div>

          <div className="hud-right">
             <div className="panel-surface glass-panel">
              <PanelHeader title="Selected Detail" meta={<span>{selectedSatellite?.id || 'No selection'}</span>} />
              <SelectedSatelliteDetail detail={detail} />
            </div>
            <div className="panel-surface glass-panel">
              <PanelHeader title="Mission Control" subtitle="Demo controls & playback" />
              <MissionControlDeck
                speed={speed}
                stepSize={stepSize}
                pathMode={pathMode}
                trackWindowMinutes={trackWindowMinutes}
                activePreset={snapshot?.scenario?.preset}
                presetLoading={presetLoading}
                benchmarkLoading={benchmarkLoading}
                onSetStepSize={setStepSize}
                onSetPathMode={setPathMode}
                onSetTrackWindow={setTrackWindowMinutes}
                onLoadPreset={onLoadPreset}
                onRunBenchmark={onRunBenchmark}
              />
            </div>
          </div>
        </div>
      </div>
      )}
    </div>
  );
}
