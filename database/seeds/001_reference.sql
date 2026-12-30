\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path=boxoffice,pg_catalog;
INSERT INTO languages(code,name) VALUES ('te','Telugu'),('hi','Hindi'),('ta','Tamil'),('kn','Kannada'),('ml','Malayalam'),('en','English') ON CONFLICT DO NOTHING;
INSERT INTO territories(code,name) VALUES ('NIZAM','Nizam'),('CEDED','Ceded'),('ANDHRA','Andhra'),('ROI','Rest of India') ON CONFLICT DO NOTHING;
-- Internal state codes (TG for Telangana, OD for Odisha); use consistently in ingestion.
INSERT INTO states(code,name) VALUES
('AP','Andhra Pradesh'),('TG','Telangana'),('KA','Karnataka'),('TN','Tamil Nadu'),
('MH','Maharashtra'),('DL','Delhi'),('HR','Haryana'),('UP','Uttar Pradesh'),('WB','West Bengal'),
('GJ','Gujarat'),('KL','Kerala'),('OD','Odisha'),('AS','Assam'),('AR','Arunachal Pradesh'),
('BR','Bihar'),('CG','Chhattisgarh'),('GA','Goa'),('HP','Himachal Pradesh'),('JH','Jharkhand'),
('MP','Madhya Pradesh'),('MN','Manipur'),('ML','Meghalaya'),('MZ','Mizoram'),('NL','Nagaland'),
('PB','Punjab'),('RJ','Rajasthan'),('SK','Sikkim'),('TR','Tripura'),('UK','Uttarakhand'),
('AN','Andaman and Nicobar Islands'),('CH','Chandigarh'),('DH','Dadra and Nagar Haveli and Daman and Diu'),
('JK','Jammu and Kashmir'),('LA','Ladakh'),('LD','Lakshadweep'),('PY','Puducherry') ON CONFLICT DO NOTHING;
-- Configurable launch candidates, NOT a researched popularity ranking or verified venue coverage.
-- Exactly 30 separate ROI city markets; NCR is modeled by component city.
INSERT INTO cities(state_code,name,slug) VALUES
('KA','Bengaluru','bengaluru'),('TN','Chennai','chennai'),('MH','Mumbai','mumbai'),
('MH','Pune','pune'),('DL','Delhi','delhi'),('HR','Gurugram','gurugram'),
('UP','Noida','noida'),('UP','Ghaziabad','ghaziabad'),('HR','Faridabad','faridabad'),
('WB','Kolkata','kolkata'),('KA','Mysuru','mysuru'),('KA','Ballari','ballari'),
('KA','Hubballi','hubballi'),('KA','Mangaluru','mangaluru'),('KA','Belagavi','belagavi'),
('KA','Tumakuru','tumakuru'),('KA','Raichur','raichur'),('GJ','Ahmedabad','ahmedabad'),
('GJ','Surat','surat'),('GJ','Vadodara','vadodara'),('MH','Nagpur','nagpur'),
('MH','Nashik','nashik'),('MH','Thane','thane'),('MH','Navi Mumbai','navi-mumbai'),
('TN','Coimbatore','coimbatore'),('TN','Madurai','madurai'),('TN','Tiruchirappalli','tiruchirappalli'),
('KL','Kochi','kochi'),('KL','Thiruvananthapuram','thiruvananthapuram'),('OD','Bhubaneswar','bhubaneswar')
ON CONFLICT(state_code,slug) DO NOTHING;
-- Initial AP/TG catalog only. Import the verified complete town/venue roster in phase 3.
INSERT INTO cities(state_code,name,slug) VALUES
('AP','Visakhapatnam','visakhapatnam'),('AP','Vijayawada','vijayawada'),('AP','Guntur','guntur'),
('AP','Tirupati','tirupati'),('AP','Kurnool','kurnool'),('AP','Nellore','nellore'),
('AP','Rajamahendravaram','rajamahendravaram'),('AP','Kakinada','kakinada'),('AP','Anantapur','anantapur'),
('AP','Kadapa','kadapa'),('AP','Srikakulam','srikakulam'),('AP','Vizianagaram','vizianagaram'),
('TG','Hyderabad','hyderabad'),('TG','Warangal','warangal'),('TG','Karimnagar','karimnagar'),
('TG','Nizamabad','nizamabad'),('TG','Khammam','khammam'),('TG','Mahbubnagar','mahbubnagar'),
('TG','Nalgonda','nalgonda'),('TG','Adilabad','adilabad')
ON CONFLICT(state_code,slug) DO NOTHING;
COMMIT;
