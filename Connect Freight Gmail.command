#!/bin/zsh
set -eu
umask 077
cd "${0:A:h}/.tools/hostpilot"
export PATH="/Library/Frameworks/Python.framework/Versions/3.14/bin:$HOME/.local/bin:$PATH"
unset PYTHONOPTIMIZE PYTHONPATH
if [[ ! -f "$HOME/.render/cli.yaml" ]]; then
  echo "Подтвердите временный вход в Render CLI в браузере."
  ./cli_v2.44.0 login
  trap './cli_v2.44.0 logout --confirm >/dev/null 2>&1 || true' EXIT
fi
python3 - <<'PY'
import sys
def safe_error(t,v,tb):
 print('Подключение не завершено. Проверьте доступ Render, Google и локальный порт 8765.',t.__name__)
sys.excepthook=safe_error
from state import get,client
sid='srv-dchlfngu01pc73bfeu20'
base='/services/'+sid
s=get(base)
assert s['name']=='freight-ai-pilot' and s['serviceDetails']['url']=='https://freight-ai-pilot.onrender.com' and s['repo'].removesuffix('.git')=='https://github.com/MRDonald1213/freight-ai-pilot' and s['branch']=='main'
print(s['name'],s['autoDeploy'],s['serviceDetails']['plan'],s['serviceDetails'].get('healthCheckPath'))
def envs():
 return {o['envVar']['key']:o['envVar']['value'] for o in get(base+'/env-vars',limit=100) if o['envVar']['key'] in ['BREVO_API_KEY','PASSWORD_RESET_FROM_EMAIL','PASSWORD_RESET_GMAIL_REFRESH_TOKEN']}
env=envs()
print('env present:', {k:bool(v.strip()) for k,v in env.items()})
for item in get(base+'/deploys',limit=2):
 d=item['deploy']
 print(d['id'],d['status'],d.get('commit',{}).get('id','')[:9])
import base64, hashlib, hmac, secrets, json, time, httpx, subprocess, re
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit, urlencode
from pathlib import Path
if 'BREVO_API_KEY' in env or (env and set(env)!={'PASSWORD_RESET_GMAIL_REFRESH_TOKEN','PASSWORD_RESET_FROM_EMAIL'}):
 sys.exit('Проверьте существующие настройки отправителя на Render.')
