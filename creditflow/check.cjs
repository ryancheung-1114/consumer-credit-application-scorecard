// Run with Node 18+ via node creditflow/check.cjs. No npm install required.
const fs=require("node:fs");
const path=require("node:path");
const html=fs.readFileSync(path.join(__dirname,"web/index.html"),"utf8");
const core=html.split('<script id="engine">')[1].split('</script>')[0];
const spec=JSON.parse(fs.readFileSync(path.join(__dirname,"../models/scorecard_spec.json"),"utf8"));
const frozen=Function(core+"\nreturn MODEL;")();
if(JSON.stringify(frozen)!==JSON.stringify(spec)) throw Error("Frozen model drift");
if(process.argv.includes("--score")){
  const rows=JSON.parse(fs.readFileSync(0,"utf8"));
  process.stdout.write(JSON.stringify(Function("rows",core+"\nreturn rows.map(score)")(rows)));
}else{
  Function(core+"\n"+checks.toString()+"\nchecks()")();
  testUI(false);
  testUI(true);
  console.log("PASS • frozen model, policy, cash flows and simulated DOM / bridge events");
}

function checks(){
  function expect(test, label){
    if(!test) throw Error("Failed: "+label);
  }
  function assess(a,p=POLICY){return decide(a,score(inputs(a)),p);}
  const original=sample("LC-01"),x=inputs(original),s=score(x);
  expect(x.dti===17.44 && s.score.toFixed(2)==="554.54","published score");
  expect((100*s.probability_bad).toFixed(2)==="17.94","36-month reference");
  const other=score({...x,term_months:60});
  expect(s.score===other.score && (100*other.probability_bad).toFixed(2)==="33.32","term intercept");
  expect(score({...x,revol_util:"50%"}).score===s.score,"percentage suffix");
  const outcomes=["Approved","Approved","Counteroffer","Manual review","Declined","Manual review","Declined"];
  Object.keys(CASES).forEach((id,i)=>expect(assess(sample(id)).status===outcomes[i],id));
  const reduced=assess(sample("LC-03"));
  expect(reduced.offer.amount===8700 && reduced.offer.dsr<=0.40,"counteroffer");
  expect(schedule(8800,reduced.offer.rate,36).peak>reduced.room,"maximal amount");
  expect(assess({...original,housing:3000}).offer===null,"no headroom");
  expect(assess({...original,income:19999}).reasons[0].startsWith("R02"),"minimum income");
  expect(assess({...original,util:null}).status==="Manual review","bureau override");
  expect(!score({...x,revol_util:null}).review_required,"trained missing bin");
  expect(score({...x,inq_last_6mths:null}).review_required,"missing enquiries");
  expect(assess({...original,purpose:"unknown"}).status==="Manual review","unseen purpose");
  expect(assess({...original,util:91}).status==="Manual review","high utilisation");
  expect(assess(original,{...POLICY,hurdle:2}).status==="Manual review","return hurdle");
  expect(decide(original,{...s,probability_bad:0.3}).status==="Manual review","D threshold");
  expect(decide(original,{...s,probability_bad:0.30001}).status==="Declined","E threshold");
  expect(decide(original,{...s,probability_bad:0.2}).grade==="C","C threshold");
  for(const bad of [{income:0},{inq:1.2},{term:48},{amount:1001},{amount:41000},{debt:-1},{util:NaN}]){
    let caught=false;
    try{assess({...original,...bad});}catch{caught=true;}
    expect(caught,"input validation "+JSON.stringify(bad));
  }
  for(const [k,rule] of Object.entries(MODEL.binning_rules)){
    if(!rule.cuts)continue;
    for(const c of rule.cuts){
      const left=score({...x,[k]:c-(rule.whole_number?1:0.01)});
      const exact=score({...x,[k]:c});
      expect(left[k+"_bin"]!==exact[k+"_bin"],k+" boundary "+c);
    }
  }
  for(const term of [36,60]){
    for(const rate of [0,0.10,0.14,0.19]){
      for(let amount=1000;amount<=40000;amount+=100){
        const q=schedule(amount,rate,term);
        expect(Math.abs(q.monthly*(term-1)+q.last-q.total)<1e-7,"cent reconciliation");
      }
    }
  }
  for(const term of [36,60]){
    for(let housing=0;housing<4000;housing+=25){
      const a={...sample("LC-02"),amount:40000,term,housing};
      const d=assess(a);
      if(d.offer){
        expect(d.offer.dsr<=POLICY.maxDSR+1e-10 && d.offer.amount<=a.amount,"offer cap");
        if(d.offer.amount<a.amount)expect(schedule(d.offer.amount+100,d.offer.rate,term).peak>d.room,"next step");
      }else expect(["Declined","Manual review"].includes(d.status),"no offer");
    }
  }
}

function testUI(inFrame){
  const elements={};
  const make=id=>({
    id, value:"", style:{}, get valueAsNumber(){return Number(this.value);},
    add(o){if(!this.value)this.value=o.value;},
    setAttribute(k,v){this[k]=v;},focus(){},scrollIntoView(){},
    set innerHTML(text){
      this.html=text;
      for(const m of text.matchAll(/id="([^"]+)"/g))elements[m[1]]=make(m[1]);
    }
  });
  const document={getElementById:id=>{if(!elements[id]) throw Error("Missing #"+id);return elements[id];},body:{offsetHeight:900}};
  for(const m of html.split('<script id="engine">')[0].matchAll(/id="([^"]+)"/g))elements[m[1]]=make(m[1]);
  function Option(name,value){return {name,value};}
  const location={pathname:"/",search:""};
  class URLSearchParams{has(){return inFrame;}}
  class ResizeObserver{observe(){}}
  const setTimeout=()=>{};
  let last,handler;
  const window={scrollTo(){},addEventListener(k,h){handler=h;},parent:{postMessage(m){if(m.value)last=m.value;}}};
  if(!inFrame)window.parent=window;
  const code=html.split('<script id="engine">')[1].split('</script>')[0]+"\n"+html.split('<script>')[1].split('</script>')[0];
  const app=Function("window","location","document","Option","URLSearchParams","ResizeObserver","setTimeout",code+"\nreturn {score,active:()=>active}")(window,location,document,Option,URLSearchParams,ResizeObserver,setTimeout);
  const respond=()=>handler({source:window.parent,data:{type:"streamlit:render",args:{response:{key:last.key,result:app.score(last.x)}}}});
  const click=id=>elements[id].onclick();
  const check=(c,k)=>{if(!c)throw Error("UI "+k);};
  const submit=()=>{click("submit");if(inFrame)respond();};
  submit();
  check(app.active()?.d.status==="Approved","initial");
  click("accept");check(app.active().accepted,"accept");
  click("submit");check(elements.application.hidden,"trace");
  click("back");click("t60");check(!app.active(),"reset");
  submit();check(app.active()?.d.status==="Declined","changed term");
  click("edit");
  elements.case.value="LC-03";elements.case.onchange();submit();
  check(app.active()?.d.offer.amount===8700,"limit");
  elements.amount.value="0";elements.amount.oninput();
  check(!app.active() && elements.submit.disabled,"revoke");
  click("reset");
  if(inFrame){
    click("submit");click("t60");respond();check(!app.active(),"stale response");
  }
  return "passed";
}
