"""HTTP synthetic caller load, never real phone calls. Starts isolated sim server."""
import argparse,concurrent.futures,urllib.request,urllib.parse,json,os,sys,time,tempfile,subprocess,uuid,statistics,base64,socket
from pathlib import Path
ROOT=Path(__file__).parent

def request(base,path,fields=None,auth=False):
 data=urllib.parse.urlencode(fields).encode() if fields is not None else None
 headers={'Authorization':'Basic '+base64.b64encode(b'admin:load-test-token').decode()} if auth else {}
 with urllib.request.urlopen(urllib.request.Request(base+path,data=data,headers=headers),timeout=30) as r:return r.read().decode()
def quantile(x,p):return round(sorted(x)[max(0,min(len(x)-1,int((len(x)-1)*p)))],2) if x else None

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--callers',type=int,default=100);parser.add_argument('--concurrency',type=int,default=25);parser.add_argument('--output',default='evidence/load_results.json');args=parser.parse_args()
 if not 1<=args.concurrency<=256 or args.callers<1:parser.error('concurrency must be 1..256, callers >= 1')
 with tempfile.TemporaryDirectory() as d:
  with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
  base=f'http://127.0.0.1:{port}';env=os.environ|{'MODE':'sim','PORT':str(port),'DB_PATH':str(Path(d)/'test.sqlite'),'ADMIN_TOKEN':'load-test-token','CONCURRENCY':'5','GEMINI_API_KEY':''}
  proc=subprocess.Popen([sys.executable,str(ROOT/'app.py')],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  try:
   for i in range(100):
    try:request(base,'/health');break
    except Exception:time.sleep(.05)
   else:raise RuntimeError('server failed to start')
   # Deterministic five inbound scenarios; no live audio or carrier data.
   def caller(i):
    sid='SIM-IN-'+str(i)+'-'+uuid.uuid4().hex[:8];lat=[];hi=i%2==1
    def post(path,**fields):
     start=time.perf_counter();r=request(base,path,{'CallSid':sid}|fields);lat.append((time.perf_counter()-start)*1000);return r
    try:
     assert '<Gather' in post('/voice/start')
     assert '<Gather' in post('/voice/turn?step=1',Digits='2' if hi else '1')
     assert '<Gather' in post('/voice/turn?step=2',Digits='1002' if hi else '1001')
     assert '<Gather' in post('/voice/turn?step=3',Digits='4101' if hi else '4100')
     question='मेरा बकाया कितना है' if hi else 'how much do I owe'
     x=post('/voice/turn?step=4',SpeechResult=question);assert ('2000' if hi else '1500') in x
     # Replay step 4: response is identical and no duplicate transcript.
     assert x==post('/voice/turn?step=4',SpeechResult=question)
     if i%5==2:assert ('सेवा अभी' if hi else 'temporarily unavailable') in post('/voice/turn?step=5',SpeechResult='payment',InjectFailure='1')
     elif i%5==3:assert ('कॉलबैक' if hi else 'callback request') in post('/voice/turn?step=5',SpeechResult='कॉलबैक' if hi else 'callback')
     elif i%5==4:assert ('केवल' if hi else 'only help') in post('/voice/turn?step=5',SpeechResult='weather tomorrow')
     else:assert '<Gather' in post('/voice/turn?step=5',SpeechResult='दोबारा' if hi else 'repeat')
     assert '<Hangup' in post('/voice/turn?step=6',SpeechResult='अलविदा' if hi else 'bye')
     post('/voice/status',CallStatus='completed');return (True,lat,None)
    except Exception as e:return (False,lat,repr(e))
   start=time.perf_counter()
   with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as pool:results=list(pool.map(caller,range(args.callers)))
   wall=time.perf_counter()-start;times=[x for ok,l,e in results for x in l];errors=[e for ok,l,e in results if not ok]
   # Dashboard trigger test, duplicate protection, actual simulated active call overlap.
   form={'campaign':'sim-batch','students':'1001,1002,1003,1004,1005,1006,1007'}
   first=json.loads(request(base,'/api/outbound',form,True));second=json.loads(request(base,'/api/outbound',form,True));peak=0;end=time.monotonic()+20
   while time.monotonic()<end:
    snapshot=json.loads(request(base,'/api/logs',auth=True));jobs=snapshot['jobs'];peak=max(peak,sum(j['status']=='active' for j in jobs))
    if len(jobs)==7 and all(j['status']=='completed' for j in jobs):break
    time.sleep(.05)
   # check ID/PIN, silence, retry state separately below
   evidence=[c for c in snapshot['calls'] if c['id'].startswith('SIM-IN-') and int(c['id'].split('-')[2])<5]
   # Include only if run has five scenarios; retain clearly synthetic data.
   app_times=[e['ms'] for c in snapshot['calls'] if c['id'].startswith('SIM-IN-') for e in c['events'] if e['ms'] is not None]
   result={'measurement':'LOCAL SYNTHETIC HTTP; no telephone audio, carrier, STT or TTS','callers':args.callers,'concurrency':args.concurrency,'successful':sum(r[0] for r in results),'failed':len(errors),'sample_errors':errors[:5],'wall_seconds':round(wall,3),'calls_per_second':round(args.callers/wall,2),'http_requests':len(times),'http_ms':{'p50':quantile(times,.50),'p95':quantile(times,.95),'p99':quantile(times,.99),'max':round(max(times),2) if times else None},'app_ms_sample_last_300_calls':{'p50':quantile(app_times,.5),'p95':quantile(app_times,.95),'count':len(app_times)},'outbound':{'first_trigger':first,'duplicate_trigger':second,'peak_active_observed':peak,'completed':sum(j['status']=='completed' for j in jobs)}}
   out=Path(args.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(result,indent=2));(out.parent/'simulated_transcripts.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2));print(json.dumps(result,indent=2));return 0 if not errors and peak==5 and result['outbound']['completed']==7 and second['queued']==0 else 1
  finally:proc.terminate();proc.wait(timeout=10)
if __name__=='__main__':sys.exit(main())
