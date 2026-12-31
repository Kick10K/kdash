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
  const numbers=Object.fromEntries(Object.keys(colors).map((code,i)=>[code,i+1]));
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
    beforeDatasetsDraw(chart){
      const {ctx,chartArea,scales:{x,y}}=chart;
      const [current,previous]=chart.data.datasets;
      if(!previous)return;
      const byCode=new Map(current.data.map(point=>[point.code,point]));
      ctx.save();
      ctx.beginPath();
      ctx.rect(chartArea.left,chartArea.top,chartArea.width,chartArea.height);
      ctx.clip();
      for(const from of previous.data){
        const to=byCode.get(from.code);
        if(!to)continue;
        const ax=x.getPixelForValue(from.x),ay=y.getPixelForValue(from.y);
        const bx=x.getPixelForValue(to.x),by=y.getPixelForValue(to.y);
        const length=Math.hypot(bx-ax,by-ay);
        if(length<=19)continue;
        const dx=(bx-ax)/length,dy=(by-ay)/length;
        const endX=bx-dx*10,endY=by-dy*10;
        const head=Math.min(6,(length-18)*.65);
        ctx.globalAlpha=.58;
        ctx.strokeStyle=ctx.fillStyle=colors[from.code];
        ctx.lineWidth=1.35;
        ctx.setLineDash([4,3]);
        ctx.beginPath();
        ctx.moveTo(ax+dx*8,ay+dy*8);
        ctx.lineTo(endX,endY);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.beginPath();
        ctx.moveTo(endX,endY);
        ctx.lineTo(endX-dx*head-dy*head*.55,endY-dy*head+dx*head*.55);
        ctx.lineTo(endX-dx*head+dy*head*.55,endY-dy*head-dx*head*.55);
        ctx.closePath();
        ctx.fill();
      }
      ctx.restore();
    },
    afterDatasetDraw(chart,{index,meta:datasetMeta}){
      const {ctx,chartArea:area}=chart;
      const dataset=chart.data.datasets[index];
      ctx.save();
      ctx.font="700 10px system-ui, sans-serif";
      ctx.textAlign="center";
      ctx.textBaseline="middle";
      datasetMeta.data.forEach((dot,i)=>{
        if(dot.x<area.left||dot.x>area.right||dot.y<area.top||dot.y>area.bottom)return;
        const {code}=dataset.data[i];
        if(dataset.previous){
          ctx.globalAlpha=.65;
          ctx.strokeStyle=ctx.fillStyle=colors[code];
          ctx.setLineDash([2,2]);
          ctx.lineWidth=1.2;
          ctx.beginPath();
          ctx.arc(dot.x,dot.y,8,0,Math.PI*2);
          ctx.stroke();
        }else ctx.fillStyle="#fff";
        ctx.fillText(String(numbers[code]),dot.x,dot.y);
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
  function drawWeekly(weekly, points){
    const panel=document.querySelector("#marketSizeWeekly");
    panel.hidden=!weekly;
    if(!weekly)return;
    const {baseStart,baseEnd,base,weeks}=weekly;
    const short=day=>day.slice(5).replace("-","/");
    const labels=weeks.map(w=>short(w.start)+"~"+short(w.end));
    const amount=value=>fN(value/1e8,0)+"억원";
    const ratio=(week,code)=>week.amounts[code]/base[code];
    document.querySelector("#marketSizeWeeklyMeta").textContent=
      `최근 9주 · 주별 일평균 거래대금 ÷ ${baseStart}~${baseEnd} 20거래일 평균 · 1배 초과는 빨강, 미만은 파랑 · 키움`;
    document.querySelector("#marketSizeWeeklyHead").innerHTML="<tr><th scope='col'>지수 / 배수</th>"+
      weeks.map((w,i)=>`<th scope="col">${labels[i]}<br><span class="sub">${w.count}거래일</span></th>`).join("")+"</tr>";
    document.querySelector("#marketSizeWeeklyRows").innerHTML=points.map(({code,name})=>{
      const cells=weeks.map(w=>{
        const value=ratio(w,code);
        const tint=value>1?"220,64,77":"60,125,220";
        const opacity=Math.min(.43,Math.abs(value-1)*.48);
        return `<td style="background:rgba(${tint},${opacity})" title="주간 일평균 ${amount(w.amounts[code])} · 기준 ${amount(base[code])}">${fN(value,2)}</td>`;
      }).join("");
      return `<tr><th scope="row"><span class="market-size-key" style="background:${colors[code]}">${numbers[code]}</span> ${name}</th>${cells}</tr>`;
    }).join("");
    const datasets=points.map(({code,name})=>({
      label:name,backgroundColor:colors[code],data:weeks.map(w=>ratio(w,code))
    }));
    mk("marketSizeWeeklyChart",{
      type:"bar",data:{labels,datasets},
      options:{
        responsive:true,maintainAspectRatio:false,animation:false,
        interaction:{mode:"index",intersect:false},
        scales:{
          x:{grid:{display:false},ticks:{color:css("--muted"),maxRotation:0}},
          y:{beginAtZero:true,suggestedMax:1.5,afterFit:axis=>{axis.width=112},
            ticks:{color:css("--muted"),callback:v=>v+"배"},
            grid:{color:ctx=>ctx.tick.value===1?css("--muted"):css("--line"),
              lineWidth:ctx=>ctx.tick.value===1?2:1}}
        },
        plugins:{
          legend:{labels:{color:css("--fg"),boxWidth:12,boxHeight:12}},
          tooltip:{callbacks:{label:({datasetIndex,dataIndex,raw})=>{
            const {name,code}=points[datasetIndex];
            return `${name}  ${fN(raw,2)}배 · ${amount(weeks[dataIndex].amounts[code])} ÷ ${amount(base[code])}`;
          }}}
        }
      }
    });
  }
  function draw(){
    let {date,src}=latest;
    const requested=date;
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
    if(src==="data/" && data){
      date=Object.keys(data).filter(day=>day<=requested && periods.every(p=>data[day][p])).sort().pop() || requested;
    }
    const windows=src==="data/"?periods.map(period=>data?.[date]?.[period]):[];
    if(windows.length!==periods.length||windows.some(window=>!window)){
      charts.hidden=true;
      meta.textContent=`${date} 기준 비교 자료가 없습니다.`;
      return;
    }
    charts.hidden=false;
    meta.textContent=`${date} 장 마감 · 한국거래소 규모별 지수`
      + (date===requested?"":` · ${requested} 자료 미수집, 최근 비교 가능일 표시`);
    const priorWindows=windows.map((window,i)=>{
      const prior=window.prior ?? data?.[window.previousEnd]?.[periods[i]];
      return prior?.start===window.previousStart?prior:null;
    });
    periods.forEach((period,i)=>{
      const window=windows[i],prior=priorWindows[i];
      document.querySelector("#marketSizePeriod"+period).textContent=
        `직전 ${window.previousStart}~${window.previousEnd} → 최근 ${window.start}~${date}`
        + (prior?"":" · 직전 위치 자료 부족");
      const displayed=prior?[window,prior]:[window];
      const currentDataset={data:window.points,pointRadius:8,pointHoverRadius:10,pointBorderWidth:1,
        pointBackgroundColor:window.points.map(point=>colors[point.code]),pointBorderColor:css("--panel"),
        label:"최근",range:`${window.start}~${date}`};
      const datasets=prior?[{...currentDataset,order:0},
        {data:prior.points,order:1,previous:true,label:"직전",range:`${prior.start}~${window.previousEnd}`,
          pointRadius:8,pointHoverRadius:9,pointBorderWidth:0,pointBackgroundColor:"transparent"}]:[currentDataset];
      mk("marketSizeChart"+period,{
        type:"scatter",
        data:{datasets},
        plugins:[background],
        options:{responsive:true,maintainAspectRatio:false,animation:false,
          interaction:{mode:"nearest",intersect:true},
          scales:{x:axis("거래대금 변화율",limit(displayed,"x",20,5)),
            y:axis("지수 등락률",limit(displayed,"y",5,2.5))},
          plugins:{legend:{display:false},tooltip:{callbacks:{
            title:items=>`${items[0].raw.name} · ${items[0].dataset.label} ${items[0].dataset.range}`,
            label:({raw})=>{
              const before=prior?.points.find(point=>point.code===raw.code);
              const after=window.points.find(point=>point.code===raw.code);
              return [`일평균 거래대금 ${amount(raw.old)} → ${amount(raw.new)} (${fP(raw.x)})`,
                `지수 등락률 ${fP(raw.y)}`,
                ...(before&&after?[`직전 → 최근 이동 · 가로 ${signedPoints(after.x-before.x)} · 세로 ${signedPoints(after.y-before.y)}`]:[])];
            },
          }}}},
      });
    });
    drawWeekly(data[date].weekly,windows[0].points);
    table.innerHTML=windows[0].points.map(point=>`<tr>
      <th scope="row" class="l"><span class="market-size-key" style="background:${colors[point.code]}">${numbers[point.code]}</span> ${point.name}</th>
      ${windows.map((window,i)=>{
        const current=window.points.find(row=>row.code===point.code);
        const prior=priorWindows[i]?.points.find(row=>row.code===point.code);
        return ["x","y"].map(key=>`<td>${prior?`<span class="sub">${fP(prior[key])} → </span>`:""}${fP(current[key])}</td>`).join("");
      }).join("")}
    </tr>`).join("");
  }
  function signedPoints(value){
    const rounded=Math.round(value*100)/100;
    return `${rounded>0?"+":""}${fN(rounded,2)}%p`;
  }
  return (date,src)=>{
    latest={date,src};
    draw();
  };
}
