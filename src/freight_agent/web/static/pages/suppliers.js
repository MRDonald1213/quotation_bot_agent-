window.SupplierIntelligencePage = async function (supplierId = null) {
  const { e, request, frame, heading } = WorkspacePages;
  const t = key => e(FreightLocale.text(key));
  const status = (row,key) => t(row[key] || 'Verification not recorded');
  const value = (row, key, fallback = 'Not provided') => {
    const found = row?.[key];
    if (found == null || found === '') return fallback === 'Not provided' ? t(fallback) : fallback;
    if (key === 'Transport_Mode') return t(found);
    return `<span translate="no">${e(found)}</span>`;
  };
  const quoteRows = rows => (rows || []).map(quote => {
    const route = `${value(quote, 'Origin_City', '?')}${quote.Origin_Country ? `, ${e(quote.Origin_Country)}` : ''} → ${value(quote, 'Destination_City', '?')}${quote.Destination_Country ? `, ${e(quote.Destination_Country)}` : ''}`;
    return `<tr>
      <td><strong>${value(quote, 'Quotation_Reference', value(quote, 'Quotation_ID'))}</strong><small class="">${value(quote, 'Quotation_ID')}</small></td>
      <td>${route}<small class="">${value(quote, 'Origin_Port', '')}${quote.Origin_Port || quote.Destination_Port ? ' → ' : ''}${value(quote, 'Destination_Port', '')}</small></td>
      <td>${value(quote, 'Transport_Mode')} · ${value(quote, 'Service_Type', '—')}<small class="">${value(quote, 'Cargo_Type')} · ${value(quote, 'Fuel_Type', '—')} · ${value(quote, 'Equipment_Type', value(quote, 'Container_Type','—'))}</small></td>
      <td><strong>${value(quote, 'Quoted_Price')} ${value(quote, 'Currency', '')}</strong><small class="">${value(quote, 'Pricing_Basis')}</small></td>
      <td>${value(quote, 'Delivery_Time', value(quote, 'Transit_Time_Min_Days'))}</td>
      <td>${value(quote, 'Payment_Terms')}<small class=""><span>Valid until</span> ${value(quote, 'Quotation_Valid_Until')}</small></td>
      <td><span class="badge badge-sm badge-ghost">${status(quote, 'Record_Data_Status')}</span><small class="">${value(quote, 'Data_Source')}</small></td>
    </tr>`;
  }).join('');
  const quoteTable = rows => rows?.length
    ? `<div class="carousel directory-table"><table class="table table-zebra table-sm"><thead><tr><th>Quotation</th><th>Route</th><th>Mode and cargo</th><th>Price</th><th>Delivery</th><th>Payment and validity</th><th>Record source</th></tr></thead><tbody>${quoteRows(rows)}</tbody></table></div>`
    : '<div class="alert alert-info">No quotation rows have been recorded for this supplier.</div>';

  if (supplierId) {
    const result = await request(`/api/supplier-intelligence/${encodeURIComponent(supplierId)}`);
    const supplier = result.supplier;
    heading(supplier.Supplier_Name, `Supplier profile · ${supplier.Supplier_ID}`);
    frame(`<div class="directory-profile"><div class="card-actions"><a class="btn btn-sm btn-ghost" href="#/suppliers">← Supplier directory</a><a class="btn btn-sm btn-outline" href="#/comparison">Compare quotations</a></div>
      <div class="alert alert-info"><span>${e(result.data_note)}</span></div>
      <section class="card"><div class="card-body">
        <div class="card-actions"><div><p class="uppercase tracking-wide">Supplier directory record</p><h2 class="card-title">${value(supplier, 'Supplier_Name')}</h2><p>${value(supplier, 'Supplier_ID')} · ${value(supplier, 'Category','—')}</p></div><span class="badge badge-soft directory-status">${status(supplier, 'Verification_Status')}</span></div>
        <dl class="card-body"><div><dt class="">Primary lanes / regions</dt><dd>${value(supplier, 'Primary_Lanes_Regions')}</dd></div><div><dt class="">Contract type</dt><dd>${value(supplier, 'Service_Contract_Type')}</dd></div><div><dt class="">Compliance status</dt><dd>${value(supplier, 'Compliance_Status')}</dd></div><div><dt class="">Default payment terms</dt><dd>${value(supplier, 'Supplier_Default_Payment_Terms', value(supplier, 'Payment_Terms'))}</dd></div><div><dt class="">Primary contact</dt><dd>${value(supplier, 'Primary_Contact_Email')}</dd></div><div><dt class="">Data source</dt><dd>${value(supplier, 'Data_Source')}</dd></div></dl>
      </div></section>
      <section class="card"><div class="card-body"><div class="card-actions"><h2 class="card-title">Quotation records</h2><span class="badge badge-primary">${supplier.quotations?.length || 0}</span></div><p class="">Each quotation is stored as a separate row with its source and evidence details.</p>${quoteTable(supplier.quotations)}</div></section></div>`);
    return;
  }

  const lang = document.documentElement.lang;
  const copy = (en,az,ru) => lang==='az'?az:lang==='ru'?ru:en;
  const title=copy('Supplier catalog','Təchizatçı kataloqu','Справочник поставщиков');
  const subtitle=copy('Review suppliers and their freight offers in one place.',
    'Təchizatçıları və təklifləri vahid bazada nəzərdən keçirin.','Сравнивайте поставщиков и их предложения в единой базе.');
  heading(title,subtitle);
  const initial = await request('/api/supplier-intelligence');
  const categories = [...new Set((initial.suppliers || []).map(item => item.Category).filter(Boolean))].sort();
  const icons={
    compare:'M3 7h18l-5-5M21 17H3l5 5',reset:'M3 4v6h6M3 10a9 9 0 1 1 1 7',plus:'M12 5v14M5 12h14',
    search:'M17 17l5 5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0',
    tag:'M3 3h9l10 10-9 9L3 12zM8 8h.1',truck:'M2 17V5h12v12H8m6-9h4l4 5v4h-2m-6 0h2M8 18a2 2 0 1 1-4 0 2 2 0 0 1 4 0m12 0a2 2 0 1 1-4 0 2 2 0 0 1 4 0',
    info:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M12 11v5m0-9v.2',
    grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
    list:'M3 5h1m4 0h13M3 12h1m4 0h13M3 19h1m4 0h13',
    warning:'M12 2L1 21h22zM12 9v5m0 3v.2',
    route:'M7 6a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0M7 6h11a3 3 0 0 1 0 6H6a3 3 0 0 0 0 6h11m5 0a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0',
    rate:'M2 5h20v14H2zM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0M5 12h.1m14 0h.1',
    open:'M14 3h7v7M21 3L10 14M10 4H4v16h16v-6'
  };
  const icon = key => `<svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[key]}"/></svg>`;
  const countLabel=n=>copy(`${n} supplier${n===1?'':'s'}`,`${n} təchizatçı`,`Поставщиков: ${n}`);
  const canAdd=window.freightSession?.company_pilot && window.freightSession.role==='admin';
  const filter=(id,label,symbol,input)=>`<label for="${id}"><span>${icon(symbol)}${label}</span>${input}</label>`;
  frame(`<section class="catalog" translate="no">
    <nav class="cat-crumbs"><a href="#/">${t('Dashboard')}</a> / <a href="#/suppliers">${t('Suppliers')}</a> / <span>${title}</span></nav>
    <header class="cat-head">
      <div><div class="cat-line"><h1>${title}</h1><span class="badge cat-count">${countLabel(initial.suppliers.length)}</span></div>
        <p>${subtitle}</p></div>
      <div class="cat-actions">
        <a class="btn btn-primary" href="#/comparison">${icon('compare')}${t('Compare quotes')}</a>
        <button class="btn btn-outline" data-reviewer-allowed id="cat-reset">${icon('reset')}${copy('Reset filters','Filtrləri sıfırla','Сбросить фильтры')}</button>
        ${canAdd?`<a class="btn btn-outline" href="#/settings/workspace?focus=suppliers">${icon('plus')}${copy('New supplier','Yeni təchizatçı','Новый поставщик')}</a>`:''}
      </div>
    </header>
    <section class="card cat-filters">
      <span class="badge cat-file">${copy('SINGLE FILE — Suppliers and offers','VAHİD FAYL — Təchizatçılar və təkliflər','ЕДИНЫЙ ФАЙЛ — Поставщики и предложения')}</span>
      <div class="alert cat-alert">${icon('info')}<span>${copy('Profiles and offers come from one file. Details without supporting evidence remain unverified.',
        'Profillər və təkliflər vahid fayldandır. Mənbə sübutu yoxdursa, məlumatlar təsdiqlənməyib.',
        'Профили и предложения загружены из одного файла. Данные без подтверждения из источника не проверены.')}</span></div>
      <div class="cat-fields">
        ${filter('supplier-search',copy('Search supplier or quote','Təchizatçı və ya təklif axtar','Поиск поставщика или предложения'),'search',
          `<input id="supplier-search" class="input" type="search" placeholder="${copy('Name, route, price, reference…','Ad, marşrut, qiymət, nömrə…','Название, маршрут, ставка, номер…')}">`)}
        ${filter('supplier-category-filter',t('Category'),'tag',`<select id="supplier-category-filter" class="select"><option value="">${t('All categories')}</option>
          ${categories.map(item=>`<option value="${e(item)}">${e(item)}</option>`).join('')}</select>`)}
        ${filter('supplier-mode-filter',copy('Transport mode','Nəqliyyat növü','Вид транспорта'),'truck',`<select id="supplier-mode-filter" class="select"><option value="">${copy('All modes','Bütün növlər','Все виды')}</option>
          ${['Ocean','Air','Road','Rail'].map(mode=>`<option value="${mode}">${t(mode)}</option>`).join('')}</select>`)}
      </div>
    </section>
    <div class="cat-toolbar">
      <span id="supplier-result-count" aria-live="polite"></span>
      <div class="join" role="group" aria-label="${copy('View','Görünüş','Вид')}">
        ${['grid','list'].map(view=>`<button class="btn btn-ghost join-item" data-reviewer-allowed data-layout="${view}" aria-pressed="${view==='list'}" aria-label="${view==='grid'?copy('Grid','Kartlar','Плитка'):copy('List','Siyahı','Список')}">${icon(view)}</button>`).join('')}
      </div>
    </div>
    <div id="supplier-directory-grid" data-layout="list"></div>
  </section>`);
  const today=new Intl.DateTimeFormat('sv-SE',{timeZone:window.freightSession?.timezone}).format(new Date());
  const isCurrent=q=>{
    const end=q.Quotation_Valid_Until?.slice(0,10),start=q.Quotation_Valid_From?.slice(0,10);
    const validDate=d=>/^\d{4}-\d{2}-\d{2}$/.test(d)&&Number.isFinite(Date.parse(d))&&new Date(d).toISOString().startsWith(d);
    return validDate(end)&&end>=today&&(!start||(validDate(start)&&start<=today));
  };
  const place=(city,port)=>[city,port&&port!==city?city?`(${port})`:port:''].filter(Boolean).join(' ')||'—';
  const price=q=>{
    const raw=String(q.Quoted_Price??'').trim();
    if(!raw)return '—';
    const amount=raw.replace(/^(\d+)(\.\d+)?$/,(_,whole,frac)=>whole.replace(/\B(?=(\d{3})+(?!\d))/g,',')+(frac&&!/^\.0+$/.test(frac)?frac:''));
    return e([amount,q.Currency].filter(Boolean).join(' '));
  };
  const quoteLine=q=>`<li><span>${icon('route')}${e(place(q.Origin_City,q.Origin_Port))} → ${e(place(q.Destination_City,q.Destination_Port))}</span><strong>${icon('rate')}${price(q)}</strong></li>`;
  const card=supplier=>{
    const quotes=supplier.quotations||[],n=quotes.length;
    const active=quotes.filter(isCurrent).length;
    const name=supplier.Supplier_Name||supplier.Supplier_ID||'—';
    const state=supplier.Verification_Status||'Verification not recorded';
    const warning=!['approved','preferred','verified'].includes(state.toLowerCase());
    const meta=(key,label)=>`<span class="badge" title="${label}">${supplier[key]?e(supplier[key]):'— '+t('Not provided')}</span>`;
    return `<article class="card cat-entry">
      <header>
        <div class="cat-identity"><div class="avatar avatar-placeholder"><span>${e([...name.trim()][0]?.toLocaleUpperCase(lang)||'—')}</span></div>
          <div><h2>${e(name)}</h2><code class="badge">${e(supplier.Supplier_ID)}</code></div>
        </div>
        <div class="cat-flags"><span class="badge ${warning?'cat-alert':''}">${warning?icon('warning'):''}${t(state)}</span>
          <span class="badge">${copy(`${n} offer${n===1?'':'s'}`,`${n} təklif`,`Предложений: ${n}`)}</span></div>
      </header>
      <div class="cat-body"><div><ul>${quotes.slice(0,2).map(quoteLine).join('')||`<li>${t('No quotation records recorded.')}</li>`}</ul>
        <div class="cat-meta">${meta('Category',t('Category'))}${meta('Primary_Lanes_Regions',t('Primary lanes / regions'))}
        ${active?`<span class="badge">${copy(`${active} active offer${active===1?'':'s'}`,`${active} qüvvədə olan təklif`,`Действующих предложений: ${active}`)}</span>`:''}</div></div>
        <a class="btn btn-outline" href="#/suppliers/${encodeURIComponent(supplier.Supplier_ID)}">${icon('open')}${copy('Open supplier','Təchizatçını aç','Открыть карточку')}</a>
      </div>
    </article>`;
  };
  const grid = document.getElementById('supplier-directory-grid');
  let revision=0;
  const render = async () => {
    const current=++revision;
    const params = new URLSearchParams();
    const search = document.getElementById('supplier-search').value.trim();
    const category = document.getElementById('supplier-category-filter').value;
    const mode = document.getElementById('supplier-mode-filter').value;
    if (search) params.set('query', search);
    if (category) params.set('category', category);
    if (mode) params.set('mode', mode);
    const result = !params.size ? initial : await request(`/api/supplier-intelligence?${params}`);
    if(current!==revision || !grid.isConnected)return;
    const suppliers = result.suppliers || [];
    document.getElementById('supplier-result-count').textContent=countLabel(suppliers.length)+copy(' · unified database',' · vahid baza',' · единая база');
    const empty=!initial.suppliers.length?'No supplier records yet. Supplier profiles will appear after a quotation record is approved and imported.':'No supplier records match this search.';
    grid.innerHTML=suppliers.map(card).join('')||`<div class="alert alert-info">${t(empty)}</div>`;
  };
  const switches=document.querySelectorAll('.cat-toolbar button');
  for(const button of switches)button.onclick=()=>{
    grid.dataset.layout=button.dataset.layout;
    for(const option of switches)option.setAttribute('aria-pressed',String(option===button));
  };
  document.getElementById('cat-reset').onclick=()=>{
    clearTimeout(timer);
    for(const input of document.querySelectorAll('.cat-fields input,.cat-fields select'))input.value='';
    render().catch(showError);
  };
  let timer;
  document.getElementById('supplier-search').addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => render().catch(showError), 160); });
  for (const id of ['supplier-category-filter', 'supplier-mode-filter']) document.getElementById(id).addEventListener('change', () => render().catch(showError));
  function showError(error) {
    const grid = document.getElementById('supplier-directory-grid');
    if (grid) grid.innerHTML = `<div class="alert alert-error">${e(error.message || 'Could not load supplier records.')}</div>`;
  }
  await render().catch(showError);
};
