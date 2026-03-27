import React, { useRef, useEffect, useMemo, useCallback } from 'react';

/* ═══ SIMPLIFIED WORLD COASTLINES (lon, lat polylines) ═══ */
const C = [
  // North America
  [[-130,50],[-125,50],[-124,48],[-123,46],[-122,42],[-120,38],[-118,34],[-117,33],[-115,32],[-110,31],[-105,29],[-100,28],[-97,26],[-97,28],[-95,29],[-91,30],[-88,30],[-85,30],[-83,29],[-82,25],[-80,25],[-82,27],[-84,30],[-88,30],[-91,30],[-95,30],[-100,30],[-105,32],[-110,32],[-115,32],[-117,33],[-120,35],[-122,37],[-124,40],[-124,43],[-125,48],[-130,50]],
  [[-82,25],[-80,25],[-81,31],[-77,35],[-76,37],[-74,40],[-71,42],[-70,43],[-67,45],[-66,44],[-64,47],[-60,47],[-56,50],[-55,52],[-60,54],[-64,58],[-68,60],[-75,62],[-80,64],[-87,66],[-94,70],[-100,72],[-115,75],[-130,72],[-140,70],[-150,71],[-163,64],[-168,66],[-170,65],[-168,72],[-155,72],[-148,70],[-140,70],[-130,55],[-130,50]],
  // Central America
  [[-117,33],[-110,31],[-105,22],[-100,19],[-96,17],[-92,16],[-88,15],[-84,14],[-82,10],[-80,9],[-77,8]],
  // South America
  [[-77,8],[-75,5],[-72,4],[-67,2],[-60,0],[-52,-2],[-48,-2],[-42,-3],[-38,-5],[-35,-8],[-35,-12],[-38,-15],[-40,-18],[-42,-23],[-46,-24],[-48,-28],[-51,-30],[-53,-33],[-56,-36],[-60,-38],[-64,-40],[-67,-43],[-68,-47],[-70,-52],[-74,-50],[-75,-47],[-74,-43],[-72,-38],[-72,-33],[-71,-28],[-70,-20],[-75,-14],[-76,-10],[-78,-5],[-80,0],[-78,4],[-77,8]],
  // Europe
  [[-10,36],[-6,36],[-2,36],[1,38],[3,43],[0,44],[-3,44],[-8,44],[-9,43],[-8,48],[-5,48],[-3,49],[0,50],[2,51],[5,53],[8,54],[10,55],[12,56],[12,58],[15,59],[20,60],[25,60],[28,60]],
  // Scandinavia
  [[5,62],[8,64],[12,66],[15,69],[18,70],[22,70],[28,71],[30,70],[28,68],[25,65],[22,62],[20,60]],
  // UK
  [[-6,50],[-4,53],[-3,56],[-5,58],[-3,58],[-1,57],[1,52],[0,51],[-4,50],[-6,50]],
  // Africa
  [[-17,15],[-17,21],[-14,24],[-10,30],[-5,34],[0,36],[5,37],[10,37],[11,34],[15,32],[22,32],[28,32],[32,31],[35,30],[40,22],[44,12],[48,8],[50,5],[42,0],[38,-6],[35,-12],[33,-17],[35,-22],[35,-27],[32,-30],[28,-34],[22,-34],[18,-34],[15,-28],[12,-18],[10,-6],[6,4],[2,6],[-5,5],[-10,6],[-15,10],[-17,15]],
  // Middle East + Arabia
  [[35,30],[38,36],[40,38],[44,38],[48,38],[52,37],[56,36],[58,28],[56,25],[52,23],[48,24],[44,28],[38,28],[35,30]],
  // India
  [[68,24],[72,20],[74,16],[76,12],[78,8],[80,10],[82,14],[86,22],[88,22],[92,20]],
  // East Asia
  [[92,20],[96,18],[100,14],[104,10],[108,16],[112,20],[116,22],[120,28],[122,32],[126,34],[130,36],[132,38],[130,42],[135,42],[138,38],[140,36],[140,42],[142,46],[146,46]],
  // Indonesia
  [[96,6],[100,2],[106,-2],[110,-7],[115,-8],[120,-9],[126,-8],[130,-4],[136,-4],[140,-8]],
  // Australia
  [[115,-35],[118,-34],[122,-33],[128,-30],[132,-32],[136,-35],[140,-38],[146,-39],[150,-35],[153,-28],[148,-20],[144,-14],[140,-12],[134,-12],[128,-16],[120,-18],[115,-22],[114,-28],[115,-35]],
  // Russia/Siberia
  [[28,60],[35,57],[42,55],[50,53],[58,54],[65,56],[72,58],[80,62],[88,60],[95,58],[105,52],[112,48],[120,50],[128,53],[135,55],[142,50],[148,53],[155,58],[162,60],[170,64],[180,66]],
  // Japan
  [[130,31],[133,34],[136,35],[139,37],[140,40],[142,43],[145,44]],
  // NZ
  [[170,-35],[174,-38],[178,-42],[176,-44],[172,-42],[170,-35]],
  // Alaska
  [[-168,66],[-160,62],[-152,58],[-148,60],[-142,60],[-136,57],[-132,55],[-130,55]],
];

