import os, re, json, uuid, time, sqlite3, threading, subprocess
from datetime import datetime, timezone, date
from pathlib import Path
from flask import Flask, request, jsonify, send_from_directory, session
from dotenv import load_dotenv
import requests
from google.auth import default
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.cloud import storage

load_dotenv()
ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'; DATA.mkdir(exist_ok=True)
OUT = ROOT / 'generated'; OUT.mkdir(exist_ok=True)
DB = DATA / 'trendhunter.db'
app = Flask(__name__, static_folder='.', static_url_path='')
app.secret_key = os.getenv('FLASK_SECRET', 'change-this-before-deploying-' + uuid.uuid4().hex)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', MAX_CONTENT_LENGTH=12*1024*1024)
OPENAI_API_KEY = os.getenv('OPENAI_API_KEY', '')
GCP_PROJECT = os.getenv('GOOGLE_CLOUD_PROJECT', '')
GCP_LOCATION = os.getenv('GOOGLE_CLOUD_LOCATION', 'us-central1')
GCS_BUCKET = os.getenv('GOOGLE_CLOUD_STORAGE_BUCKET', '')
VEO_MODEL = os.getenv('VEO_MODEL', 'veo-3.1-fast-generate-001')
OPENAI_TEXT_MODEL = os.getenv('OPENAI_TEXT_MODEL', 'gpt-6.2-astra')
OPENAI_TTS_MODEL = os.getenv('OPENAI_TTS_MODEL', 'gpt-4o-mini-tts')


def db():
    c=sqlite3.connect(DB, timeout=30); c.row_factory=sqlite3.Row
    c.execute('''CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, trial_started TEXT, videos_day TEXT, videos_count INTEGER DEFAULT 0)''')
    c.execute('''CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, user_id TEXT, status TEXT, message TEXT, video_file TEXT, created_at TEXT)''')
    return c

def uid():
    if 'uid' not in session: session['uid']=uuid.uuid4().hex
    user=session['uid']; c=db(); c.execute('INSERT OR IGNORE INTO users(id) VALUES(?)',(user,)); c.commit(); c.close(); return user

def openai_headers(): return {'Authorization':f'Bearer {OPENAI_API_KEY}','Content-Type':'application/json'}
def require_openai():
    if not OPENAI_API_KEY: return jsonify(error='OPENAI_API_KEY مش متضبط على الخادم.'),503
    return None

@app.get('/')
def home(): return send_from_directory(ROOT,'index.html')
@app.get('/api/health')
def health():
    return jsonify(ok=True, openai=bool(OPENAI_API_KEY), google=bool(GCP_PROJECT and GCS_BUCKET), video_provider='Vertex AI Veo 3.1', trial_days=10, daily_video_limit=1)

@app.get('/api/account')
def account():
    user=uid(); c=db(); row=c.execute('SELECT * FROM users WHERE id=?',(user,)).fetchone(); c.close()
    started=row['trial_started']; left=10
    if started:
        elapsed=(date.today()-date.fromisoformat(started[:10])).days; left=max(0,10-elapsed)
    return jsonify(trialStarted=bool(started), trialDaysLeft=left, videosToday=row['videos_count'] if row['videos_day']==date.today().isoformat() else 0, dailyLimit=1)

@app.post('/api/script')
def make_script():
    err=require_openai()
    if err: return err
    d=request.get_json(force=True); product=(d.get('product') or '').strip(); benefit=(d.get('benefit') or '').strip()
    if not product or not benefit: return jsonify(error='اكتب اسم المنتج والميزة الأساسية.'),400
    prompt=f'''اكتب إعلان فيديو قصير باللهجة المصرية لمنتج في السوق المصري. لا تخترع مزايا أو أسعارًا. المنتج: {product}. الميزة المؤكدة: {benefit}. الجمهور: {d.get('audience','الجميع')}. الأسلوب: {d.get('style','واقعي تجاري')}. تفاصيل: {d.get('notes','')}. المدة المستهدفة 25 ثانية. أعطني JSON فقط بالمفاتيح: hook, narration, scenes (ثلاثة عناصر فيها visual_prompt بالإنجليزية وcaption بالعربية), cta. narration نص منطوق حوالي 45-55 كلمة.'''
    r=requests.post('https://api.openai.com/v1/responses',headers=openai_headers(),json={'model':OPENAI_TEXT_MODEL,'input':prompt},timeout=90)
    if not r.ok: return jsonify(error='OpenAI رفض الطلب: '+r.text[:500]),502
    data=r.json(); text=data.get('output_text','')
    if not text:
        for item in data.get('output',[]):
            for part in item.get('content',[]):
                if part.get('type')=='output_text': text+=part.get('text','')
    match=re.search(r'\{.*\}',text,re.S)
    if not match: return jsonify(error='لم أستطع قراءة السيناريو. جرّب مرة أخرى.',raw=text[:1000]),502
    try: result=json.loads(match.group())
    except Exception: return jsonify(error='صيغة السيناريو غير صالحة.',raw=text[:1000]),502
    return jsonify(script=result)

