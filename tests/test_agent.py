import unittest,os,tempfile,sys,uuid,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
TMP=tempfile.TemporaryDirectory();os.environ['DB_PATH']=str(Path(TMP.name)/'test.sqlite');os.environ['MODE']='sim';os.environ['GEMINI_API_KEY']=''
import app,store,agent
class FlowTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):store.init()
 def sid(self):return 'TEST-'+uuid.uuid4().hex
 def test_no_disclosure_and_wrong_pin(self):
  s=self.sid();x=app.start(s);self.assertNotIn('1500',x);app.turn(s,1,'1');app.turn(s,2,'1001');x=app.turn(s,3,'9999');self.assertNotIn('1500',x);app.turn(s,4,'9999');self.assertIn('Hangup',app.turn(s,5,'9999'))
 def test_silence(self):
  s=self.sid();app.start(s);self.assertIn('did not hear',app.turn(s,1));self.assertIn('Hangup',app.turn(s,2))
 def test_hangup(self):
  s=self.sid();app.start(s);app.status(s,None,0,'completed');self.assertIn('Hangup',app.turn(s,1,'1'))
 def test_memory_switch_and_callback(self):
  s=self.sid();app.start(s);app.turn(s,1,'1');app.turn(s,2,'1001');app.turn(s,3,'4100');self.assertIn('1500',app.turn(s,4,speech='how much'));self.assertIn('1500',app.turn(s,5,speech='repeat'));self.assertIn('hi-IN',app.turn(s,6,'2'));self.assertIn('कॉलबैक',app.turn(s,7,speech='कॉलबैक'))
  with store.db() as c:
   self.assertEqual(c.execute("SELECT count(*) FROM events WHERE call_id=? AND stage='callback_requested'",(s,)).fetchone()[0],1)
   self.assertFalse(c.execute("SELECT 1 FROM events WHERE call_id=? AND detail='4100'",(s,)).fetchone())
 def test_retry_and_dedupe(self):
  campaign=self.sid();self.assertEqual(store.enqueue(campaign,['1001']),1);self.assertEqual(store.enqueue(campaign,['1001']),0);j=store.claim(5);sid=self.sid();app.status(sid,j['id'],j['attempt'],'busy')
  with store.db() as c:
   r=c.execute('SELECT * FROM jobs WHERE id=?',(j['id'],)).fetchone();self.assertEqual(r['status'],'queued');c.execute('UPDATE jobs SET ready=0 WHERE id=?',(j['id'],))
  k=store.claim(5);self.assertEqual(k['attempt'],2);app.status(self.sid(),k['id'],2,'no-answer')
  with store.db() as c:self.assertEqual(c.execute('SELECT status FROM jobs WHERE id=?',(j['id'],)).fetchone()[0],'no-answer')
 def test_outbound_personalization(self):
  store.enqueue(self.sid(),['1003']);j=store.claim(5);s=self.sid();x=app.start(s,'outbound',j['id'],j['attempt']);self.assertNotIn('Vivaan',x);app.turn(s,1,'1');x=app.turn(s,2,'4102');self.assertIn('Vivaan',x);self.assertIn('2500',x);app.status(s,j['id'],j['attempt'],'completed')
 def test_grounded_data(self):
  state={'lang':'en','student':'1001','verified':False};self.assertIn('verify',agent.answer('how much',state)[0]);self.assertIn('only help',agent.answer('weather',state)[0])
if __name__=='__main__':unittest.main()
