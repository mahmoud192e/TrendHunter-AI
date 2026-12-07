/* TrendHunter AI v0.3 — Frontend talks to the secure Flask backend. API keys stay server-side. */
const DAILY_VIDEO_LIMIT=1;
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let currentScript=null;
async function api(path,options={}){
  const r=await fetch(path,{credentials:'same-origin',...options,headers:{'Content-Type':'application/json',...(options.headers||{})}});
  const data=await r.json().catch(()=>({error:'استجابة غير مفهومة من الخادم.'}));
  if(!r.ok) throw new Error(data.error||`خطأ ${r.status}`);
  return data;
}
function notice(msg){const el=$('generationNotice');el.hidden=false;el.textContent=msg;el.scrollIntoView({behavior:'smooth',block:'nearest'});}
async function updateDashboard(){
  try{const a=await api('/api/account');$('daysLeft').textContent=a.trialStarted?`${a.trialDaysLeft} أيام`:'10 أيام';$('sideTrial').textContent=a.trialStarted?(a.trialDaysLeft?`متبقي ${a.trialDaysLeft} أيام`:'انتهت التجربة المجانية'):'تبدأ عند أول استخدام';$('trialProgress').style.width=`${a.trialStarted?a.trialDaysLeft/10*100:100}%`;$('videoCount').textContent=a.videosToday;$('generateBtn').disabled=a.videosToday>=DAILY_VIDEO_LIMIT;if(a.videosToday>=1)$('generateBtn').textContent='استخدمت إعلان اليوم بالفعل';}
  catch(e){$('sideTrial').textContent='الخادم غير متصل';}
  const saved=JSON.parse(localStorage.getItem('tha_saved_products_v03')||'[]');$('savedCount').textContent=saved.length;$('savedLabel').textContent=`${saved.length} منتج`;$('savedList').textContent=saved.length?saved.join('، '):'لسه مفيش منتجات محفوظة.';
}
$('menuBtn').addEventListener('click',()=>$('sidebar').classList.toggle('open'));
$('productSearch').addEventListener('keydown',e=>{if(e.key==='Enter')$('searchBtn').click()});
$('searchBtn').addEventListener('click',()=>{const q=$('productSearch').value.trim();if(!q)return;$('results').innerHTML=`<div class="empty-symbol">⌕</div><b>البحث عن «${esc(q)}»</b><p>مصدر بيانات الترندات لم يتم ربطه بعد. لن نعرض نتائج وهمية.</p>`;});
['adProduct','adBenefit'].forEach(id=>$(id).addEventListener('input',()=>{$('previewTitle').textContent=$('adProduct').value.trim()||'منتجك يستحق أن يُرى';$('previewBenefit').textContent=$('adBenefit').value.trim()||'هنجهّز لك فكرة إعلان قصيرة وجذابة';}));
$('productImage').addEventListener('change',e=>$('fileName').textContent=e.target.files[0]?.name||'صورة واضحة للمنتج تساعد على إخراج أفضل');
$('scriptBtn').addEventListener('click',async()=>{
 const product=$('adProduct').value.trim(),benefit=$('adBenefit').value.trim();if(!product||!benefit){notice('اكتب اسم المنتج والميزة الأساسية الأول.');return;}
 const b=$('scriptBtn');b.disabled=true;b.textContent='الذكاء الاصطناعي بيكتب السيناريو…';
 try{const r=await api('/api/script',{method:'POST',body:JSON.stringify({product,benefit,audience:$('audience').value,style:$('style').value,notes:$('adNotes').value.trim()})});currentScript=r.script;$('scriptOutput').value=[r.script.hook,r.script.narration,r.script.cta].filter(Boolean).join('\n\n');notice('تم إنشاء سيناريو الإعلان. راجعه وعدّله قبل توليد الفيديو.');}
 catch(e){notice(e.message);}
 finally{b.disabled=false;b.textContent='✦ اكتب سيناريو الإعلان بالذكاء الاصطناعي';}
});
$('generateBtn').addEventListener('click',async()=>{
 const product=$('adProduct').value.trim(),benefit=$('adBenefit').value.trim();if(!product||!benefit){notice('اكتب اسم المنتج والميزة الأساسية.');return;}
 if(!currentScript){notice('اضغط أولًا على «اكتب سيناريو الإعلان بالذكاء الاصطناعي» وراجع النص.');return;}
 currentScript.narration=$('scriptOutput').value.trim()||currentScript.narration;
 const b=$('generateBtn');b.disabled=true;b.textContent='جاري إرسال الإعلان لمحرك الفيديو…';
 try{const r=await api('/api/videos',{method:'POST',body:JSON.stringify({product,benefit,audience:$('audience').value,style:$('style').value,notes:$('adNotes').value.trim(),durationSeconds:25,aspectRatio:'9:16',script:currentScript})});notice(`تم استلام طلب الفيديو. رقم المهمة: ${r.jobId}. هنتابع حالة التوليد هنا.`);pollJob(r.jobId);}
 catch(e){notice(e.message);b.disabled=false;b.textContent='✦ جهّز إعلان الفيديو 25 ثانية';updateDashboard();}
});
async function pollJob(id){
 const b=$('generateBtn');let tries=0;
 const timer=setInterval(async()=>{tries++;try{const r=await api(`/api/videos/${id}`);notice(`${r.message||'جاري العمل'} — الحالة: ${r.status}`);
 if(r.status==='done'){clearInterval(timer);$('generationNotice').innerHTML=`تم إنشاء الفيديو بنجاح. <a href="${esc(r.videoUrl)}" target="_blank" rel="noopener">شاهد الإعلان أو حمّله</a>`;b.disabled=true;b.textContent='استخدمت إعلان اليوم بالفعل';updateDashboard();}
 else if(r.status==='failed'){clearInterval(timer);b.disabled=false;b.textContent='✦ جهّز إعلان الفيديو 25 ثانية';notice('تعذر إنشاء الفيديو: '+r.message);updateDashboard();}
 }catch(e){if(tries>100){clearInterval(timer);notice('انقطع الاتصال أثناء متابعة المهمة.');b.disabled=false;updateDashboard();}}
 },15000);
}
updateDashboard();
