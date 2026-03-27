import React, { useState, useEffect, useRef } from 'react';

function useCountUp(target, dur = 1500) {
  const [v, setV] = useState(0);
  const prev = useRef(target);
  useEffect(() => {
    const n = typeof target === 'number' ? target : parseFloat(target) || 0;
    const from = prev.current;
    prev.current = n;
    const t0 = performance.now();
    let raf;
    const tick = now => {
      const p = Math.min((now - t0) / dur, 1);
      const ease = 1 - (1 - p) ** 3;
      setV(from + (n - from) * ease);
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [target]);
  return v;
}

function HeroStat({ label, value, color, danger, suffix = '', decimals = 0 }) {
  const animated = useCountUp(typeof value === 'number' ? value : 0);
  const display = decimals > 0 ? animated.toFixed(decimals) : Math.round(animated).toLocaleString();
  return (
    <div style={{ textAlign:'center', padding:'0 14px', minWidth:56 }}>
      <div style={{
        fontSize:9, fontWeight:600, textTransform:'uppercase', letterSpacing:'2px',
        color:'var(--dim)', fontFamily:'var(--display)', marginBottom:3,
      }}>{label}</div>
      <div style={{
        fontSize:20, fontWeight:200, fontFamily:'var(--mono)', color, lineHeight:1,
        textShadow: danger ? `0 0 24px ${color}` : 'none',
        animation: danger ? 'pulse 1.5s infinite' : 'none',
      }}>{display}{suffix}</div>
    </div>
  );
}

export default function StatsPanel({ stats, timestamp }) {
  const [clock, setClock] = useState({ h:'--', m:'--', s:'--', date:'' });

  useEffect(() => {
    if (!timestamp) return;
    const d = new Date(timestamp);
    setClock({
      h: String(d.getUTCHours()).padStart(2,'0'),
      m: String(d.getUTCMinutes()).padStart(2,'0'),
      s: String(d.getUTCSeconds()).padStart(2,'0'),
      date: d.toISOString().slice(0,10),
    });
  }, [timestamp]);

  if (!stats) return null;

  return (
    <div style={{
      display:'flex', alignItems:'center', height:54, padding:'0 20px', flexShrink:0,
      background:'rgba(6,11,22,0.92)', backdropFilter:'blur(16px)',
      borderBottom:'1px solid transparent',
      backgroundImage:'linear-gradient(rgba(6,11,22,0.92), rgba(6,11,22,0.92)), linear-gradient(90deg, transparent 10%, rgba(6,182,212,0.12) 50%, transparent 90%)',
      backgroundOrigin:'border-box', backgroundClip:'padding-box, border-box',
    }}>
      {/* Brand */}
      <div style={{ marginRight:24, display:'flex', alignItems:'center', gap:10 }}>
        <span style={{ fontSize:22, fontWeight:800, letterSpacing:'6px', fontFamily:'var(--display)', color:'var(--white)' }}>ACM</span>
        <div style={{ display:'flex', flexDirection:'column' }}>
          <span style={{ fontSize:7, letterSpacing:'2.5px', color:'var(--dim)', fontFamily:'var(--display)', fontWeight:500, textTransform:'uppercase' }}>
            Autonomous Constellation Manager
          </span>
          <span style={{ fontSize:6.5, letterSpacing:'1.5px', color:'var(--ghost)', fontFamily:'var(--display)' }}>
            NSH 2026 &middot; IIT DELHI &middot; ISRO
          </span>
        </div>
      </div>

      {/* Sep */}
      <div style={{ width:1, height:26, background:'var(--panel-border)', marginRight:18 }} />

      {/* Clock */}
      <div style={{ display:'flex', alignItems:'baseline', gap:1, marginRight:6 }}>
        {[clock.h, ':', clock.m, ':', clock.s].map((seg, i) =>
          seg === ':' ?
            <span key={i} style={{ fontSize:18, color:'var(--dim)', fontFamily:'var(--mono)', animation:'pulse 1s infinite', fontWeight:200 }}>:</span> :
            <span key={i} style={{ fontSize:26, fontWeight:200, fontFamily:'var(--mono)', color: i===4 ? 'var(--cyan)' : 'var(--white)', letterSpacing:'2px' }}>{seg}</span>
        )}
      </div>
      <div style={{ display:'flex', flexDirection:'column', marginRight:20 }}>
        <span style={{ fontSize:7.5, color:'var(--dim)', fontFamily:'var(--mono)', letterSpacing:'1px' }}>UTC</span>
        <span style={{ fontSize:7, color:'var(--ghost)', fontFamily:'var(--mono)' }}>{clock.date}</span>
      </div>

      <div style={{ flex:1 }} />

      {/* Stats */}
      <HeroStat label="Fleet" value={stats.n_satellites} color="var(--cyan)" />
      <HeroStat label="Debris" value={stats.n_debris} color="var(--gray)" />
      <HeroStat label="CDMs" value={stats.n_cdm_warnings} color={stats.n_cdm_warnings > 0 ? 'var(--amber)' : 'var(--dim)'} />
      <HeroStat label="Critical" value={stats.n_critical} color={stats.n_critical > 0 ? 'var(--red)' : 'var(--green)'} danger={stats.n_critical > 0} />
      <HeroStat label="Impacts" value={stats.n_collisions} color={stats.n_collisions > 0 ? 'var(--red)' : 'var(--green)'} />
      <HeroStat label="Burns" value={stats.n_maneuvers_executed} color="var(--cyan)" />
      <HeroStat label="Fuel" value={stats.avg_fuel_pct} color={stats.avg_fuel_pct < 20 ? 'var(--red)' : stats.avg_fuel_pct < 50 ? 'var(--amber)' : 'var(--green)'} suffix="%" decimals={1} />

      {/* Beacon */}
      <div style={{ marginLeft:18, paddingLeft:18, borderLeft:'1px solid var(--panel-border)', display:'flex', alignItems:'center', gap:8 }}>
        <div style={{
          width:7, height:7, borderRadius:'50%',
          background: stats.n_critical > 0 ? 'var(--red)' : 'var(--green)',
          boxShadow: stats.n_critical > 0 ? '0 0 12px var(--red-glow)' : '0 0 12px rgba(16,185,129,0.3)',
          animation:'pulse 2s infinite',
        }} />
        <span style={{
          fontSize:9, fontWeight:700, letterSpacing:'2px', fontFamily:'var(--display)', textTransform:'uppercase',
          color: stats.n_critical > 0 ? 'var(--red)' : 'var(--green)',
        }}>
          {stats.n_critical > 0 ? 'ALERT' : 'NOMINAL'}
        </span>
      </div>
    </div>
  );
}
