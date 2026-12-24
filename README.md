# TYRKK Court Refer V2.2 — Database Prototype
ต้นแบบระบบแยกจาก HIS โดยต่อยอด UI จากไฟล์ที่ผู้ใช้แนบ (ชื่อภายใน V2.1)
**ใช้ข้อมูลสมมติเท่านั้น ห้ามเปิดสู่ Internet หรือบันทึกข้อมูลจริง**

## เริ่มใช้งาน (Windows / Linux)
1. ติดตั้ง Python 3.10 ขึ้นไป หากยังไม่มี (ไม่ต้อง pip install)
2. แตก ZIP ทั้งโฟลเดอร์ เปิด Command Prompt ในโฟลเดอร์นี้
3. รัน `python server.py` หรือ `py server.py` บน Windows; Linux ใช้ `python3 server.py`
4. เปิด http://127.0.0.1:8765 ใน Chrome/Edge (ไม่เปิด index.html โดยตรง)
5. ปิดระบบด้วย Ctrl+C ที่หน้าต่าง command prompt

บัญชีทดลองทั้งหมดใช้รหัสผ่าน 1234: `court_kk`, `court_ud`, `court_mk`, `tyrkk`, `admin`.
เจ้าหน้าที่ศาลเห็นเฉพาะรายการศาลตนเอง; โรงพยาบาลและ admin เห็นทุกศาลในต้นแบบ.
ThaiD ยังไม่เชื่อมจริง ใช้ username/password แบบทดลองแทน.

## ไฟล์
- public/index.html: UI เดิมที่ปรับให้เรียก API
- server.py: HTTP API, session, validation, SQLite transaction, role/scope
- database/court_refer.sqlite3: ฐานข้อมูลจริงแบบไฟล์ มี 6 เคสสมมติ
- database/schema.sql: DDL และ index/view ของ SQLite
- database/seed.json: ข้อมูลตั้งต้น
- database/demo_dump.sql: SQL dump สำหรับสร้างสำเนาฐานข้อมูล SQLite (ใช้กับฐานข้อมูลว่าง)
- test_api.py: integration test ใช้ฐานข้อมูลชั่วคราว ไม่กระทบฐานข้อมูลหลัก
- start-windows.bat: ตัวช่วยเปิด server

## การเปลี่ยนสถานะ
| ID | สถานะ | เปลี่ยนไปได้โดยโรงพยาบาล / admin |
|---|---|---|
| 0 | รอตอบรับ | 1, 6 |
| 1 | ตอบรับแล้ว | 2, 5, 6 |
| 2 | กำลังบำบัด | 3, 4, 5, 6 |
| 3 | หลบหนี | 2, 4, 6 |
| 4 | สิ้นสุดการรักษา | ไม่มี |
| 5 | ไม่มาตามนัด | 2, 4, 6 (API รองรับ 1 เพิ่มเติม) |
| 6 | ขอข้อมูลเพิ่ม | 1 |

ศาลตอบกลับจาก 6 ไป 0 พร้อมหมายเหตุเท่านั้น (แล้ว รพ. ตอบรับใหม่) เป็นข้อกำหนดต้นแบบ ควรพิจารณากลไกคืนสถานะก่อนขอข้อมูลในรุ่นจริง โดยเฉพาะกรณีอยู่ระหว่างบำบัดแล้ว
สถานะ 3,4,5,6 และการตอบกลับของศาล ต้องมีหมายเหตุ; กรณี 4 ใช้หมายเหตุเป็นผลสรุปการบำบัด ยังไม่มีเอกสารรับรองหรือขั้นตอนศาลรับทราบแยกต่างหาก
เมื่อบันทึกสำเร็จ UI โหลดข้อมูลใหม่จากฐานข้อมูลและเปิดหน้าสถานะใหม่ทันที การ์ดและจำนวนในเมนูคำนวณจากรายการที่บัญชีมีสิทธิ์เห็น อีกบัญชีหนึ่งใช้ปุ่มรีเฟรชเพื่อโหลดข้อมูลใหม่

## API
GET /api/state — รายการที่ได้รับอนุญาต พร้อม events
POST /api/login — username,password
POST /api/logout — {}
POST /api/referrals — ฟิลด์ตาม schema; court/officer/status ถูกกำหนดที่ server
POST /api/status — id,status,version,password,note; ตรวจสิทธิ์และสถานะก่อนบันทึก
POST /api/users — admin only; action: add,active,permission,password

## ฐานข้อมูล
organizations, users, statuses, referrals, events, sequences; view status_counts
referrals.status เป็นสถานะปัจจุบันหนึ่งเดียว ไม่ย้ายหรือลบแถวจริง; events เก็บประวัติจากสถานะเดิมไปใหม่พร้อมเวลาและผู้ดำเนินการ
สร้าง ID ผ่าน sequence ใน transaction; version ป้องกันเขียนทับสถานะเก่า; SQL parameterization; password PBKDF2 salted hash; session cookie HttpOnly/SameSite

## ทดสอบ / สำรอง
`python test_api.py` ตรวจการสร้างเคส เปลี่ยนสถานะ ประวัติ การจำกัดสิทธิ์ การปฏิเสธ version เก่า และ integrity_check
สำรองไฟล์ SQLite หลังหยุด server และตรวจสอบว่าไม่มีการเขียนค้าง; ไม่ควรคัดลอกฐานข้อมูลระหว่างมีการเขียน WAL โดยไม่ใช้ SQLite backup API

## ก่อนใช้งานจริง
ระบบนี้เป็น development prototype บน localhost, ไม่ใช่ production-ready. เปลี่ยนบัญชี/รหัสผ่านเริ่มต้น, ใช้ HTTPS, production web server, MFA/ThaiD จริง, session storage, rate limit, CSRF protection, การเพิกถอน session, audit การอ่าน/ดาวน์โหลด, encryption at rest, สำรองและทดสอบกู้คืน, data retention, ทดสอบ browser/UAT และตรวจสอบฐานกฎหมายและสิทธิการเปิดเผยข้อมูลร่วมกับศาล/รพ.
เอกสารแนบบันทึกชื่อไฟล์เท่านั้น; ไม่มี upload จริง. ฐานกฎหมายและรายชื่อศาลคงจากต้นแบบเดิม ยังไม่ได้ยืนยันความถูกต้องทางกฎหมาย. รหัสอ้างอิงบุคคลใน demo ไม่ใช่เลขบัตรประชาชน. ไม่มี HIS integration.
SQLite เหมาะกับต้นแบบเครื่องเดียว; หากขยายหลายผู้ใช้ พิจารณา MariaDB/PostgreSQL และ migration แยก เนื่องจาก SQL นี้เป็น SQLite ไม่ใช่ MariaDB โดยตรง.
