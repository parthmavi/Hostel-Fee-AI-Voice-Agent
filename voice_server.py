"""Phone/webhook server and durable outbound dispatcher; standard library only."""
import os,sys,time,json,re,uuid,threading,base64,hmac,hashlib,html,urllib.request,urllib.error,http.client
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs,urlencode
from xml.etree.ElementTree import Element,SubElement,tostring
ROOT=Path(__file__).resolve().parent
BUILD="verified-v3"
for line in (ROOT/'.env').read_text().splitlines() if (ROOT/'.env').exists() else []:
 if '=' in line and not line.lstrip().startswith('#'):
  k,v=line.split('=',1);os.environ[k.strip()]=v.strip().strip('"').strip("'")
import agent,store
MODE=os.getenv('MODE','sim'); PORT=8001; PUBLIC=os.getenv('PUBLIC_URL','').rstrip('/')
ADMIN=os.getenv('ADMIN_TOKEN','local-demo-only'); TOKEN=os.getenv('TWILIO_AUTH_TOKEN',''); ACCOUNT=os.getenv('TWILIO_ACCOUNT_SID',''); FROM=os.getenv('TWILIO_FROM',''); LIMIT=int(os.getenv('CONCURRENCY','5')); RETRY=int(os.getenv('RETRY_SECONDS','30')); FALLBACK=os.getenv('TWILIO_FALLBACK_URL','')
TRIAL_KEY=os.getenv('TRIAL_WEBHOOK_KEY','')
LOCKS=[threading.Lock() for _ in range(128)]

def lock(sid):return LOCKS[hash(sid)%len(LOCKS)]
def say(parent,text,lang='en'):
 SubElement(parent,'Say',{'voice':'Polly.Aditi','language':'hi-IN' if lang=='hi' else 'en-IN'}).text=text

def xml(root):return tostring(root,encoding='unicode')
def goodbye(text,lang='en'):
 r=Element('Response');say(r,text,lang);SubElement(r,'Hangup');return xml(r)
def emergency():return goodbye('Sorry, the assistant is temporarily unavailable. Please call the hostel accounts desk later. सेवा अभी उपलब्ध नहीं है। कृपया बाद में फोन करें।')
def prompt(state,step,text):
 r=Element('Response');phase=state['phase'];lang=state['lang'];a={'action':f'/voice/turn?step={step}','method':'POST','timeout':'5','actionOnEmptyResult':'true'}
 if state.get('trial_proxy'):
  a['action']=PUBLIC+'/voice/trial/'+TRIAL_KEY+'/turn/'+str(step)
 if phase in ('language','id','pin'):
  a.update(input='dtmf',numDigits='1' if phase=='language' else '4')
 else:a.update(input='dtmf speech',numDigits='1',speechTimeout='auto',language='hi-IN' if lang=='hi' else 'en-IN')
 g=SubElement(r,'Gather',a);say(g,text,lang)
 return xml(r)
def state_prompt(s):
 return {'language':'For English press 1. हिंदी के लिए 2 दबाएँ।','id':agent.bilingual(s['lang'],'Enter your four digit mock student ID.','चार अंकों का मॉक छात्र आई डी दर्ज करें।'),'pin':agent.bilingual(s['lang'],'Enter your four digit demo PIN. Never enter a real bank PIN.','चार अंकों का डेमो पिन दर्ज करें। असली बैंक पिन न डालें।'),'talk':agent.bilingual(s['lang'],'Ask a hostel fee question, or say callback. Press 2 for Hindi.','हॉस्टल फीस का सवाल पूछें या कॉलबैक कहें। अंग्रेजी के लिए 1 दबाएँ।')}[s['phase']]

