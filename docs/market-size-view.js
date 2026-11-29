"use strict";

function createMarketSizeView({loadScript, mk, css, fP, fN}) {
  const meta=document.querySelector("#marketSizeMeta");
  const charts=document.querySelector("#marketSizeCharts");
  const table=document.querySelector("#marketSizeRows");
  let latest, loading;
  const periods=[5,20];
  const colors={
    "1002":"#214ea3","1003":"#3179dc","1004":"#65a8dc",
    "2002":"#a44718","2003":"#d26b19","2004":"#d99030",
  };
  const quadrants=[
    {right:false,top:true,label:"대금 감소 · 상승",color:"rgba(210,164,49,.10)"},
    {right:true,top:true,label:"대금 증가 · 상승",color:"rgba(209,64,68,.11)"},
    {right:false,top:false,label:"대금 감소 · 하락",color:"rgba(127,139,158,.11)"},
    {right:true,top:false,label:"대금 증가 · 하락",color:"rgba(54,104,218,.11)"},
  ];
  const background={
    id:"marketSizeQuadrants",
    beforeDraw(chart){
      const {ctx,chartArea:{left,right,top,bottom},scales:{x,y}}=chart;
      const zeroX=x.getPixelForValue(0),zeroY=y.getPixelForValue(0);
      ctx.save();
      ctx.font="600 11px system-ui, sans-serif";
      for(const quadrant of quadrants){
        const a=quadrant.right?zeroX:left,b=quadrant.top?top:zeroY;
        ctx.fillStyle=quadrant.color;
        ctx.fillRect(a,b,(quadrant.right?right:zeroX)-a,(quadrant.top?zeroY:bottom)-b);
        ctx.fillStyle=css("--muted");
        ctx.textAlign=quadrant.right?"right":"left";
        ctx.textBaseline=quadrant.top?"top":"bottom";
        ctx.fillText(quadrant.label,quadrant.right?right-6:left+6,quadrant.top?top+5:bottom-5);
      }
      ctx.restore();
    },
    afterDatasetsDraw(chart){
      const {ctx,chartArea:area}=chart;
      ctx.save();
      ctx.font="700 10px system-ui, sans-serif";
      ctx.textAlign="center";
      ctx.textBaseline="middle";
      chart.getDatasetMeta(0).data.forEach((dot,i)=>{
        if(dot.x<area.left||dot.x>area.right||dot.y<area.top||dot.y>area.bottom)return;
        ctx.fillStyle="#fff";
        ctx.fillText(String(i+1),dot.x,dot.y);
      });
      ctx.restore();
    },
  };
  const amount=value=>fN(value/1e12,2)+"조원";
  const axis=(title, limit)=>({type:"linear",min:-limit,max:limit,
    title:{display:true,text:title,color:css("--muted")},
    ticks:{maxTicksLimit:7,color:css("--muted"),callback:value=>fP(value,Number.isInteger(value)?0:1)},
    grid:{color:context=>context.tick.value===0?css("--faint"):css("--line"),
      lineWidth:context=>context.tick.value===0?1.5:1},
  });
  function limit(windows,key,min,step){
    const max=Math.max(min,...windows.flatMap(window=>window.points.map(point=>Math.abs(point[key]))))*1.13;
    return Math.ceil(max/step)*step;
  }
  function draw(){
    const {date,src}=latest;
    const data=window.KD_MARKET_SIZE_MAP;
    if(src==="data/"&&!data){
      charts.hidden=true;
      meta.textContent="규모별 지수 자료를 불러오는 중입니다.";
      if(!loading)loading=loadScript(src+"market-size-map.js").then(()=>{
        if(!window.KD_MARKET_SIZE_MAP)throw new Error("Missing market size data");
        draw();
      }).catch(()=>{
        loading=null;
        meta.textContent="규모별 지수 자료를 불러오지 못했습니다.";
      });
      return;
    }
    const windows=src==="data/"?periods.map(period=>data?.[date]?.[period]):[];
    if(windows.length!==periods.length||windows.some(window=>!window)){
      charts.hidden=true;
      meta.textContent=`${date} 기준 비교 자료가 없습니다.`;
      return;
    }
    charts.hidden=false;
    meta.textContent=`${date} 장 마감 · 한국거래소 규모별 지수`;
    const xLimit=limit(windows,"x",20,5),yLimit=limit(windows,"y",5,2.5);
    periods.forEach((period,i)=>{
      const window=windows[i];
      document.querySelector("#marketSizePeriod"+period).textContent=
        `${window.start} ~ ${date} · 거래대금 비교 기준 ${window.previousStart} ~ ${window.previousEnd}`;
      mk("marketSizeChart"+period,{
        type:"scatter",
        data:{datasets:[{data:window.points,pointRadius:8,pointHoverRadius:10,pointBorderWidth:1,
          pointBackgroundColor:window.points.map(point=>colors[point.code]),pointBorderColor:css("--panel")}]},
        plugins:[background],
        options:{responsive:true,maintainAspectRatio:false,animation:false,
          interaction:{mode:"nearest",intersect:true},
          scales:{x:axis("거래대금 변화율",xLimit),y:axis("지수 등락률",yLimit)},
          plugins:{legend:{display:false},tooltip:{callbacks:{
            title:items=>items[0].raw.name,
            label:({raw})=>[`일평균 거래대금 ${amount(raw.old)} → ${amount(raw.new)} (${fP(raw.x)})`,
              `지수 등락률 ${fP(raw.y)}`],
          }}}},
      });
    });
    table.innerHTML=windows[0].points.map((point,i)=>`<tr>
      <th scope="row" class="l"><span class="market-size-key" style="background:${colors[point.code]}">${i+1}</span> ${point.name}</th>
      ${windows.map(window=>{const {x,y}=window.points[i];return `<td>${fP(x)}</td><td>${fP(y)}</td>`;}).join("")}
    </tr>`).join("");
  }
  return (date,src)=>{
    latest={date,src};
    draw();
  };
}
