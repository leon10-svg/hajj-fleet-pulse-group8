import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from validate_faults import match_events

def row(id,reason=None,bus=1,dt=10,lt=21.,ln=39.):
    return dict(position_id=id,reason=reason,b_id=bus,dt=dt,lt=lt,ln=ln,sp=10.)

def test_duplicate_only_second_row():
    e=dict(fault='duplicate',bId=1,dt=10,wall_ms=20)
    c,d,s=match_events([e],[row(1),row(2,'duplicate_or_repeated_key')])
    assert c['duplicate']['matched_rule']==1 and s['same_rule_matched_rows']==1

def test_unknown_emitted_id_and_unobserved():
    e=dict(fault='unknown_bus',bId=1,emitted_bId=99,dt=10,wall_ms=20)
    c,d,s=match_events([e],[row(1,'unknown_bus',bus=99)])
    assert c['unknown_bus']['matched_rule']==1
    c,d,s=match_events([e],[])
    assert c['unknown_bus']['not_observed']==1

def test_jump_matching_coordinates():
    e=dict(fault='gps_jump',bId=1,dt=10,wall_ms=20,to_lt=22.,to_ln=39.)
    c,d,s=match_events([e],[row(1),row(2,'impossible_jump',lt=22.)])
    assert c['gps_jump']['matched_rule']==1 and d[0]['candidate_rows']==1
