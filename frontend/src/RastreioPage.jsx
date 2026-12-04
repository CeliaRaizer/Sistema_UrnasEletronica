import { useEffect, useRef, useState } from "react";
import { confirmarChegada, enviarPosicao } from "./api";
import JusticaEleitoralLogo from "./JusticaEleitoralLogo";
import MapaRotas from "./MapaRotas";
import "./confirmacao.css";

const INTERVALO_MS = 15000;   // no máx. uma posição a cada 15 s (poupa bateria e dados)

export default function RastreioPage() {
  const codigo = window.location.pathname.split("/")[2] || "";
  const [ativo, setAtivo] = useState(false);
  const [estado, setEstado] = useState(null);   // última resposta do servidor
  const [erro, setErro] = useState("");
  const [ultimoEnvio, setUltimoEnvio] = useState(null);
  const [pos, setPos] = useState(null);         // posição atual deste celular, para o mapa
  const [chegadaMsg, setChegadaMsg] = useState("");
  const [chegadaErro, setChegadaErro] = useState("");
  const [confirmando, setConfirmando] = useState(false);
  // locais cujo push de chegada já foi enviado nesta sessão (evita clique duplo)
  const [chegadasOk, setChegadasOk] = useState(() => new Set());
  const ultima = useRef({ t: 0 });
  const wake = useRef(null);

  useEffect(() => {
    if (!ativo) return undefined;
    if (!navigator.geolocation) { setErro("Este aparelho não oferece GPS ao navegador."); setAtivo(false); return undefined; }

    // Mantém a tela ligada: navegadores pausam o GPS de páginas em segundo plano ou com tela apagada.
    navigator.wakeLock?.request("screen").then((w) => { wake.current = w; }).catch(() => {});

    const id = navigator.geolocation.watchPosition(
      async (p) => {
        if (Date.now() - ultima.current.t < INTERVALO_MS) return;
        ultima.current.t = Date.now();
        try {
          const r = await enviarPosicao(codigo, {
            latitude: p.coords.latitude, longitude: p.coords.longitude, precisao: p.coords.accuracy,
          });
          setEstado(r); setErro(""); setUltimoEnvio(new Date());
          setPos({ latitude: p.coords.latitude, longitude: p.coords.longitude, precisao_m: p.coords.accuracy });
        } catch (e) { setErro(e.message); }
      },
      (e) => {
        setErro(e.code === 1 ? "Permissão de localização negada. Libere nas configurações do navegador." : "Não foi possível obter a localização.");
        if (e.code === 1) setAtivo(false);
      },
      { enableHighAccuracy: true, maximumAge: 10000, timeout: 20000 },
    );
    return () => { navigator.geolocation.clearWatch(id); wake.current?.release?.(); };
  }, [ativo, codigo]);

  async function aoConfirmarChegada() {
    if (!estado?.proximo || confirmando) return;
    const localId = estado.proximo.local_id;
    if (chegadasOk.has(localId)) return;
    // um toque sem querer faria o local sumir da lista e avisaria o cartório à toa
    if (!window.confirm(`Confirmar que você chegou em ${estado.proximo.local}?`)) return;
    setConfirmando(true);
    setChegadaErro("");
    setChegadaMsg("");
    try {
      const r = await confirmarChegada(codigo, { local_id: localId });
      setChegadasOk((prev) => new Set(prev).add(localId));
      // o servidor já devolve o PRÓXIMO local (o confirmado sai da lista): a tela avança na hora
      if ("proximo" in r) {
        setEstado((anterior) => ({
          ...anterior, proximo: r.proximo, restantes: r.restantes, pendentes: r.pendentes, confirmados: r.confirmados,
        }));
      }
      const onde = r.local?.nome || "este local";
      const seguinte = r.proximo ? ` Próximo local: ${r.proximo.local}.` : "";
      setChegadaMsg(r.resultado === "ja_confirmada"
        ? `A chegada em ${onde} já tinha sido confirmada. O cartório já foi avisado.${seguinte}`
        : `Chegada em ${onde} confirmada. O cartório foi notificado.${seguinte}`);
    } catch (e) {
      setChegadaErro(e.message || "Não foi possível confirmar a chegada.");
    } finally {
      setConfirmando(false);
    }
  }

  const p = estado?.proximo;
  const jaConfirmouEste = p && chegadasOk.has(p.local_id);
  const confirmados = estado?.confirmados ?? 0;
  const totalLocais = confirmados + (estado?.restantes ?? 0);   // só aparece "x de y" se a rota tem mais de um local

  return (
    <div className="conf">
      <header className="conf-topo">
        <JusticaEleitoralLogo size={40} />
        <div><strong>Rota em andamento</strong><span>Justiça Eleitoral</span></div>
      </header>

      <main className="conf-corpo">
        {erro && <div className="conf-aviso conf-erro" role="alert">{erro}</div>}

        {!ativo ? (
          <section className="conf-cartao">
            <h1>Compartilhar localização</h1>
            <p>
              Ao tocar em <strong>Iniciar</strong>, este celular envia a sua localização ao Cartório Eleitoral
              <strong> apenas enquanto esta página estiver aberta</strong>, para acompanhar a entrega das urnas e
              avisar os locais de votação. Só a última posição fica guardada. Toque em <em>Parar</em> a qualquer
              momento.
            </p>
            <button className="conf-pri" onClick={() => { setErro(""); setAtivo(true); }}>Iniciar compartilhamento</button>
          </section>
        ) : (
          <>
            <div className="conf-aviso conf-ok" role="status">
              ● Compartilhando localização{ultimoEnvio ? ` (última: ${ultimoEnvio.toLocaleTimeString("pt-BR")})` : "…"}
              <br />Mantenha esta tela aberta e ligada.
            </div>

            {chegadaMsg && <div className="conf-aviso conf-ok" role="status">✓ {chegadaMsg}</div>}

            {p ? (
              <section className="conf-cartao">
                <h2>Próximo local{totalLocais > 1 ? ` (${confirmados + 1} de ${totalLocais})` : ""}</h2>
                <div className="conf-local">
                  <div>
                    <strong>{p.local}</strong>
                    <span>{p.municipio}</span>
                  </div>
                </div>
                <p>
                  <strong>≈ {p.km_estrada} km</strong> · chegada em cerca de <strong>{p.eta_min} min</strong>
                  <br /><span style={{ fontSize: 13, color: "#666" }}>
                    {p.fonte === "ruas" ? "distância pelas ruas" : "estimativa por estrada; use Navegar para a rota exata"}
                  </span>
                  <br />{estado.restantes} local(is) pendente(s) nesta rota.
                </p>
                <a className="conf-pri" style={{ textAlign: "center", textDecoration: "none", display: "block", lineHeight: "26px" }}
                  href={`https://www.google.com/maps/dir/?api=1&destination=${p.latitude},${p.longitude}&travelmode=driving`}
                  target="_blank" rel="noreferrer">Navegar até este local</a>

                <button
                  type="button"
                  className="conf-pri"
                  style={{ marginTop: 12, width: "100%" }}
                  disabled={confirmando || jaConfirmouEste}
                  onClick={aoConfirmarChegada}
                >
                  {jaConfirmouEste
                    ? "Chegada já confirmada"
                    : confirmando
                      ? "Confirmando…"
                      : "Confirmar chegada neste local"}
                </button>
                <p className="ajuda" style={{ marginTop: 8, fontSize: 13, color: "#555" }}>
                  Use quando chegar ao local para entregar as urnas. O cartório recebe uma notificação no celular/navegador.
                </p>
                {chegadaErro && <div className="conf-aviso conf-erro" role="alert" style={{ marginTop: 10 }}>{chegadaErro}</div>}
              </section>
            ) : estado ? (
              <section className="conf-cartao">
                <p>{confirmados > 0
                  ? `Chegada confirmada em todos os locais desta rota (${confirmados}). Bom trabalho!`
                  : "Nenhum local pendente com localização cadastrada. Bom trabalho!"}</p>
              </section>
            ) : null}

            {pos && (
              <MapaRotas altura={320} legenda={false}
                rotas={[{ rota: 0, rotulo: "Você", posicao: pos, pendentes: estado?.pendentes || [] }]} />
            )}

            <button className="conf-sec" onClick={() => setAtivo(false)}>Parar</button>
          </>
        )}
      </main>
    </div>
  );
}