def start(sid,direction='inbound',job_id=None,attempt=0,trial_proxy=False):
 with lock(sid),store.db() as c:
  old=c.execute('SELECT last_xml FROM calls WHERE id=?',(sid,)).fetchone()
  if old and old['last_xml']:return old['last_xml']
  student=''
  if job_id:
   j=c.execute('SELECT * FROM jobs WHERE id=?',(job_id,)).fetchone()
   if not j or j['attempt']!=attempt:return emergency()
   student=j['student']
  s={'phase':'language','lang':'en','student':student,'verified':False,'tries':0,'silence':0,'callback':False,'last_intent':None,'trial_proxy':trial_proxy}
  text='Hello, this is the automated mock hostel fee assistant. We log conversations for this demo. Hang up to decline. '+state_prompt(s)
  result=prompt(s,1,text);now=time.time()
  c.execute('INSERT INTO calls(id,direction,job_id,attempt,stage,state,created,updated,last_xml) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET stage=excluded.stage,state=excluded.state,updated=excluded.updated,last_xml=excluded.last_xml',(sid,direction,job_id,attempt,'language',json.dumps(s),now,now,result));store.event(c,sid,'answered',text)
  return result

def turn(sid,step,digits='',speech='',inject=False):
 t=time.perf_counter()
 with lock(sid):
  with store.db() as c:r=c.execute('SELECT * FROM calls WHERE id=?',(sid,)).fetchone()
  if not r:return emergency()
  if step<=r['last_step']:return r['last_xml'] # duplicate webhook, no repeated state change
  if step!=r['last_step']+1 or r['stage']=='ended' or r['outcome']:return emergency()
  s=json.loads(r['state']);phase=s['phase']; lang=s['lang']; end=False; error=None; label='[redacted keypad]' if phase in ('id','pin') and digits else (speech or digits or '[silence]')
  if inject:reply=agent.bilingual(lang,'The service is temporarily unavailable. Please try again or say callback.','सेवा अभी उपलब्ध नहीं है। फिर कोशिश करें या कॉलबैक कहें।');error='simulated_service_failure'
  elif not (digits or speech):
   s['silence']+=1;end=s['silence']>=2;reply=agent.bilingual(lang,'No response. Goodbye.','कोई जवाब नहीं मिला। अलविदा।') if end else agent.bilingual(lang,'I did not hear you. ','आपकी आवाज़ नहीं सुनाई दी। ')+state_prompt(s)
  else:
   s['silence']=0
   if phase=='language':
    if digits not in ('1','2'):reply=state_prompt(s)
    else:s['lang']='hi' if digits=='2' else 'en';s['phase']='pin' if s['student'] else 'id';reply=state_prompt(s)
   elif phase=='id':
    if digits in agent.STUDENTS:s['student']=digits;s['phase']='pin';s['tries']=0;reply=state_prompt(s)
    else:s['tries']+=1;end=s['tries']>=3;reply=agent.bilingual(lang,'Invalid ID. ','गलत आई डी। ')+(agent.bilingual(lang,'Please call accounts. Goodbye.','लेखा कार्यालय से संपर्क करें। अलविदा।') if end else state_prompt(s))
   elif phase=='pin':
    record=agent.STUDENTS[s['student']]
    if hmac.compare_digest(digits,record['pin']):
     s['verified']=True;s['phase']='talk';n=record['dues'];name=record['name'];s['last_intent']='dues' if r['direction']=='outbound' else None
     reply=agent.bilingual(lang,f'Thank you, {name}. Your mock fee balance is {n} rupees, due December 10. You can ask questions now.' if r['direction']=='outbound' else f'Thank you, {name}. You are verified. How can I help?',f'धन्यवाद। आपका मॉक फीस बकाया {n} रुपये है। अंतिम तारीख दस दिसंबर है। आप सवाल पूछ सकते हैं।' if r['direction']=='outbound' else 'धन्यवाद। पहचान सत्यापित है। मैं कैसे मदद करूँ?')
    else:s['tries']+=1;end=s['tries']>=3;reply=agent.bilingual(lang,'Incorrect demo PIN. ','गलत डेमो पिन। ')+(agent.bilingual(lang,'Please contact accounts. Goodbye.','लेखा कार्यालय से संपर्क करें। अलविदा।') if end else state_prompt(s))
   else:
    reply,end,error=agent.answer({'1':'english','2':'hindi'}.get(digits,speech or 'unknown'),s)
  if MODE=='live' and step>=8 and not end:
   end=True;reply+=' '+agent.bilingual(s['lang'],'This demo call is ending. Please call again if needed.','डेमो कॉल समाप्त हो रही है। आवश्यकता हो तो फिर फोन करें।')
  if end:s['phase']='ended';result=goodbye(reply,s['lang'])
  else:result=prompt(s,step+1,reply)
  elapsed=round((time.perf_counter()-t)*1000,3)
  with store.db() as c:
   c.execute('UPDATE calls SET state=?,stage=?,updated=?,last_step=?,last_xml=? WHERE id=?',(json.dumps(s),s['phase'],time.time(),step,result,sid));store.event(c,sid,'caller',re.sub(r'\d{4,}','[number]',label));store.event(c,sid,'agent',reply,elapsed)
   if error:store.event(c,sid,'error',error)
   if s['callback'] and not json.loads(r['state']).get('callback'):store.event(c,sid,'callback_requested','Mock callback ticket; manual follow-up')
   if end:store.event(c,sid,'conversation_ended','normal or safety exit')
  return result

