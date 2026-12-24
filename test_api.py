"""Integration test against isolated temporary database, not the supplied database."""
import server, tempfile, threading, urllib.request, urllib.error, http.cookiejar, json
from pathlib import Path
with tempfile.TemporaryDirectory() as tmp:
    server.DB=Path(tmp)/'test.sqlite3'; server.init()
    srv=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler); threading.Thread(target=srv.serve_forever,daemon=True).start()
    url='http://127.0.0.1:'+str(srv.server_port)
    def client(): return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def req(c,p,d=None,expected=200):
        try:
            with c.open(urllib.request.Request(url+p,data=None if d is None else json.dumps(d).encode(),headers={'Content-Type':'application/json'})) as r: code=r.status; result=json.load(r)
        except urllib.error.HTTPError as e: code=e.code; result=json.load(e)
        assert code==expected,(p,code,result); return result
    court=client(); hospital=client(); other=client()
    req(court,'/api/state',expected=401)
    for c,u in [(court,'court_kk'),(hospital,'tyrkk'),(other,'court_ud')]: req(c,'/api/login',{'username':u,'password':'1234'})
    payload=dict(name='ผู้ป่วยทดสอบ',citizenId='DEMO-TEST',caseNo='TEST-1',caseName='ทดสอบ',escortOfficer='เจ้าหน้าที่ทดสอบ',date='2026-12-24',treatType='OPD',legal=server.LEGAL[0],court='wrong')
    rid=req(court,'/api/referrals',payload,201)['id']
    def state(c): return next(x for x in req(c,'/api/state')['data'] if x['id']==rid)
    assert state(court)['court']==server.SEED['courts'][0]; assert not any(x['id']==rid for x in req(other,'/api/state')['data'])
    def change(c,s,code=200,version=None):
        return req(c,'/api/status',dict(id=rid,status=s,version=state(hospital)['version'] if version is None else version,password='1234',note='ทดสอบ'),code)
    change(other,1,404); change(court,1,403); change(hospital,2,403)
    change(hospital,6); change(court,0); change(hospital,1); change(hospital,2,409,1); change(hospital,2); change(hospital,5); change(hospital,2); change(hospital,3); change(hospital,2); change(hospital,4)
    assert state(court)['status']==4 and len(state(court)['events'])==10
    server.init(); assert state(hospital)['status']==4
    with server.db() as c: assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    srv.shutdown(); print('PASS: persistent records, state transitions, history, access scope, stale update, integrity')

DOS
python test_api.py
