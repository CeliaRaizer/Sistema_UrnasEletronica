import { useEffect, useState } from "react";
import { getPushConfig, removerPush, salvarPush } from "./api";

function decodificarChave(chave) {
  const base64 = chave.replace(/-/g, "+").replace(/_/g, "/");
  const binario = window.atob(base64);
  return Uint8Array.from(binario, (caractere) => caractere.charCodeAt(0));
}

export default function NotificacoesPush({ token }) {
  const [config, setConfig] = useState(null);
  const [registro, setRegistro] = useState(null);
  const [inscricao, setInscricao] = useState(null);
  const [mensagem, setMensagem] = useState("");
  const [erro, setErro] = useState("");
  const [ocupado, setOcupado] = useState(false);

  useEffect(() => {
    let ativo = true;
    if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
      // No iPhone/iPad, o push só existe para o site INSTALADO na tela inicial (iOS 16.4 ou mais novo).
      const ehIos = /iPhone|iPad|iPod/.test(navigator.userAgent)
        || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
      const instalado = window.matchMedia?.("(display-mode: standalone)").matches || navigator.standalone === true;
      setMensagem(ehIos && !instalado
        ? "No iPhone, instale o painel: toque em Compartilhar > Adicionar à Tela de Início e abra pelo ícone para ativar as notificações."
        : "Este navegador não oferece notificações push.");
      return () => { ativo = false; };
    }

    (async () => {
      try {
        const dados = await getPushConfig(token);
        if (!ativo) return;
        setConfig(dados);
        if (!dados.enabled) {
          setMensagem("Notificações push não configuradas no servidor.");
          return;
        }
        const sw = await navigator.serviceWorker.register("/service-worker.js");
        const inscricaoAtual = await sw.pushManager.getSubscription();
        if (!ativo) return;
        setRegistro(sw);
        setInscricao(inscricaoAtual);
        if (inscricaoAtual) {
          await salvarPush(token, inscricaoAtual.toJSON());
          setMensagem("Notificações ativadas neste dispositivo.");
        } else if (Notification.permission === "denied") {
          setMensagem("Notificações bloqueadas nas permissões do navegador.");
        }
      } catch (e) {
        if (ativo) setErro(e.message);
      }
    })();

    return () => { ativo = false; };
  }, [token]);

  async function alternar() {
    setErro("");
    setOcupado(true);
    try {
      if (inscricao) {
        await removerPush(token, inscricao.endpoint);
        await inscricao.unsubscribe();
        setInscricao(null);
        setMensagem("Notificações desativadas neste dispositivo.");
      } else {
        const permissao = await Notification.requestPermission();
        if (permissao !== "granted") {
          setMensagem(permissao === "denied"
            ? "Notificações bloqueadas nas permissões do navegador."
            : "Permissão para notificações não concedida.");
          return;
        }
        const sw = registro || await navigator.serviceWorker.register("/service-worker.js");
        const novaInscricao = await sw.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: decodificarChave(config.public_key),
        });
        await salvarPush(token, novaInscricao.toJSON());
        setRegistro(sw);
        setInscricao(novaInscricao);
        setMensagem("Notificações ativadas neste dispositivo.");
      }
    } catch (e) {
      setErro(e.message);
    } finally {
      setOcupado(false);
    }
  }

  if (!config?.enabled || !("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
    return <p className="push-mensagem" role={erro ? "alert" : undefined}>{erro || mensagem}</p>;
  }

  return (
    <div className="push-controle">
      <button className="menu-item" type="button" onClick={alternar} disabled={ocupado}>
        {inscricao ? "Desativar notificações" : "Ativar notificações"}
      </button>
      {(mensagem || erro) && <p className="push-mensagem" role={erro ? "alert" : undefined}>{erro || mensagem}</p>}
    </div>
  );
}
