(() => {
 const brand = new URLSearchParams(location.search).get("brand") || "dw8";
 const zh = brand === "xmodel";
 const $ = id => document.getElementById(id);
 $("title").textContent = zh ? "在线客服" : "Customer support";
 $("send").textContent = zh ? "发送" : "Send";
 $("body").placeholder = zh ? "请输入消息" : "Type your message";
 $("close").onclick = () => parent.postMessage("chatbridge-close","*");
 let session, cursor=0, busy=false;
 const storageKey="chatbridge-session:"+brand;
 try {
   const saved=JSON.parse(sessionStorage.getItem(storageKey)||"null");
   if(saved && /^[0-9a-f]{32}$/.test(saved.id) && typeof saved.token==="string") session=saved;
 } catch {}
 function save(){try{sessionStorage.setItem(storageKey,JSON.stringify(session));}catch{}}
 function showRef(){
   // The alert names the conversation; showing the same id here is how the
   // operator (or a customer reading a ticket) matches the two up.
   const el=$("ref");
   el.textContent=session?(zh?"会话编号 ":"Reference ")+session.id.slice(0,8):"";
   el.title=session?session.id:"";
 }
 function reset(){session=undefined;cursor=0; $("messages").replaceChildren();showRef();try{sessionStorage.removeItem(storageKey);}catch{}}
 async function request(path, body) {
   const headers={"Content-Type":"application/json"};
   if(session) headers["X-Chat-Token"]=session.token;
   const r=await fetch(path,{method:body===undefined?"GET":"POST",headers,body:body===undefined?undefined:JSON.stringify(body),cache:"no-store"});
   if(!r.ok){const error=Error("Request failed");error.status=r.status;throw error;}
   return r.json();
 }
 async function poll(){
   if(!session || busy) return;
   busy=true;
   try {
     const rows=await request("/v1/conversations/"+session.id+"/messages?after="+cursor);
     for(const row of rows){
       const p=document.createElement("p");p.className=row.sender;p.textContent=row.body;
       $("messages").append(p);cursor=row.id;
     }
     if(rows.length) $("messages").scrollTop=$("messages").scrollHeight;
     $("status").textContent="";
   } catch (error) { if(error.status===404) reset(); $("status").textContent=zh?"连接失败，正在重试":"Connection interrupted; retrying"; }
   finally {busy=false;}
 }
 document.querySelector("form").onsubmit=async e=>{
   e.preventDefault();$("send").disabled=true;
   try {
     if(!session){session=await request("/v1/conversations",{brand});save();showRef();}
     await request("/v1/conversations/"+session.id+"/messages",{body:$("body").value});
     $("body").value="";await poll();
   } catch {$("status").textContent=zh?"发送失败，请重试":"Send failed; please retry";}
   finally {$("send").disabled=false;}
 };
 showRef();
 poll();
 setInterval(poll,2500);
})();