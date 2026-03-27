import React, { useRef, useEffect } from 'react';

export default function ManeuverTimeline({ satellites, cdmWarnings }) {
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

      ctx.fillStyle='#030712';
      ctx.fillRect(0,0,w,h);

      // Title
      ctx.font='700 10px Outfit,sans-serif';
      ctx.fillStyle='rgba(241,245,249,0.2)';
      ctx.fillText('EVENTS',14,20);

      const active = satellites?.filter(s=>s.pending_maneuvers>0||s.status==='EVADING'||s.status==='RECOVERING')||[];

      ctx.textAlign='right';
      ctx.font='300 8px JetBrains Mono,monospace';
      ctx.fillStyle=active.length?'#06B6D4':'rgba(148,163,184,0.25)';
      ctx.fillText(`${active.length} active`,w-14,20);
      ctx.textAlign='left';

      let y=32;

      // Active maneuver rows
      if (active.length) {
        const rh=24;
        active.slice(0,4).forEach(sat=>{
          const c=sat.status==='EVADING'?'#EF4444':sat.status==='RECOVERING'?'#F59E0B':'#06B6D4';

          if (sat.status==='EVADING') {
            ctx.fillStyle='rgba(239,68,68,0.025)';
            ctx.fillRect(0,y,w,rh);
          }

          // Status dot
          ctx.shadowColor=c;ctx.shadowBlur=5;
          ctx.beginPath();ctx.arc(14,y+rh/2,3,0,Math.PI*2);
          ctx.fillStyle=c;ctx.fill();
          ctx.shadowBlur=0;

          // ID
          ctx.font='500 9px JetBrains Mono,monospace';
          ctx.fillStyle=c;
          ctx.fillText(sat.id.replace('SAT-Alpha-','A-'),24,y+rh/2+3);

          // Status
          ctx.font='400 7px Outfit,sans-serif';
          ctx.fillStyle='rgba(148,163,184,0.3)';
          ctx.fillText(sat.status,62,y+rh/2+3);

          // Mini Gantt
          const bx=112, bw=w-bx-36;
          ctx.fillStyle='rgba(148,163,184,0.025)';
          ctx.beginPath();ctx.roundRect(bx,y+5,bw,rh-10,3);ctx.fill();

          if (sat.status==='EVADING') {
            // Evasion block
            const eg=ctx.createLinearGradient(bx,0,bx+bw*0.18,0);
            eg.addColorStop(0,'rgba(239,68,68,0.03)');
            eg.addColorStop(0.5,'rgba(239,68,68,0.3)');
            eg.addColorStop(1,'rgba(239,68,68,0.03)');
            ctx.fillStyle=eg;
            ctx.beginPath();ctx.roundRect(bx+bw*0.05,y+5,bw*0.12,rh-10,2);ctx.fill();

            // Cooldown hatching
            ctx.strokeStyle='rgba(148,163,184,0.05)';ctx.lineWidth=0.5;
            for (let hx=bx+bw*0.17;hx<bx+bw*0.32;hx+=4) {
              ctx.beginPath();ctx.moveTo(hx,y+5);ctx.lineTo(hx+5,y+rh-5);ctx.stroke();
            }

            // Recovery
            if (sat.pending_maneuvers>1) {
              const rg=ctx.createLinearGradient(bx+bw*0.35,0,bx+bw*0.47,0);
              rg.addColorStop(0,'rgba(6,182,212,0.03)');
              rg.addColorStop(0.5,'rgba(6,182,212,0.25)');
              rg.addColorStop(1,'rgba(6,182,212,0.03)');
              ctx.fillStyle=rg;
              ctx.beginPath();ctx.roundRect(bx+bw*0.35,y+5,bw*0.1,rh-10,2);ctx.fill();
            }
          }

          // Now line
          ctx.strokeStyle='rgba(6,182,212,0.2)';ctx.lineWidth=1;
          ctx.beginPath();ctx.moveTo(bx+1,y+4);ctx.lineTo(bx+1,y+rh-4);ctx.stroke();
          // Diamond
          ctx.fillStyle='#06B6D4';
          ctx.beginPath();
          ctx.moveTo(bx+1,y+2);ctx.lineTo(bx+3.5,y+5);ctx.lineTo(bx+1,y+8);ctx.lineTo(bx-1.5,y+5);
          ctx.closePath();ctx.fill();

          // Burns count
          if (sat.pending_maneuvers>0) {
            ctx.textAlign='right';ctx.font='500 8px JetBrains Mono,monospace';ctx.fillStyle='#F59E0B';
            ctx.fillText(`${sat.pending_maneuvers}`,w-12,y+rh/2+3);ctx.textAlign='left';
          }

          y+=rh+2;
        });
      }

      // CDM section
      if (cdmWarnings?.length) {
        y+=6;
        ctx.strokeStyle='rgba(148,163,184,0.04)';ctx.lineWidth=0.5;
        ctx.beginPath();ctx.moveTo(14,y);ctx.lineTo(w-14,y);ctx.stroke();
        y+=10;

        ctx.font='600 8px Outfit,sans-serif';
        ctx.fillStyle='rgba(148,163,184,0.25)';ctx.letterSpacing='1px';
        ctx.fillText('CDM WARNINGS',14,y);
        y+=14;

        const maxItems=Math.floor((h-y-20)/18);
        cdmWarnings.slice(0,Math.max(1,maxItems)).forEach(cdm=>{
          const crit=cdm.risk_level==='CRITICAL';
          const c=crit?'#EF4444':'#F59E0B';

          if (crit) { ctx.fillStyle='rgba(239,68,68,0.02)';ctx.fillRect(0,y-3,w,16); }

          // Dot
          ctx.shadowColor=c;ctx.shadowBlur=3;
          ctx.beginPath();ctx.arc(14,y+5,2.5,0,Math.PI*2);ctx.fillStyle=c;ctx.fill();
          ctx.shadowBlur=0;

          // Sat
          ctx.font='400 8px JetBrains Mono,monospace';
          ctx.fillStyle='rgba(241,245,249,0.45)';
          ctx.fillText(cdm.satellite_id.replace('SAT-Alpha-','A-'),24,y+8);

          // Miss
          ctx.fillStyle=c;
          const miss=cdm.miss_distance_km<0.1?`${(cdm.miss_distance_km*1000).toFixed(0)}m`:`${cdm.miss_distance_km.toFixed(2)}km`;
          ctx.fillText(miss,54,y+8);

          // Risk tag
          ctx.font='600 6px Outfit,sans-serif';
          const tw=ctx.measureText(cdm.risk_level).width+8;
          ctx.fillStyle=c+'12';
          ctx.beginPath();ctx.roundRect(94,y+1,tw,11,3);ctx.fill();
          ctx.fillStyle=c+'aa';
          ctx.fillText(cdm.risk_level,98,y+9);

          y+=18;
        });
      }

      // Empty
      if (!active.length&&!cdmWarnings?.length) {
        ctx.font='300 10px Inter,sans-serif';ctx.fillStyle='rgba(148,163,184,0.12)';
        ctx.textAlign='center';ctx.fillText('No active events',w/2,h/2);ctx.textAlign='left';
      }

      // Legend
      const ly=h-10;
      ctx.font='300 7px Inter,sans-serif';
      [['#EF4444','Evasion'],['#475569','Cooldown'],['#06B6D4','Recovery']].forEach(([c,l],i)=>{
        const lx=12+i*60;
        ctx.fillStyle=c+'55';
        ctx.beginPath();ctx.roundRect(lx,ly-4,10,5,1.5);ctx.fill();
        ctx.fillStyle='rgba(148,163,184,0.25)';ctx.fillText(l,lx+14,ly+1);
      });

      raf.current=requestAnimationFrame(draw);
    };
    raf.current=requestAnimationFrame(draw);
    return()=>{if(raf.current)cancelAnimationFrame(raf.current);};
  }, [satellites, cdmWarnings]);

  return (
    <div className="glass" style={{ width:'100%', height:'100%' }}>
      <canvas ref={cvs} style={{ width:'100%', height:'100%', display:'block' }} />
    </div>
  );
}