def status(sid,jid,attempt,st):
 with lock(sid),store.db() as c:
  now=time.time();r=c.execute('SELECT * FROM calls WHERE id=?',(sid,)).fetchone()
  if not r:c.execute('INSERT INTO calls(id,direction,job_id,attempt,stage,state,created,updated) VALUES(?,?,?,?,?,?,?,?)',(sid,'outbound' if jid else 'inbound',jid,attempt,'dialing','{}',now,now))
  store.event(c,sid,'provider_status',st)
  if st in store.TERMINAL:c.execute('UPDATE calls SET outcome=?,updated=? WHERE id=? AND outcome=""',(st,now,sid))
  if jid:store.job_status(c,jid,attempt,sid,st,RETRY)

def phone_map():
 p=ROOT/'phone_map.json';return json.loads(p.read_text()) if p.exists() else {}
def dispatch(job):
 jid=job['id'];a=job['attempt'];s=job['student'];sid='SIM-'+uuid.uuid4().hex
 if MODE=='sim':
  status(sid,jid,a,'in-progress');start(sid,'outbound',jid,a);time.sleep(1.0)
  turn(sid,1,digits='1');turn(sid,2,digits=agent.STUDENTS[s]['pin']);turn(sid,3,speech='how much');turn(sid,4,speech='bye');status(sid,jid,a,'completed');return
 try:
  dest=phone_map()[s];q=urlencode({'job':jid,'attempt':a}); fields=[('To',dest),('From',FROM),('Url',PUBLIC+'/voice/start?'+q),('StatusCallback',PUBLIC+'/voice/status?'+q),('StatusCallbackEvent','initiated'),('StatusCallbackEvent','ringing'),('StatusCallbackEvent','answered'),('StatusCallbackEvent','completed'),('Timeout','25')]
  if FALLBACK:fields.append(('FallbackUrl',FALLBACK))
  auth=base64.b64encode(f'{ACCOUNT}:{TOKEN}'.encode()).decode();req=urllib.request.Request(f'https://api.twilio.com/2010-04-01/Accounts/{ACCOUNT}/Calls.json',data=urlencode(fields).encode(),headers={'Authorization':'Basic '+auth})
  with urllib.request.urlopen(req,timeout=8) as resp:result=json.load(resp)
  status(result['sid'],jid,a,result.get('status','queued'))
 except urllib.error.HTTPError as e:
  # Definitive 4xx response means no call accepted; retry only provider throttling.
  st='failed' if e.code==429 else 'canceled' if 400<=e.code<500 else 'uncertain';status('DISPATCH-'+jid+'-'+str(a),jid,a,st)
  with store.db() as c:store.event(c,'DISPATCH-'+jid+'-'+str(a),'error','provider HTTP '+str(e.code))
 except Exception as e:
  # Ambiguous network failure: never blindly redial, reconcile provider console.
  status('DISPATCH-'+jid+'-'+str(a),jid,a,'uncertain')
  with store.db() as c:store.event(c,'DISPATCH-'+jid+'-'+str(a),'error',type(e).__name__+'; manual reconciliation required')

def worker():
 while True:
  try:
   # Stale dispatch is uncertain rather than retried (prevents duplicate real calls).
   with store.db() as c:
    stale=c.execute("SELECT * FROM jobs WHERE status IN ('dispatching','active') AND updated<?",(time.time()-900,)).fetchall()
    for j in stale:
     c.execute("UPDATE jobs SET status='uncertain',updated=? WHERE id=?",(time.time(),j['id']));store.event(c,j['call_id'] or 'JOB-'+j['id'],'error','stale job; reconcile manually')
   j=store.claim(LIMIT)
   if j:threading.Thread(target=dispatch,args=(j,),daemon=True).start();time.sleep(.05 if MODE=='sim' else 1.05)
   else:time.sleep(.15)
  except Exception as e:print('dispatcher:',type(e).__name__,flush=True);time.sleep(1)

