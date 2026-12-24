import json, sqlite3, secrets, hashlib, hmac, os, re
from pathlib import Path
from datetime import datetime, timezone, timedelta
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from http.cookies import SimpleCookie
from contextlib import contextmanager

ROOT=Path(__file__).resolve().parent
DB=ROOT/'database/court_refer.sqlite3'
SEED=json.loads((ROOT/'database/seed.json').read_text(encoding='utf-8'))
LABELS=SEED['statuses']; LEGAL=SEED['legalBases']; SESSIONS={}
TRANS={0:{1,6},1:{2,5,6},2:{3,4,5,6},3:{2,4,6},5:{1,2,4,6},6:{1}}
FIELDS=['court','officer','escortOfficer','name','citizenId','phone','caseNo','caseName','legal','legalOther','treatType','date','arrivalDue','due','courtNote','doc','note']

def now(): return datetime.now(timezone(timedelta(hours=7))).isoformat(timespec='seconds')
def hashpw(p,salt=None):
    salt=salt or secrets.token_hex(16); return salt+':'+hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(salt),210000).hex()
def verify(p,h): return hmac.compare_digest(hashpw(p,h.split(':')[0]),h)

@contextmanager
def db():
    c=sqlite3.connect(DB,timeout=10); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON')
    try:
        with c: yield c
    finally: c.close()

def event(c,r,old,new,txt,u): c.execute('INSERT INTO events(referral_id,old_status,new_status,text,at,actor_id,by_name) VALUES(?,?,?,?,?,?,?)',(r,old,new,txt,now(),u['id'] if u else None,u['name'] if u else 'ข้อมูลสมมติ'))
def insert(c,x): c.execute('INSERT INTO referrals(id,'+','.join(FIELDS)+',status) VALUES('+','.join('?' for _ in range(len(FIELDS)+2))+')',[x['id']]+[x.get(k,'') for k in FIELDS]+[x['status']])

def init():
    with db() as c:
        c.executescript((ROOT/'database/schema.sql').read_text(encoding='utf-8')); c.execute('PRAGMA journal_mode=WAL')
        if c.execute('SELECT COUNT(*) FROM users').fetchone()[0]: return
        c.executemany('INSERT INTO organizations VALUES(?)',[(x,) for x in SEED['courts']]); c.executemany('INSERT INTO statuses VALUES(?,?)',enumerate(LABELS))
        for u in SEED['defaultUsers']:
            c.execute('INSERT INTO users VALUES(?,?,?,?,?,?,?,?,?)',(u['id'],u['username'],hashpw('1234'),'ผู้ดูแลระบบตัวอย่าง' if u['role']=='admin' else u['name'],u['role'],u['court'],u['org'],1,1))
        for i,x in enumerate(SEED['seedData']):
            x=dict(x); x['citizenId']='DEMO-P%03d'%(i+1); x['phone']=''; insert(c,x); event(c,x['id'],None,x['status'],'นำเข้าข้อมูลตัวอย่าง: '+LABELS[x['status']],None)
        c.execute('INSERT INTO sequences VALUES(2570,6)')

def public(u): return {k:u[k] for k in u.keys() if k!='password_hash'}

class Err(Exception):
    def __init__(self,msg,code=400): self.msg=msg; self.code=code

