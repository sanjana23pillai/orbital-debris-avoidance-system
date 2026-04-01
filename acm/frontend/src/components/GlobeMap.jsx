import React, { useCallback, useEffect, useMemo, useRef } from 'react';
import Globe from 'react-globe.gl';
import * as THREE from 'three';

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

function makeGlowSprite(color, radius) {
  const canvas = document.createElement('canvas');
  const size = 64;
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');

  const gradient = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  gradient.addColorStop(0, color);
  gradient.addColorStop(0.3, color);
  gradient.addColorStop(0.65, `${color}55`);
  gradient.addColorStop(1, 'transparent');
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, size, size);

  const texture = new THREE.CanvasTexture(canvas);
  const material = new THREE.SpriteMaterial({
    map: texture,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
  const sprite = new THREE.Sprite(material);
  sprite.scale.set(radius, radius, 1);
  return sprite;
}

function trackPointWindow(points, minutes, kind) {
  const count = Math.max(2, Math.floor(minutes / 5) + 1);
  if (!Array.isArray(points) || points.length === 0) return [];
  return kind === 'history' ? points.slice(-count) : points.slice(0, count);
}

export default function GlobeMap({
  snapshot,
  selectedId,
  onSelect,
  liveSatellitePositions,
  liveDebrisPositions,
}) {
  const globeRef = useRef(null);

  useEffect(() => {
    const globe = globeRef.current;
    if (!globe) return undefined;

    const timer = window.setTimeout(() => {
      try {
        const controls = globe.controls();
        controls.autoRotate = true;
        controls.autoRotateSpeed = 0.35;
        controls.enableDamping = true;
        controls.dampingFactor = 0.12;
        controls.minDistance = 150;
        controls.maxDistance = 600;
      } catch (error) {
        // Globe controls may not be ready on the first tick.
      }

      try {
        globe.pointOfView({ altitude: 2.5 });
        const material = globe.globeMaterial();
        if (material) {
          material.color = new THREE.Color('#07111f');
          material.emissive = new THREE.Color('#123b61');
          material.emissiveIntensity = 0.72;
          material.shininess = 0.55;
        }

        const scene = globe.scene();
        if (scene) {
          scene.background = new THREE.Color('#020712');
          const ambient = new THREE.AmbientLight(0x334466, 0.6);
          const directional = new THREE.DirectionalLight(0xffffff, 0.75);
          directional.position.set(5, 3, 5);
          scene.add(ambient);
          scene.add(directional);
        }
      } catch (error) {
        // Scene or material may not be ready yet.
      }
    }, 500);

    return () => window.clearTimeout(timer);
  }, []);

  const satPoints = useMemo(() => {
    if (!snapshot?.satellites) return [];
    return snapshot.satellites.map((satellite) => {
      const position = liveSatellitePositions?.get(satellite.id) || satellite;
      const isCritical = satellite.active_threat_count > 0;
      const isSelected = satellite.id === selectedId;
      return {
        id: satellite.id,
        lat: position.lat,
        lng: position.lon,
        alt: 0.02 + (satellite.alt_km / 6371) * 0.08,
        color: isSelected
          ? '#FFFFFF'
          : isCritical
            ? RISK_COLORS.CRITICAL
            : STATUS_COLORS[satellite.status] || STATUS_COLORS.NOMINAL,
        radius: isSelected ? 6 : isCritical ? 4.5 : 3,
        label: `${satellite.id} | ${satellite.status} | ${(satellite.alt_km || 0).toFixed(0)} km`,
      };
    });
  }, [snapshot?.satellites, liveSatellitePositions, selectedId]);

  const debrisPoints = useMemo(() => {
    if (!snapshot?.debris_cloud) return [];
    return snapshot.debris_cloud
      .filter((_, index) => index % 5 === 0)
      .map((item) => {
        const [id, lat, lon] = item;
        const position = liveDebrisPositions?.get(id) || { lat, lon };
        const isCritical = (snapshot.active_cdm_warnings || []).some(
          (warning) => warning.debris_id === id && warning.risk_level === 'CRITICAL',
        );
        const isTracked = Boolean(snapshot.debris_tracks?.[id]);
        return {
          id,
          lat: position.lat,
          lng: position.lon,
          alt: 0.01,
          color: isCritical
            ? RISK_COLORS.CRITICAL
            : isTracked
              ? '#F59E0B'
              : 'rgba(148,163,184,0.35)',
          radius: isCritical ? 2 : isTracked ? 1.2 : 0.6,
        };
      });
  }, [snapshot?.active_cdm_warnings, snapshot?.debris_cloud, snapshot?.debris_tracks, liveDebrisPositions]);

  const stationLabels = useMemo(() => {
    if (!snapshot?.ground_stations) return [];
    return snapshot.ground_stations.map((station) => ({
      id: station.name,
      lat: station.lat,
      lng: station.lon,
      alt: 0.005,
      name: station.name
        .toUpperCase()
        .replace(' SAT STATION', '')
        .replace(' GROUND NODE', '')
        .replace(/_/g, ' '),
    }));
  }, [snapshot?.ground_stations]);

  const stationRings = useMemo(() => {
    if (!snapshot?.ground_stations) return [];
    return snapshot.ground_stations.map((station) => ({
      lat: station.lat,
      lng: station.lon,
      maxR: Math.max(4, 18 - Math.min(station.min_elev_deg || 5, 15) * 0.35),
      propagationSpeed: 2,
      repeatPeriod: 1200,
      color: () => 'rgba(6, 182, 212, 0.3)',
      altitude: 0.001,
    }));
  }, [snapshot?.ground_stations]);

  const trajectoryArcs = useMemo(() => {
    if (!snapshot?.ground_tracks || !snapshot?.satellites) return [];
    const arcs = [];

    for (const satellite of snapshot.satellites) {
      const tracks = snapshot.ground_tracks[satellite.id];
      if (!tracks) continue;
      const isSelected = satellite.id === selectedId;
      if (!isSelected && snapshot.satellites.length > 6) continue;

      const history = trackPointWindow(tracks.history, 90, 'history');
      const predicted = trackPointWindow(tracks.predicted, 90, 'predicted');
      const baseColor = STATUS_COLORS[satellite.status] || STATUS_COLORS.NOMINAL;

      if (history.length >= 2) {
        for (let index = 1; index < history.length; index += 1) {
          arcs.push({
            startLat: history[index - 1].lat,
            startLng: history[index - 1].lon,
            endLat: history[index].lat,
            endLng: history[index].lon,
            color: isSelected ? baseColor : `${baseColor}55`,
            stroke: isSelected ? 1.8 : 0.7,
            altitude: 0.004,
          });
        }
      }

      if (predicted.length >= 2) {
        for (let index = 1; index < predicted.length; index += 1) {
          arcs.push({
            startLat: predicted[index - 1].lat,
            startLng: predicted[index - 1].lon,
            endLat: predicted[index].lat,
            endLng: predicted[index].lon,
            color: isSelected ? `${baseColor}88` : `${baseColor}28`,
            stroke: isSelected ? 1.2 : 0.5,
            dashLength: 0.4,
            dashGap: 0.2,
            altitude: 0.004,
          });
        }
      }
    }

    return arcs;
  }, [snapshot?.ground_tracks, snapshot?.satellites, selectedId]);

  const threatArcs = useMemo(() => {
    if (!snapshot?.active_cdm_warnings) return [];
    return (snapshot.active_cdm_warnings || [])
      .filter((warning) => warning.risk_level === 'CRITICAL' || warning.risk_level === 'WARNING')
      .map((warning) => {
        const satellite = (snapshot.satellites || []).find((item) => item.id === warning.satellite_id);
        const debris = (snapshot.debris_cloud || []).find((item) => item[0] === warning.debris_id);
        if (!satellite || !debris) return null;

        const satPosition = liveSatellitePositions?.get(satellite.id) || satellite;
        const debrisPosition = liveDebrisPositions?.get(debris[0]) || { lat: debris[1], lon: debris[2] };
        const isCritical = warning.risk_level === 'CRITICAL';

        return {
          startLat: satPosition.lat,
          startLng: satPosition.lon,
          endLat: debrisPosition.lat,
          endLng: debrisPosition.lon,
          color: isCritical ? ['#EF4444', '#EF444466'] : ['#F59E0B', '#F59E0B44'],
          stroke: isCritical ? 2.5 : 1.5,
          dashLength: 0.5,
          dashGap: 0.25,
          dashAnimateTime: 800,
          altitude: 0.12,
          label: `Threat ${warning.satellite_id} -> ${warning.debris_id}: ${(warning.miss_distance_km || 0).toFixed(3)} km`,
        };
      })
      .filter(Boolean);
  }, [snapshot?.active_cdm_warnings, snapshot?.debris_cloud, snapshot?.satellites, liveDebrisPositions, liveSatellitePositions]);

  const satThreeObject = useCallback((point) => makeGlowSprite(point.color, point.radius), []);

  const debrisThreeObject = useCallback((point) => {
    const geometry = new THREE.SphereGeometry(0.25, 6, 6);
    const material = new THREE.MeshBasicMaterial({
      color: new THREE.Color(point.color || '#94a3b8'),
      transparent: true,
      opacity: 0.55,
    });
    return new THREE.Mesh(geometry, material);
  }, []);

  const stationLabelElement = useCallback((station) => {
    const element = document.createElement('div');
    element.style.cssText = `
      font-family: Aptos, "Segoe UI Variable", "Segoe UI", sans-serif;
      font-size: 9px;
      letter-spacing: 0.16em;
      text-transform: uppercase;
      color: #06b6d4;
      text-shadow: 0 0 8px rgba(6,182,212,0.6);
      padding: 2px 6px;
      background: rgba(4,9,18,0.75);
      border: 1px solid rgba(6,182,212,0.25);
      border-radius: 4px;
      pointer-events: none;
      white-space: nowrap;
    `;
    element.textContent = `GS ${station.name}`;
    return element;
  }, []);

  const allArcs = useMemo(() => [...trajectoryArcs, ...threatArcs], [trajectoryArcs, threatArcs]);

  return (
    <div className="globe-container">
      <Globe
        ref={globeRef}
        backgroundImageUrl=""
        showAtmosphere
        atmosphereColor="#06b6d4"
        atmosphereAltitude={0.18}
        animateIn
        objectsData={satPoints}
        objectLat="lat"
        objectLng="lng"
        objectAltitude="alt"
        objectThreeObject={satThreeObject}
        objectLabel="label"
        onObjectClick={(point) => onSelect?.(point.id)}
        customLayerData={debrisPoints}
        customThreeObject={debrisThreeObject}
        customThreeObjectUpdate={(object, point) => {
          if (object.material) {
            object.material.color.set(point.color || '#94a3b8');
          }
        }}
        htmlElementsData={stationLabels}
        htmlLat="lat"
        htmlLng="lng"
        htmlAltitude="alt"
        htmlElement={stationLabelElement}
        arcsData={allArcs}
        arcStartLat="startLat"
        arcStartLng="startLng"
        arcEndLat="endLat"
        arcEndLng="endLng"
        arcColor="color"
        arcStroke="stroke"
        arcDashLength="dashLength"
        arcDashGap="dashGap"
        arcDashAnimateTime="dashAnimateTime"
        arcAltitude="altitude"
        arcLabel="label"
        ringsData={stationRings}
        ringLat="lat"
        ringLng="lng"
        ringMaxRadius="maxR"
        ringPropagationSpeed="propagationSpeed"
        ringRepeatPeriod="repeatPeriod"
        ringColor="color"
        ringAltitude="altitude"
      />
    </div>
  );
}
