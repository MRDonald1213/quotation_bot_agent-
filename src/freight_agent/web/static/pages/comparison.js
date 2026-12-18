window.ComparisonPage=async function(){
  const {e,request,frame,heading,run,notice}=WorkspacePages;
  const params=new URLSearchParams(location.hash.split('?')[1]||'');
  const masterData=await request('/api/comparison/supplier-master');
  const companyPilot=!!window.freightSession?.company_pilot;
  const shipments=params.get('shipment')&&!companyPilot?await request('/api/shipments'):[];
  const suggestedShipment=params.get('shipment');
  const arrivalDates=[...new Set((masterData.quotes||[]).map(quote=>quote.Quotation_Received_Date?.slice(0,10))
    .filter(value=>/^\d{4}-\d{2}-\d{2}$/.test(value||'')))].sort().reverse();
  const requestedDate=params.get('arrival');
  const selectedDate=arrivalDates.includes(requestedDate)
    ? requestedDate : '';
  const dailyData=selectedDate
    ? await request('/api/comparison/supplier-master?arrival_date='+encodeURIComponent(selectedDate))
    : masterData;
  const analytics=window.ComparisonAnalytics({params, masterData, dailyData, selectedDate, arrivalDates, e});
  const reportData=analytics.filtersActive && analytics.quotes.length
    ? await request('/api/comparison/supplier-master?'+analytics.exportParams)
    : analytics.filtersActive ? {...dailyData, quotes:[], groups:[]} : dailyData;
  const accepted=new Set(dailyData.accepted_ids||[]);
  const recommendationIds=new Set((reportData.groups||[])
    .filter(group=>group.recommended_quote_id&&!dailyData.groups.find(original=>original.quotation_ids.includes(group.recommended_quote_id))?.quotation_ids.some(id=>accepted.has(id)))
    .map(group=>group.recommended_quote_id));
  const recommendationBadge=quote=>recommendationIds.has(quote.Quotation_ID)
    ? '<span class="badge badge-primary badge-soft" title="Lowest confirmed total among comparable offers with confirmed costs">Recommended · lowest confirmed total</span>'
    : '';
  const canAcceptQuote=quote=>!quote.not_selected&&(!companyPilot||quote.confirmed_total!=null);
  const canDecide=(window.freightSession?.can_accept_offer ?? window.freightSession?.role==='admin')&&!window.freightSession?.public_demo_mode;
  heading('Freight Analytics','Compare supplier offers by arrival date.');
  const allQuotes=reportData.quotes||[];
  const byMasterId=new Map(allQuotes.map(q=>[q.Quotation_ID,q]));
  const isSynthetic=quote=>/synthetic|fictional/i.test(`${quote.Record_Data_Status||''} ${quote.Data_Source||''}`);
  const fieldStatus=(quote,key)=>quote.field_status?.[key]||{};
  const plainValue=(quote,key,fallback='Not stated')=>{
    const value=quote?.[key];
    return value==null||String(value).trim()===''?`<span class="comparison-not-stated">${e(fallback)}</span>`:e(value);
  };
  const fieldStatusLabel=status=>({high_confidence:'Evidence supported',uncertain:'Needs review',missing:'Missing',not_applicable:'Not applicable',not_stated:'Not stated',unverified:'Unverified',demo:'Synthetic data'}[status]||'Not assessed');
  const statusCell=(quote,key)=>{
    const status=fieldStatus(quote,key).status;
    return `<span class="badge badge-neutral badge-outline comparison-field-status">${e(fieldStatusLabel(status||'not_stated'))}</span>`;
  };
  const formatAmount=value=>{
    const raw=String(value??'').trim();
    if(!raw)return 'Not stated';
    if(!/^-?\d{1,3}(?:,\d{3})*(?:\.\d+)?$|^-?\d+(?:\.\d+)?$/.test(raw))return raw;
    const amount=Number(raw.replaceAll(',',''));
    return Number.isFinite(amount)?new Intl.NumberFormat('en-US',{minimumFractionDigits:2,maximumFractionDigits:2}).format(amount):raw;
  };
  const priceLabel=(quote,showTotal=false)=>{
    if(quote.Quoted_Price==null||String(quote.Quoted_Price).trim()==='')return '<span class="comparison-not-stated">Not stated</span>';
    const currency=String(quote.Currency||'').trim().toUpperCase();
    const amount=`${currency?`${e(currency)} `:''}${e(formatAmount(quote.Quoted_Price))}`;
    const normalized=quote.USD_Converted_Price||quote.Converted_Price_USD||quote.Price_USD;
    const reply=quote.supplier_reply;
    const total=reply?.shipment_total??quote.confirmed_total;
    const allIn=showTotal&&total!=null?`<small class="cmp-allin">All-in: ${e(reply?.currency||currency)} ${e(formatAmount(total))}</small>`:'';
    const usd=normalized?`USD ${e(formatAmount(normalized))}`:'USD eq. unavailable';
    return `<strong class="comparison-price">${amount}</strong>${allIn}${currency==='USD'?'':`<small class="comparison-price-note">${usd}</small>`}`;
  };
  const routeLocation=(quote,city,country)=>[quote[city],quote[country]].filter(value=>String(value||'').trim()).join(', ')||'Not stated';
  const formatDate=value=>{
    if(!value)return 'Not stated';
    const dateMatch=String(value).match(/^\d{4}-\d{2}-\d{2}/);
    if(!dateMatch)return String(value);
    const date=new Date(`${dateMatch[0]}T12:00:00Z`);
    return Number.isNaN(date.getTime())?String(value):dateMatch[0].split('-').reverse().join('.');
  };
  const transitValue=quote=>{
    const min=String(quote.Transit_Time_Min_Days||'').trim(),max=String(quote.Transit_Time_Max_Days||'').trim();
    if(min||max){
      const unit=/business/i.test(min+" "+max)?"business days":"days";
      const range=[...new Set([min,max].filter(Boolean).map(v=>v.replace(/(?:\s+(?:business\s+)?days?)+$/i,"")))].join("–");
      return e(/^[0-9.–]+$/.test(range)?`${range} ${unit}`:range);
    }
    return plainValue(quote,'Delivery_Time');
  };
  const reviewLabel=({ru:'За всю перевозку · проверьте условия',az:'Ümumi daşıma haqqı · şərtləri yoxlayın'}[document.documentElement.lang]||'Shipment total · review terms');
  const replyTotal=q=>{
    const r=q.supplier_reply;
    return r?.shipment_total ? `<strong>${e(r.currency)} ${e(new Intl.NumberFormat('en-US',{minimumFractionDigits:2}).format(r.shipment_total))}</strong><br><small>${e(reviewLabel)}</small>` : '';
  };
  const replyTerms=q=>[...(q.supplier_reply?.exclusions||[]),...(q.supplier_reply?.variable_charges||[])].map(line=>`<p>${e(line)}</p>`).join('');
  const overallStatus=quote=>{
    if(accepted.has(quote.Quotation_ID))return 'Accepted';
    if(quote.not_selected)return ({az:'Seçilməyib',ru:'Не выбрано'}[document.documentElement.lang]||'Not selected');
    if(quote.review_stage==='ready_for_approval')return 'Awaiting approval';
    if(quote.review_stage==='approved')return 'Approved · awaiting import';
    if(isSynthetic(quote))return 'Synthetic demo';
    if(quote.availability_status==='expired')return 'Expired';
    if(quote.availability_status==='upcoming')return 'Validity not started';
    if(quote.availability_status==='unknown')return 'Validity not stated';
    const needsReview=Object.values(quote.field_status||{}).some(state=>['missing','uncertain','unverified'].includes(state?.status));
    if(quote.supplier_reply?.shipment_total && quote.confirmed_total==null)return reviewLabel;
    if(quote.total_cost_status==='unknown')return 'Total cost unconfirmed';
    if(quote.supplier_verification && !['approved','preferred'].includes(quote.supplier_verification.toLowerCase()))return 'Supplier verification needed';
    if(needsReview)return 'Needs review';
    return quote.comparison_group?'Comparable':'Not grouped';
  };
  const evidenceDetails=quote=>{
    const items=Object.entries(quote.evidence||{}).flatMap(([field,entries])=>(Array.isArray(entries)?entries:[]).map(item=>({field,...item})));
    const excerpts=items.length?items.map(item=>`<blockquote class="comparison-evidence-item"><strong>${e(String(item.field||'Field').replaceAll('_',' '))}</strong><p>${e(item.snippet||'')}</p><small>${e(item.filename||'Source document')}${item.page_or_sheet?` · ${e(item.page_or_sheet)}`:''}</small></blockquote>`).join(''):'<p class="comparison-muted">No source excerpts are stored for this quotation.</p>';
    return `<section class="comparison-detail-card"><h4>Source email and evidence</h4><dl class="comparison-detail-list"><dt>Arrival date</dt><dd>${e(formatDate(quote.Quotation_Received_Date))}</dd><dt>Source</dt><dd>${plainValue(quote,'Data_Source','Source not recorded')}</dd><dt>Quotation reference</dt><dd>${plainValue(quote,'Quotation_Reference')}</dd><dt>Record provenance</dt><dd>${plainValue(quote,'Record_Data_Status','Supplier quotation')}</dd></dl><div class="comparison-evidence-list">${excerpts}</div></section>`;
  };
  const validationDetails=quote=>{
    const entries=Object.entries(quote.field_status||{});
    const issues=entries.filter(([,state])=>['missing','uncertain','unverified'].includes(state.status));
    const diagnosticRows=entries.map(([key,state])=>`<tr><th scope="row">${e(key.replaceAll('_',' '))}</th><td>${e(fieldStatusLabel(state.status))}</td><td>${state.confidence==null?'Not available':`${e(state.confidence)}%`}</td></tr>`).join('');
    const issueRows=issues.map(([key,state])=>`<tr><th scope="row">${e(key.replaceAll('_',' '))}</th><td>${plainValue(quote,key)}</td><td>${statusCell(quote,key)}</td></tr>`).join('');
    return `<section class="comparison-detail-card"><h4>Extraction and validation</h4>${issues.length?`<div class="carousel"><table class="table table-sm comparison-field-table"><thead><tr><th>Field</th><th>Extracted value</th><th>Validation</th></tr></thead><tbody>${issueRows}</tbody></table></div>`:'<p class="comparison-muted">No missing, uncertain, or unverified fields are recorded.</p>'}<details class="comparison-diagnostics"><summary>Technical extraction diagnostics</summary><p class="comparison-muted">Confidence measures extraction confidence only; it does not mean a value is independently verified.</p><div class="carousel"><table class="table table-xs comparison-field-table"><thead><tr><th>Field</th><th>Evidence status</th><th>Extraction confidence</th></tr></thead><tbody>${diagnosticRows}</tbody></table></div></details></section>`;
  };
  const quoteDetails=quote=>{
    const originalCurrency=String(quote.Currency||'').toUpperCase();
    const normalized=quote.USD_Converted_Price||quote.Converted_Price_USD||quote.Price_USD;
    const hasQuotedPrice=quote.Quoted_Price!=null&&String(quote.Quoted_Price).trim()!=='';
    const usdValue=originalCurrency==='USD'&&hasQuotedPrice?`USD ${e(formatAmount(quote.Quoted_Price))}`:normalized!=null&&String(normalized).trim()!==''?`USD ${e(formatAmount(normalized))}`:'Not available in supplier directory data';
    const origin=`${e(routeLocation(quote,'Origin_City','Origin_Country'))}${quote.Origin_Port?` · ${e(quote.Origin_Port)}`:''}`;
    const destination=`${e(routeLocation(quote,'Destination_City','Destination_Country'))}${quote.Destination_Port?` · ${e(quote.Destination_Port)}`:''}`;
    const detail=(label,key)=>`<div><dt>${e(label)}</dt><dd>${plainValue(quote,key)}</dd></div>`;
    return `<div class="comparison-expanded-content"><div class="comparison-details-grid">
      <section class="comparison-detail-card"><h4>Route and service</h4><dl class="comparison-detail-list"><dt>Origin</dt><dd>${origin}</dd><dt>Destination</dt><dd>${destination}</dd>${detail('Transport mode','Transport_Mode')}${detail('Service','Service_Type')}${detail('Cargo','Cargo_Type')}${detail('Fuel','Fuel_Type')}${detail('Equipment','Equipment_Type')}${detail('Container type','Container_Type')}${detail('Weight','Cargo_Weight')}${detail('Volume','Cargo_Volume')}</dl></section>
      <section class="comparison-detail-card"><h4>Price and charges</h4><dl class="comparison-detail-list"><dt>Confirmed total</dt><dd>${quote.confirmed_total==null?(replyTotal(quote)||'Unconfirmed'):e(quote.Currency+' '+formatAmount(quote.confirmed_total))}${replyTerms(quote)}</dd><dt>Original quoted price</dt><dd>${priceLabel(quote)}</dd><dt>USD equivalent</dt><dd>${e(usdValue)}</dd>${detail('Pricing basis','Pricing_Basis')}${detail('Fuel surcharge','Fuel_Surcharge')}${detail('Additional charges','Additional_Charges')}${detail('Included charges','Included_Charges')}${detail('Excluded charges','Excluded_Charges')}</dl></section>
      <section class="comparison-detail-card"><h4>Payment and validity</h4><dl class="comparison-detail-list">${detail('Payment terms','Payment_Terms')}<dt>Valid until</dt><dd>${quote.Quotation_Valid_Until?`Until ${e(formatDate(quote.Quotation_Valid_Until))}`:'Not stated'}</dd>${detail('Validity period','Quotation_Validity_Period')}${detail('Incoterms','Incoterms')}${detail('Insurance included','Insurance_Included')}${detail('Transit time','Delivery_Time')}<dt>Transit range</dt><dd>${transitValue(quote)}</dd></dl></section>
      ${validationDetails(quote)}${evidenceDetails(quote)}
    </div></div>`;
  };
  const masterQuoteRow=(quote, compact)=>{
    const id=String(quote.Quotation_ID||'quotation');
    const modeAndCargo=[quote.Transport_Mode,quote.Service_Type,quote.Cargo_Type,quote.Equipment_Type||quote.Container_Type].filter(Boolean).join(' · ')||'Service details not stated';
    const route=`${routeLocation(quote,'Origin_City','Origin_Country')} → ${routeLocation(quote,'Destination_City','Destination_Country')}`;
    const status=overallStatus(quote);
    const group=dailyData.groups?.find(g=>g.quotation_ids.includes(quote.Quotation_ID));
    const choose=selectedDate&&canDecide&&canAcceptQuote(quote)&&quote.review_stage==='imported'&&group&&!group.quotation_ids.some(id=>accepted.has(id))
      ? `<button class="btn btn-primary btn-sm" type="button" data-accept-offer="${e(id)}">Accept offer</button>`:'';
    const day=quote.Quotation_Received_Date?.slice(0,10);
    const dayLink=!selectedDate&&arrivalDates.includes(day)
      ? `<a class="link link-primary" href="#/comparison?arrival=${e(day)}">${e(day)}</a><br>`:'';
    const supplier=`${dayLink}<strong class="comparison-supplier-name">${e(quote.Supplier_Name||'Supplier not identified')}</strong>
      <small>${e(quote.Quotation_Reference||quote.Quotation_ID||'Reference not available')}</small>`;
    const actions=`<div class="card-actions"><button class="btn btn-sm btn-outline" data-reviewer-allowed type="button" aria-haspopup="dialog" aria-controls="comparison-drawer" data-comparison-detail="${e(id)}">Details</button>${choose}</div>`;
    const tone=quote.not_selected?'cmp-time':status===reviewLabel?'review':status==='Supplier verification needed'?'linkage':['Comparable','Accepted'].includes(status)?'received':'pending';
    const statusLabel=`<div class="card-actions">${recommendationBadge(quote)}<span class="cmp-pill ${tone}">${e(status)}</span></div>`;
    const total=quote.confirmed_total==null?(replyTotal(quote)||'Unconfirmed'):e(quote.Currency+' '+formatAmount(quote.confirmed_total));
    return `<tr>
      <td>${supplier}</td>
      ${compact?`<td><strong>${total}</strong></td>`:`<td><strong>${e(route)}</strong><small>${e(modeAndCargo)}</small></td><td>${priceLabel(quote,true)}</td><td>${plainValue(quote,'Pricing_Basis')}</td>`}
      <td><span class="cmp-time">${transitValue(quote)}</span></td>
      ${compact?'':`<td>${quote.Quotation_Valid_Until?e(formatDate(quote.Quotation_Valid_Until)):'Not stated'}</td>`}
      <td>${statusLabel}</td>
      <td>${actions}</td>
    </tr>`;
  };
  const masterTable=(quotes,compact=false)=>{
    const columns=compact?['Supplier','Confirmed total','Transit','Status','Actions']:
      ['Supplier','Route and service','Quoted rate','Pricing basis','Transit','Validity','Status','Actions'];
    return `<div class="carousel cmp-grid" role="region" aria-label="Supplier offer table" tabindex="0">
      <table class="table table-sm"><thead><tr>${columns.map(label=>`<th scope="col">${label}</th>`).join('')}</tr></thead>
      <tbody>${quotes.map(quote=>masterQuoteRow(quote,compact)).join('')}</tbody></table>
    </div>`;
  };
  const comparisonMatrix=(quotes,group)=>{
    const rows=[
      ['Quoted rate',priceLabel],
      ['Pricing basis',q=>plainValue(q,'Pricing_Basis')],
      ['Fuel surcharge',q=>plainValue(q,'Fuel_Surcharge','Unknown')],
      ['Additional charges',q=>plainValue(q,'Additional_Charges','Unknown')],
      ['Confirmed total',q=>q.confirmed_total==null?(replyTotal(q)||'Unconfirmed'):e(q.Currency+' '+formatAmount(q.confirmed_total))],
      ['Transit',transitValue],
      ['Valid until',q=>e(formatDate(q.Quotation_Valid_Until))],
      ['Exclusions',q=>plainValue(q,'Excluded_Charges')],
      ['Status',q=>e(overallStatus(q))]
    ];
    const originalGroup=dailyData.groups.find(original=>original.quotation_ids.includes(group.quotation_ids[0]));
    const groupAccepted=originalGroup?.quotation_ids.some(id=>accepted.has(id));
    const actions=q=>`<div class="card-actions">
      <button class="btn btn-sm btn-outline" type="button" data-reviewer-allowed aria-haspopup="dialog" aria-controls="comparison-drawer" data-comparison-detail="${e(q.Quotation_ID)}">Details</button>
      ${selectedDate&&canDecide&&!groupAccepted&&canAcceptQuote(q)&&q.review_stage==='imported'?`<button class="btn btn-sm btn-primary" type="button" data-accept-offer="${e(q.Quotation_ID)}">Accept offer</button>`:''}
    </div>`;
    return `<div class="table-scroll comparison-matrix" role="region" aria-label="Supplier comparison matrix" tabindex="0">
      <table class="table"><thead><tr><th scope="col">Offer details</th>
      ${quotes.map(q=>`<th scope="col">${e(q.Supplier_Name||'Supplier not identified')}<small>${e(q.Quotation_Reference)}</small>${recommendationBadge(q)}${recommendationIds.has(q.Quotation_ID)?'<button class="btn btn-sm btn-ghost" data-why-offer data-reviewer-allowed type="button">Why this offer?</button>':''}</th>`).join('')}</tr></thead>
      <tbody>${rows.map(([label,value])=>`<tr><th scope="row">${label}</th>${quotes.map(q=>`<td>${value(q)}</td>`).join('')}</tr>`).join('')}
      <tr><th scope="row">Actions</th>${quotes.map(q=>`<td>${actions(q)}</td>`).join('')}</tr></tbody></table>
    </div>`;
  };
  const renderedGroupIds=new Set();
  const renderGroup=(group,synthetic)=>{
    const groupQuotes=group.quotes||[];
    const groupSynthetic=groupQuotes.some(isSynthetic),groupReal=groupQuotes.some(quote=>!isSynthetic(quote));
    if(groupSynthetic&&groupReal)return '';
    const quotes=groupQuotes.filter(quote=>isSynthetic(quote)===synthetic);
    if(quotes.length<2)return '';
    quotes.forEach(quote=>renderedGroupIds.add(quote.Quotation_ID));
    const bars=quotes.filter(quote=>quote.confirmed_total!=null);
    const costChart=`<section class="card"><div class="card-body">
      <h3 class="card-title">Confirmed costs</h3>
      <p class="">${e(group.currency)} · ${e(group.pricing_basis)}</p>
      ${bars.map(quote=>`<label class="card-body">
        <span class="card-actions"><span>${e(quote.Supplier_Name)}</span>
        <strong>${e(formatAmount(quote.confirmed_total))}</strong></span>
        <progress class="progress ${recommendationIds.has(quote.Quotation_ID)?'progress-secondary':'progress-info'}" value="${e(quote.confirmed_total)}" max="${e(group.chart_max_total)}"></progress>
      </label>`).join('')}
      ${bars.length?'':'<p>No confirmed totals for this group.</p>'}
      ${group.quotes_with_unknown_total?`<p class="">${group.quotes_with_unknown_total} offers with unconfirmed costs are omitted from the chart.</p>`:''}
      </div></section>`;
    const kind=synthetic?'demo offers':'offers';
    return `<details class="collapse collapse-arrow" open>
      <summary class="collapse-title"><strong>${e(group.route)}</strong><br>
        <small>${e(group.transport_mode)} · ${e(group.cargo_type)} · ${e(group.equipment||'Equipment not stated')} · ${quotes.length} ${kind}</small>
      </summary>
      <div class="collapse-content">
        <div class="comparison-panels">
          ${costChart}
          <section class="card"><div class="card-body">
            <h3 class="card-title">Supplier comparison</h3>${comparisonMatrix(quotes,group)}
          </div></section>
        </div>
      </div>
    </details>`;
  };
  const realGroups=(reportData.groups||[]).map(group=>renderGroup(group,false)).join('');
  const demoGroups=(reportData.groups||[]).map(group=>renderGroup(group,true)).join('');
  const realUngrouped=allQuotes.filter(quote=>!isSynthetic(quote)&&!renderedGroupIds.has(quote.Quotation_ID));
  const demoUngrouped=allQuotes.filter(quote=>isSynthetic(quote)&&!renderedGroupIds.has(quote.Quotation_ID));
  const realOtherHTML=realUngrouped.length?`<details class="collapse collapse-arrow comparison-group"><summary class="collapse-title"><strong>Other supplier quotations</strong><small>${realUngrouped.length} quotation(s) not grouped with another offer</small></summary><div class="collapse-content"><p class="comparison-reading-guide">These records remain visible, but the service has not grouped them with another offer for comparison.</p>${masterTable(realUngrouped)}</div></details>`:'';
  const demoQuotes=allQuotes.filter(isSynthetic);
  const demoOtherHTML=demoUngrouped.length?`<details class="collapse collapse-arrow comparison-group"><summary class="collapse-title"><strong>Other fictional demo quotations</strong><small>${demoUngrouped.length} sample quotation(s)</small></summary><div class="collapse-content">${masterTable(demoUngrouped)}</div></details>`:'';
  const liveQuotes=allQuotes.filter(quote=>!isSynthetic(quote));
  const realSection=liveQuotes.length?`<section class="comparison-record-section"><div class="comparison-section-heading"><h3>Supplier quotations</h3><span>${liveQuotes.length} record(s)</span></div>${realGroups}${realOtherHTML}</section>`:'';
  const demoSection=demoQuotes.length?`<section class="comparison-record-section comparison-demo-section"><div class="alert comparison-demo-notice"><span><strong>Fictional demo data</strong><br>These sample offers are synthetic and are kept separate from supplier quotations.</span><span>${demoQuotes.length} sample record(s)</span></div>${demoGroups}${demoOtherHTML}</section>`:'';
  const emptyState=!allQuotes.length?'<div class="alert comparison-empty-state">No quotation records are available for comparison yet. Offers appear automatically when their required information is resolved.</div>':'';
  const masterHTML=`<div class="card-body">${emptyState}${realSection}${demoSection}</div>`;
  const briefingHTML=selectedDate&&allQuotes.length?`<section class="analytics-card card card-border" tabindex="-1" id="recommendation-panel"><div class="card-body">
    <h2 class="card-title">Buying recommendation</h2><div id="daily-brief" role="status">Preparing the comparison…</div>
    </div></section>`:'';
  const analyticsHTML=analytics.renderReport({allQuotes,rankingNotes:reportData.ranking_notes,allDatesTable:selectedDate?null:masterTable([...allQuotes].sort((a,b)=>String(b.Quotation_Received_Date||'').localeCompare(String(a.Quotation_Received_Date||'')))),groups:reportData.groups||[],masterHTML,overviewStatus:overallStatus,recommendationIds});
  frame(`<div class="comparison-page">${analyticsHTML}${briefingHTML}${shipments.length?`<section class="comparison-setup"><div class="workspace-toolbar comparison-controls"><label>Shipment / lane<select id="compare-shipment">${shipments.map(s=>`<option value="${e(s.id)}" ${s.id===suggestedShipment?'selected':''}>${e(s.label||s.route||s.reference)}</option>`).join('')}</select></label><label>Pricing basis<input id="compare-unit" placeholder="Optional, e.g. shipment"></label></div><form id="comparison-question" class="comparison-question" data-reviewer-allowed><label for="comparison-query">What would you like to compare?</label><div><input id="comparison-query" aria-label="Comparison question" value="${e(params.get('question')||'Compare the current quotations')}"><button class="btn btn-primary" type="submit" data-reviewer-allowed>Compare quotations</button></div></form></section><div id="comparison-summary" class="comparison-summary" role="status"></div><div class="workspace-tabs comparison-tabs" role="tablist" aria-label="Comparison information"><button role="tab" data-compare-tab="overview" aria-selected="true">Overview</button><button role="tab" data-compare-tab="commercial">Price and charges</button><button role="tab" data-compare-tab="service">Route and service</button><button role="tab" data-compare-tab="supplier">Commercial terms</button><button role="tab" data-compare-tab="evidence">Evidence and caveats</button></div><section class="panel table-scroll comparison-results" id="comparison-results"><p>Choose a shipment to compare quotations.</p></section>`:''}<dialog id="comparison-drawer" class="modal modal-end comparison-drawer" aria-labelledby="comparison-drawer-title"><div class="modal-box"><header class="card-actions"><h3 id="comparison-drawer-title"></h3><button id="close-comparison-drawer" class="btn btn-ghost" type="button" data-reviewer-allowed>Close</button></header><div id="comparison-drawer-body"></div></div></dialog></div>`);
  analytics.bind();
  document.querySelectorAll('[data-followup]').forEach(button=>button.onclick=()=>run(button,async()=>{
    const draft=await request('/api/comparison/followup',{quotation_id:button.dataset.followup});
    location.hash='#/email-draft/'+encodeURIComponent(draft.id);
  }));
  const brief=document.getElementById('daily-brief');
  if(brief){
    const csvButton=document.getElementById('daily-csv');
    request('/api/comparison/daily/briefing?'+analytics.exportParams).then(result=>{
      brief.innerHTML=`<strong>${e(result.source)}</strong><ul class="list">${result.lines.map(line=>`<li class="list-row">${e(line)}</li>`).join('')}</ul>`;
      csvButton.disabled=false;
      csvButton.onclick=()=>{
        const rows=[['Arrival date','Supplier','Reference','Route','Currency','Quoted price','Pricing basis','Confirmed total','Supplier shipment total (review)','Exclusions','Variable charges','Transit','Valid until','Status'],
          ...allQuotes.map(q=>[selectedDate,q.Supplier_Name,q.Quotation_Reference,[q.Origin_City,q.Destination_City].join(' → '),q.Currency,q.Quoted_Price,q.Pricing_Basis,q.confirmed_total,q.supplier_reply?.shipment_total,q.supplier_reply?.exclusions?.join(" · "),q.supplier_reply?.variable_charges?.join(" · "),q.Delivery_Time,q.Quotation_Valid_Until,overallStatus(q)]),
          [],[result.source],...result.lines.map(line=>[line])];
        const cell=value=>{
          let raw=String(value??'');
          if(/^[\s]*[=+@-]|^[\t\r\n]/.test(raw))raw="'"+raw;
          return '"'+raw.replaceAll('"','""')+'"';
        };
        const url=URL.createObjectURL(new Blob(['\uFEFF',rows.map(row=>row.map(cell).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}));
        const link=document.createElement('a');link.href=url;link.download='quotation-comparison-'+selectedDate+'.csv';link.click();
        setTimeout(()=>URL.revokeObjectURL(url),1000);
      };
    }).catch(error=>{if(error.name!=='AbortError')brief.textContent='Summary unavailable. Reload to retry. The offer details remain available.';});
  }
  document.querySelectorAll('[data-accept-offer]').forEach(button=>button.onclick=()=>{
    const quote=byMasterId.get(button.dataset.acceptOffer);
    if(!quote)return;
    run(button,async()=>{
      const group=dailyData.groups.find(item=>item.quotation_ids.includes(quote.Quotation_ID));
      const confirmed=quote.confirmed_total==null?'Unconfirmed':quote.Currency+' '+formatAmount(quote.confirmed_total);
      const body=`<dl class="list">
        <div class="list-row"><dt>Supplier</dt><dd>${e(quote.Supplier_Name)}</dd></div>
        <div class="list-row"><dt>Confirmed total</dt><dd>${e(confirmed)} · ${e(quote.Pricing_Basis)}${replyTotal(quote)?`<br>${replyTotal(quote)}${replyTerms(quote)}`:""}</dd></div>
        <div class="list-row"><dt>Valid until</dt><dd>${e(formatDate(quote.Quotation_Valid_Until))}</dd></div>
        <div class="list-row"><dt>Payment terms</dt><dd>${plainValue(quote,'Payment_Terms')}</dd></div>
        </dl><p>This records your selection. Other imported offers in this group will appear in Archived as “Not selected”.</p>`;
      if(!await confirmDialog({title:"Accept supplier offer",body,confirmLabel:"Confirm selection"}))return;
      await request('/api/comparison/daily/accept?arrival_date='+encodeURIComponent(selectedDate),
        {quotation_id:quote.Quotation_ID,revision:group?.revision});
      await window.ComparisonPage();
    });
  });
  document.querySelectorAll('[data-why-offer]').forEach(button=>button.onclick=()=>{
    document.getElementById('recommendation-panel')?.focus();
  });
  const drawer=document.getElementById('comparison-drawer');
  document.getElementById('close-comparison-drawer').onclick=()=>drawer.close();
  document.querySelectorAll('[data-comparison-detail]').forEach(button=>button.addEventListener('click',()=>{
    const quote=byMasterId.get(button.dataset.comparisonDetail);
    if(!quote)return;
    document.getElementById('comparison-drawer-title').textContent=quote.Supplier_Name||quote.Quotation_Reference||'Quotation';
    document.getElementById('comparison-drawer-body').innerHTML=quoteDetails(quote);
    drawer.showModal();
  }));
  if(!shipments.length)return;
  let report=null,details={},currentTab='overview',focusTerms=[];
  const field=(quote,key)=>quote?.fields?.find(f=>f.field===key);
  const sourceEvidence=quote=>quote?.fields?.flatMap(f=>f.evidence.map(ev=>({field:f.field,...ev})))||[];
  const comparisonLink=(shipment,question)=>`#/comparison?shipment=${encodeURIComponent(shipment)}&question=${encodeURIComponent(question)}`;
  const tabForQuestion=q=>{const v=q.toLowerCase();if(/payment|terms|incoterm|insurance|validity/.test(v))return 'supplier';if(/evidence|source|missing|uncertain/.test(v))return 'evidence';if(/price|cost|charge|currency|surcharge|basis|fuel/.test(v))return /fuel/.test(v)?'service':'commercial';if(/route|transit|time|fast|mode|equipment|cargo|service/.test(v))return 'service';return 'overview';};
  const focusForQuestion=q=>{const v=q.toLowerCase();if(/payment|prepay|credit|net \d/.test(v))return ['payment terms'];if(/incoterm|insurance|validity/.test(v))return ['incoterms','insurance','validity'];if(/transit|delivery time|fast|time/.test(v))return ['transit','delivery'];if(/route|origin|destination|lane/.test(v))return ['route','origin','destination'];if(/mode|equipment|cargo|service/.test(v))return ['transport mode','equipment','cargo','services'];if(/fuel/.test(v))return ['fuel','surcharge'];if(/price|cost|charge|currency|basis/.test(v))return ['price','charge','subtotal','currency','basis'];if(/evidence|source|missing|uncertain/.test(v))return ['evidence','missing','uncertain'];return [];};
  const render=()=>{
    if(!report)return;const rows=report.rows||[];const selected=new Set(report.selected_ids||[]);const target=document.getElementById('comparison-results');
    const rowClass=r=>selected.has(r.quotation_id)?'comparison-focus-row':'';
    const quotation=(r)=>details[r.quotation_id];
    let columns=[];
    if(currentTab==='overview')columns=[['Supplier / reference',r=>`<a href="#/quotations/${e(r.quotation_id)}">${e(r.carrier_name||r.quote_reference||'Supplier not identified')}</a>${selected.has(r.quotation_id)?'<span class="supplier-status info">AI focus</span>':''}`],['Comparable price',r=>r.converted_subtotal==null?'<span class="meta">Not comparable</span>':`${e(formatAmount(r.converted_subtotal))} ${e(report.currency||'')} / ${e(r.pricing_unit||'basis unavailable')}`],['Transit estimate',r=>e(r.transit_time||'Not stated')],['Comparison status',r=>e(r.exclusions?.join('; ')||String(r.comparison_status).replaceAll('_',' '))]];
    else if(currentTab==='commercial')columns=[['Supplier / reference',r=>`<a href="#/quotations/${e(r.quotation_id)}">${e(r.carrier_name||r.quote_reference||'Quotation')}</a>`],['Base price',r=>r.base_price==null?'Not extracted':`${e(formatAmount(r.base_price))} ${e(r.currency||'')}`],['Confirmed added charges',r=>r.known_additional_total==null?'Not stated':`${e(formatAmount(r.known_additional_total))} ${e(r.currency||'')}`],['Known subtotal',r=>r.known_subtotal==null?'Not available':`${e(formatAmount(r.known_subtotal))} ${e(r.currency||'')}`],['Converted total',r=>r.converted_subtotal==null?`Not comparable${r.fx_note?` · ${e(r.fx_note)}`:''}`:`${e(formatAmount(r.converted_subtotal))} ${e(report.currency||'')}`],['Pricing basis',r=>e(r.pricing_unit||'Not stated')],['Other charge uncertainty',r=>e(r.uncertain_charges?.join('; ')||'No unresolved charge detail')]];
    else if(currentTab==='service')columns=[['Supplier / reference',r=>`<a href="#/quotations/${e(r.quotation_id)}">${e(r.carrier_name||r.quote_reference||'Quotation')}</a>`],['Freight route',r=>`${val(quotation(r),'origin')} → ${val(quotation(r),'destination')}`],['Delivery scope',r=>e(String(r.delivery_scope||'not stated').replaceAll('_',' '))],['Transport mode',r=>val(quotation(r),'transport_type')],['Service',r=>val(quotation(r),'service_type')],['Cargo / equipment',r=>`${val(quotation(r),'cargo_type')} · ${val(quotation(r),'equipment_type')} · ${val(quotation(r),'container_type')}`],['Fuel',r=>val(quotation(r),'fuel_type')],['Transit estimate',r=>e(r.transit_time||'Not stated')],['Delivery time',r=>val(quotation(r),'delivery_time')],['Weight / volume',r=>`${val(quotation(r),'weight_kg')} · ${val(quotation(r),'volume_m3')}`],['Included services',r=>e(r.included_services?.join(', ')||'Not stated')],['Excluded services',r=>e(r.excluded_services?.join(', ')||'Not stated')]];
    else if(currentTab==='supplier')columns=[['Supplier / reference',r=>`<a href="#/quotations/${e(r.quotation_id)}">${e(r.carrier_name||r.quote_reference||'Quotation')}</a>`],['Payment terms',r=>val(quotation(r),'payment_terms')],['Fuel surcharge',r=>val(quotation(r),'fuel_surcharge')],['Additional charges',r=>e(r.additional_charges?.join('; ')||'Not stated')],['Quotation validity',r=>`${r.valid_until?`Until ${e(formatDate(r.valid_until))}`:'Not stated'} · ${val(quotation(r),'quotation_validity_period')}`],['Incoterms',r=>val(quotation(r),'incoterms')],['Insurance',r=>val(quotation(r),'insurance_included')],['Estimated delivery date',r=>val(quotation(r),'estimated_delivery_date')]];
    else columns=[['Supplier / reference',r=>`<a href="#/quotations/${e(r.quotation_id)}">${e(r.carrier_name||r.quote_reference||'Quotation')}</a>`],['Extracted source excerpts',r=>sourceEvidence(quotation(r)).length?sourceEvidence(quotation(r)).slice(0,3).map(ev=>`<details class="comparison-evidence"><summary>${e(ev.field.replaceAll('_',' '))} · ${e(ev.source_filename||'Original document')}</summary><blockquote>${e(ev.snippet||'')}</blockquote><small>${e(ev.page_or_sheet||'Location not recorded')} · ${e(ev.validation_status||'Evidence status unavailable')}</small></details>`).join(''):'No evidence excerpts found'],['Evidence references',r=>e(r.evidence_refs?.join(' · ')||'No evidence references available')],['Missing or uncertain details',r=>e([...(r.exclusions||[]),...(r.unresolved_critical_gaps||[]),...(r.unresolved_other_gaps||[])].join('; ')||'No comparison caveat recorded')],['FX caveat',r=>e(r.fx_note||r.usd_note||'No FX note')]];
    target.innerHTML=rows.length?`<div class="comparison-route-banner"><span><strong>${e(report.route)}</strong><small>${e(report.rows.length)} quotation(s) · target currency ${e(report.currency||'not selected')}</small></span><a class="btn btn-sm btn-outline" href="${comparisonLink(document.getElementById('compare-shipment').value,document.getElementById('comparison-query').value)}">Share current view</a></div><div class="table-scroll"><table class="workspace-table comparison-detail-table"><thead><tr>${columns.map(([title])=>`<th>${e(title)}</th>`).join('')}</tr></thead><tbody>${rows.map(r=>`<tr class="${rowClass(r)}">${columns.map(([title,value])=>`<td class="${focusTerms.some(term=>title.toLowerCase().includes(term))?'comparison-focus-cell':''}">${value(r)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>${currentTab==='overview'?`<div class="comparison-recommendation">${report.explanation?`<h3>What this comparison shows</h3><p>${e(report.explanation)}</p>`:''}${report.recommendation?`<p><strong>Price recommendation:</strong> ${e(report.recommendation)}</p>`:''}${(report.recommendation_basis||[]).length?`<ul>${report.recommendation_basis.map(x=>`<li>${e(x)}</li>`).join('')}</ul>`:''}</div>`:''}`:'<div class="alert alert-info">No quotations are recorded for the selected shipment yet.</div>';
    document.querySelectorAll('[data-compare-tab]').forEach(b=>{b.setAttribute('aria-selected',String(b.dataset.compareTab===currentTab));});
    const focus=target.querySelector('.comparison-focus-cell');
    if(focus)requestAnimationFrame(()=>{focus.classList.add('assistant-highlight');focus.scrollIntoView({behavior:'smooth',block:'center',inline:'nearest'});});
  };
  function val(q,name){const f=field(q,name);if(!f||f.value==null)return '<span class="comparison-not-stated">Not stated</span>';return e(f.value);}
  async function query(){if(!shipments.length){notice('Create a shipment by receiving and reviewing a quotation first.');return;}const id=document.getElementById('compare-shipment').value;const question=document.getElementById('comparison-query').value;const data=await request('/api/workspace/comparison',{shipment_id:id,question,pricing_unit:document.getElementById('compare-unit').value||null});report=data;const quoteDetails=await Promise.all(data.rows.map(r=>request(`/api/workspace/quotes/${encodeURIComponent(r.quotation_id)}`).catch(()=>null)));details=Object.fromEntries(quoteDetails.filter(Boolean).map(d=>[d.quotation.id,d]));const summary=document.getElementById('comparison-summary');summary.innerHTML=`<div class="alert alert-info"><span>${e(data.explanation||'Review the differences and caveats below.')}</span></div>`;currentTab=tabForQuestion(question);focusTerms=focusForQuestion(question);render();}
  document.getElementById('comparison-question').onsubmit=event=>{event.preventDefault();run(event.submitter,query);};document.getElementById('compare-shipment').onchange=()=>query().catch(error=>notice(error.message));document.querySelectorAll('[data-compare-tab]').forEach(button=>button.onclick=()=>{currentTab=button.dataset.compareTab;render();});
  document.getElementById('compare-unit').addEventListener('change',()=>query().catch(error=>notice(error.message)));
  await query();
};
