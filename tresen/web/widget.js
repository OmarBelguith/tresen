// <script src="https://your-front-desk/widget.js" data-company="your-company" async></script>
(() => {
  const me = document.currentScript;
  const chat = new URL(`/chat/${encodeURIComponent(me.dataset.company)}`, me.src);
  const color = me.dataset.color || "#1f3a5f";
  const place = "position:fixed;right:20px;z-index:2147483000;";
  const frame = document.createElement("iframe");
  frame.title = me.dataset.label || "Chat";
  frame.style.cssText = `${place}bottom:88px;width:min(390px,calc(100vw - 40px));height:min(600px,calc(100dvh - 120px));border:0;border-radius:16px;box-shadow:0 18px 50px rgb(0 0 0/.28);background:#fff;display:none`;
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = me.dataset.label || "Chat with us";
  button.setAttribute("aria-expanded", "false");
  button.style.cssText = `${place}bottom:20px;padding:14px 22px;border:0;border-radius:28px;background:${color};color:#fff;font:600 16px system-ui,sans-serif;cursor:pointer;box-shadow:0 6px 20px rgb(0 0 0/.25)`;
  button.onclick = () => {
    const open = frame.style.display === "none";
    if (open && !frame.src) frame.src = chat;
    frame.style.display = open ? "block" : "none";
    button.textContent = open ? "×" : me.dataset.label || "Chat with us";
    button.setAttribute("aria-label", open ? "Close chat" : "Open chat");
    button.setAttribute("aria-expanded", String(open));
  };
  document.body.append(frame, button);
})();
