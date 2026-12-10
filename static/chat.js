(() => {
 const brand = new URLSearchParams(location.search).get("brand") || "dw8";
 const zh = brand === "xmodel";
 const $ = id => document.getElementById(id);
 $("title").textContent = zh ? "在线客服" : "Customer support";
 $("send").textContent = zh ? "发送" : "Send";
 $("body").placeholder = zh ? "请输入消息" : "Type your message";
 $("close").onclick = () => parent.postMessage("chatbridge-close","*");
 let session, cursor=0, busy=false;
 async function request(path, body) {
   const headers={"Content-Type":"application/json"};
   if(session) headers["X-Chat-Token"]=session.token;
   const r=await fetch(path,{method:body===undefined?"GET":"POST",headers,body:body===undefined?undefined:JSON.stringify(body),cache:"no-store"});
   if(!r.ok) throw Error("Request failed");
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
   } catch { $("status").textContent=zh?"连接失败，正在重试":"Connection interrupted; retrying"; }
   finally {busy=false;}
 }
 document.querySelector("form").onsubmit=async e=>{
   e.preventDefault();$("send").disabled=true;
   try {
     if(!session) session=await request("/v1/conversations",{brand});
     await request("/v1/conversations/"+session.id+"/messages",{body:$("body").value});
     $("body").value="";await poll();
   } catch {$("status").textContent=zh?"发送失败，请重试":"Send failed; please retry";}
   finally {$("send").disabled=false;}
 };
 setInterval(poll,2500);
})();