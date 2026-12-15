(() => {
  const root = document.querySelector("[data-atd]");
  if (!root) return;
  const fab = root.querySelector("[data-atd-open]");
  const panel = root.querySelector(".atd-panel");
  const log = root.querySelector("[data-atd-log]");
  const form = root.querySelector("[data-atd-form]");
  const input = form.querySelector("textarea");
  const send = form.querySelector("button[type=submit]");
  const text = (key) => root.dataset[key] || "";
  let loaded = false, lastId = 0, poll = null, waitingHuman = false;
  document.body.classList.add("atd-on");

  const add = (kind, body, label) => {
    const item = document.createElement("li");
    item.className = `atd-msg atd-msg--${kind}`;
    if (label) { const tag = document.createElement("small"); tag.textContent = label; item.append(tag); }
    item.append(document.createTextNode(body));  // textContent only: no HTML from the server is ever rendered
    log.append(item);
    log.scrollTop = log.scrollHeight;
    return item;
  };

  const history = async () => {
    try {
      const response = await fetch("/api/atendimento/historico", {credentials: "same-origin", headers: {Accept: "application/json"}});
      if (!response.ok) return;
      const data = await response.json();
      for (const message of data.mensagens) {
        if (message.id <= lastId) continue;
        lastId = message.id;
        if (!loaded && message.autor === "cliente") add("me", message.texto);
        else if (message.autor === "equipe") add("team", message.texto, text("atdTeam"));
        else if (!loaded) add("bot", message.texto);
      }
      waitingHuman = data.estado === "humano";
      loaded = true;
    } catch (_) { /* offline: the panel still works for new messages */ }
  };

  const startPolling = () => {
    clearInterval(poll);
    poll = setInterval(() => { if (!panel.hidden && waitingHuman && !document.hidden) history(); }, 20000);
  };

  const open = async () => {
    panel.hidden = false;
    fab.setAttribute("aria-expanded", "true");
    input.focus();
    if (!loaded) await history();
    startPolling();
  };
  const close = () => {
    panel.hidden = true;
    fab.setAttribute("aria-expanded", "false");
    clearInterval(poll);
    fab.focus();
  };

  fab.addEventListener("click", open);
  root.querySelector("[data-atd-close]").addEventListener("click", close);
  panel.addEventListener("keydown", (event) => { if (event.key === "Escape") close(); });
  input.addEventListener("input", () => { input.style.height = "auto"; input.style.height = `${Math.min(input.scrollHeight, 120)}px`; });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); form.requestSubmit(); }
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message || send.disabled) return;
    add("me", message);
    input.value = ""; input.style.height = "";
    send.disabled = true;
    const typing = add("info", text("atdTyping"));
    try {
      const response = await fetch("/api/atendimento/mensagem", {
        method: "POST", credentials: "same-origin",
        headers: {"Content-Type": "application/json", Accept: "application/json"},
        body: JSON.stringify({texto: message}),
      });
      typing.remove();
      if (!response.ok) throw new Error(String(response.status));
      const data = await response.json();
      if (data.resposta) add("bot", data.resposta);
      const last = log.lastElementChild;
      if (data.humano && !(last && last.classList.contains("atd-msg--info") && last.textContent === text("atdHuman"))) {
        add("info", text("atdHuman"));
      }
      if (data.humano) waitingHuman = true;
      await history();  // advances lastId past the messages just shown
    } catch (_) {
      typing.remove();
      add("info", text("atdError"));
    } finally {
      send.disabled = false;
      input.focus();
    }
  });
})();
