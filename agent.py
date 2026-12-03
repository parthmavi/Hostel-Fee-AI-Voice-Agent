"""Bilingual, grounded intent router. Optional Gemini only selects an intent."""
import csv,json,os,re,urllib.request
from pathlib import Path
BASE=Path(__file__).parent
STUDENTS={r['student_id']:r for r in csv.DictReader((BASE/'data/students.csv').open())}
FAQ=json.loads((BASE/'data/faq.json').read_text())
INTENTS={
 'bye':['bye','goodbye','hang up','end call','अलविदा','फोन रख',],
 'callback':['callback','call back','call me','human','agent','कॉलबैक','फिर फोन','बात कर','baad mein','call karo'],
 'hindi':['hindi','हिंदी','हिन्दी'], 'english':['english','अंग्रेजी','इंग्लिश'],
 'late':['late fee','penalty','fine','late','जुर्माना','विलंब','देर','late fees'],
 'date':['due date','last date','deadline','when','कब','तारीख','अंतिम','kab'],
 'payment':['how to pay','pay online','payment method','payment','portal','pay','भुगतान','कैसे','जमा','kaise','jama'],
 'receipt':['receipt','रसीद'], 'hours':['office','timing','hours','open','कार्यालय','समय'],
 'extension':['extension','extend','more time','समय बढ़','मोहलत'],
 'dues':['how much','balance','pending','dues','amount','fee','कितना','बकाया','फीस','रकम','kitna','paise','fees'],
 'repeat':['repeat','again','what about that','फिर से','दोबारा','repeat karo'],
 'thanks':['thanks','thank you','शुक्रिया','धन्यवाद','thank'], 'greeting':['hello','hi','namaste','नमस्ते','हेलो']}

def classify(text):
 t=text.lower().strip(); matches=[]
 for intent, phrases in INTENTS.items():
  for p in phrases:
   if re.search(r'(?<![a-z0-9])'+re.escape(p)+r'(?![a-z0-9])',t): matches.append((len(p),intent))
 if matches: return max(matches)[1],None
 key=os.getenv('GEMINI_API_KEY','')
 if key:
  try:
   model=os.getenv('GEMINI_MODEL','gemini-2.5-flash-lite')
   url=f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
   # Redact digit runs; only intent labels are accepted, never generated account facts.
   safe=re.sub(r'\d+','[number]',t)[:400]
   prompt='Classify hostel fee utterance. Output exactly one of '+', '.join(INTENTS)+', unknown. Utterance: '+safe
   req=urllib.request.Request(url,data=json.dumps({'contents':[{'parts':[{'text':prompt}]}],'generationConfig':{'temperature':0,'maxOutputTokens':32}}).encode(),headers={'Content-Type':'application/json','x-goog-api-key':key})
   with urllib.request.urlopen(req,timeout=1.0) as resp: result=json.load(resp)['candidates'][0]['content']['parts'][0]['text'].strip().lower()
   if result in INTENTS or result=='unknown': return result,None
   return 'unknown','classifier_invalid'
  except Exception: return 'unknown','classifier_unavailable'
 return 'unknown',None

def bilingual(lang,en,hi): return hi if lang=='hi' else en

def answer(text,state):
 lang=state['lang']; intent,error=classify(text); record=STUDENTS.get(state.get('student',''))
 if intent=='repeat': intent=state.get('last_intent') or 'unknown'
 if intent in ['hindi','english']:
  state['lang']='hi' if intent=='hindi' else 'en';return bilingual(state['lang'],'Sure, we can continue in English.','ज़रूर, अब हम हिंदी में बात करेंगे।'),False,error
 if intent=='bye': return bilingual(lang,'Thank you. Goodbye.','धन्यवाद। फिर मिलेंगे।'),True,error
 if intent=='callback':
  state['callback']=True;return bilingual(lang,'I have recorded a callback request for the mock accounts team.','मैंने मॉक लेखा टीम के लिए कॉलबैक का अनुरोध दर्ज कर लिया है।'),False,error
 if intent in ('dues','date'):
  if not state.get('verified') or not record: return bilingual(lang,'Please verify your identity first.','पहले अपनी पहचान सत्यापित करें।'),False,error
  if intent=='dues':
   n=record['dues']; reply=bilingual(lang,f'Your mock outstanding balance is {n} rupees.',f'आपका मॉक बकाया {n} रुपये है।')
  else: reply=bilingual(lang,'The mock due date is December 10, 2026.','मॉक अंतिम तारीख दस दिसंबर दो हजार छब्बीस है।')
 elif intent in FAQ: reply=FAQ[intent][lang]
 elif intent=='thanks': reply=bilingual(lang,'You are welcome. Anything else?','आपका स्वागत है। और कुछ पूछना है?')
 elif intent=='greeting': reply=bilingual(lang,'Hello. How can I help with hostel fees?','नमस्ते। हॉस्टल फीस में कैसे मदद करूँ?')
 else: reply=bilingual(lang,'I can only help with hostel fees, due dates, payments and receipts. Say callback to reach accounts.','मैं केवल हॉस्टल फीस, तारीख, भुगतान और रसीद में मदद कर सकता हूँ। लेखा टीम के लिए कॉलबैक कहें।')
 if intent in FAQ or intent in ('dues','date'): state['last_intent']=intent
 return reply,False,error