const GS = [
  { n:'ISTRAC Bengaluru', la:13.03, lo:77.52 },
  { n:'Svalbard', la:78.23, lo:15.41 },
  { n:'Goldstone', la:35.43, lo:-116.89 },
  { n:'Punta Arenas', la:-53.15, lo:-70.92 },
  { n:'IIT Delhi', la:28.55, lo:77.19 },
  { n:'McMurdo', la:-77.85, lo:166.67 },
];

const SC = { NOMINAL:'#06B6D4', EVADING:'#EF4444', RECOVERING:'#F59E0B', EOL:'#475569' };

export default function GroundTrackMap({ satellites, debris, cdmWarnings, selectedSat, onSelectSat }) {
  const cvs = useRef(null);
  const oc = useRef(null); // offscreen debris
  const debrisVer = useRef(0);
  const raf = useRef(null);
  const hover = useRef(null);

  const dSample = useMemo(() => {
    if (!debris) return [];
    const step = Math.max(1, Math.floor(debris.length / 3500));
    return debris.filter((_,i) => i % step === 0);
  }, [debris]);

  const cdmSet = useMemo(() => new Set((cdmWarnings||[]).map(c=>c.satellite_id)), [cdmWarnings]);

  // Pre-render debris
  useEffect(() => {
    if (!dSample.length || !cvs.current) return;
    const par = cvs.current.parentElement.getBoundingClientRect();
    const dpr = devicePixelRatio || 1;
    const w = par.width, h = par.height;
    let c = oc.current;
    if (!c) { c = document.createElement('canvas'); oc.current = c; }
    c.width = w*dpr; c.height = h*dpr;
    const ctx = c.getContext('2d');
    ctx.setTransform(dpr,0,0,dpr,0,0);
    ctx.clearRect(0,0,w,h);
    const X = lo => ((lo+180)/360)*w;
    const Y = la => ((90-la)/180)*h;
    ctx.fillStyle = 'rgba(148,163,184,0.14)';
    dSample.forEach(d => { ctx.fillRect(X(d[1])-0.4, Y(d[0])-0.4, 0.8, 0.8); });
    debrisVer.current++;
  }, [dSample]);

  const draw = useCallback(t => {
    const el = cvs.current;
    if (!el) return;
    const par = el.parentElement.getBoundingClientRect();
    const dpr = devicePixelRatio || 1;
    const w = par.width, h = par.height;
    if (el.width !== ~~(w*dpr)) { el.width = w*dpr; el.style.width = w+'px'; }
    if (el.height !== ~~(h*dpr)) { el.height = h*dpr; el.style.height = h+'px'; }
    const ctx = el.getContext('2d');
    ctx.setTransform(dpr,0,0,dpr,0,0);

    const X = lo => ((lo+180)/360)*w;
    const Y = la => ((90-la)/180)*h;

    // BG
    ctx.fillStyle = '#030712';
    ctx.fillRect(0,0,w,h);

    // Atmospheric glow
    const atm = ctx.createRadialGradient(w*0.35,h*0.45,0,w/2,h/2,w*0.65);
    atm.addColorStop(0,'rgba(6,80,130,0.012)');
    atm.addColorStop(1,'transparent');
    ctx.fillStyle = atm;
    ctx.fillRect(0,0,w,h);

    // Grid
    ctx.strokeStyle = 'rgba(148,163,184,0.025)';
    ctx.lineWidth = 0.5;
    for (let la=-60;la<=60;la+=30) { ctx.beginPath(); ctx.moveTo(0,Y(la)); ctx.lineTo(w,Y(la)); ctx.stroke(); }
    for (let lo=-150;lo<=150;lo+=30) { ctx.beginPath(); ctx.moveTo(X(lo),0); ctx.lineTo(X(lo),h); ctx.stroke(); }

    // Equator accent
    const eq = ctx.createLinearGradient(0,Y(0)-12,0,Y(0)+12);
    eq.addColorStop(0,'transparent'); eq.addColorStop(0.5,'rgba(6,182,212,0.015)'); eq.addColorStop(1,'transparent');
    ctx.fillStyle = eq;
    ctx.fillRect(0,Y(0)-12,w,24);

    // Landmasses (fill + stroke)
    C.forEach(seg => {
      if (seg.length < 3) return;
      // Check for date-line wraps
      let hasWrap = false;
      for (let i=1;i<seg.length;i++) if (Math.abs(seg[i][0]-seg[i-1][0])>180) { hasWrap=true; break; }

      if (!hasWrap) {
        ctx.beginPath();
        ctx.moveTo(X(seg[0][0]),Y(seg[0][1]));
        for (let i=1;i<seg.length;i++) ctx.lineTo(X(seg[i][0]),Y(seg[i][1]));
        ctx.closePath();
        ctx.fillStyle = 'rgba(30,41,59,0.25)';
        ctx.fill();
      }

      // Coastline stroke
      ctx.beginPath();
      ctx.moveTo(X(seg[0][0]),Y(seg[0][1]));
      for (let i=1;i<seg.length;i++) {
        if (Math.abs(seg[i][0]-seg[i-1][0])>180) ctx.moveTo(X(seg[i][0]),Y(seg[i][1]));
        else ctx.lineTo(X(seg[i][0]),Y(seg[i][1]));
      }
      ctx.strokeStyle = 'rgba(148,163,184,0.12)';
      ctx.lineWidth = 0.7;
      ctx.stroke();
    });

    // Debris
    if (oc.current) ctx.drawImage(oc.current,0,0,w,h);

    // Ground stations
    const gp = 0.5 + 0.3*Math.sin(t/1600);
    GS.forEach(gs => {
      const x=X(gs.lo), y=Y(gs.la);
      // Range circle
      ctx.beginPath(); ctx.arc(x,y,16,0,Math.PI*2);
      ctx.fillStyle = `rgba(6,182,212,${gp*0.025})`;
      ctx.fill();
      // Diamond
      ctx.save(); ctx.translate(x,y); ctx.rotate(Math.PI/4);
      ctx.fillStyle = `rgba(6,182,212,${0.35+gp*0.2})`;
      ctx.fillRect(-2.5,-2.5,5,5);
      ctx.restore();
      // Label
      ctx.font = '300 7px Inter,sans-serif';
      ctx.fillStyle = 'rgba(148,163,184,0.25)';
      ctx.fillText(gs.n, x+7, y+2);
    });

    // Satellites
    if (satellites) {
      satellites.forEach(sat => {
        const x=X(sat.lon), y=Y(sat.lat);
        const col = SC[sat.status]||SC.EOL;
        const isSel = selectedSat===sat.id;
        const hasCdm = cdmSet.has(sat.id);

        // CDM halo
        if (hasCdm) {
          const a = 0.1+0.1*Math.sin(t/300);
          ctx.beginPath(); ctx.arc(x,y,18,0,Math.PI*2);
          ctx.fillStyle = `rgba(239,68,68,${a})`;
          ctx.fill();
        }

        // Selection ring + crosshair
        if (isSel) {
          const r = 11+1.5*Math.sin(t/400);
          ctx.beginPath(); ctx.arc(x,y,r,0,Math.PI*2);
          ctx.strokeStyle = col+'30'; ctx.lineWidth=1.5; ctx.stroke();
          ctx.strokeStyle = col+'12'; ctx.lineWidth=0.5;
          ctx.beginPath();
          ctx.moveTo(x-26,y); ctx.lineTo(x-8,y);
          ctx.moveTo(x+8,y); ctx.lineTo(x+26,y);
          ctx.moveTo(x,y-26); ctx.lineTo(x,y-8);
          ctx.moveTo(x,y+8); ctx.lineTo(x,y+26);
          ctx.stroke();
        }

        // Dot
        ctx.shadowColor = col; ctx.shadowBlur = isSel?18:7;
        ctx.beginPath(); ctx.arc(x,y,isSel?4.5:2.5,0,Math.PI*2);
        ctx.fillStyle = col; ctx.fill();
        ctx.shadowBlur = 0;

        // Selected info
        if (isSel) {
          ctx.font = '600 11px Outfit,sans-serif';
          ctx.fillStyle = col;
          ctx.fillText(sat.id, x+16, y-6);
          ctx.font = '300 9px JetBrains Mono,monospace';
          ctx.fillStyle = '#94A3B8';
          ctx.fillText(`ALT ${sat.alt.toFixed(0)}km · FUEL ${sat.fuel_pct}% · ${sat.status}`, x+16, y+7);
        }
      });
    }

    // Hover tooltip
    const hv = hover.current;
    if (hv && !hv.sat?.id?.startsWith?.(selectedSat)) {
      const s = hv.sat;
      if (s) {
        const tx=hv.mx+16, ty=hv.my-8;
        ctx.fillStyle = 'rgba(10,17,32,0.92)';
        ctx.strokeStyle = 'rgba(148,163,184,0.12)';
        ctx.lineWidth = 1;
        ctx.beginPath(); ctx.roundRect(tx,ty-12,170,40,8); ctx.fill(); ctx.stroke();
        ctx.font = '600 10px Outfit,sans-serif';
        ctx.fillStyle = SC[s.status]||'#94A3B8';
        ctx.fillText(s.id, tx+10, ty+2);
        ctx.font = '300 9px JetBrains Mono,monospace';
        ctx.fillStyle = '#94A3B8';
        ctx.fillText(`${s.alt.toFixed(1)}km  ${s.fuel_pct}% fuel  ${s.status}`, tx+10, ty+16);
      }
    }

    // Title
    ctx.font = '700 10px Outfit,sans-serif';
    ctx.fillStyle = 'rgba(241,245,249,0.2)';
    ctx.letterSpacing = '2px';
    ctx.fillText('GROUND TRACK', 14, 20);

    // Lat/Lon at cursor
    if (hover.current?.mx) {
      const la = 90 - (hover.current.my/h)*180;
      const lo = (hover.current.mx/w)*360 - 180;
      ctx.font = '300 8px JetBrains Mono,monospace';
      ctx.fillStyle = 'rgba(148,163,184,0.2)';
      ctx.fillText(`${la.toFixed(1)}° ${lo.toFixed(1)}°`, 14, h-12);
    }

    // Count
    ctx.textAlign = 'right';
    ctx.font = '300 8px JetBrains Mono,monospace';
    ctx.fillStyle = 'rgba(148,163,184,0.2)';
    ctx.fillText(`${satellites?.length||0} SAT · ${(debris?.length||0).toLocaleString()} OBJ`, w-14, h-12);
    ctx.textAlign = 'left';

    raf.current = requestAnimationFrame(draw);
  }, [satellites, selectedSat, cdmSet]);

  useEffect(() => {
    raf.current = requestAnimationFrame(draw);
    return () => { if (raf.current) cancelAnimationFrame(raf.current); };
  }, [draw]);

  const onClick = useCallback(e => {
    if (!satellites||!onSelectSat) return;
    const r=e.target.getBoundingClientRect();
    const mx=e.clientX-r.left, my=e.clientY-r.top, w=r.width, h=r.height;
    let best=null, bd=24;
    satellites.forEach(s => {
      const d = Math.hypot(mx-((s.lon+180)/360)*w, my-((90-s.lat)/180)*h);
      if (d<bd) { best=s.id; bd=d; }
    });
    onSelectSat(best);
  }, [satellites, onSelectSat]);

  const onMove = useCallback(e => {
    if (!satellites) return;
    const r=e.target.getBoundingClientRect();
    const mx=e.clientX-r.left, my=e.clientY-r.top, w=r.width, h=r.height;
    let found=null;
    satellites.forEach(s => {
      if (Math.hypot(mx-((s.lon+180)/360)*w, my-((90-s.lat)/180)*h)<16) found=s;
    });
    hover.current = { sat:found, mx, my };
  }, [satellites]);

  return (
    <div className="glass" style={{ width:'100%', height:'100%', cursor:'crosshair' }}>
      <canvas ref={cvs} onClick={onClick} onMouseMove={onMove} onMouseLeave={()=>{hover.current=null;}}
        style={{ width:'100%', height:'100%', display:'block' }} />
    </div>
  );
}