def signature(url,form):
 message=url+''.join(k+v for k in sorted(form) for v in sorted(set(form[k])))
 return base64.b64encode(hmac.new(TOKEN.encode(),message.encode(),hashlib.sha1).digest()).decode()
def rows(q=''):
 with store.db() as c:
  calls=[dict(r) for r in c.execute('SELECT id,direction,job_id,attempt,stage,created,updated,outcome,state FROM calls WHERE id LIKE ? OR state LIKE ? OR outcome LIKE ? OR EXISTS (SELECT 1 FROM events WHERE events.call_id=calls.id AND detail LIKE ?) ORDER BY created DESC LIMIT 300',('%'+q+'%',)*4)]
  for r in calls:
   state=json.loads(r.pop('state'));r['verified']=state.get('verified',False);r['callback']=state.get('callback',False);r['events']=[dict(e) for e in c.execute('SELECT ts,stage,detail,ms FROM events WHERE call_id=? ORDER BY id',(r['id'],))]
  jobs=[dict(r) for r in c.execute('SELECT * FROM jobs ORDER BY created DESC LIMIT 300')]
 return {'mode':MODE,'calls':calls,'jobs':jobs}

def dashboard(q):
 d=rows(q);esc=lambda v:html.escape(str(v));parts=['<!doctype html><meta charset=utf-8><title>Hostel Voice Agent</title><style>body{font:16px system-ui;max-width:1100px;margin:30px auto;padding:0 20px;background:#f6f8fa;color:#142a3a}article{background:white;border:1px solid #ccd5dd;padding:15px;margin:10px 0;border-radius:9px}small{color:#51616d}pre{white-space:pre-wrap}input,button{padding:8px}h1{color:#075a65}</style><h1>Hostel Voice Agent | Call operations</h1><p>Mode: '+esc(MODE)+' | Concurrency: '+str(LIMIT)+'</p><form><input name=q placeholder="Search call ID, student, outcome" value="'+esc(q)+'"><button>Search</button></form><p><a href=/api/logs>JSON logs</a> · <a href=/health>Health</a></p><h2>Outbound trigger</h2><form method=post action=/trigger><input name=campaign required placeholder="Campaign ID"><input name=students required placeholder="1001,1002,1003,1004,1005" size=35><button>Queue calls</button></form><h2>Jobs ('+str(len(d['jobs']))+')</h2>']
 for j in d['jobs'][:30]:parts.append('<div>'+esc(j['campaign'])+' / '+esc(j['student'])+' — '+esc(j['status'])+' (attempt '+str(j['attempt'])+')</div>')
 parts.append('<h2>Calls ('+str(len(d['calls']))+')</h2>')
 for r in d['calls']:
  parts.append('<article><strong>'+esc(r['direction'])+' · '+esc(r['outcome'] or r['stage'])+'</strong><br><small>'+esc(r['id'])+' | attempt '+str(r['attempt'])+' | verified '+str(r['verified'])+' | callback '+str(r['callback'])+'</small><details><summary>Transcript / events</summary><pre>')
  for e in r['events']:parts.append(esc(time.strftime('%Y-%m-%d %H:%M:%S UTC',time.gmtime(e['ts']))+' '+e['stage']+' '+e['detail']+(' ['+str(e['ms'])+' ms app]' if e['ms'] is not None else ''))+'\n')
  parts.append('</pre></details></article>')
 return ''.join(parts)