@app.post('/api/audio')
def make_audio():
    err=require_openai()
    if err: return err
    d=request.get_json(force=True); text=(d.get('text') or '').strip()
    if not text: return jsonify(error='نص التعليق الصوتي مطلوب.'),400
    # Note: the selected OpenAI speech model is configurable; verify its availability for your API project.
    r=requests.post('https://api.openai.com/v1/audio/speech',headers=openai_headers(),json={'model':OPENAI_TTS_MODEL,'voice':d.get('voice','nova'),'input':text,'instructions':'تحدث باللهجة المصرية بصوت إعلاني طبيعي وواضح وبسرعة مناسبة.','response_format':'mp3'},timeout=120)
    if not r.ok: return jsonify(error='خدمة الصوت: '+r.text[:500]),502
    name=f'{uuid.uuid4().hex}.mp3'; (OUT/name).write_bytes(r.content)
    return jsonify(audioUrl=f'/generated/{name}')


def google_token():
    credentials, _ = default(scopes=['https://www.googleapis.com/auth/cloud-platform'])
    credentials.refresh(GoogleAuthRequest())
    return credentials.token

def veo_clip(prompt, job_id, n):
    if not GCP_PROJECT or not GCS_BUCKET: raise RuntimeError('اضبط GOOGLE_CLOUD_PROJECT و GOOGLE_CLOUD_STORAGE_BUCKET أولًا.')
    token=google_token(); base=f'https://{GCP_LOCATION}-aiplatform.googleapis.com/v1/projects/{GCP_PROJECT}/locations/{GCP_LOCATION}/publishers/google/models/{VEO_MODEL}'
    body={'instances':[{'prompt':prompt}], 'parameters':{'aspectRatio':'9:16','durationSeconds':8,'sampleCount':1,'resolution':'720p','storageUri':f'gs://{GCS_BUCKET}/trendhunter/{job_id}/clip{n}/'}}
    r=requests.post(base+':predictLongRunning',headers={'Authorization':f'Bearer {token}'},json=body,timeout=90)
    if not r.ok: raise RuntimeError(f'Veo request failed {r.status_code}: {r.text[:500]}')
    operation=r.json().get('name')
    if not operation: raise RuntimeError('Veo لم يُرجع رقم المهمة.')
    deadline=time.time()+1200
    while time.time()<deadline:
        time.sleep(15)
        poll=requests.post(base+':fetchPredictOperation',headers={'Authorization':f'Bearer {token}'},json={'operationName':operation},timeout=90)
        if not poll.ok: raise RuntimeError('فشل متابعة Veo: '+poll.text[:400])
        state=poll.json()
        if state.get('done'):
            if state.get('error'): raise RuntimeError(str(state['error']))
            videos=state.get('response',{}).get('videos',[])
            uri=videos[0].get('gcsUri') if videos else None
            if not uri: raise RuntimeError('انتهى Veo دون ملف فيديو.')
            blob=storage.Client().bucket(GCS_BUCKET).blob(uri.replace(f'gs://{GCS_BUCKET}/',''))
            target=OUT/f'{job_id}_{n}.mp4'; blob.download_to_filename(target)
            return target
    raise RuntimeError('انتهت مهلة انتظار توليد الفيديو.')

