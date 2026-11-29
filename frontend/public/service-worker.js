self.addEventListener("push", (event) => {
  let aviso = {};
  try {
    aviso = event.data ? event.data.json() : {};
  } catch {
    aviso = { body: event.data?.text() || "" };
  }

  event.waitUntil(
    self.registration.showNotification(aviso.title || "Controle de Urnas", {
      body: aviso.body || "Houve uma atualização na entrega de urnas.",
      data: { url: aviso.url || "/" },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const destino = new URL(event.notification.data?.url || "/", self.location.origin).href;
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((janelas) => {
      const existente = janelas.find((janela) => janela.url === destino);
      return existente ? existente.focus() : self.clients.openWindow(destino);
    }),
  );
});