class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def send(self,body,status=200,ctype='application/json; charset=utf-8'):
  if not isinstance(body,str):body=json.dumps(body,ensure_ascii=False)
  b=body.encode();self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(b)));self.end_headers()
  try:self.wfile.write(b)
  except (BrokenPipeError,ConnectionResetError):pass
 def auth(self):
  expected='Basic '+base64.b64encode(('admin:'+ADMIN).encode()).decode()
  if hmac.compare_digest(self.headers.get('Authorization',''),expected):return True
  self.send_response(401);self.send_header('WWW-Authenticate','Basic realm="Hostel Voice Agent"');self.send_header('Content-Length','0');self.end_headers();return False
 def do_GET(self):
  u=urlsplit(self.path);q=parse_qs(u.query).get('q',[''])[0]
  if u.path=='/health':return self.send({'ok':True,'mode':MODE,'build':BUILD,'port':PORT,'pid':os.getpid()})
  if not self.auth():return
  if u.path=='/':return self.send(dashboard(q),ctype='text/html; charset=utf-8')
  if u.path=='/api/logs':return self.send(rows(q))
  self.send({'error':'not found'},404)
 def do_POST(self):
  u=urlsplit(self.path);query={k:v[0] for k,v in parse_qs(u.query).items()}
  trial_path=re.fullmatch(r'/voice/trial/([A-Za-z0-9_-]+)/(outbound|inbound|turn/[0-9]+)',u.path)
  route=u.path
  if trial_path:
   operation=trial_path.group(2)
   route='/voice/turn' if operation.startswith('turn/') else '/voice/start'
   if route=='/voice/turn':query['step']=operation.split('/')[1]
   else:query['direction']=operation
  try:
   n=int(self.headers.get('Content-Length','0'))
   if n>65536:return self.send({'error':'request too large'},413)
   raw=self.rfile.read(n).decode();form=parse_qs(raw,keep_blank_values=True);f={k:v[0] for k,v in form.items()}
   if u.path.startswith('/voice/'):
    trial_proxy=False
    if MODE=='live':
     sig=self.headers.get('X-Twilio-Signature','')
     if trial_path:
      trial_proxy=(len(TRIAL_KEY)>=32 and hmac.compare_digest(trial_path.group(1),TRIAL_KEY) and bool(ACCOUNT) and hmac.compare_digest(f.get('AccountSid',''),ACCOUNT) and not any(k in query for k in ('job','attempt')))
      if not trial_proxy:
       print('Trial authentication rejected: key_match='+str(hmac.compare_digest(trial_path.group(1),TRIAL_KEY))+' account_match='+str(hmac.compare_digest(f.get('AccountSid',''),ACCOUNT)),flush=True)
       return self.send({'error':'invalid trial credentials'},403)
     elif sig:
      if not hmac.compare_digest(sig,signature(PUBLIC+self.path,form)):return self.send({'error':'invalid signature'},403)
     else:
      # Explicit opt-in for the unsigned trial console proxy, not normal webhooks.
      trial_proxy=(len(TRIAL_KEY)>=32 and hmac.compare_digest(query.get('trial_key',''),TRIAL_KEY) and bool(ACCOUNT) and hmac.compare_digest(f.get('AccountSid',''),ACCOUNT) and u.path in ('/voice/start','/voice/turn') and 'job' not in query and 'attempt' not in query)
      if not trial_proxy:return self.send({'error':'invalid signature'},403)
    sid=f.get('CallSid','');jid=query.get('job');attempt=int(query.get('attempt','0'))
    if not sid:return self.send({'error':'missing CallSid'},400)
    if trial_proxy and route=='/voice/turn':
     with store.db() as c: existing=c.execute('SELECT state FROM calls WHERE id=?',(sid,)).fetchone()
     if not existing or not json.loads(existing['state']).get('trial_proxy'):return self.send({'error':'unknown trial call'},403)
    if route=='/voice/start':
     direction='outbound' if jid or (trial_proxy and query.get('direction')=='outbound') else 'inbound'
     result=start(sid,direction,jid,attempt,trial_proxy)
    elif route=='/voice/turn':result=turn(sid,int(query.get('step','0')),f.get('Digits',''),f.get('SpeechResult',''),MODE=='sim' and f.get('InjectFailure')=='1')
    elif u.path=='/voice/status':status(sid,jid,attempt,f.get('CallStatus','unknown'));return self.send('OK',ctype='text/plain')
    else:return self.send({'error':'not found'},404)
    return self.send(result,ctype='text/xml; charset=utf-8')
   if not self.auth():return
   # Dashboard form CSRF defense: browser must originate locally or on configured public origin.
   origin=self.headers.get('Origin');allowed={PUBLIC,f'http://localhost:{PORT}',f'http://127.0.0.1:{PORT}'}
   if origin and origin not in allowed:return self.send({'error':'invalid origin'},403)
   if u.path in ('/trigger','/api/outbound'):
    d=json.loads(raw) if 'application/json' in self.headers.get('Content-Type','') else f
    campaign=d.get('campaign','');students=d.get('students',[]);students=students.split(',') if isinstance(students,str) else students;students=list(dict.fromkeys(str(x).strip() for x in students))
    if not re.fullmatch(r'[\w.-]{1,80}',campaign) or not students or any(x not in agent.STUDENTS for x in students):return self.send({'error':'invalid campaign or students'},400)
    if MODE=='live':
     mapping=phone_map();nums=[mapping.get(s,'') for s in students]
     if any(not re.fullmatch(r'\+[1-9]\d{7,14}',x) for x in nums) or len(set(nums))!=len(nums):return self.send({'error':'map distinct verified consenting numbers in phone_map.json'},400)
     # Prevent two mock IDs sharing a number in different requests.
     if len(set(mapping.values()))!=len(mapping):return self.send({'error':'phone map must contain distinct numbers'},400)
    count=store.enqueue(campaign,students)
    if u.path=='/trigger':self.send_response(303);self.send_header('Location','/');self.send_header('Content-Length','0');self.end_headers();return
    return self.send({'queued':count,'duplicates_skipped':len(students)-count})
   self.send({'error':'not found'},404)
  except Exception as e:
   print('request error:',type(e).__name__,flush=True)
   if u.path.startswith('/voice/'):
    try:
     with store.db() as c:store.event(c,locals().get('sid','UNKNOWN'),'error',type(e).__name__)
    except Exception:pass
    return self.send(emergency(),ctype='text/xml; charset=utf-8')
   self.send({'error':type(e).__name__},400)

