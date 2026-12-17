"""Role C final integration: PDF Section 10/11 demo sequence and failure
cases. Temp local SQLite + stubs only; mock is never Hindsight. Demo wording is
the transparent prepared scenario in docs/demo-scripts.md."""
import json, os, pathlib, shutil, subprocess, sys, uuid
os.environ["MEMORY_MODE"]="mock"
ROOT=pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0,str(ROOT))
from fastapi.testclient import TestClient  # noqa: E402
from recallops.main import app  # noqa: E402
c=TestClient(app)
def h(t): return {"Authorization":f"Bearer {t}"}
def signup(seed=False):
    e=f"final-{uuid.uuid4().hex[:10]}@example.com"
    r=c.post("/api/auth/signup",json={"name":"Demo Engineer","email":e,"password":"password-123","org_name":"Clean demo","seed_demo":seed})
    assert r.status_code==200,r.text; return r.json()["token"]

def test_section11_demo_sequence_clean_org_mock_labelled():
    t=signup(); b=c.get("/api/bootstrap",headers=h(t)).json()
    assert b["incidents"]==[] and b["memories"]==[]
    body={"service":"Payments","title":"Checkout database connection pool exhausted",
      "description":"Checkout requests time out waiting for a database connection. Idle database sessions keep climbing after failed payments, and the connection pool reaches its limit.",
      "environment":"simulated","severity":"critical","recent_change":"No deploy today",
      "log_excerpt":"ERROR connection pool exhausted 200/200\nWARN idle sessions climbing","client_request_id":uuid.uuid4().hex}
    r=c.post("/api/incidents",headers=h(t),json=body).json(); i1=r["incident"]["id"]
    assert r["analysis"]["has_relevant_history"] is False
    assert r["analysis"]["recalled_memories"]==[]
    assert "no LLM" in r["analysis"]["summary_source"]
    # duplicate retry: same request id, no new incident
    d=c.post("/api/incidents",headers=h(t),json=body).json()
    assert d["duplicate"] is True and d["incident"]["id"]==i1
    a=c.post(f"/api/incidents/{i1}/actions",headers=h(t),json={"action_text":"Inspect idle database sessions and close connections leaked on failed checkout paths","state":"suggested","source":"engineer"}).json()
    assert a["retained"] is False; aid=a["action"]["id"]
    # no Suggested -> Verified jump
    bad=c.post(f"/api/incidents/{i1}/outcome",headers=h(t),json={"fix_attempted":"x fix","outcome_state":"verified_successful","engineer_confirmed":True,"evidence":"e","action_id":aid})
    assert bad.status_code==409
    assert c.post(f"/api/incidents/{i1}/actions/{aid}/attempted",headers=h(t),json={}).status_code==200
    o=c.post(f"/api/incidents/{i1}/outcome",headers=h(t),json={"fix_attempted":"Fixed failed checkout paths so database connections are always closed, then drained leaked idle sessions","outcome_state":"verified_successful","root_cause":"Connection leak in Payments on failed checkout paths","engineer_confirmed":True,"evidence":"Idle sessions flat and checkout timeouts gone for one hour in synthetic test","action_id":aid})
    assert o.status_code==200,o.text; o=o.json()
    assert o["memory"]["simulated"] is True  # environment=simulated
    assert o["memory"]["outcome_label"]=="Verified successful"
    assert o["retain"]["is_hindsight"] is False and "mock" in o["retain"]["provider"]
    assert o["incident"]["status"]=="resolved"
    # second, differently worded, same technical signals (prepared demo text)
    r2=c.post("/api/incidents",headers=h(t),json={"service":"Payments","title":"Payments timing out on database pool",
      "description":"Payment requests time out waiting for database connections. Idle sessions keep rising until the pool has no connections left.",
      "environment":"simulated","severity":"high","recent_change":"No deploy","log_excerpt":"ERROR timeout waiting for connection pool","client_request_id":uuid.uuid4().hex}).json()
    assert r2["analysis"]["has_relevant_history"] is True, r2["analysis"]["retrieval"]
    assert [m["incident"] for m in r2["analysis"]["recalled_memories"]]==[o["memory"]["id"]]
    assert r2["analysis"]["recalled_memories"][0]["source_incident_id"]==i1
    i2=r2["incident"]["id"]
    o2=c.post(f"/api/incidents/{i2}/outcome",headers=h(t),json={"fix_attempted":"Checked failed payment paths, closed leaked connections and verified idle sessions","outcome_state":"verified_successful","root_cause":"Same connection leak pattern, confirmed by engineer","engineer_confirmed":True,"evidence":"Pool recovered and timeouts stopped in synthetic test"})
    assert o2.status_code==200,o2.text
    f=c.post("/api/memory/reflect",headers=h(t),json={}).json()
    assert f["is_hindsight"] is False and f["memories_in_bank"]==2
    assert f["observed_patterns"]["by_outcome_state"]=={"verified_successful":2}
    assert "does not synthesise" in f["interpretation"]["note"]
    b=c.get("/api/bootstrap",headers=h(t)).json()
    assert len(b["incidents"])==2 and len(b["memories"])==2
    assert all(i["status"]=="resolved" for i in b["incidents"])  # consistency

