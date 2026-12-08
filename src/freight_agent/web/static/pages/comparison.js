window.ComparisonPage=async function(){
  const {e,request,frame,heading,run,notice}=WorkspacePages;
  const params=new URLSearchParams(location.hash.split('?')[1]||'');
  const [shipments,masterData]=await Promise.all([request('/api/shipments'),request('/api/comparison/supplier-master')]);
  const suggestedShipment=params.get('shipment');
  heading('Compare quotations','Compare supplier-master quote records on matching route, cargo, equipment, currency, and pricing basis. Missing or uncertain terms stay visible.');
  const allQuotes=masterData.quotes||[];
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
    return Number.isFinite(amount)?new Intl.NumberFormat('en-US',{maximumFractionDigits:2}).format(amount):raw;
  };
  const priceLabel=quote=>{
    if(quote.Quoted_Price==null||String(quote.Quoted_Price).trim()==='')return '<span class="comparison-not-stated">Not stated</span>';
    const currency=String(quote.Currency||'').trim().toUpperCase();
    const amount=`${currency?`${e(currency)} `:''}${e(formatAmount(quote.Quoted_Price))}`;
    const normalized=quote.USD_Converted_Price||quote.Converted_Price_USD||quote.Price_USD;
    if(currency==='USD')return `<strong class="comparison-price">${amount}</strong>`;
    const usd=normalized?`USD ${e(formatAmount(normalized))}`:'USD equivalent unavailable';
    return `<strong class="comparison-price">${amount}</strong><small class="comparison-price-note">${usd}</small>`;
  };
  const routeLocation=(quote,city,country)=>[quote[city],quote[country]].filter(value=>String(value||'').trim()).join(', ')||'Not stated';
  const formatDate=value=>{
    if(!value)return 'Not stated';
    const dateMatch=String(value).match(/^\d{4}-\d{2}-\d{2}/);
    if(!dateMatch)return String(value);
    const date=new Date(`${dateMatch[0]}T12:00:00Z`);
    return Number.isNaN(date.getTime())?String(value):new Intl.DateTimeFormat('en-GB',{day:'numeric',month:'long',year:'numeric',timeZone:'UTC'}).format(date);
  };
  const transitValue=quote=>{
    const min=String(quote.Transit_Time_Min_Days||'').trim(),max=String(quote.Transit_Time_Max_Days||'').trim();
    if(min&&max&&min!==max)return `${e(min)}–${e(max)} days`;
    if(min||max)return `${e(min||max)} days`;
    return plainValue(quote,'Delivery_Time');
  };
  const overallStatus=quote=>{
    if(isSynthetic(quote))return 'Synthetic demo';
    if(quote.availability_status==='expired')return 'Expired';
    if(quote.availability_status==='unknown')return 'Validity not stated';
    const needsReview=Object.values(quote.field_status||{}).some(state=>['missing','uncertain','unverified'].includes(state?.status));
    if(quote.total_cost_status==='unknown')return 'Total cost unconfirmed';
    if(needsReview)return 'Needs review';
    return quote.comparison_group?'Comparable':'Not grouped';
  };
  const evidenceDetails=quote=>{
    const items=Object.entries(quote.evidence||{}).flatMap(([field,entries])=>(Array.isArray(entries)?entries:[]).map(item=>({field,...item})));
    const excerpts=items.length?items.map(item=>`<blockquote class="comparison-evidence-item"><strong>${e(String(item.field||'Field').replaceAll('_',' '))}</strong><p>${e(item.snippet||'')}</p><small>${e(item.filename||'Source document')}${item.page_or_sheet?` · ${e(item.page_or_sheet)}`:''}</small></blockquote>`).join(''):'<p class="comparison-muted">No source excerpts are stored for this quotation.</p>';
    return `<section class="comparison-detail-card"><h4>Source email and evidence</h4><dl class="comparison-detail-list"><dt>Source</dt><dd>${plainValue(quote,'Data_Source','Source not recorded')}</dd><dt>Quotation reference</dt><dd>${plainValue(quote,'Quotation_Reference')}</dd><dt>Record provenance</dt><dd>${plainValue(quote,'Record_Data_Status','Supplier quotation')}</dd></dl><div class="comparison-evidence-list">${excerpts}</div></section>`;
  };
  const validationDetails=quote=>{
    const entries=Object.entries(quote.field_status||{});
    const issues=entries.filter(([,state])=>['missing','uncertain','unverified'].includes(state.status));
    const diagnosticRows=entries.map(([key,state])=>`<tr><th scope="row">${e(key.replaceAll('_',' '))}</th><td>${e(fieldStatusLabel(state.status))}</td><td>${state.confidence==null?'Not available':`${e(state.confidence)}%`}</td></tr>`).join('');
    const issueRows=issues.map(([key,state])=>`<tr><th scope="row">${e(key.replaceAll('_',' '))}</th><td>${plainValue(quote,key)}</td><td>${statusCell(quote,key)}</td></tr>`).join('');
    return `<section class="comparison-detail-card"><h4>Extraction and validation</h4>${issues.length?`<div class="overflow-x-auto"><table class="table table-sm comparison-field-table"><thead><tr><th>Field</th><th>Extracted value</th><th>Validation</th></tr></thead><tbody>${issueRows}</tbody></table></div>`:'<p class="comparison-muted">No missing, uncertain, or unverified fields are recorded.</p>'}<details class="comparison-diagnostics"><summary>Technical extraction diagnostics</summary><p class="comparison-muted">Confidence measures extraction confidence only; it does not mean a value is independently verified.</p><div class="overflow-x-auto"><table class="table table-xs comparison-field-table"><thead><tr><th>Field</th><th>Evidence status</th><th>Extraction confidence</th></tr></thead><tbody>${diagnosticRows}</tbody></table></div></details></section>`;
  };
  const quoteDetails=quote=>{
    const originalCurrency=String(quote.Currency||'').toUpperCase();
    const normalized=quote.USD_Converted_Price||quote.Converted_Price_USD||quote.Price_USD;
    const hasQuotedPrice=quote.Quoted_Price!=null&&String(quote.Quoted_Price).trim()!=='';
    const usdValue=originalCurrency==='USD'&&hasQuotedPrice?`USD ${e(formatAmount(quote.Quoted_Price))}`:normalized!=null&&String(normalized).trim()!==''?`USD ${e(formatAmount(normalized))}`:'Not available in supplier master data';
    const origin=`${e(routeLocation(quote,'Origin_City','Origin_Country'))}${quote.Origin_Port?` · ${e(quote.Origin_Port)}`:''}`;
    const destination=`${e(routeLocation(quote,'Destination_City','Destination_Country'))}${quote.Destination_Port?` · ${e(quote.Destination_Port)}`:''}`;
    const detail=(label,key)=>`<div><dt>${e(label)}</dt><dd>${plainValue(quote,key)}</dd></div>`;
    return `<div class="comparison-expanded-content"><div class="comparison-details-grid">
      <section class="comparison-detail-card"><h4>Route and service</h4><dl class="comparison-detail-list"><dt>Origin</dt><dd>${origin}</dd><dt>Destination</dt><dd>${destination}</dd>${detail('Transport mode','Transport_Mode')}${detail('Service','Service_Type')}${detail('Cargo','Cargo_Type')}${detail('Fuel','Fuel_Type')}${detail('Equipment','Equipment_Type')}${detail('Container type','Container_Type')}${detail('Weight','Cargo_Weight')}${detail('Volume','Cargo_Volume')}</dl></section>
      <section class="comparison-detail-card"><h4>Price and charges</h4><dl class="comparison-detail-list"><dt>Original quoted price</dt><dd>${priceLabel(quote)}</dd><dt>USD equivalent</dt><dd>${e(usdValue)}</dd>${detail('Pricing basis','Pricing_Basis')}${detail('Fuel surcharge','Fuel_Surcharge')}${detail('Additional charges','Additional_Charges')}${detail('Included charges','Included_Charges')}${detail('Excluded charges','Excluded_Charges')}</dl></section>
      <section class="comparison-detail-card"><h4>Payment and validity</h4><dl class="comparison-detail-list">${detail('Payment terms','Payment_Terms')}<dt>Valid until</dt><dd>${quote.Quotation_Valid_Until?`Until ${e(formatDate(quote.Quotation_Valid_Until))}`:'Not stated'}</dd>${detail('Validity period','Quotation_Validity_Period')}${detail('Incoterms','Incoterms')}${detail('Insurance included','Insurance_Included')}${detail('Transit time','Delivery_Time')}<dt>Transit range</dt><dd>${transitValue(quote)}</dd></dl></section>
      ${validationDetails(quote)}${evidenceDetails(quote)}
    </div></div>`;
  };
  const masterQuoteRow=quote=>{
    const id=String(quote.Quotation_ID||'quotation'),detailId=`comparison-detail-${id}`;
    const modeAndCargo=[quote.Transport_Mode,quote.Service_Type,quote.Cargo_Type,quote.Equipment_Type||quote.Container_Type].filter(Boolean).join(' · ')||'Service details not stated';
    const route=`${routeLocation(quote,'Origin_City','Origin_Country')} → ${routeLocation(quote,'Destination_City','Destination_Country')}`;
    const status=overallStatus(quote);
    return `<tr class="comparison-master-row">
      <td data-label="Supplier"><strong class="comparison-supplier-name">${e(quote.Supplier_Name||'Supplier not identified')}</strong><small>${e(quote.Quotation_Reference||quote.Quotation_ID||'Reference not available')}</small></td>
      <td data-label="Route and service"><span class="comparison-route-value" title="${e(route)}">${e(route)}</span><small class="comparison-service-value" title="${e(modeAndCargo)}">${e(modeAndCargo)}</small></td>
      <td data-label="Quoted rate">${priceLabel(quote)}</td>
      <td data-label="Pricing basis">${plainValue(quote,'Pricing_Basis')}</td>
      <td data-label="Transit">${transitValue(quote)}</td>
      <td data-label="Validity">${quote.Quotation_Valid_Until?`Until ${e(formatDate(quote.Quotation_Valid_Until))}`:'Not stated'}</td>
      <td data-label="Status"><span class="badge badge-neutral badge-outline comparison-overall-status">${e(status)}</span></td>
      <td data-label="Actions"><button class="btn btn-sm btn-ghost comparison-expand-button" data-reviewer-allowed type="button" aria-expanded="false" aria-controls="${e(detailId)}" data-comparison-detail="${e(detailId)}">Details</button></td>
    </tr><tr class="comparison-expanded-row" id="${e(detailId)}" hidden><td colspan="8">${quoteDetails(quote)}</td></tr>`;
  };
  const masterTable=quotes=>`<div class="overflow-x-auto rounded-box border border-base-300 comparison-table-wrap"><table class="table table-zebra table-sm comparison-master-table"><thead><tr><th>Supplier</th><th>Route and service</th><th>Quoted rate</th><th>Pricing basis</th><th>Transit</th><th>Validity</th><th>Overall status</th><th>Actions</th></tr></thead><tbody>${quotes.map(masterQuoteRow).join('')}</tbody></table></div>`;
  const highlight=(title,quote,value,detail)=>`<article class="comparison-highlight"><span>${e(title)}</span><strong>${quote?e(quote.Supplier_Name):'Not available'}</strong><p>${quote?e(value):'No confirmed value to show'}${quote&&detail?` · ${e(detail)}`:''}</p></article>`;
  const renderedGroupIds=new Set();
  const renderGroup=(group,index,synthetic)=>{
    const groupQuotes=group.quotes||[];
    const groupSynthetic=groupQuotes.some(isSynthetic),groupReal=groupQuotes.some(quote=>!isSynthetic(quote));
    if(groupSynthetic&&groupReal)return '';
    const quotes=groupQuotes.filter(quote=>isSynthetic(quote)===synthetic);
    if(quotes.length<2)return '';
    quotes.forEach(quote=>renderedGroupIds.add(quote.Quotation_ID));
    const ids=new Set(quotes.map(quote=>quote.Quotation_ID));
    const allowedQuote=id=>ids.has(id)?byMasterId.get(id):null;
    const lowest=allowedQuote(group.lowest_price_quote_id),lowestTotal=allowedQuote(group.lowest_confirmed_total_quote_id),fastest=allowedQuote(group.fastest_quote_id),flexible=allowedQuote(group.most_flexible_payment_quote_id);
    const rateAmount=lowest?`${lowest.Currency} ${formatAmount(lowest.Quoted_Price)}`:'';
    const totalAmount=lowestTotal?`${lowestTotal.Currency} ${formatAmount(lowestTotal.confirmed_total)}`:'';
    const rateNote=lowest?.total_cost_status==='unknown'?'Total cost unconfirmed':group.pricing_basis;
    const totalNote=group.quotes_with_unknown_total?'Excludes offers with unconfirmed costs':group.pricing_basis;
    const highlights=`<section class="comparison-highlights" aria-label="Comparison highlights">${highlight('Lowest quoted rate',lowest,rateAmount,rateNote)}${highlight('Lowest confirmed total',lowestTotal,totalAmount,totalNote)}${highlight('Fastest transit',fastest,fastest?transitValue(fastest):'','documented transit')}${highlight('Payment terms',flexible,flexible?.Payment_Terms||'','')}</section>`;
    const kind=synthetic?'fictional demo offers':'supplier quotations';
    return `<details class="collapse collapse-arrow bg-base-100 border border-base-300 comparison-group" ${index===0?'open':''}><summary class="collapse-title"><span class="comparison-group-heading"><strong>${e(group.route)}</strong><span>${e(group.transport_mode)}</span></span><small>${e(group.cargo_type)} · ${e(group.fuel_type)} · ${e(group.equipment||'Equipment not stated')} · ${e(group.currency)} / ${e(group.pricing_basis)} · ${quotes.length} ${kind}</small></summary><div class="collapse-content"><p class="comparison-reading-guide">Offers are grouped only when the existing comparison rules find matching terms. Unknown costs remain unknown.</p>${highlights}${masterTable(quotes)}</div></details>`;
  };
  const realGroups=(masterData.groups||[]).map((group,index)=>renderGroup(group,index,false)).join('');
  const demoGroups=(masterData.groups||[]).map((group,index)=>renderGroup(group,index,true)).join('');
  const realUngrouped=allQuotes.filter(quote=>!isSynthetic(quote)&&!renderedGroupIds.has(quote.Quotation_ID));
  const demoUngrouped=allQuotes.filter(quote=>isSynthetic(quote)&&!renderedGroupIds.has(quote.Quotation_ID));
  const realOtherHTML=realUngrouped.length?`<details class="collapse collapse-arrow bg-base-100 border border-base-300 comparison-group"><summary class="collapse-title"><strong>Other supplier quotations</strong><small>${realUngrouped.length} quotation(s) not grouped with another offer</small></summary><div class="collapse-content"><p class="comparison-reading-guide">These records remain visible, but the service has not grouped them with another offer for comparison.</p>${masterTable(realUngrouped)}</div></details>`:'';
  const demoQuotes=allQuotes.filter(isSynthetic);
  const demoOtherHTML=demoUngrouped.length?`<details class="collapse collapse-arrow bg-base-100 border border-base-300 comparison-group"><summary class="collapse-title"><strong>Other fictional demo quotations</strong><small>${demoUngrouped.length} sample quotation(s)</small></summary><div class="collapse-content">${masterTable(demoUngrouped)}</div></details>`:'';
  const liveQuotes=allQuotes.filter(quote=>!isSynthetic(quote));
  const realSection=liveQuotes.length?`<section class="comparison-record-section"><div class="comparison-section-heading"><h3>Supplier quotations</h3><span>${liveQuotes.length} record(s)</span></div>${realGroups}${realOtherHTML}</section>`:'';
  const demoSection=demoQuotes.length?`<section class="comparison-record-section comparison-demo-section"><div class="alert comparison-demo-notice"><span><strong>Fictional demo data</strong><br>These sample offers are synthetic and are kept separate from supplier quotations.</span><span>${demoQuotes.length} sample record(s)</span></div>${demoGroups}${demoOtherHTML}</section>`:'';
  const emptyState=!allQuotes.length?'<div class="alert comparison-empty-state">No quotation records are available for comparison yet. Approved quotation imports will appear here.</div>':'';
  const masterHTML=`<section class="card bg-base-100 border border-base-300 shadow-sm mb-5 comparison-master-card"><div class="card-body"><div class="comparison-card-heading"><div><p class="comparison-kicker">Supplier master</p><h2>Quotation comparison</h2><p>Quoted amounts stay in their source currency. USD equivalents appear only when supplied by the existing data.</p></div><span class="badge badge-neutral badge-outline comparison-count">${liveQuotes.length} supplier quotation(s)</span></div>${emptyState}${realSection}${demoSection}</div></section>`;
  frame(`<div class="comparison-page">${masterHTML}<section class="comparison-setup"><div class="workspace-toolbar comparison-controls"><label>Shipment / lane<select id="compare-shipment">${shipments.map(s=>`<option value="${e(s.id)}" ${s.id===suggestedShipment?'selected':''}>${e(s.label||s.route||s.reference)}</option>`).join('')}</select></label><label>Pricing basis<input id="compare-unit" placeholder="Optional, e.g. shipment"></label></div><form id="comparison-question" class="comparison-question" data-reviewer-allowed><label for="comparison-query">What would you like to compare?</label><div><input id="comparison-query" aria-label="Comparison question" value="${e(params.get('question')||'Compare the current quotations')}"><button class="btn btn-primary" type="submit" data-reviewer-allowed>Compare quotations</button></div></form></section><div id="comparison-summary" class="comparison-summary" role="status"></div><div class="workspace-tabs comparison-tabs" role="tablist" aria-label="Comparison information"><button role="tab" data-compare-tab="overview" aria-selected="true">Overview</button><button role="tab" data-compare-tab="commercial">Price and charges</button><button role="tab" data-compare-tab="service">Route and service</button><button role="tab" data-compare-tab="supplier">Commercial terms</button><button role="tab" data-compare-tab="evidence">Evidence and caveats</button></div><section class="panel table-scroll comparison-results" id="comparison-results"><p>Choose a shipment to compare quotations.</p></section></div>`);
  document.querySelectorAll('[data-comparison-detail]').forEach(button=>button.addEventListener('click',()=>{
    const row=document.getElementById(button.dataset.comparisonDetail);
    if(!row)return;
    const expanded=button.getAttribute('aria-expanded')==='true';
    button.setAttribute('aria-expanded',String(!expanded));
    button.textContent=expanded?'Details':'Hide details';
    row.hidden=expanded;
  }));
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
