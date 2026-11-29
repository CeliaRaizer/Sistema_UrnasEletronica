import { useEffect, useRef, useState } from "react";

/**
 * Conexão WebSocket com o servidor (/ws/painel/). Chama `aoEvento` quando algo muda.
 * - A autenticação vai na primeira mensagem (não na URL, para o token não aparecer em logs).
 * - Se cair, reconecta sozinho com espera crescente (até 30 s). O chamador deve manter um
 *   recarregamento periódico de reserva enquanto `conectado` for falso.
 */
export default function useTempoReal(token, aoEvento) {
  const [conectado, setConectado] = useState(false);
  const callback = useRef(aoEvento);
  callback.current = aoEvento;

  useEffect(() => {
    if (!token) return undefined;
    let ws, parar = false, tentativa = 0, timer;

    const abrir = () => {
      const protocolo = window.location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${protocolo}://${window.location.host}/ws/painel/`);
      ws.onopen = () => ws.send(JSON.stringify({ token }));
      ws.onmessage = (m) => {
        let dados;
        try { dados = JSON.parse(m.data); } catch { return; }
        if (dados.tipo === "conectado") { tentativa = 0; setConectado(true); return; }
        callback.current?.(dados);
      };
      ws.onclose = (e) => {
        setConectado(false);
        if (parar || e.code === 4401) return;          // 4401 = token recusado: não insiste
        timer = setTimeout(abrir, Math.min(30000, 1000 * 2 ** tentativa++));
      };
      ws.onerror = () => ws.close();
    };

    abrir();
    return () => { parar = true; clearTimeout(timer); ws?.close(); };
  }, [token]);

  return conectado;
}
