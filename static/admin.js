(() => {
const $=id=>document.getElementById(id);
let token="",cid="",offset=0,before=0,generation=0;
async function api(path,body){
 const r=await fetch("/v1/operator/"+path,{cache:"no-store",method:body===undefined?"GET":"POST",headers:{"X-Operator-Token":token,"Content-Type":"application/json"},body:body===undefined?undefined:JSON.stringify(body)});
 if(!r.ok) throw Error("Request failed ("+r.status+")");
 return r.json();
}
async function run(fn){try{await fn();$("status").textContent="";}catch(e){$("status").textContent=e.message;}}
async function list(){
 const g=generation;
 const q=new URLSearchParams({brand:$("brand").value,mode:$("mode").value,offset});
 const data=await api("conversations?"+q);
 if(g!==generation)return;
 $("waiting").textContent="Waiting for human: "+data.waiting;
 $("list").replaceChildren();
 for(const item of data.items){const b=document.createElement("button");b.textContent=item.brand+" | "+item.mode+" | "+item.id.slice(0,8);b.onclick=()=>run(async()=>{cid=item.id;before=0;await history();});$("list").append(b);}
 $("next").disabled=!data.more;
}
async function history(){
 if(!cid)return;
 const selected=cid,g=generation;
 const data=await api(cid+"/history?before="+before);
 if(g!==generation||selected!==cid)return;
 $("selected").textContent=data.brand+" | "+data.mode+" | "+cid;
 $("actions").hidden=false;$("history").replaceChildren();
 for(const m of data.messages){const p=document.createElement("p");p.textContent=m.sender+": "+m.body;$("history").append(p);}
 $("older").disabled=!data.more;$("older").onclick=()=>run(async()=>{before=data.messages[0].id;await history();});
 $("reply").disabled=data.mode==="closed";
}
$("login").onsubmit=e=>{e.preventDefault();run(async()=>{token=$("token").value;$("token").value="";await list();$("dashboard").hidden=false;$("login").hidden=true;$("logout").hidden=false;});};
$("logout").onclick=()=>{generation++;token="";cid="";offset=0;before=0;$("dashboard").hidden=true;$("actions").hidden=true;$("history").replaceChildren();$("list").replaceChildren();$("reply").value="";$("selected").textContent="Select a conversation";$("waiting").textContent="";$("status").textContent="";$("login").hidden=false;$("logout").hidden=true;};
for(const id of ["brand","mode"])$(id).onchange=()=>run(async()=>{offset=0;await list();});
$("refresh").onclick=()=>run(async()=>{await list();before=0;await history();});
$("next").onclick=()=>run(async()=>{offset+=50;await list();});
document.querySelectorAll("[data-mode]").forEach(b=>b.onclick=()=>run(async()=>{await api(cid+"/mode",{mode:b.dataset.mode});before=0;await history();await list();}));
$("send").onsubmit=e=>{e.preventDefault();run(async()=>{await api(cid+"/reply",{body:$("reply").value});$("reply").value="";before=0;await history();await list();});};
})();