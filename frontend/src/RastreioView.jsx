import { useCallback, useEffect, useRef, useState } from "react";
import { avaliarRota, gerarLinkRastreio, getRastreio } from "./api";
import MapaRotas from "./MapaRotas";
import useTempoReal from "./useTempoReal";

const hora = (iso) => (iso ? new Date(iso).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" }) : "—");

export default function RastreioView({ token }) {
  const [rotas, setRotas] = useState([]);
  const [erro, setErro] = useState("");
  const [link, setLink] = useState({});         // { [rota]: url completa }
  const [avaliacao, setAvaliacao] = useState(null);

  const carregar = useCallback(() => {
    getRastreio(token).then((d) => { setRotas(d); setErro(""); }).catch((e) => setErro(e.message));
  }, [token]);

  const espera = useRef(null);
  const aoEvento = useCallback((e) => {
    if (e.tipo !== "posicao" && e.tipo !== "entrega") return;
    clearTimeout(espera.current);
    espera.current = setTimeout(carregar, 300);
  }, [carregar]);
  const aoVivo = useTempoReal(token, aoEvento);

  useEffect(() => {
    carregar();
    const t = setInterval(carregar, aoVivo ? 60000 : 15000);
    return () => clearInterval(t);
  }, [carregar, aoVivo]);

  async function gerar(numero, renovar) {
    if (renovar && !window.confirm("Renovar o link invalida o anterior (o motorista precisará abrir o novo). Continuar?")) return;
    try {
      const r = await gerarLinkRastreio(token, numero, renovar);
      setLink((l) => ({ ...l, [numero]: `${window.location.origin}${r.caminho}` }));
      carregar();
    } catch (e) { setErro(e.message); }
  }

  async function avaliar(numero) {
    try { setAvaliacao(await avaliarRota(token, numero)); setErro(""); }
    catch (e) { setErro(e.message); setAvaliacao(null); }
  }

  return (
    <>
      <header className="cabecalho">
        <h1>Rotas em campo (GPS)</h1>
        <div className="atualizacao">
          <span className={`ao-vivo ${aoVivo ? "ligado" : ""}`}>{aoVivo ? "● Ao vivo" : "○ Atualização periódica"}</span>
        </div>
      </header>

      {erro && <div className="alerta-erro-claro" role="alert">{erro}</div>}

      <p className="ajuda">
        Gere o link de cada rota e envie ao motorista. Ele abre no celular, toca em <em>Iniciar</em> e mantém a tela
        ligada; o sistema acompanha a posição, calcula o local mais próximo e avisa por SMS o presidente de prédio
        quando a chegada estiver próxima (somente no dia da entrega).
      </p>

      <MapaRotas rotas={rotas} />

      <div className="tabela-rolagem cartoes">
      <table className="tabela tabela-cartoes simples">
        <thead><tr><th>Rota</th><th>Responsável</th><th>Última posição</th><th>Próximo local</th><th>Distância / chegada</th><th>Ações</th></tr></thead>
        <tbody>
          {rotas.map((r) => (
            <tr key={r.rota}>
              <td data-label="Rota"><div className="valor">{r.rota}</div></td>
              <td data-label="Responsável"><div className="valor">{r.responsavel || "—"}{r.placa ? ` · ${r.placa}` : ""}</div></td>
              <td data-label="Última posição"><div className="valor">
                {r.posicao ? (
                  <>
                    {hora(r.posicao.atualizado_em)}
                    {r.posicao.precisao_m ? ` · ±${Math.round(r.posicao.precisao_m)} m` : ""}
                    <br />
                    <a href={`https://www.google.com/maps?q=${r.posicao.latitude},${r.posicao.longitude}`} target="_blank" rel="noreferrer">Abrir no Google Maps</a>
                  </>
                ) : r.rastreando ? "aguardando o motorista" : "sem link"}
              </div></td>
              <td data-label="Próximo local"><div className="valor">{r.proximo ? `${r.proximo.local} (${r.proximo.municipio})` : r.finalizada ? "✓ Rota finalizada" : r.posicao ? "nada pendente" : "—"}</div></td>
              <td data-label="Distância / chegada"><div className="valor">
                {r.proximo ? (
                  <>
                    <strong>≈ {r.proximo.km_estrada} km</strong> · ~{r.proximo.eta_min} min
                    <br /><span className="ajuda">{r.proximo.fonte === "ruas" ? "pelas ruas" : "estimativa por estrada"} · {r.proximo.distancia_km} km em linha reta</span>
                  </>
                ) : "—"}
              </div></td>
              <td data-label="Ações"><div className="valor">
                <button className="botao-sec" onClick={() => gerar(r.rota, false)}>{r.rastreando ? "Ver link" : "Gerar link"}</button>{" "}
                {r.rastreando && <button className="botao-sec" onClick={() => gerar(r.rota, true)}>Renovar</button>}{" "}
                {r.posicao && <button className="botao-sec" onClick={() => avaliar(r.rota)}>Avaliar rota</button>}
              </div></td>
            </tr>
          ))}
          {rotas.length === 0 && <tr><td colSpan={6}>Nenhuma rota cadastrada. Importe as planilhas primeiro.</td></tr>}
        </tbody>
      </table>
      </div>

      {Object.entries(link).map(([numero, url]) => (
        <div key={numero} className="caixa-link">
          <strong>Rota {numero}:</strong> <input readOnly value={url} onFocus={(e) => e.target.select()} style={{ width: "min(560px, 100%)" }} />{" "}
          <button className="botao-pri" onClick={() => navigator.clipboard?.writeText(url)}>Copiar</button>
          <div className="ajuda">Quem tem este link consegue enviar a posição da rota. Compartilhe só com o motorista.</div>
        </div>
      ))}

      {avaliacao && (
        <section className="caixa-link">
          <h2>Avaliação da rota {avaliacao.rota}</h2>
          {avaliacao.aviso && <div className="alerta-erro-claro">{avaliacao.aviso} Sem coordenadas: {avaliacao.sem_coordenadas.join("; ")}</div>}
          <ol>
            {avaliacao.por_proximidade.map((i) => (
              <li key={i.local_id}>{i.local} — ≈{i.km_estrada} km por estrada (estimativa; {i.distancia_km} km em linha reta), ~{i.eta_min} min</li>
            ))}
          </ol>
          {avaliacao.ordem_sugerida.length > 1 && <p><strong>Ordem sugerida (vizinho mais próximo):</strong> {avaliacao.ordem_sugerida.join(" → ")}</p>}
          <p className="ajuda">Km por estrada é uma estimativa (linha reta × fator de estrada), podendo variar uns 15 a 25% do trajeto real. Para a rota exata, use o botão de navegação da tela do motorista ou configure OSRM_URL.</p>
        </section>
      )}
    </>
  );
}