def test_failure_cases_backend():
    c.cookies.clear()  # shared client may hold a session cookie
    assert c.get("/api/bootstrap").status_code==401
    assert c.get("/api/bootstrap",headers=h("bad")).status_code==401
    t=signup()
    assert c.get("/api/bootstrap",headers=h(t)).json()["memories"]==[]
    assert c.post("/api/memory/recall",headers=h(t),json={"query":"anything here"}).json()["results"]==[]
    v=c.post("/api/incidents",headers=h(t),json={"service":"X","title":"t","description":"d","severity":"urgent"})
    assert v.status_code==422 and v.json()["error_type"]=="validation"
    assert c.get("/api/incidents/999999",headers=h(t)).status_code==404

def test_render_preserves_place_and_seed_cap():
    app_js=(ROOT/"dist/app.js").read_text()
    assert "preservePlace === true" in app_js  # hashchange event != true
    assert app_js.count("render(true)")>=10
    assert "window.scrollTo(0, savedScroll)" in app_js
    assert "seed.slice(0, seedShown)" in app_js and "Show more simulated" in app_js

def test_api_client_failure_stubs_in_node(tmp_path):
    node=shutil.which("node")
    if not node: return
    script=tmp_path/"t.mjs"
    script.write_text("""
import fs from 'fs';
globalThis.window=globalThis;
let store={projectk_token:'tok'};
globalThis.document={cookie:'projectk_csrf=csrf-test'};
let mode='offline', unauth=0;
globalThis.fetch=async()=>{
 if(mode==='offline') throw new TypeError('offline');
 if(mode==='timeout'){const e=new Error('a');e.name='AbortError';throw e;}
 if(mode==='malformed') return {ok:true,status:200,json:async()=>{throw new Error('bad')}};
 if(mode==='401') return {ok:false,status:401,json:async()=>({detail:'expired',error_type:'auth'})};
 if(mode==='403') return {ok:false,status:403,json:async()=>({detail:'no',error_type:'forbidden'})};
 if(mode==='429') return {ok:false,status:429,json:async()=>({detail:'limit',retryable:true})};
 if(mode==='422') return {ok:false,status:422,json:async()=>({detail:'bad',errors:[{field:'severity',message:'x'}]})};
};
eval(fs.readFileSync(process.argv[2],'utf8'));
window.PKApi.setToken(); window.PKApi.setUnauthorizedHandler(()=>unauth++);
let out={};
for(const m of ['offline','timeout','malformed','401','403','429','422']){
 mode=m; try{await window.PKApi.bootstrap(); out[m]='NO ERROR'}catch(e){out[m]={s:e.status,t:e.errorType,msg:e.message,f:e.fieldErrors}}
}
out.unauth=unauth; console.log(JSON.stringify(out));
""")
    r=subprocess.run([node,str(script),str(ROOT/"dist/api.js")],capture_output=True,text=True,timeout=30)
    assert r.returncode==0,r.stderr; o=json.loads(r.stdout)
    assert o["offline"]["t"]=="offline" and o["timeout"]["t"]=="timeout"
    assert o["malformed"]["t"]=="malformed"
    assert o["401"]["s"]==401 and o["unauth"]==1 and o["403"]["s"]==403
    assert o["429"]["s"]==429 and "upstream" in o["429"]["msg"]
    assert o["422"]["f"][0]["field"]=="severity"