def build_video(job_id, user, payload):
    c=db(); c.execute('UPDATE jobs SET status=?,message=? WHERE id=?',('processing','جاري إنشاء المشاهد والصوت',job_id)); c.commit(); c.close()
    try:
        script=payload.get('script') or {}
        scenes=script.get('scenes') or []
        if len(scenes)<3: raise RuntimeError('السيناريو يحتاج ثلاثة مشاهد على الأقل. أنشئ السيناريو أولًا.')
        clips=[]
        for i,scene in enumerate(scenes[:3],1):
            prompt=scene.get('visual_prompt') or f'Vertical 9:16 cinematic product commercial for {payload.get("product")}. Scene {i}. No text, no logos.'
            clips.append(veo_clip(prompt,job_id,i))
        narration=script.get('narration','')
        audio_path=None
        if narration and OPENAI_API_KEY:
            rr=requests.post('https://api.openai.com/v1/audio/speech',headers=openai_headers(),json={'model':OPENAI_TTS_MODEL,'voice':'nova','input':narration,'instructions':'Egyptian Arabic commercial voiceover, warm and energetic.','response_format':'mp3'},timeout=180)
            if rr.ok:
                audio_path=OUT/f'{job_id}.mp3'; audio_path.write_bytes(rr.content)
        concat=OUT/f'{job_id}_list.txt'
        concat.write_text(''.join(f"file '{x.as_posix()}'\n" for x in clips))
        silent=OUT/f'{job_id}_silent.mp4'; final=OUT/f'{job_id}.mp4'
        subprocess.run(['ffmpeg','-y','-f','concat','-safe','0','-i',str(concat),'-t','25','-vf','scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,fps=24,tpad=stop_mode=clone:stop_duration=1','-an','-c:v','libx264','-pix_fmt','yuv420p',str(silent)],check=True,capture_output=True)
        if audio_path:
            subprocess.run(['ffmpeg','-y','-i',str(silent),'-i',str(audio_path),'-t','25','-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-shortest',str(final)],check=True,capture_output=True)
        else: silent.replace(final)
        c=db(); c.execute('UPDATE jobs SET status=?,message=?,video_file=? WHERE id=?',('done','تم إنشاء الإعلان',final.name,job_id)); c.commit(); c.close()
    except Exception as e:
        c=db(); c.execute('UPDATE jobs SET status=?,message=? WHERE id=?',('failed',str(e)[:700],job_id)); c.commit(); c.close()

@app.post('/api/videos')
def create_video():
    user=uid(); d=request.get_json(force=True); product=(d.get('product') or '').strip(); benefit=(d.get('benefit') or '').strip()
    if not product or not benefit: return jsonify(error='اسم المنتج والميزة مطلوبان.'),400
    if not GCP_PROJECT or not GCS_BUCKET: return jsonify(error='محرك الفيديو غير مهيأ بعد: يلزم مشروع Google Cloud وBucket وبيانات اعتماد الخادم. لم يتم استهلاك محاولتك.'),503
    if not d.get('script'): return jsonify(error='أنشئ سيناريو الإعلان أولًا.'),400
    c=db(); row=c.execute('SELECT * FROM users WHERE id=?',(user,)).fetchone(); today=date.today().isoformat()
    if row['trial_started'] and (date.today()-date.fromisoformat(row['trial_started'][:10])).days >= 10: c.close(); return jsonify(error='انتهت فترة التجربة المجانية ذات العشرة أيام. يلزم تفعيل باقة قبل إنشاء فيديو جديد.'),402
    if row['videos_day']==today and row['videos_count']>=1: c.close(); return jsonify(error='استخدمت إعلان اليوم. ارجع غدًا.'),429
    # Trial starts on first successful enqueue, and is persisted server-side.
    started=row['trial_started'] or datetime.now(timezone.utc).isoformat()
    c.execute('UPDATE users SET trial_started=?,videos_day=?,videos_count=? WHERE id=?',(started,today,(row['videos_count']+1 if row['videos_day']==today else 1),user))
    job=uuid.uuid4().hex; c.execute('INSERT INTO jobs(id,user_id,status,message,created_at) VALUES(?,?,?,?,?)',(job,user,'queued','تم استلام الطلب',datetime.now(timezone.utc).isoformat())); c.commit(); c.close()
    threading.Thread(target=build_video,args=(job,user,d),daemon=True).start()
    return jsonify(jobId=job,status='queued'),202

@app.get('/api/videos/<job_id>')
def video_status(job_id):
    user=uid(); c=db(); row=c.execute('SELECT * FROM jobs WHERE id=? AND user_id=?',(job_id,user)).fetchone(); c.close()
    if not row: return jsonify(error='المهمة غير موجودة.'),404
    result={'jobId':job_id,'status':row['status'],'message':row['message']}
    if row['video_file']: result['videoUrl']=f"/generated/{row['video_file']}"
    return jsonify(result)

@app.get('/generated/<path:name>')
def generated(name): return send_from_directory(OUT,name,as_attachment=False)

if __name__=='__main__': app.run(host='0.0.0.0',port=int(os.getenv('PORT','5000')),debug=False)
