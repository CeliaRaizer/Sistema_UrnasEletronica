import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";

const AZUL = "#1B3A8F", DOURADO = "#C79A1E";

/**
 * Mapa das rotas em campo: ● azul = onde cada rota está agora (com o círculo de precisão do GPS),
 * ● dourado = locais de votação ainda pendentes, e uma linha tracejada até o próximo local de cada rota.
 * Fundo de mapa: OpenStreetMap (precisa de internet no navegador do cartório).
 */
export default function MapaRotas({ rotas, altura = 420, legenda = true }) {
  const div = useRef(null);
  const mapa = useRef(null);
  const camada = useRef(null);
  const enquadrado = useRef("");

  useEffect(() => {
    mapa.current = L.map(div.current, { zoomControl: true }).setView([-27.1, -51.3], 10);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(mapa.current);
    camada.current = L.layerGroup().addTo(mapa.current);
    return () => { mapa.current.remove(); mapa.current = null; };
  }, []);

  useEffect(() => {
    if (!mapa.current) return;
    camada.current.clearLayers();
    const pontos = [];

    rotas.forEach((r) => {
      if (!r.posicao) return;
      const pos = [r.posicao.latitude, r.posicao.longitude];
      pontos.push(pos);

      if (r.posicao.precisao_m) {
        L.circle(pos, { radius: r.posicao.precisao_m, color: AZUL, weight: 1, fillOpacity: 0.08 }).addTo(camada.current);
      }
      (r.pendentes || []).forEach((p, i) => {
        const ponto = [p.latitude, p.longitude];
        pontos.push(ponto);
        L.circleMarker(ponto, { radius: 6, color: "#fff", weight: 2, fillColor: DOURADO, fillOpacity: 1 })
          .bindTooltip(`${p.local} · ≈${p.km_estrada} km · ~${p.eta_min} min`).addTo(camada.current);
        if (i === 0) L.polyline([pos, ponto], { color: AZUL, weight: 2, dashArray: "6 6" }).addTo(camada.current);
      });
      L.circleMarker(pos, { radius: 10, color: "#fff", weight: 3, fillColor: AZUL, fillOpacity: 1 })
        .bindTooltip(r.rotulo || `Rota ${r.rota}`, { permanent: true, direction: "top", offset: [0, -10] })
        .addTo(camada.current);
    });

    // Enquadra tudo só quando muda o conjunto de rotas com posição: assim o zoom que o usuário
    // escolheu não é desfeito a cada atualização de 15 s.
    const chave = rotas.filter((r) => r.posicao).map((r) => r.rota).join(",");
    if (pontos.length && chave !== enquadrado.current) {
      mapa.current.fitBounds(L.latLngBounds(pontos), { padding: [55, 55], maxZoom: 15 });
      enquadrado.current = chave;
    }
  }, [rotas]);

  const comPosicao = rotas.some((r) => r.posicao);
  return (
    <div style={{ position: "relative", margin: "12px 0 20px" }}>
      <div ref={div} style={{ height: altura, border: "1px solid #D9D9D4", background: "#EDEDEA" }} role="img"
        aria-label="Mapa com a posição atual das rotas e os locais de votação pendentes" />
      {!comPosicao && (
        <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", pointerEvents: "none" }}>
          <p style={{ background: "#fff", padding: "10px 16px", border: "1px solid #D9D9D4", zIndex: 1000 }}>
            Nenhuma rota enviou posição ainda. Gere o link e peça ao motorista para iniciar o compartilhamento.
          </p>
        </div>
      )}
      {legenda && <p className="ajuda">
          <span style={{ color: AZUL }}>●</span> azul: onde a rota está agora (círculo = precisão do GPS) ·{" "}
          <span style={{ color: DOURADO }}>●</span> dourado: local de votação com urnas pendentes · linha tracejada: próximo local.
        </p>}
    </div>
  );
}
