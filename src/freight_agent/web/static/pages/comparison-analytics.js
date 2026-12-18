/* Report controls and data visualization. Pricing and eligibility come from the comparison service. */
window.ComparisonAnalytics = function ({params, masterData, dailyData, selectedDate, arrivalDates, e}) {
  const routes = quote => [quote.Origin_City, quote.Destination_City].filter(Boolean).join(' → ');
  const supplierKey = quote => quote.Supplier_ID || quote.Supplier_Name || '';
  const query = params.get('q') || '';
  const scope = ['route','supplier','reference'].includes(params.get('scope')) ? params.get('scope') : 'all';
  const filters = Object.fromEntries(['route','mode','currency'].map(key=>[key,params.get(key)||'']));
  const requestId = window.freightSession?.company_pilot ? params.get('shipment') : null;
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
    return (!requestId || requestId===quote.request_id)
      && (!filters.route || filters.route===fields.route)
      && (!filters.mode || filters.mode===quote.Transport_Mode)
      && (!filters.currency || filters.currency===quote.Currency)
      && (!selected.length || selected.includes(supplierKey(quote)))
      && haystack.toLowerCase().includes(query.toLowerCase());
  };
  const sourceQuotes = dailyData.quotes || [];
  const quotes = sourceQuotes.filter(filterQuote);
  const filtersActive = !!(requestId || query || selected.length || Object.values(filters).some(Boolean));
  const exportParams = new URLSearchParams(selectedDate?{arrival_date:selectedDate}:{});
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
  const glyph=name=>{
    const paths={
      period:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2',
      route:'M5 8a3 3 0 1 0 0-6 3 3 0 1 0 0 6M8 5h9a3.5 3.5 0 0 1 0 7H7a3.5 3.5 0 0 0 0 7h9M19 22a3 3 0 1 0 0-6 3 3 0 1 0 0 6',
      mode:'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
      currency:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M15 8h-4a2 2 0 1 0 0 4h2a2 2 0 1 1 0 4H9m3-10v12',
      date:'M4 5h16v16H4zM3 10h18M8 3v4m8-4v4m-8 8 3 3 5-5',
      mail:'M2 9l10-7 10 7v12H2zM2 9l10 7 10-7',
      down:'M6 9l6 6 6-6'
    };
    return `<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linejoin="round" stroke-linecap="round"><path d="${paths[name]}"/></svg>`;
  };
  const filter = (name,label,values) => `<label><span>${glyph(name)} ${label}</span>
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
    for (const date of arrivalDates.filter(date=>date<=(selectedDate||arrivalDates[0])).slice(0,14).reverse()) dateBuckets.set(bucketOf(date),[]);
    for (const quote of masterData.quotes||[]) if (inReport(quote) && dateOf(quote) && dateOf(quote)<=(selectedDate||arrivalDates[0])) {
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
  const renderReport = ({allQuotes,rankingNotes={},allDatesTable,groups,masterHTML,overviewStatus,recommendationIds}) => {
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
      ['Requests',window.freightSession?.company_pilot?new Set(allQuotes.map(q=>q.request_id).filter(Boolean)).size:'—','Requests represented in these results'],['Offers',allQuotes.length,'Recorded quotations'],
      ['Complete costs',allQuotes.length?`${Math.round(complete*100/allQuotes.length)}%`:'—','Offers with confirmed totals'],
      ['Response time','—','Response timing unavailable'],
      ['Lowest cost',lowest?`${lowest.Currency} ${amounts.format(lowest.confirmed_total)}`:'—',lowest?lowest.Pricing_Basis:'Requires one compatible group'],
      ['Expiring soon',allQuotes.length?expiring:'—',`Within ${expiryWindow} days`]
    ];
    const filterNames = [['Route','route','↗',sourceQuotes.map(routes)],['Transport mode','mode','◇',sourceQuotes.map(q=>q.Transport_Mode)],['Currency','currency','¤',sourceQuotes.map(q=>q.Currency)]];
    const companyOptions=[...companyNames].filter(([key,name])=>key&&name).sort((a,b)=>a[1].localeCompare(b[1]));
    const local=(en,ru,az)=>({ru,az}[document.documentElement.lang]||en);
    const allDates=local('All dates','Все даты','Bütün tarixlər');
    const skipped=allQuotes.filter(q=>!q.not_selected&&!dailyData.accepted_ids?.includes(q.Quotation_ID)&&q.ranking_blockers?.length)
      .sort((a,b)=>String(b.Quotation_Received_Date||'').localeCompare(String(a.Quotation_Received_Date||'')));
    const note=code=>rankingNotes[code]?.[document.documentElement.lang]||rankingNotes[code]?.en;
    const chip=code=>local(({service:"Service level differs",equipment:"Equipment / qty differs",terms:"Terms differ",cost:"Total unconfirmed",review_total:"Review shipment total"})[code]||note(code),note(code),note(code));
    const reasons=skipped.length?`<section id="ranking-reasons" class="card card-border">
      <div class="card-body">
        <h3 class="card-title">${skipped.length===allQuotes.length
          ? local('Why there’s no recommended offer','Почему нет рекомендации','Niyə təklif tövsiyə edilmir?')
          : local('Offers without a recommendation','Предложения без рекомендации','Tövsiyə verilməyən təkliflər')}</h3>
        <p>${local('A recommendation needs two comparable offers with confirmed costs and one lowest total.',
          'Для рекомендации нужны две сопоставимые ставки с подтверждёнными расходами и одна минимальная сумма.',
          'Tövsiyə üçün xərcləri təsdiqlənmiş iki müqayisə edilə bilən təklif lazımdır. Ən aşağı məbləğ yalnız bir təklifdə olmalıdır.')}</p>
        ${rankingNotes.request&&skipped.some(q=>q.ranking_blockers.includes("request")&&!q.supplier_reply?.rfq)?`<p>${local('Link only offers for the same shipment. For future quotes, ask suppliers to include your open request reference on its own line, for example',
          'Связывайте только предложения на одну перевозку. В дальнейшем просите указать номер открытой заявки отдельной строкой, например',
          'Yalnız eyni daşımaya aid təklifləri birləşdirin. Növbəti təkliflərdə açıq sorğunun nömrəsini ayrıca sətirdə göstərməyi xahiş edin, məsələn')} <code>RFQ: RFQ-2026-001</code></p>`:''}
        ${skipped.map(q=>{
          const day=q.Quotation_Received_Date?.slice(0,10);
          const scope=[q.Origin_City,q.Destination_City].filter(Boolean).join(' → ');
          const details=[scope,q.Transport_Mode,q.Service_Type,q.Delivery_Time,q.Cargo_Type,q.Equipment_Type||q.Container_Type].filter(Boolean);
          const reply=q.supplier_reply;
          return `<details class="analytics-offer-details" data-offer-id="${e(q.Quotation_ID)}">
            <summary><strong>${e(q.Quotation_Reference||q.Supplier_Name)}</strong>
              <time>${e(day||'')}</time>
              ${reply?`<span class="cmp-pill received">${local("Reply received","Ответ получен","Cavab alındı")} ${e(reply.rfq||"")}${reply.shipment_total?e(" · "+reply.currency+" "+new Intl.NumberFormat('en-US',{minimumFractionDigits:2}).format(reply.shipment_total)):""}</span>`:""}
              <span class="cmp-pill linkage">${e(note(q.ranking_blockers[0]))}${q.ranking_blockers.length>1?` (+${q.ranking_blockers.length-1})`:''}</span>
            </summary>
            <p class="cmp-route">${e(details.join(' · '))}</p>
            ${reply?.total_evidence?`<div class="cmp-reply"><strong>${local('Supplier total for review','Сумма на проверку','Yoxlanılacaq məbləğ')} · ${e(reply.total_evidence)}</strong>
              ${[...(reply.exclusions||[]),...(reply.variable_charges||[])].map(line=>`<p>${e(line)}</p>`).join('')}</div>`:''}
            <div class="cmp-tags">${q.ranking_blockers.slice(1).map(code=>`<span title="${e(note(code))}" class="${['supplier','cost','review_total','validity'].includes(code)?'warn':''}">${e(chip(code))}</span>`).join('')}</div>
            <div class="cmp-actions">
            ${reply?`<a class="btn btn-ghost btn-sm" href="#/gmail/${encodeURIComponent(reply.cost_message_id||reply.message_id)}">${glyph("mail")}${local("Read supplier reply","Прочитать ответ","Cavabı oxu")}</a>`:""}
            ${reply?.followup_id?`<a class="btn btn-sm btn-primary" href="#/email-draft/${encodeURIComponent(reply.followup_id)}">${local('Review follow-up','Проверить черновик','Qaralamanı yoxla')}</a>`:''}
            ${q.ranking_blockers.includes('request')?`<a class="btn btn-outline btn-sm" href="#/requests${arrivalDates.includes(day)?'?arrival='+e(day):''}">${local('Review and link this offer','Проверить и привязать к заявке','Təklifi yoxla və sorğuya bağla')} →</a>`:''}
            </div>
            ${q.followup_preview && window.freightSession?.can_review_email?`
              <details class="analytics-offer-details">
                <summary>${local('Preview supplier email','Черновик письма поставщику','Təchizatçıya məktubun ilkin mətni')}</summary>
                <textarea readonly class="textarea w-full" rows="8" aria-label="${e(q.followup_preview.subject)}">${e(q.followup_preview.body)}</textarea>
                <button type="button" class="btn btn-primary btn-sm" data-followup="${e(q.Quotation_ID)}">${local('Save or open draft','Сохранить или открыть черновик','Qaralamanı saxla və ya aç')}</button>
                <small>${local('Review before sending. No email is sent here.', 'Проверьте письмо перед отправкой. Здесь оно не отправляется.', 'Göndərməzdən əvvəl yoxlayın. Burada məktub göndərilmir.')}</small>
              </details>`:''}
          </details>`;
        }).join('')}
      </div></section>`:'';
    const summaryCard=`<div class="analytics-between analytics-report-title">
      <h1>${local('Freight Analytics','Аналитика перевозок','Daşıma analitikası')} · <button type="button" id="cmp-route" data-reviewer-allowed>${e(subject)} ${glyph('down')}</button></h1>
      <div class="analytics-actions">
      <button class="btn btn-ghost" type="button" id="analytics-reset" data-reviewer-allowed>↺ New report</button>
      <a class="link link-hover" href="/welcome#how-it-works">How it works</a>
        ${selectedDate&&allQuotes.length?`<div class="analytics-actions">
          <a class="btn btn-outline" href="/api/comparison/supplier-master/export.pdf?${e(exportParams)}">Export PDF</a>
          <button class="btn btn-outline" id="daily-csv" type="button" disabled data-reviewer-allowed>CSV</button>
          <a class="btn btn-primary" href="/api/comparison/supplier-master/export.xlsx?${e(exportParams)}">Export Excel</a></div>`:''}</div></div>
      <form id="analytics-filters" class="analytics-filters" data-reviewer-allowed>
        <label><span>${glyph('period')} Period</span><select class="select" name="arrival" id="arrival-day" ${arrivalDates.length?'':'disabled'}>
          ${arrivalDates.length?option('',allDates,selectedDate)+arrivalDates.map(date=>option(date,date,selectedDate)).join(''):option('','No dated offers','')}</select></label>
        ${filterNames.map(([label,name,icon,values])=>filter(name,label,distinct(values))).join('')}
      </form>
      ${reasons}
      ${!selectedDate&&allQuotes.length?`<p class="cmp-caption">${glyph("date")}${local('Select an arrival date for the daily summary, exports and offer selection.', 'Выберите дату получения для сводки за день, экспорта и выбора предложения.', 'Gündəlik xülasə, ixrac və təklif seçimi üçün daxilolma tarixini seçin.')}</p>
      <div id="all-date-offers">${allDatesTable}</div>`:''}`;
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
      <section class="stats analytics-metrics" aria-label="Comparison metrics">${summary.map(([label,value,note],i)=>`<div class="stat"><div class="stat-title">${label}</div><div class="stat-value">${e(value)}</div>${i===2?`<progress class="progress progress-primary" max="${allQuotes.length||1}" value="${complete}" aria-label="Complete costs"></progress>`:""}<div class="stat-desc">${e(note)}</div></div>`).join('')}</section>
      <div class="analytics-between analytics-breakdown"><label for="analytics-breakdown">Breakdown</label><select class="select" id="analytics-breakdown">${tabs.map(([key,label])=>option(key,label,active)).join('')}</select>
      <p>${groups.length} compatible groups <span>·</span> ${allQuotes.filter(q=>q.confirmed_total==null).length} unconfirmed totals</p></div>
      ${active==='overview'&&recommended.length===1?`<div class="analytics-between analytics-recommended"><span><strong>${e(recommended[0].Supplier_Name)}</strong> · Lowest confirmed total</span><button class="btn btn-sm btn-ghost" type="button" data-why-offer data-reviewer-allowed>Why this offer?</button></div>`:''}
      <div id="analytics-results" tabindex="-1">${filtersActive&&!allQuotes.length?'<p class="alert">No offers match the selected filters. Clear to see available offers.</p>':detail}</div>`);
    const trend = card(`<div class="analytics-between"><h2 class="card-title">Trend by <span>· Supplier</span></h2><div class="analytics-actions">
        <select class="select" id="trend-supplier" aria-label="Trend supplier">${option('','All selected suppliers','')}${[...new Map(allQuotes.map(q=>[supplierKey(q),q.Supplier_Name]))].filter(([key,name])=>key&&name).map(([key,name])=>option(key,name,'')).join('')}</select>
        <select class="select" id="trend-interval" aria-label="Trend interval"><option value="day">Daily</option><option value="week">Weekly</option></select>
      </div></div>
      <div class="join analytics-series" aria-label="Trend metric">${trendMetrics.map(([key,label])=>`<button class="btn join-item ${key==='offers'?'btn-secondary':'btn-ghost'}" type="button" aria-pressed="${key==='offers'}" data-trend="${key}" data-reviewer-allowed>${label}</button>`).join('')}</div>
      <p class="analytics-chart-period">Up to 14 arrival dates through ${e(selectedDate||arrivalDates[0]||'—')}. Completeness is the share with confirmed costs.</p>
      <div id="trend-point" class="analytics-plot-tooltip" aria-live="polite"></div>
      <div id="trend-plot"></div>
      <details><summary>View trend data</summary><div id="trend-data"></div></details>`);
    return summaryCard+panel+trend;
  };
  const bind = () => {
    const filtersForm=document.getElementById('analytics-filters');
    document.getElementById('cmp-route').onclick=()=>{
      const route=filtersForm.elements.route;
      route.focus();
      try {route.showPicker?.();} catch {route.focus();}
    };
    const filterValues=()=>Object.fromEntries(new FormData(filtersForm));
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
    document.getElementById('analytics-clear').onclick=()=>setParams({},['route','mode','currency','supplier','q','scope','shipment']);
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
