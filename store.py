import sqlite3,json,time,os,uuid
from contextlib import contextmanager
from pathlib import Path
DB=Path(os.getenv('DB_PATH',Path(__file__).parent/'calls.sqlite'))
TERMINAL=('completed','busy','no-answer','failed','canceled','uncertain')
@contextmanager
def db():
 c=sqlite3.connect(DB,timeout=10);c.row_factory=sqlite3.Row;c.execute('PRAGMA busy_timeout=10000')
 try: yield c;c.commit()
 except: c.rollback();raise
 finally:c.close()
def init():
 with db() as c:
  c.execute('PRAGMA journal_mode=WAL');c.executescript('''
  CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,campaign TEXT,student TEXT,status TEXT,attempt INTEGER DEFAULT 0,ready REAL,call_id TEXT,created REAL,updated REAL,UNIQUE(campaign,student));
  CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY,direction TEXT,job_id TEXT,attempt INTEGER,stage TEXT,state TEXT,created REAL,updated REAL,outcome TEXT DEFAULT '',last_step INTEGER DEFAULT 0,last_xml TEXT DEFAULT '');
  CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT,call_id TEXT,ts REAL,stage TEXT,detail TEXT,ms REAL);
  CREATE INDEX IF NOT EXISTS ev_call ON events(call_id,id);
  CREATE INDEX IF NOT EXISTS job_ready ON jobs(status,ready);
  ''')
def event(c,sid,stage,detail='',ms=None):c.execute('INSERT INTO events(call_id,ts,stage,detail,ms) VALUES(?,?,?,?,?)',(sid,time.time(),stage,str(detail)[:2000],ms))
def enqueue(campaign,students):
 now=time.time(); n=0
 with db() as c:
  for s in students:
   n+=c.execute('INSERT OR IGNORE INTO jobs(id,campaign,student,status,ready,created,updated) VALUES(?,?,?,?,?,?,?)',(uuid.uuid4().hex,campaign,s,'queued',now,now,now)).rowcount
 return n
def claim(limit):
 with db() as c:
  c.execute('BEGIN IMMEDIATE'); active=c.execute("SELECT count(*) FROM jobs WHERE status IN ('dispatching','active')").fetchone()[0]
  if active>=limit:return None
  r=c.execute("SELECT * FROM jobs WHERE status='queued' AND ready<=? AND NOT EXISTS (SELECT 1 FROM jobs active WHERE active.student=jobs.student AND active.status IN ('dispatching','active','uncertain')) ORDER BY created LIMIT 1",(time.time(),)).fetchone()
  if not r:return None
  c.execute("UPDATE jobs SET status='dispatching',attempt=attempt+1,updated=? WHERE id=?",(time.time(),r['id']));return dict(r)|{'attempt':r['attempt']+1}
def job_status(c,jid,attempt,sid,status,retry=30):
 r=c.execute('SELECT * FROM jobs WHERE id=?',(jid,)).fetchone()
 if not r or r['attempt']!=attempt or r['status'] not in ('dispatching','active'):return
 answered=c.execute("SELECT 1 FROM events WHERE call_id=? AND stage='answered' LIMIT 1",(sid,)).fetchone()
 if status in ('busy','no-answer','failed') and attempt<2 and not answered:
  c.execute("UPDATE jobs SET status='queued',ready=?,call_id=?,updated=? WHERE id=?",(time.time()+retry,sid,time.time(),jid))
 elif status in TERMINAL:c.execute('UPDATE jobs SET status=?,call_id=?,updated=? WHERE id=?',(status,sid,time.time(),jid))
 else:c.execute("UPDATE jobs SET status='active',call_id=?,updated=? WHERE id=?",(sid,time.time(),jid))
