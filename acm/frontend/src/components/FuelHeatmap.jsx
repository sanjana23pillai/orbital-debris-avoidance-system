import React, { useRef, useEffect } from 'react';

function fc(p) { return p>75?'#06B6D4':p>50?'#10B981':p>25?'#F59E0B':p>10?'#EA580C':'#EF4444'; }

export default function FuelHeatmap({ satellites }) {
  const cvs = useRef(null);

  useEffect(() => {
    const el = cvs.current;
    if (!el) return;
    const par = el.parentElement.getBoundingClientRect();
    const dpr = devicePixelRatio||1;
    const w=par.width, h=par.height;
    el.width=w*dpr; el.height=h*dpr;
    el.style.width=w+'px'; el.style.height=h+'px';
    const ctx = el.getContext('2d');
    ctx.setTransform(dpr,0,0,dpr,0,0);

    ctx.fillStyle='#030712';
    ctx.fillRect(0,0,w,h);

    // Title
    ctx.font='700 10px Outfit,sans-serif';
    ctx.fillStyle='rgba(241,245,249,0.2)';
    ctx.fillText('FUEL MATRIX',14,20);

    if (!satellites?.length) return;

    const avg = satellites.reduce((s,x)=>s+x.fuel_pct,0)/satellites.length;
    ctx.textAlign='right';
    ctx.font='300 9px JetBrains Mono,monospace';
    ctx.fillStyle=fc(avg);
    ctx.fillText(`AVG ${avg.toFixed(1)}%`,w-14,20);
    ctx.textAlign='left';

    const sorted = [...satellites].sort((a,b)=>a.fuel_pct-b.fuel_pct);
    const n=sorted.length;
    const cols=11, rows=Math.ceil(n/cols);

    const gridTop=32, gridBot=h-24;
    const avail = Math.min((w-24)/cols, (gridBot-gridTop)/rows) - 2;
    const sz = Math.max(8, Math.min(avail, 22));
    const gap=2;

    const totalW=cols*(sz+gap)-gap, totalH=rows*(sz+gap)-gap;
    const ox=(w-totalW)/2, oy=gridTop+(gridBot-gridTop-totalH)/2;

    sorted.forEach((sat,i)=>{
      const col=i%cols, row=Math.floor(i/cols);
      const x=ox+col*(sz+gap), y=oy+row*(sz+gap);
      const c=fc(sat.fuel_pct);

      // Cell bg
      ctx.fillStyle='rgba(15,23,42,0.35)';
      ctx.beginPath(); ctx.roundRect(x,y,sz,sz,3); ctx.fill();

      // Fill proportional
      const fh=(sat.fuel_pct/100)*sz;
      if (fh>0) {
        const g=ctx.createLinearGradient(0,y+sz,0,y+sz-fh);
        g.addColorStop(0,c+'88');
        g.addColorStop(1,c+'15');
        ctx.fillStyle=g;
        ctx.beginPath(); ctx.roundRect(x,y+sz-fh,sz,fh,[0,0,3,3]); ctx.fill();
      }

      // EOL X
      if (sat.fuel_pct<5) {
        ctx.strokeStyle='rgba(239,68,68,0.45)';ctx.lineWidth=1.2;
        ctx.beginPath();
        ctx.moveTo(x+3,y+3);ctx.lineTo(x+sz-3,y+sz-3);
        ctx.moveTo(x+sz-3,y+3);ctx.lineTo(x+3,y+sz-3);
        ctx.stroke();
      }

      // Critical glow
      if (sat.fuel_pct<15) {
        ctx.shadowColor='#EF4444';ctx.shadowBlur=5;
        ctx.strokeStyle='rgba(239,68,68,0.15)';ctx.lineWidth=0.5;
        ctx.beginPath();ctx.roundRect(x,y,sz,sz,3);ctx.stroke();
        ctx.shadowBlur=0;
      }
    });

    // Summary
    const lowest=sorted[0];
    const eol=sorted.filter(s=>s.fuel_pct<5).length;
    ctx.font='300 7.5px Inter,sans-serif';
    ctx.fillStyle='rgba(148,163,184,0.3)';
    ctx.fillText(`Lowest: ${lowest.id.replace('SAT-Alpha-','')} (${lowest.fuel_pct}%)`,14,h-8);
    if (eol>0) {
      ctx.textAlign='right';ctx.fillStyle='#EF4444';
      ctx.fillText(`${eol} EOL`,w-14,h-8);
      ctx.textAlign='left';
    }
  }, [satellites]);

  return (
    <div className="glass" style={{ width:'100%', height:'100%' }}>
      <canvas ref={cvs} style={{ width:'100%', height:'100%', display:'block' }} />
    </div>
  );
}
