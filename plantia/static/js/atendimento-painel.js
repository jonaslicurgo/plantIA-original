(() => {
  const form = document.getElementById("atd-simulador");
  if (!form) return;
  const out = document.getElementById("atd-resposta");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    out.textContent = "…";
    try {
      const response = await fetch(form.action, {method: "POST", body: new FormData(form), credentials: "same-origin"});
      const data = await response.json();
      out.textContent = response.ok ? `[${data.origem}] ${data.resposta || "(sem resposta automática)"}` : "Erro " + response.status;
    } catch (error) { out.textContent = "Falha de conexão"; }
  });
})();