class Handler(BaseHTTPRequestHandler):
    def reply(self,obj,code=200,cookie=None):
        b=json.dumps(obj,ensure_ascii=False).encode(); self.send_response(code); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff');
        if cookie: self.send_header('Set-Cookie',cookie)
        self.end_headers(); self.wfile.write(b)
    def token(self):
        c=SimpleCookie(self.headers.get('Cookie','')); return c['sid'].value if 'sid' in c else ''
    def user(self,c):
        s=SESSIONS.get(self.token()); u=c.execute('SELECT * FROM users WHERE id=? AND active=1',(s[0],)).fetchone() if s and s[1]>datetime.now().timestamp() else None
        if not u: raise Err('กรุณาเข้าสู่ระบบ',401)
        return u
    def do_GET(self):
        if self.path=='/':
            self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write((ROOT/'public/index.html').read_bytes()); return
        self.handle_api({})
    def do_POST(self):
        try:
            if self.headers.get('Origin') not in (None,'http://'+self.headers.get('Host','')): raise Err('Origin ไม่ถูกต้อง',403)
            n=int(self.headers.get('Content-Length','0'))
            if n>65536: raise Err('ข้อมูลใหญ่เกินกำหนด',413)
            d=json.loads(self.rfile.read(n));
            if not isinstance(d,dict): raise Err('ข้อมูลไม่ถูกต้อง')
            self.handle_api(d)
        except Err as e: self.reply({'error':e.msg},e.code)
        except (ValueError,TypeError): self.reply({'error':'ข้อมูลไม่ถูกต้อง'},400)
    def handle_api(self,d):
        try:
            with db() as c:
                p=self.path; post=self.command=='POST'
                if p=='/api/login' and post:
                    u=c.execute('SELECT * FROM users WHERE username=? AND active=1',(str(d.get('username','')),)).fetchone()
                    if not u or not verify(str(d.get('password','')),u['password_hash']): raise Err('บัญชีหรือรหัสผ่านไม่ถูกต้อง',401)
                    SESSIONS.pop(self.token(),None); t=secrets.token_urlsafe(32); SESSIONS[t]=(u['id'],datetime.now().timestamp()+28800); self.reply(public(u),cookie='sid='+t+'; HttpOnly; SameSite=Strict; Path=/'); return
                if p=='/api/logout' and post:
                    SESSIONS.pop(self.token(),None); self.reply({},cookie='sid=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict'); return
                u=self.user(c)
                if p=='/api/state' and not post:
                    rs=c.execute('SELECT * FROM referrals'+(' WHERE court=?' if u['role']=='court' else '')+' ORDER BY id DESC',(u['court'],) if u['role']=='court' else ()).fetchall(); out=[]
                    for r in rs:
                        x=dict(r); x['events']=[dict(e) for e in c.execute('SELECT text,at,by_name AS by,old_status,new_status FROM events WHERE referral_id=? ORDER BY id',(r['id'],))]; out.append(x)
                    self.reply({'user':public(u),'data':out,'users':[public(x) for x in c.execute('SELECT * FROM users')] if u['role']=='admin' else []}); return
                if p=='/api/referrals' and post:
                    if u['role']!='court': raise Err('เฉพาะเจ้าหน้าที่ศาล',403)
                    x={k:str(d.get(k,'')).strip() for k in FIELDS}
                    chosen_court = x['court'] if x['court'] in SEED['courts'] else u['court']
                    x.update(court=chosen_court,officer=u['name'],status=0,note='')
                    if any(not x[k] for k in ['name','citizenId','caseNo','caseName','escortOfficer','date']) or any(len(v)>1000 for v in x.values() if isinstance(v,str)): raise Err('กรอกข้อมูลบังคับให้ครบ')
                    if not re.fullmatch(r'\d{13}', x['citizenId']): raise Err('กรุณากรอกเลขประจำตัวประชาชน (CID) เป็นตัวเลข 13 หลัก')
                    if x['treatType'] not in ['OPD','IPD'] or x['legal'] not in LEGAL: raise Err('ประเภทไม่ถูกต้อง')
                    for k in ['date','arrivalDue','due']:
                        if x[k]: datetime.strptime(x[k],'%Y-%m-%d')
                    y=datetime.fromisoformat(now()); year=y.year+543+(y.month>=10)
                    c.execute('BEGIN IMMEDIATE'); c.execute('INSERT INTO sequences VALUES(?,1) ON CONFLICT(year) DO UPDATE SET last_number=last_number+1',(year,)); n=c.execute('SELECT last_number FROM sequences WHERE year=?',(year,)).fetchone()[0]; x['id']=f'CR-{year}-{n:04d}'; insert(c,x); event(c,x['id'],None,0,'สร้างรายการส่งตัว',u); c.commit(); self.reply({'id':x['id']},201); return
                if p=='/api/status' and post:
                    c.execute('BEGIN IMMEDIATE'); r=c.execute('SELECT * FROM referrals WHERE id=?',(d.get('id'),)).fetchone()
                    if not r or (u['role']=='court' and r['court']!=u['court']): raise Err('ไม่พบรายการ',404)
                    if not u['canChangeStatus'] or not verify(str(d.get('password','')),u['password_hash']): raise Err('ยืนยันสิทธิ์ไม่สำเร็จ',403)
                    if r['version']!=d.get('version'): raise Err('ข้อมูลเปลี่ยนแล้ว กรุณารีเฟรช',409)
                    old=r['status']; new=d.get('status'); allowed={0} if u['role']=='court' and old==6 else TRANS.get(old,set()) if u['role'] in ('hospital','admin') else set()
                    if type(new)!=int or new not in allowed: raise Err('ไม่อนุญาตให้เปลี่ยนสถานะนี้',403)
                    note=str(d.get('note','')).strip()
                    if len(note)>1000 or (new in (0,3,4,5,6) and not note): raise Err('กรุณาระบุหมายเหตุ/ผลการรักษา (ไม่เกิน 1000 ตัวอักษร)')
                    c.execute('UPDATE referrals SET status=?,note=?,version=version+1,updated_at=? WHERE id=?',(new,note,now(),r['id'])); event(c,r['id'],old,new,'เปลี่ยนสถานะเป็น: '+LABELS[new]+(' — '+note if note else ''),u); c.commit(); self.reply({'ok':True}); return
                if p=='/api/users' and post:
                    if u['role']!='admin': raise Err('ไม่มีสิทธิ์',403)
                    action=d.get('action'); target=c.execute('SELECT * FROM users WHERE id=?',(d.get('id'),)).fetchone()
                    if action=='add':
                        role=d.get('role'); court=d.get('court') if role=='court' else None; username=str(d.get('username','')).strip(); name=str(d.get('name','')).strip(); password=str(d.get('password',''))
                        if role not in ('court','hospital','admin') or (role=='court' and court not in SEED['courts']) or not re.fullmatch(r'[a-zA-Z0-9_.-]{3,40}',username) or not name or len(password)<4: raise Err('ข้อมูลบัญชีไม่ถูกต้อง')
                        c.execute('INSERT INTO users VALUES(?,?,?,?,?,?,?,?,?)',(secrets.token_hex(10),username,hashpw(password),name,role,court,court or 'รพ.ธัญญารักษ์ขอนแก่น',1,1))
                    elif target and target['username']!='admin' and action in ('active','permission','password'):
                        if action=='active': c.execute('UPDATE users SET active=1-active WHERE id=?',(target['id'],))
                        elif action=='permission': c.execute('UPDATE users SET canChangeStatus=1-canChangeStatus WHERE id=?',(target['id'],))
                        elif len(str(d.get('password','')))>=4: c.execute('UPDATE users SET password_hash=? WHERE id=?',(hashpw(str(d['password'])),target['id']))
                        else: raise Err('รหัสผ่านสั้นเกินไป')
                    else: raise Err('ไม่อนุญาต')
                    c.commit(); self.reply({'ok':True}); return
                raise Err('ไม่พบ API',404)
        except Err as e: self.reply({'error':e.msg},e.code)
        except (ValueError,TypeError,sqlite3.IntegrityError): self.reply({'error':'ข้อมูลไม่ถูกต้องหรือซ้ำ'},400)
        except Exception as e: print(type(e).__name__,str(e)); self.reply({'error':'เกิดข้อผิดพลาดในระบบ'},500)

if __name__=='__main__':
    init(); print('DEMO only: [http://127.0.0.1:8765](http://127.0.0.1:8765)'); ThreadingHTTPServer(('127.0.0.1',8765),Handler).serve_forever()