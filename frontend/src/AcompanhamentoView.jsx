import { useCallback, useEffect, useRef, useState } from "react";
import { getLocais, getPainel } from "./api";
import useTempoReal from "./useTempoReal";

const STATUS = {
  entregue: "Entregue",
  em_transito: "Em trânsito",
  aguardando: "Aguardando saída",
  pendencia: "Pendência",
};

const diaMes = (iso) => (iso ? iso.slice(8, 10) + "/" + iso.slice(5, 7) : "");

const formatarData = (iso) =>
  iso
    ? new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" })
    : "—";

export default function AcompanhamentoView({ token, onIrImportar }) {
  const [municipios, setMunicipios] = useState([]);
  const [filtros, setFiltros] = useState({ municipio: "", local: "", rota: "", status: "" });
  const [dados, setDados] = useState(null);
  const [erro, setErro] = useState("");
  const [atualizadoEm, setAtualizadoEm] = useState(null);

  useEffect(() => {
    getLocais().then(setMunicipios).catch(() => {});
  }, []);

  const carregar = useCallback(() => {
    getPainel(token, filtros)
      .then((d) => {
        setDados(d);
        setErro("");
        setAtualizadoEm(new Date());
      })
      .catch((e) => setErro(e.message));
  }, [token, filtros]);

  // Tempo real: o servidor avisa por WebSocket e o painel recarrega (com pequena espera para juntar
  // várias mudanças seguidas). Se o WebSocket cair, volta ao recarregamento a cada 15 s.
  const espera = useRef(null);
  const aoEvento = useCallback((e) => {
    if (e.tipo === "posicao") return;                 // posição GPS não altera esta tela
    clearTimeout(espera.current);
    espera.current = setTimeout(carregar, 300);
  }, [carregar]);
  const aoVivo = useTempoReal(token, aoEvento);

  useEffect(() => {
    carregar();
    // ao vivo: só uma verificação de segurança por minuto; sem conexão: a cada 15 s
    const t = setInterval(carregar, aoVivo ? 60000 : 15000);
    return () => clearInterval(t);
  }, [carregar, aoVivo]);

  const locais = municipios.find((m) => String(m.id) === filtros.municipio)?.locais || [];
  const mudar = (campo) => (e) =>
    setFiltros((f) => ({
      ...f,
      [campo]: e.target.value,
      ...(campo === "municipio" ? { local: "" } : {}),
    }));

  const r = dados?.resumo;
  const pct = (n) => (r && r.total ? (n / r.total) * 100 : 0);
  const semFiltro = !filtros.municipio && !filtros.local && !filtros.rota && !filtros.status;

  return (
    <>
      <header className="cabecalho">
        <h1>Acompanhamento das entregas</h1>
        <div className="atualizacao">
          <span className={`ao-vivo ${aoVivo ? "ligado" : ""}`} title={aoVivo ? "Recebendo atualizações em tempo real" : "Tempo real indisponível: atualizando a cada 15 s"}>
            {aoVivo ? "● Ao vivo" : "○ Atualização periódica"}
          </span>
          {atualizadoEm && <span>Atualizado às {atualizadoEm.toLocaleTimeString("pt-BR")}</span>}
          <button className="botao-sec" onClick={carregar}>Atualizar agora</button>
        </div>
      </header>

      {erro && <div className="alerta-erro-claro" role="alert">{erro}</div>}

      {r && (
        <section className="resumo" aria-label="Resumo das entregas">
          <div className="resumo-numeros">
            <div><strong>{r.total}</strong> urnas</div>
            <div className="n-entregue"><strong>{r.entregue}</strong> entregues</div>
            <div className="n-transito"><strong>{r.em_transito}</strong> em trânsito</div>
            <div className="n-aguardando"><strong>{r.aguardando}</strong> aguardando saída</div>
            <div className="n-pendencia"><strong>{r.pendencia}</strong> com pendência</div>
          </div>
          <div className="barra" role="img"
               aria-label={`${r.entregue} entregues, ${r.em_transito} em trânsito, ${r.aguardando} aguardando saída, ${r.pendencia} com pendência`}>
            <span className="b-entregue" style={{ width: `${pct(r.entregue)}%` }} />
            <span className="b-transito" style={{ width: `${pct(r.em_transito)}%` }} />
            <span className="b-aguardando" style={{ width: `${pct(r.aguardando)}%` }} />
            <span className="b-pendencia" style={{ width: `${pct(r.pendencia)}%` }} />
          </div>
        </section>
      )}

      <div className="filtros">
        <label>Município
          <select value={filtros.municipio} onChange={mudar("municipio")}>
            <option value="">Todos</option>
            {municipios.map((m) => <option key={m.id} value={m.id}>{m.nome}</option>)}
          </select>
        </label>
        <label>Local de votação
          <select value={filtros.local} onChange={mudar("local")} disabled={!filtros.municipio}>
            <option value="">Todos</option>
            {locais.map((l) => <option key={l.id} value={l.id}>{l.nome}</option>)}
          </select>
        </label>
        <label>Rota
          <select value={filtros.rota} onChange={mudar("rota")}>
            <option value="">Todas</option>
            {(dados?.rotas || []).map((n) => <option key={n} value={n}>Rota {n}</option>)}
          </select>
        </label>
        <label>Situação
          <select value={filtros.status} onChange={mudar("status")}>
            <option value="">Todas</option>
            {Object.entries(STATUS).map(([v, n]) => <option key={v} value={v}>{n}</option>)}
          </select>
        </label>
      </div>

      {dados && dados.entregas.length === 0 ? (
        <div className="vazio">
          {semFiltro ? (
            <>
              <p>Nenhuma urna cadastrada ainda.</p>
              <button className="botao-pri" onClick={onIrImportar}>Importar planilha de locais e rotas</button>
            </>
          ) : (
            <p>Nenhuma urna encontrada com esses filtros.</p>
          )}
        </div>
      ) : (
        dados && (
          <div className="tabela-rolagem cartoes">
            <table className="tabela-cartoes">
              <thead>
                <tr>
                  <th>Patrimônio</th><th>Local de votação</th><th>Seção</th><th>Rota</th>
                  <th>Previsto</th><th>Distribuição</th><th>Recebimento</th><th>Situação</th>
                </tr>
              </thead>
              <tbody>
                {dados.entregas.map((e) => (
                  <tr key={e.patrimonio} className={`linha-${e.status}`}>
                    <td className="mono c-pat">{e.patrimonio}</td>
                    <td className="c-local">
                      {e.local ? e.local.nome : <em>Contingência</em>}
                      <small>{e.municipio}</small>
                      {e.presidente && (
                        <small>Presidente: {e.presidente}{e.presidente_telefone && ` · ${e.presidente_telefone}`}</small>
                      )}
                    </td>
                    <td className="c-secao" data-label="Seção">{e.secao ? `${e.secao} (zona ${e.zona})` : "—"}</td>
                    <td className="c-rota" data-label="Rota">{e.rota ?? "—"}</td>
                    <td className={`c-prev ${e.hora_prevista ? "" : "sem-dado"}`} data-label="Previsto">
                      {e.hora_prevista ? `${diaMes(e.data_entrega)} ${e.hora_prevista}`.trim() : "—"}
                      {e.hora_saida && <small>saída {e.data_entrega ? `${diaMes(e.data_entrega)} ` : ""}{e.hora_saida}</small>}
                    </td>
                    <td className={`c-dist ${e.responsavel_distribuicao ? "" : "sem-dado"}`} data-label="Distribuição">
                      {e.responsavel_distribuicao || "—"}
                      {e.placa && <small>Placa {e.placa}</small>}
                    </td>
                    <td className={`c-rec ${e.recebido_por ? "" : "sem-dado"}`} data-label="Recebimento">
                      {e.recebido_por || "—"}
                      {e.confirmado_em && <small>{formatarData(e.confirmado_em)}</small>}
                      {e.atraso_min > 0 && <small className="atraso">{e.atraso_min} min após o previsto</small>}
                    </td>
                    <td className="c-sit">
                      <span className={`selo selo-${e.status}`}>{STATUS[e.status] || "—"}</span>
                      {e.ocorrencias > 0 && <small>{e.ocorrencias} ocorrência(s)</small>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      )}
    </>
  );
}
