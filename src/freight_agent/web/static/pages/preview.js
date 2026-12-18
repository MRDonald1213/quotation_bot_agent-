window.entryPreview = function(lang="en", step=0) {
 const copy = ({
 en:["Compare freight quotes.","See what’s missing.","Choose with confidence.","Review supplier emails, check extra charges and compare confirmed costs in one workspace.","Set up your company","Define your review rules"],
 ru:["Сравните ставки.","Уточните детали.","Выберите перевозчика.","Проверяйте письма, доплаты и итоговую стоимость перевозки в одном месте.","Настройте компанию","Задайте правила проверки"],
 az:["Qiymətləri müqayisə edin.","Çatışmayanları görün.","İnamla seçim edin.","Məktubları və əlavə ödənişləri yoxlayın, təsdiqlənmiş xərcləri müqayisə edin.","Şirkətinizi qurun","Yoxlama qaydalarını seçin"]
 })[lang] || [];
 return `<aside class="entry-art" aria-hidden="true"><div>
 <h2>${step ? copy[step+3] : copy[0]+'<br>'+copy[1]+'<br><em>'+copy[2]+'</em>'}</h2>
 <p>${copy[3]}</p>
 <div class="entry-screens"><img alt="" src="/static/overview-preview.png"><img alt="" src="/static/offer-preview.png"></div>
 </div></aside>`;
};
