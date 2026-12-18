/* Report controls and data visualization. Pricing and eligibility come from the comparison service. */
window.ComparisonAnalytics = function ({params, masterData, dailyData, selectedDate, arrivalDates, e}) {
  const routes = quote => [quote.Origin_City, quote.Destination_City].filter(Boolean).join(' → ');
  const supplierKey = quote => quote.Supplier_ID || quote.Supplier_Name || '';
  const query = params.get('q') || '';
  const scope = ['route','supplier','reference'].includes(params.get('scope')) ? params.get('scope') : 'all';
  const filters = Object.fromEntries(['route','mode','currency'].map(key=>[key,params.get(key)||'']));
  const selected = [...new Set(params.getAll('supplier'))].slice(0,5);
  const tabs = [['overview','Overview','▥'],['suppliers','Suppliers','◇'],['charges','Charges','≡'],
    ['response','Response time','◷'],['routes','Routes','↗']];
  const active = tabs.some(([key])=>key===params.get('tab')) ? params.get('tab') : 'overview';
  const amounts = new Intl.NumberFormat(undefined,{maximumFractionDigits:2});
  const filterQuote = quote => {
    const fields = {
      route: routes(quote), supplier: quote.Supplier_Name,
      reference: [quote.Quotation_Reference,quote.Quotation_ID].filter(Boolean).join(' ')
    };
    const haystack = fields[scope] ?? Object.values(fields).filter(Boolean).join(' ');
    return (!filters.route || filters.route===fields.route)
      && (!filters.mode || filters.mode===quote.Transport_Mode)
      && (!filters.currency || filters.currency===quote.Currency)
      && (!selected.length || selected.includes(supplierKey(quote)))
      && haystack.toLowerCase().includes(query.toLowerCase());
  };
  const sourceQuotes = dailyData.quotes || [];
  const quotes = sourceQuotes.filter(filterQuote);
  const filtersActive = !!(query || selected.length || Object.values(filters).some(Boolean));
  const exportParams = new URLSearchParams({arrival_date:selectedDate});
  if (filtersActive) quotes.forEach(quote=>exportParams.append('quotation_id',quote.Quotation_ID));
  const distinct = values => [...new Set(values.filter(Boolean))].sort((a,b)=>a.localeCompare(b));
  const companyNames = new Map(sourceQuotes.map(quote=>[supplierKey(quote),quote.Supplier_Name]));
  const option = (value,label,current) => `<option value="${e(value)}"${value===current?' selected':''}>${e(label)}</option>`;
  const setParams = (entries, clear=[]) => {
    const next = new URLSearchParams(params);
    clear.forEach(key=>next.delete(key));
    for (const [key,value] of Object.entries(entries)) {
      next.delete(key);
      for (const item of [value].flat().filter(Boolean)) next.append(key,item);
    }
    const destination = '#/comparison'+(next.size?'?'+next:'');
    if (location.hash!==destination) location.hash=destination;
    else document.getElementById('analytics-results')?.focus();
  };
  const listTable = (headers, rows) => `<div class="table-scroll" tabindex="0" role="region" aria-label="${e(headers[0])} breakdown">
    <table class="table"><thead><tr>${headers.map(header=>`<th scope="col">${e(header)}</th>`).join('')}</tr></thead>
    <tbody>${rows.map(row=>`<tr><th scope="row">${e(row[0])}</th>${row.slice(1).map(cell=>`<td>${e(cell)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  const card = (children,extra='') => `<section class="card card-border analytics-card ${extra}"><div class="card-body">${children}</div></section>`;
  const filter = (name,label,values,icon) => `<label><span><span aria-hidden="true">${icon}</span> ${label}</span>
    <select class="select" name="${name}">${option('', ({route:'All routes',mode:'All modes',currency:'All currencies'})[name],filters[name])}
    ${values.map(value=>option(value,value,filters[name])).join('')}</select></label>`;
  let reportGroups = [];
  let trendMetric = 'offers';
  const trendMetrics = [['offers','Offers'],['completeness','Completeness'],['response','Response time'],['cost','Confirmed cost']];
  const chart = () => {
    const supplier = document.getElementById('trend-supplier').value;
    const interval = document.getElementById('trend-interval').value;
    const inReport = quote => filterQuote(quote) && (!supplier || supplier===supplierKey(quote));
    const costGroup = reportGroups.length===1 ? reportGroups[0] : null;
    const historicalGroup = costGroup && (masterData.groups||[]).find(group=>
      costGroup.quotation_ids.every(id=>group.quotation_ids.includes(id)));
    const dateBuckets = new Map();
    const dateOf = quote => quote.Quotation_Received_Date?.slice(0,10);
    const bucketOf = date => interval==='week' ? (()=>{const day=new Date(date+'T12:00:00Z');day.setUTCDate(day.getUTCDate()-(day.getUTCDay()+6)%7);return day.toISOString().slice(0,10);})() : date;
    for (const date of arrivalDates.filter(date=>date<=selectedDate).slice(0,14).reverse()) dateBuckets.set(bucketOf(date),[]);
    for (const quote of masterData.quotes||[]) if (inReport(quote) && dateOf(quote) && dateOf(quote)<=selectedDate) {
      const bucket=bucketOf(dateOf(quote));
      if(dateBuckets.has(bucket)) dateBuckets.get(bucket).push(quote);
    }
    const records = [...dateBuckets].map(([label,items])=>{
      let value = null;
      if(trendMetric==='offers' && items.length) value=items.length;
      if(trendMetric==='completeness' && items.length) value=items.filter(q=>q.confirmed_total!=null).length*100/items.length;
      if(trendMetric==='cost' && costGroup) {
        const eligibleIds = historicalGroup?.quotation_ids || costGroup.quotation_ids;
        const confirmed=items.filter(q=>eligibleIds.includes(q.Quotation_ID)&&q.confirmed_total!=null);
        value=confirmed.length?Math.min(...confirmed.map(q=>Number(q.confirmed_total))):null;
      }
      return {label,value};
    });
    const unit = {offers:'offers',completeness:'% with confirmed costs',response:'',cost:costGroup?`${costGroup.currency} · ${costGroup.pricing_basis}`:''}[trendMetric];
    const tooltip=document.getElementById('trend-point');
    const host=document.getElementById('trend-plot');
    const values=records.filter(record=>record.value!==null);
    tooltip.textContent='';
    if (!values.length) {
      host.innerHTML='<p class="analytics-chart-empty">No recorded values for this trend.</p>';
    } else {
      const left=64, right=790, top=24, bottom=226;
      const max=trendMetric==='completeness'?100:Math.max(1,...values.map(row=>row.value));
      const point=(row,index)=>[records.length===1?(left+right)/2:left+index*(right-left)/(records.length-1),bottom-(bottom-top)*row.value/max];
      const segments=[];
      let segment=[];
      records.forEach((record,index)=>{
        if(record.value===null){if(segment.length)segments.push(segment);segment=[];}
        else segment.push(point(record,index));
      });
      if(segment.length)segments.push(segment);
      const readable=row=>`${row.label} · ${amounts.format(row.value)} ${unit}`;
      host.innerHTML=`<svg class="analytics-chart" viewBox="0 0 820 264" role="group" aria-label="${e(trendMetrics.find(([key])=>key===trendMetric)[1])} trend">
        ${[0,.25,.5,.75,1].map(part=>`<line class="trend-gridline" x1="${left}" x2="${right}" y1="${bottom-(bottom-top)*part}" y2="${bottom-(bottom-top)*part}"/>
          <text x="${left-9}" y="${bottom-(bottom-top)*part+4}" text-anchor="end">${e(amounts.format(max*part))}</text>`).join('')}
        ${segments.map(points=>`<polyline class="trend-line" points="${points.map(item=>item.join(',')).join(' ')}"/>`).join('')}
        ${records.map((row,index)=>{
          const [x,y]=point(row,index);
          const showLabel=records.length<=7||index%Math.ceil(records.length/6)===0||index===records.length-1;
          return `${showLabel?`<text x="${x}" y="251" text-anchor="middle">${e(row.label.slice(5))}</text>`:''}
            ${row.value===null?'':`<g class="trend-target${values.length===1?' trend-single':''}" tabindex="0" role="button" aria-label="${e(readable(row))}" data-point="${e(readable(row))}">
              <line x1="${x}" x2="${x}" y1="${top}" y2="${bottom}"/><circle class="trend-dot" cx="${x}" cy="${y}" r="5"/><circle cx="${x}" cy="${y}" r="17" fill="transparent"/>
            </g>`}`;
        }).join('')}</svg>`;
      host.querySelectorAll('[data-point]').forEach(target=>{
        const show=()=>{
          host.querySelector('.trend-target.is-active')?.classList.remove('is-active');
          target.classList.add('is-active');
          tooltip.textContent=target.dataset.point;
        };
        target.addEventListener('focus',show);
        target.addEventListener('pointerenter',show);
        target.addEventListener('click',show);
        target.addEventListener('keydown',event=>{if(['Enter',' '].includes(event.key)){event.preventDefault();show();}});
      });
    }
    document.getElementById('trend-data').innerHTML=listTable(['Period',unit||'Value'],
      records.map(row=>[row.label,row.value===null?'—':amounts.format(row.value)]));
  };
  const renderReport = ({allQuotes,groups,masterHTML,overviewStatus,recommendationIds}) => {
    reportGroups=groups;
    const scopedRoutes=distinct(allQuotes.map(routes));
    const subject=filters.route || (scopedRoutes.length===1?scopedRoutes[0]:'All freight routes');
    const complete=allQuotes.filter(q=>q.confirmed_total!=null).length;
    const expiryWindow=7;
    const today = new Date();
    const end = new Date(today.getFullYear(),today.getMonth(),today.getDate()+expiryWindow,23,59,59);
    const expiring = allQuotes.filter(q=>q.availability_status==='active' &&
      q.Quotation_Valid_Until && new Date(q.Quotation_Valid_Until.slice(0,10)+'T23:59:59')<=end).length;
    const comparableGroup=groups.length===1 && groups[0].quotation_ids.length===allQuotes.length ? groups[0] : null;
    const lowest=allQuotes.find(q=>q.Quotation_ID===comparableGroup?.lowest_confirmed_total_quote_id);
    const summary=[
      ['Requests','—','Request history unavailable'],['Offers',allQuotes.length,'Recorded quotations'],
      ['Complete costs',allQuotes.length?`${Math.round(complete*100/allQuotes.length)}%`:'—','Offers with confirmed totals'],
      ['Response time','—','Response timing unavailable'],
      ['Lowest cost',lowest?`${lowest.Currency} ${amounts.format(lowest.confirmed_total)}`:'—',lowest?lowest.Pricing_Basis:'Requires one compatible group'],
      ['Expiring soon',allQuotes.length?expiring:'—',`Within ${expiryWindow} days`]
    ];
    const filterNames = [['Route','route','↗',sourceQuotes.map(routes)],['Transport mode','mode','◇',sourceQuotes.map(q=>q.Transport_Mode)],['Currency','currency','¤',sourceQuotes.map(q=>q.Currency)]];
    const companyOptions=[...companyNames].filter(([key,name])=>key&&name).sort((a,b)=>a[1].localeCompare(b[1]));
    const summaryCard=card(`<div class="analytics-between">
      <button class="btn btn-ghost" type="button" id="analytics-reset" data-reviewer-allowed>↺ New report</button>
      <a class="link link-hover" href="/welcome#how-it-works">How it works</a></div>
      <div class="analytics-between analytics-report-title">
        <h2>Freight Analytics <span>· ${e(subject)}</span></h2>
        ${selectedDate&&allQuotes.length?`<div class="analytics-actions">
          <button class="btn btn-outline" type="button" id="print-comparison" data-reviewer-allowed>Export PDF</button>
          <button class="btn btn-outline" id="daily-csv" type="button" disabled data-reviewer-allowed>CSV</button>
          <a class="btn btn-primary" href="/api/comparison/supplier-master/export.xlsx?${e(exportParams)}">Export Excel</a></div>`:''}</div>
      <form id="analytics-filters" class="analytics-filters" data-reviewer-allowed>
        <label><span>◷ Period</span><select class="select" name="arrival" id="arrival-day" ${arrivalDates.length?'':'disabled'}>
          ${arrivalDates.length?arrivalDates.map(date=>option(date,date,selectedDate)).join(''):option('','No dated offers','')}</select></label>
        ${filterNames.map(([label,name,icon,values])=>filter(name,label,distinct(values),icon)).join('')}
      </form>`);
    const detail = {
      overview:`<details class="analytics-offer-details"><summary>Review supplier offers</summary>${masterHTML}</details>`,
      suppliers:allQuotes.length?listTable(['Supplier','Reference','Review status'],allQuotes.map(q=>[q.Supplier_Name||'Unknown',q.Quotation_Reference||'—',overviewStatus(q)])):masterHTML,
      charges:masterHTML,
      response:'<p class="alert">Request and response timestamps are unavailable for these offers.</p>',
      routes:allQuotes.length?listTable(['Route','Transport mode','Currency','Reference'],allQuotes.map(q=>[routes(q)||'Unknown',q.Transport_Mode||'—',q.Currency||'—',q.Quotation_Reference||'—'])):masterHTML
    }[active];
    const recommended = groups.map(group=>group.recommended_quote_id)
      .map(id=>allQuotes.find(quote=>quote.Quotation_ID===id))
      .filter(quote=>quote&&recommendationIds.has(quote.Quotation_ID));
    const panel=card(`<nav class="tabs tabs-border analytics-tabs" aria-label="Report views">${tabs.map(([key,label,icon])=>`
      <button type="button" class="tab${active===key?' tab-active':''}" ${active===key?'aria-current="page"':''} data-report-tab="${key}" data-reviewer-allowed><span aria-hidden="true">${icon}</span> ${label}</button>`).join('')}</nav>
      <form id="analytics-suppliers" class="analytics-suppliers" data-reviewer-allowed>
        <div class="analytics-supplier-picks">${selected.map(key=>`<button type="button" class="btn btn-secondary" data-remove-supplier="${e(key)}" data-reviewer-allowed aria-label="Remove ${e(companyNames.get(key)||key)}">${e(companyNames.get(key)||key)} ×</button>`).join('')}
        ${Array.from({length:Math.min(5-selected.length,companyOptions.filter(([key])=>!selected.includes(key)).length)},(_,i)=>`<select name="supplier" class="select" aria-label="Supplier ${selected.length+i+1}">${option('','Add supplier','')}${companyOptions.filter(([key])=>!selected.includes(key)).map(([key,name])=>option(key,name,'')).join('')}</select>`).join('')}</div>
        <button class="btn btn-primary" type="submit" data-reviewer-allowed>Compare</button><button class="btn btn-ghost" type="button" id="analytics-clear" data-reviewer-allowed>Clear</button>
      </form>
      <section class="stats analytics-metrics" aria-label="Comparison metrics">${summary.map(([label,value,note])=>`<div class="stat"><div class="stat-title">${label}</div><div class="stat-value">${e(value)}</div><div class="stat-desc">${e(note)}</div></div>`).join('')}</section>
      <div class="analytics-between analytics-breakdown"><label for="analytics-breakdown">Breakdown</label><select class="select" id="analytics-breakdown">${tabs.map(([key,label])=>option(key,label,active)).join('')}</select>
      <p>${groups.length} compatible groups <span>·</span> ${allQuotes.filter(q=>q.confirmed_total==null).length} unconfirmed totals</p></div>
      ${active==='overview'&&recommended.length===1?`<div class="analytics-between analytics-recommended"><span><strong>${e(recommended[0].Supplier_Name)}</strong> · Lowest confirmed total</span><button class="btn btn-sm btn-ghost" type="button" data-why-offer data-reviewer-allowed>Why this offer?</button></div>`:''}
      <div id="analytics-results" tabindex="-1">${filtersActive&&!allQuotes.length?'<p class="alert">No offers match the selected filters. Clear to see available offers.</p>':detail}</div>`);
    const trend = card(`<div class="analytics-between"><h2 class="card-title">Trend by <span>· Supplier</span></h2><div class="analytics-actions">
        <select class="select" id="trend-supplier" aria-label="Trend supplier">${option('','All selected suppliers','')}${[...new Map(allQuotes.map(q=>[supplierKey(q),q.Supplier_Name]))].filter(([key,name])=>key&&name).map(([key,name])=>option(key,name,'')).join('')}</select>
        <select class="select" id="trend-interval" aria-label="Trend interval"><option value="day">Daily</option><option value="week">Weekly</option></select>
      </div></div>
      <div class="join analytics-series" aria-label="Trend metric">${trendMetrics.map(([key,label])=>`<button class="btn join-item ${key==='offers'?'btn-secondary':'btn-ghost'}" type="button" aria-pressed="${key==='offers'}" data-trend="${key}" data-reviewer-allowed>${label}</button>`).join('')}</div>
      <p class="analytics-chart-period">Up to 14 arrival dates through ${e(selectedDate||'—')}. Completeness is the share with confirmed costs.</p>
      <div id="trend-point" class="analytics-plot-tooltip" aria-live="polite"></div>
      <div id="trend-plot"></div>
      <details><summary>View trend data</summary><div id="trend-data"></div></details>`);
    return summaryCard+panel+trend;
  };
  const bind = () => {
    const filtersForm=document.getElementById('analytics-filters');
    const filterValues=()=>Object.fromEntries(new FormData(filtersForm));
    const search=document.getElementById('workspace-search');
    search.elements.q.value=query;
    search.elements.scope.value=scope;
    window.searchFreightAnalytics = fields => setParams({q:String(fields.get('q')||'').trim(),scope:fields.get('scope')||'all'});
    filtersForm.addEventListener('change',event=>{
      const dateChanged=event.target.name==='arrival';
      setParams(dateChanged?{arrival:event.target.value}:{...filterValues()},dateChanged?['route','mode','currency','supplier']:[]);
    });
    filtersForm.addEventListener('submit',event=>event.preventDefault());
    document.getElementById('analytics-reset').onclick=()=>setParams({},['arrival','route','mode','currency','supplier','q','scope','tab','shipment','question']);
    document.getElementById('analytics-suppliers').onsubmit=event=>{
      event.preventDefault();
      setParams({supplier:[...new Set([...selected,...new FormData(event.currentTarget).getAll('supplier').filter(Boolean)])].slice(0,5)});
    };
    document.querySelectorAll('[data-remove-supplier]').forEach(button=>button.onclick=()=>setParams({supplier:selected.filter(key=>key!==button.dataset.removeSupplier)}));
    document.getElementById('analytics-clear').onclick=()=>setParams({},['route','mode','currency','supplier','q','scope']);
    document.querySelectorAll('[data-report-tab]').forEach(button=>button.onclick=()=>setParams({tab:button.dataset.reportTab}));
    document.getElementById('analytics-breakdown').onchange=event=>setParams({tab:event.target.value});
    document.querySelectorAll('[data-trend]').forEach(button=>button.onclick=()=>{
      trendMetric=button.dataset.trend;
      document.querySelectorAll('[data-trend]').forEach(option=>{
        const active=option===button;
        option.setAttribute('aria-pressed',String(active));
        option.classList.toggle('btn-secondary',active);
        option.classList.toggle('btn-ghost',!active);
      });
      chart();
    });
    ['trend-supplier','trend-interval'].forEach(id=>document.getElementById(id).onchange=chart);
    chart();
  };
  return {quotes, filtersActive, exportParams, renderReport, bind};
};
