import React from 'react';

const SC = { NOMINAL:'#06B6D4', EVADING:'#EF4444', RECOVERING:'#F59E0B', EOL:'#475569' };
const PRI = { EVADING:0, RECOVERING:1, NOMINAL:2, EOL:3 };

function fuelColor(p) {
  if (p>70) return '#10B981';
  if (p>40) return '#06B6D4';
  if (p>20) return '#F59E0B';
  return '#EF4444';
}

function SatCard({ sat, selected, onSelect }) {
  const col = SC[sat.status]||SC.EOL;
  const fc = fuelColor(sat.fuel_pct);
  const isSel = selected===sat.id;

  return (
    <div onClick={()=>onSelect(sat.id)} style={{
      padding:'8px 10px',
      background: isSel ? 'rgba(15,25,45,0.7)' : 'rgba(10,17,32,0.35)',
      border:`1px solid ${isSel ? col+'30' : sat.status==='EVADING' ? 'rgba(239,68,68,0.12)' : 'rgba(148,163,184,0.04)'}`,
      borderRadius:10,
      cursor:'pointer',
      transition:'all 0.2s',
      opacity: sat.status==='EOL' ? 0.45 : 1,
    }}>
      {/* Header row */}
      <div style={{ display:'flex', alignItems:'center', justifyContent:'space-between', marginBottom:5 }}>
        <div style={{ display:'flex', alignItems:'center', gap:6 }}>
          <div style={{
            width:6, height:6, borderRadius:'50%', background:col, flexShrink:0,
            boxShadow: sat.status==='EVADING' ? `0 0 8px ${col}` : 'none',
            animation: sat.status==='EVADING' ? 'pulse 1.5s infinite' : 'none',
          }} />
          <span style={{ fontSize:10, fontWeight:600, fontFamily:'var(--mono)', color:col }}>
            {sat.id.replace('SAT-Alpha-','A-')}
          </span>
        </div>
        <span style={{ fontSize:7, fontWeight:600, fontFamily:'var(--display)', letterSpacing:'1.5px', color:col+'99', textTransform:'uppercase' }}>
          {sat.status}
        </span>
      </div>

      {/* Fuel bar */}
      <div style={{ display:'flex', alignItems:'center', gap:6, marginBottom:3 }}>
        <div style={{ flex:1, height:3, background:'rgba(148,163,184,0.06)', borderRadius:2, overflow:'hidden' }}>
          <div style={{
            width:`${sat.fuel_pct}%`, height:'100%', borderRadius:2,
            background:`linear-gradient(90deg, ${fc}22, ${fc})`,
            boxShadow: sat.fuel_pct<15 ? `0 0 6px ${fc}` : 'none',
          }} />
        </div>
        <span style={{ fontSize:8, fontFamily:'var(--mono)', color:fc, fontWeight:400, minWidth:28, textAlign:'right' }}>
          {sat.fuel_pct}%
        </span>
      </div>

      {/* Details */}
      <div style={{ display:'flex', gap:10, fontSize:8, fontFamily:'var(--mono)', color:'rgba(148,163,184,0.4)' }}>
        <span>{sat.alt.toFixed(0)}km</span>
        {sat.pending_maneuvers > 0 && (
          <span style={{ color:'var(--amber)' }}>{sat.pending_maneuvers} burn{sat.pending_maneuvers>1?'s':''}</span>
        )}
      </div>
    </div>
  );
}

export default function FleetOverview({ satellites, selectedSat, onSelectSat }) {
  if (!satellites || !satellites.length) return (
    <div className="glass" style={{ width:'100%', height:'100%', display:'flex', alignItems:'center', justifyContent:'center' }}>
      <span style={{ fontSize:10, color:'var(--dim)', fontFamily:'var(--display)', letterSpacing:'2px' }}>NO FLEET DATA</span>
    </div>
  );

  const sorted = [...satellites].sort((a,b) => (PRI[a.status]??2) - (PRI[b.status]??2) || a.fuel_pct - b.fuel_pct);

  return (
    <div className="glass" style={{ width:'100%', height:'100%', display:'flex', flexDirection:'column', overflow:'hidden' }}>
      {/* Header */}
      <div style={{
        padding:'10px 12px 6px', flexShrink:0,
        display:'flex', justifyContent:'space-between', alignItems:'center',
        borderBottom:'1px solid rgba(148,163,184,0.04)',
      }}>
        <span style={{ fontSize:10, fontWeight:700, fontFamily:'var(--display)', color:'rgba(241,245,249,0.2)', letterSpacing:'1.5px' }}>
          FLEET
        </span>
        <span style={{ fontSize:8, fontFamily:'var(--mono)', color:'var(--dim)' }}>
          {satellites.length} SAT
        </span>
      </div>

      {/* Scrollable cards */}
      <div style={{ flex:1, overflow:'auto', padding:'6px 8px', display:'flex', flexDirection:'column', gap:4 }}>
        {sorted.map(sat => (
          <SatCard key={sat.id} sat={sat} selected={selectedSat} onSelect={onSelectSat} />
        ))}
      </div>
    </div>
  );
}
