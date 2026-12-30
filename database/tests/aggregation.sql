\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path=boxoffice,pg_catalog;
DO $test$
DECLARE
  cid bigint; vid bigint; sid bigint; sid2 bigint; sid3 bigint; mid bigint;
  te bigint; hi bigint; src bigint; sh bigint; future_show bigint; empty_show bigint;
  snap bigint; d date; start_at timestamptz; before_latest timestamptz;
  before_cancel timestamptz; f record; rejected boolean;
BEGIN
  SELECT id INTO cid FROM cities WHERE state_code='AP' AND slug='visakhapatnam';
  INSERT INTO venues(city_id,state_code,territory_code,name,slug,kind)
    VALUES(cid,'AP','ANDHRA','Fixture Cinema','fixture-cinema','single_screen') RETURNING id INTO vid;
  INSERT INTO screens(venue_id,name,nominal_capacity) VALUES(vid,'Auditorium A',150) RETURNING id INTO sid;
  INSERT INTO screens(venue_id,name,nominal_capacity) VALUES(vid,'Auditorium B',100) RETURNING id INTO sid2;
  INSERT INTO screens(venue_id,name,nominal_capacity) VALUES(vid,'Auditorium C',100) RETURNING id INTO sid3;
  INSERT INTO data_sources(code,name,kind,authorization_reference)
    VALUES('fixture-source','Synthetic test source','manual','test-only') RETURNING id INTO src;
  start_at := clock_timestamp()-interval '2 hours';
  d := (start_at AT TIME ZONE 'Asia/Kolkata')::date;
  INSERT INTO movies(slug,title,india_release_date) VALUES('fixture-film','Fixture film',d) RETURNING id INTO mid;
  INSERT INTO movie_versions(movie_id,language_code,title) VALUES(mid,'te','Fixture film TE') RETURNING id INTO te;
  INSERT INTO movie_versions(movie_id,language_code,title) VALUES(mid,'hi','Fixture film HI') RETURNING id INTO hi;
  INSERT INTO shows(version_id,movie_id,language_code,screen_id,venue_id,city_id,state_code,territory_code,primary_source_id,starts_at)
  VALUES(te,mid,'te',sid,vid,cid,'AP','ANDHRA',src,start_at) RETURNING id INTO sh;
  INSERT INTO shows(version_id,movie_id,language_code,screen_id,venue_id,city_id,state_code,territory_code,primary_source_id,starts_at)
  VALUES(hi,mid,'hi',sid2,vid,cid,'AP','ANDHRA',src,start_at+interval '2 days') RETURNING id INTO future_show;
  INSERT INTO shows(version_id,movie_id,language_code,screen_id,venue_id,city_id,state_code,territory_code,primary_source_id,starts_at)
  VALUES(te,mid,'te',sid3,vid,cid,'AP','ANDHRA',src,start_at) RETURNING id INTO empty_show;

  INSERT INTO show_snapshots(show_id,source_id,external_snapshot_key,observed_at,inventory_seats)
  VALUES(sh,src,'s1',clock_timestamp()-interval '2 minutes',150) RETURNING id INTO snap;
  INSERT INTO snapshot_tiers(snapshot_id,tier_key,tier_name,total_seats,booked_seats,available_seats,blocked_seats,quoted_price_paise,gst_bps)
  VALUES(snap,'a','A',100,20,65,5,10000,1800);
  INSERT INTO snapshot_tiers(snapshot_id,tier_key,tier_name,total_seats,booked_seats,available_seats,quoted_price_paise,gst_bps)
  VALUES(snap,'b','B',50,10,40,10000,1800);
  before_latest:=clock_timestamp();
  PERFORM pg_sleep(0.01);

  INSERT INTO show_snapshots(show_id,source_id,external_snapshot_key,observed_at,inventory_seats)
  VALUES(sh,src,'s2',clock_timestamp()-interval '1 minute',150) RETURNING id INTO snap;
  INSERT INTO snapshot_tiers(snapshot_id,tier_key,tier_name,total_seats,booked_seats,available_seats,blocked_seats,quoted_price_paise,gst_bps)
  VALUES(snap,'a','A',100,25,60,5,20000,1800);
  INSERT INTO snapshot_tiers(snapshot_id,tier_key,tier_name,total_seats,booked_seats,available_seats,quoted_price_paise,gst_bps,actual_gross_paise,actual_net_paise)
  VALUES(snap,'b','B',50,10,40,99999,1800,90000,80000);
  INSERT INTO show_snapshots(show_id,source_id,external_snapshot_key,observed_at,inventory_seats)
  VALUES(future_show,src,'future1',clock_timestamp(),100) RETURNING id INTO snap;
  INSERT INTO snapshot_tiers(snapshot_id,tier_key,tier_name,total_seats,booked_seats,available_seats,quoted_price_paise,gst_bps)
  VALUES(snap,'a','A',100,30,70,10000,NULL);
  SELECT * INTO f FROM show_facts(d,d,before_latest,mid,false) WHERE show_id=sh;
  IF f.booked_seats IS DISTINCT FROM 30::bigint OR f.gross_paise IS DISTINCT FROM 300000::numeric THEN
    RAISE EXCEPTION 'historical observation failure: %', f;
  END IF;
  SELECT * INTO f FROM show_facts(d,d,clock_timestamp(),mid,false) WHERE show_id=sh;
  IF f.day_number IS DISTINCT FROM 1 OR f.booked_seats IS DISTINCT FROM 35::bigint
     OR f.total_seats IS DISTINCT FROM 150::bigint OR f.unknown_seats IS DISTINCT FROM 10::bigint
     OR f.gross_paise IS DISTINCT FROM 590000::numeric OR f.net_paise IS DISTINCT FROM 503729::numeric
     OR f.gross_method IS DISTINCT FROM 'price_estimate' THEN
    RAISE EXCEPTION 'latest tier revenue/availability failure: %', f;
  END IF;
  SELECT * INTO f FROM show_facts(d,d,clock_timestamp(),mid,false) WHERE show_id=empty_show;
  IF f.snapshot_id IS NOT NULL OR f.gross_paise IS NOT NULL OR f.gross_method IS DISTINCT FROM 'missing' THEN
    RAISE EXCEPTION 'missing snapshot must remain unknown: %',f;
  END IF;
  INSERT INTO walkup_rules(request_id,venue_id,valid_from,valid_to,multiplier,reason,actor)
  VALUES('00000000-0000-4000-8000-000000000001',vid,d,d+3,1.500,'Fixture adjustment','test');
  SELECT * INTO f FROM show_facts(d,d,clock_timestamp(),mid,false) WHERE show_id=sh;
  IF f.raw_gross_paise IS DISTINCT FROM 590000::numeric OR f.gross_paise IS DISTINCT FROM 850000::numeric
     OR f.booked_seats IS DISTINCT FROM 35::bigint OR f.walkup_applied IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'walk-up effect failure: %', f;
  END IF;
  SELECT * INTO f FROM show_facts(d,d+3,clock_timestamp(),mid,true);
  IF f.show_id IS DISTINCT FROM future_show OR f.language_code IS DISTINCT FROM 'hi'
     OR f.gross_paise IS DISTINCT FROM 300000::numeric OR f.net_paise IS NOT NULL
     OR f.walkup_applied IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'advance/gst isolation failure: %',f;
  END IF;
  INSERT INTO show_overrides(request_id,show_id,gross_paise,net_paise,reason,actor)
  VALUES('00000000-0000-4000-8000-000000000002',sh,800000,700000,'Fixture override','test');
  SELECT * INTO f FROM show_facts(d,d,clock_timestamp(),mid,false) WHERE show_id=sh;
  IF f.gross_paise IS DISTINCT FROM 800000::numeric OR f.net_paise IS DISTINCT FROM 700000::numeric
     OR f.override_applied IS DISTINCT FROM true OR f.walkup_applied IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'override precedence failure: %',f;
  END IF;
  INSERT INTO show_overrides(request_id,show_id,gross_paise,net_paise,reason,actor)
  VALUES('00000000-0000-4000-8000-000000000003',sh,NULL,NULL,'Clear fixture override','test');
  SELECT * INTO f FROM show_facts(d,d,clock_timestamp(),mid,false) WHERE show_id=sh;
  IF f.gross_paise IS DISTINCT FROM 850000::numeric THEN RAISE EXCEPTION 'override clear failed'; END IF;
  INSERT INTO walkup_rules(request_id,venue_id,valid_from,valid_to,multiplier,reason,actor)
  VALUES('00000000-0000-4000-8000-000000000004',vid,d,d,NULL,'Clear fixture walk-up','test');
  SELECT * INTO f FROM show_facts(d,d,clock_timestamp(),mid,false) WHERE show_id=sh;
  IF f.gross_paise IS DISTINCT FROM 590000::numeric THEN RAISE EXCEPTION 'walk-up clear failed'; END IF;
  before_cancel:=clock_timestamp();
  PERFORM pg_sleep(0.01);
  INSERT INTO show_status_events(show_id,status,reason,actor) VALUES(sh,'cancelled','Fixture cancellation','test');
  IF NOT EXISTS(SELECT 1 FROM show_facts(d,d,before_cancel,mid,false) WHERE show_id=sh)
     OR EXISTS(SELECT 1 FROM show_facts(d,d,clock_timestamp(),mid,false) WHERE show_id=sh) THEN
    RAISE EXCEPTION 'status as-of failed';
  END IF;
  rejected:=false;
  BEGIN
    INSERT INTO show_snapshots(show_id,source_id,external_snapshot_key,observed_at,inventory_seats)
      VALUES(sh,src,'s2',clock_timestamp(),150);
  EXCEPTION WHEN unique_violation THEN rejected:=true;
  END;
  IF NOT rejected THEN RAISE EXCEPTION 'duplicate snapshot accepted'; END IF;
  rejected:=false;
  BEGIN
    UPDATE show_snapshots SET inventory_seats=1 WHERE id=snap;
  EXCEPTION WHEN SQLSTATE '55000' THEN rejected:=true;
  END;
  IF NOT rejected THEN RAISE EXCEPTION 'immutable snapshot updated'; END IF;
  rejected:=false;
  BEGIN
    INSERT INTO show_snapshots(show_id,source_id,external_snapshot_key,observed_at,inventory_seats)
      VALUES(sh,src,'incomplete',clock_timestamp(),150);
    SET CONSTRAINTS ALL IMMEDIATE;
  EXCEPTION WHEN check_violation THEN rejected:=true;
  END;
  IF NOT rejected THEN RAISE EXCEPTION 'incomplete snapshot accepted'; END IF;
  SET CONSTRAINTS ALL IMMEDIATE;
  RAISE NOTICE 'All database aggregation and integrity assertions passed';
END;
$test$;
ROLLBACK;