class Server(ThreadingHTTPServer):
 request_queue_size=256

if __name__=='__main__':
 if MODE not in ('live','sim'):sys.exit('MODE must be sim or live')
 if MODE=='live' and (not all([PUBLIC.startswith('https://'),TOKEN,ACCOUNT,FROM]) or ADMIN in ('local-demo-only','change-this-to-a-long-random-password') or len(ADMIN)<16):sys.exit('Live mode requires HTTPS PUBLIC_URL, Twilio credentials and strong ADMIN_TOKEN')
 if TRIAL_KEY and not re.fullmatch(r'[A-Za-z0-9_-]{32,}',TRIAL_KEY):sys.exit('TRIAL_WEBHOOK_KEY must be at least 32 URL-safe characters')
 if MODE!='live' or not TRIAL_KEY:sys.exit('This diagnostic launcher needs MODE=live and TRIAL_WEBHOOK_KEY in .env')
 try: server=Server(('127.0.0.1',PORT),Handler)
 except OSError:sys.exit('Port 8001 unavailable. Stop the process using it and retry.')
 store.init()
 print(f'{BUILD} | PID {os.getpid()} | {MODE} | http://127.0.0.1:{PORT}',flush=True)
 print('Trial path support: enabled',flush=True)
 t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
 def check(key):
  # No CallSid deliberately: valid authentication must reach the missing-CallSid guard.
  c=http.client.HTTPConnection('127.0.0.1',PORT,timeout=5)
  try:
   c.request('POST','/voice/trial/'+key+'/outbound',urlencode({'AccountSid':ACCOUNT}),{'Content-Type':'application/x-www-form-urlencoded'})
   r=c.getresponse();return r.status,json.loads(r.read())
  finally:c.close()
 try:
  good=check(TRIAL_KEY);bad=check('not-the-secret')
  if good!=(400,{'error':'missing CallSid'}) or bad!=(403,{'error':'invalid trial credentials'}):
   sys.exit('SELF-TEST FAILED: valid status '+str(good[0])+' invalid status '+str(bad[0]))
  print('SELF-TEST PASS: correct key accepted; incorrect key rejected.',flush=True)
  print('No telephone calls made by the self-test.',flush=True)
  threading.Thread(target=worker,daemon=True).start()
  t.join()
 except KeyboardInterrupt:pass
 finally:server.shutdown();server.server_close()
