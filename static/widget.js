(() => {
  const script = document.currentScript;
  const brand = script.dataset.brand || "dw8";
  if (!["dw8","ultraai","xmodel"].includes(brand)) return;
  const url = new URL("/chat", script.src);
  url.searchParams.set("brand", brand);
  const frame = document.createElement("iframe");
  frame.src = url.href;
  frame.title = brand === "xmodel" ? "在线客服" : "Customer support";
  frame.style.cssText = "position:fixed;bottom:16px;right:16px;width:min(360px,calc(100vw - 32px));height:min(520px,calc(100dvh - 32px));border:0;z-index:2147483000;display:none;border-radius:12px;background:white";
  const button = document.createElement("button");
  button.textContent = brand === "xmodel" ? "在线客服" : "Chat with us";
  button.style.cssText = "position:fixed;bottom:16px;right:16px;z-index:2147483001;padding:12px 18px;border:0;border-radius:24px;background:#14532d;color:white;cursor:pointer";
  button.setAttribute("aria-expanded","false");
  button.onclick = () => {
    const open = frame.style.display === "none";
    frame.style.display = open ? "block" : "none";
    button.style.bottom = open ? "min(548px,calc(100dvh - 12px))" : "16px";
    button.setAttribute("aria-expanded",String(open));
    button.textContent = open ? (brand === "xmodel" ? "关闭" : "Close") : (brand === "xmodel" ? "在线客服" : "Chat with us");
  };
  window.addEventListener("message", e => {
    if (e.origin === url.origin && e.source === frame.contentWindow && e.data === "chatbridge-close" && frame.style.display !== "none") button.click();
  });
  const mount = () => document.body.append(frame,button);
  if (document.body) mount(); else document.addEventListener("DOMContentLoaded",mount,{once:true});
})();