live=get(base+'/deploys',limit=1)[0]['deploy']
if live['status']!='live':sys.exit('Выполняется другое развёртывание. Повторите позже.')
sha=live['commit']['id']
google=json.loads(Path('../../secrets/cloud-pilot.json').read_text())['google']['web']
origin='http://127.0.0.1:8765'
callback='/api/gmail/oauth/callback'
assert origin+callback in google['redirect_uris']
ss='https://www.googleapis.com/auth/gmail.send'
nonce=secrets.token_urlsafe(32)
start='/setup/'+nonce
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def show(self,text,body=''):
  self.send_response(200)
  self.send_header('Content-Type','text/html;charset=utf-8')
  self.send_header('Cache-Control','no-store')
  self.send_header('Referrer-Policy','no-referrer')
  self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
  self.end_headers()
  self.wfile.write(('''<!doctype html><html lang=ru><meta name="viewport" content="width=device-width,initial-scale=1"><title>Freight AI · Подключение Gmail</title><style>body{margin:0;background:#f8f7ff;color:#181633;font:16px/1.55 system-ui}main{max-width:500px;margin:9vh auto;padding:36px;background:white;border-radius:22px;border:1px solid #e3def5}b{color:#6d28d9}h1{font-size:24px;line-height:1.3}p{color:#444365}input,button{display:block;font:inherit;width:100%;border-radius:10px;border:1px solid #aea5cf;padding:11px;box-sizing:border-box;margin:8px 0 18px}button{color:white;background:#6d28d9;cursor:pointer;font-weight:600}a{color:#5b21b6}</style><main><b>Freight AI · Настройка отправителя</b><h1>'''+text+'</h1>'+body+'</main></html>').encode())
 def do_POST(self):
  if self.path!=start or self.headers.get('Origin')!=origin or self.headers.get('Host')!='127.0.0.1:8765':return self.send_error(403)
  size=int(self.headers.get('Content-Length',0))
  if not 0<size<1024:return self.send_error(400)
  email=parse_qs(self.rfile.read(size).decode()).get('email',[''])[0].strip().lower()
  if not re.fullmatch(r'[a-z0-9.]{6,64}@gmail\.com',email) or email.replace('.','').split('@')[0] in ['faxrisjalilov','fmvideo2020','fakhraddinjalilov178']:
   return self.show('Укажите новый служебный Gmail.', '<a href="'+start+'">Вернуться</a>')
  self.server.email=email
  self.server.state=secrets.token_urlsafe(32)
  self.server.pkce=secrets.token_urlsafe(60)
  challenge=base64.urlsafe_b64encode(hashlib.sha256(self.server.pkce.encode()).digest()).decode().rstrip('=')
  params=dict(client_id=google['client_id'],redirect_uri=origin+callback,response_type='code',scope='openid email '+ss,access_type='offline',prompt='consent',login_hint=email,state=self.server.state,code_challenge=challenge,code_challenge_method='S256')
  self.send_response(303)
  self.send_header('Location','https://accounts.google.com/o/oauth2/v2/auth?'+urlencode(params))
  self.send_header('Referrer-Policy','no-referrer')
  self.end_headers()
  print('OAuth started',flush=True)
 def do_GET(self):
  if self.headers.get('Host')!='127.0.0.1:8765':return self.send_error(403)
  if self.path==start:
   return self.show('Подключите отдельную Gmail для кодов', '''<p>Сначала добавьте новый адрес в <a href="https://console.cloud.google.com/auth/audience?project=freight-ai-agent" target="_blank" rel="noreferrer">Google Cloud → Test users</a>. Используйте отдельный ящик, который вы создали для Freight AI.</p><form method="post"><label>Служебный адрес Gmail<input required type=email name=email autocomplete=off placeholder="example@gmail.com"></label><button>Перейти к подтверждению Google</button></form><p>Потребуется подтвердить адрес и разрешить отправку писем. Доступ к чтению почты не запрашивается. После согласия настройки будут сохранены в Render для freight-ai-pilot.</p>''')
  q=urlsplit(self.path)
  if q.path!=callback:return self.send_error(404)
  args=parse_qs(q.query)
  if not self.server.state or not hmac.compare_digest(self.server.state,args.get('state',[''])[0]):return self.send_error(403)
  self.server.state=None
  try:
   if 'code' not in args:raise ValueError('denied')
   data=dict(client_id=google['client_id'],client_secret=google['client_secret'])
   url='https://oauth2.googleapis.com/token'
   t=httpx.post(url,data=dict(data,code=args['code'][0],code_verifier=self.server.pkce,grant_type='authorization_code',redirect_uri=origin+callback),timeout=15)
   t.raise_for_status()
   tok=t.json()['refresh_token']
   ref=httpx.post(url,data=dict(data,grant_type='refresh_token',refresh_token=tok),timeout=15)
   ref.raise_for_status()
   grant=ref.json()
   scopes=set(grant['scope'].split())
   assert ss in scopes and not scopes.difference({ss,'openid','email','https://www.googleapis.com/auth/userinfo.email'})
   who=httpx.get('https://openidconnect.googleapis.com/v1/userinfo',headers={'Authorization':'Bearer '+grant['access_token']},timeout=12)
   who.raise_for_status()
   profile=who.json()
   assert profile.get('email_verified') is True and self.server.email==profile['email'].lower()
   if env and env['PASSWORD_RESET_FROM_EMAIL']!=self.server.email:
    return self.show('Этот адрес отличается от действующего отправителя. Настройки сохранены без изменений.')
   assert envs()==env and get(base+'/deploys',limit=1)[0]['deploy']['id']==live['id']
   expected={'PASSWORD_RESET_GMAIL_REFRESH_TOKEN':tok,'PASSWORD_RESET_FROM_EMAIL':self.server.email}
   try:
    for k,v in expected.items():
     r=client.put(base+'/env-vars/'+k,json={'value':v})
     r.raise_for_status()
    assert envs()==expected
   except Exception:
    current=envs()
    if current!=expected:
     for k,v in expected.items():
      if current.get(k)!=v:continue
      if k in env:client.put(base+'/env-vars/'+k,json={'value':env[k]}).raise_for_status()
      else:client.delete(base+'/env-vars/'+k).raise_for_status()
     raise
   self.server.done=True
   print('Verified Google grant and both Render secrets',flush=True)
   self.show('Gmail подключена', '<p>Настройки сохранены в Render. Дождитесь завершения развёртывания в Терминале.</p>')
  except Exception as e:
   print('setup failed',type(e).__name__,getattr(getattr(e,'response',None),'status_code',None),e.__traceback__.tb_lineno,flush=True)
   self.show('Не удалось завершить проверку Google.', '<a href="'+start+'">Вернуться к подключению</a>')
with HTTPServer(('127.0.0.1',8765),Handler) as server:
 server.state=None
 server.done=False
 server.timeout=2
 subprocess.run(['open','-a','Google Chrome',origin+start],capture_output=True)
 print('Local Google setup ready',flush=True)
 end=time.monotonic()+900
 while not server.done and time.monotonic()<end:server.handle_request()
 if not server.done:sys.exit('Время ожидания истекло. Запустите подключение снова.')
print('Обновляю сервис Freight AI на Render…',flush=True)
assert get(base+'/deploys',limit=1)[0]['deploy']['id']==live['id']
r=subprocess.run(['./cli_v2.44.0','deploys','create',sid,'--commit',sha,'--wait','--confirm','-o','json'],capture_output=True,timeout=900)
latest=get(base+'/deploys',limit=1)[0]['deploy']
if r.returncode or latest['status']!='live' or latest['id']==live['id'] or latest['commit']['id']!=sha:
 sys.exit('Проверьте статус последнего развёртывания в Render.')
health=httpx.get('https://freight-ai-pilot.onrender.com/health',timeout=40)
health.raise_for_status()
print('Сайт доступен. Для проверки нажмите «Забыли пароль?» и запросите код для своего аккаунта.')
subprocess.run(['open','https://freight-ai-pilot.onrender.com/company?view=forgot'])

PY
