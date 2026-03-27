import React, { useRef, useEffect } from 'react';

export default function BullseyePlot({ cdmWarnings, selectedSat }) {
  const cvs = useRef(null);
  const raf = useRef(null);

  useEffect(() => {
    const el = cvs.current;
    if (!el) return;

    const draw = t => {
      const par = el.parentElement.getBoundingClientRect();
      const dpr = devicePixelRatio||1;
      const w=par.width, h=par.height;
      if (el.width!==~~(w*dpr)) { el.width=w*dpr; el.style.width=w+'px'; }
      if (el.height!==~~(h*dpr)) { el.height=h*dpr; el.style.height=h+'px'; }
      const ctx = el.getContext('2d');
      ctx.setTransform(dpr,0,0,dpr,0,0);

      const cx=w/2, cy=h/2+6, maxR=Math.min(cx,cy)-34;

      // BG
      ctx.fillStyle = '#030712';
      ctx.fillRect(0,0,w,h);

      // Center glow
      const cg = ctx.createRadialGradient(cx,cy,0,cx,cy,maxR*0.35);
      cg.addColorStop(0,'rgba(6,182,212,0.012)');
      cg.addColorStop(1,'transparent');
      ctx.fillStyle = cg;
      ctx.fillRect(0,0,w,h);

      // Rings
      const rings = [{h:1,l:'1H',crit:true},{h:3,l:'3H'},{h:6,l:'6H'},{h:12,l:'12H'},{h:24,l:'24H'}];
      rings.forEach(({h:hr,l,crit})=>{
        const r=(hr/24)*maxR;
        ctx.beginPath(); ctx.arc(cx,cy,r,0,Math.PI*2);
        if (crit) {
          const a=0.06+0.05*Math.sin(t/600);
          ctx.fillStyle=`rgba(239,68,68,${a*0.5})`;
          ctx.fill();
          ctx.strokeStyle=`rgba(239,68,68,${0.12+0.08*Math.sin(t/500)})`;
          ctx.setLineDash([3,6]); ctx.lineWidth=0.8; ctx.stroke(); ctx.setLineDash([]);
        } else {
          ctx.strokeStyle='rgba(148,163,184,0.05)';
          ctx.lineWidth=0.5; ctx.stroke();
        }
        ctx.font='300 7px Outfit,sans-serif';
        ctx.fillStyle='rgba(148,163,184,0.18)';
        ctx.fillText(l,cx+r+4,cy-3);
      });

      // Crosshairs
      ctx.strokeStyle='rgba(148,163,184,0.03)';
      ctx.lineWidth=0.5;
      ctx.beginPath();
      ctx.moveTo(cx-maxR,cy);ctx.lineTo(cx+maxR,cy);
      ctx.moveTo(cx,cy-maxR);ctx.lineTo(cx,cy+maxR);
      ctx.stroke();
      // 45deg
      const d=maxR*0.707;
      ctx.beginPath();
      ctx.moveTo(cx-d,cy-d);ctx.lineTo(cx+d,cy+d);
      ctx.moveTo(cx+d,cy-d);ctx.lineTo(cx-d,cy+d);
      ctx.stroke();

      // CDMs
      const filtered = selectedSat ? cdmWarnings?.filter(c=>c.satellite_id===selectedSat)||[] : cdmWarnings||[];

      filtered.forEach(cdm => {
        const hrs = Math.max(0.1, (new Date(cdm.tca).getTime()-Date.now())/3.6e6);
        const nr = Math.min(hrs/24,1)*maxR;
        const hash = cdm.debris_id.split('').reduce((a,c)=>a+c.charCodeAt(0),0);
        const ang = (hash%360)*Math.PI/180;
        const px=cx+nr*Math.cos(ang), py=cy+nr*Math.sin(ang);

        let col;
        if (cdm.miss_distance_km<0.1) col='#EF4444';
        else if (cdm.miss_distance_km<1) col='#F59E0B';
        else if (cdm.miss_distance_km<5) col='#D97706';
        else col='#10B981';

        const isCrit = cdm.risk_level==='CRITICAL';
        const sz = isCrit?5.5:3.5;

        // Line
        ctx.beginPath();ctx.moveTo(cx,cy);ctx.lineTo(px,py);
        ctx.strokeStyle=col+'10';ctx.lineWidth=0.5;
        ctx.setLineDash([2,8]);ctx.stroke();ctx.setLineDash([]);

        // Pulse for critical
        if (isCrit) {
          const p=0.12+0.18*Math.sin(t/280);
          ctx.beginPath();ctx.arc(px,py,sz+6+2*Math.sin(t/400),0,Math.PI*2);
          ctx.strokeStyle=`rgba(239,68,68,${p})`;ctx.lineWidth=1;ctx.stroke();
        }

        // Dot
        ctx.shadowColor=col; ctx.shadowBlur=isCrit?16:6;
        ctx.beginPath();ctx.arc(px,py,sz,0,Math.PI*2);
        ctx.fillStyle=col;ctx.fill();
        ctx.shadowBlur=0;

        // Label
        const lbl = cdm.miss_distance_km<1?`${(cdm.miss_distance_km*1000).toFixed(0)}m`:`${cdm.miss_distance_km.toFixed(1)}km`;
        ctx.font=`${isCrit?'500':'300'} ${isCrit?9:7.5}px JetBrains Mono,monospace`;
        ctx.fillStyle=col+(isCrit?'dd':'88');
        ctx.fillText(lbl, px+sz+5, py+3);

        if (isCrit) {
          ctx.font='400 7px Inter,sans-serif';
          ctx.fillStyle='rgba(148,163,184,0.35)';
          ctx.fillText(cdm.satellite_id.replace('SAT-Alpha-','A-'), px+sz+5, py+13);
        }
      });

      // Center
      ctx.shadowColor='#06B6D4';ctx.shadowBlur=12;
      ctx.beginPath();ctx.arc(cx,cy,4,0,Math.PI*2);
      ctx.fillStyle='#06B6D4';ctx.fill();
      ctx.shadowBlur=0;

      ctx.font='600 9px Outfit,sans-serif';
      ctx.fillStyle='#06B6D4';ctx.textAlign='center';
      ctx.fillText(selectedSat?selectedSat.replace('SAT-Alpha-','ALPHA '):'ALL FLEET',cx,cy+18);
      ctx.textAlign='left';

      // Title
      ctx.font='700 10px Outfit,sans-serif';
      ctx.fillStyle='rgba(241,245,249,0.2)';
      ctx.fillText('CONJUNCTION BULLSEYE',14,20);

      // Count
      const nCrit=filtered.filter(c=>c.risk_level==='CRITICAL').length;
      ctx.textAlign='right';
      if (nCrit>0) { ctx.font='500 9px JetBrains Mono,monospace'; ctx.fillStyle='#EF4444'; ctx.fillText(`${nCrit} CRITICAL`,w-14,18); }
      ctx.font='300 8px JetBrains Mono,monospace'; ctx.fillStyle='rgba(148,163,184,0.25)';
      ctx.fillText(`${filtered.length} conjunction${filtered.length!==1?'s':''}`,w-14,nCrit?30:18);
      ctx.textAlign='left';

      // Legend
      const ly=h-12;
      [['#EF4444','<100m'],['#F59E0B','<1km'],['#D97706','<5km'],['#10B981','>5km']].forEach(([c,l],i)=>{
        const lx=14+i*62;
        ctx.shadowColor=c;ctx.shadowBlur=3;
        ctx.beginPath();ctx.arc(lx+3,ly,2.5,0,Math.PI*2);ctx.fillStyle=c;ctx.fill();
        ctx.shadowBlur=0;
        ctx.font='300 7px Inter,sans-serif';ctx.fillStyle='rgba(148,163,184,0.3)';
        ctx.fillText(l,lx+10,ly+3);
      });

      raf.current = requestAnimationFrame(draw);
    };
    raf.current = requestAnimationFrame(draw);
    return () => { if (raf.current) cancelAnimationFrame(raf.current); };
  }, [cdmWarnings, selectedSat]);

  return (
    <div className="glass" style={{ width:'100%', height:'100%' }}>
      <canvas ref={cvs} style={{ width:'100%', height:'100%', display:'block' }} />
    </div>
  );
}
