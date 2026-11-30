import React, { useEffect, useState } from "react";
import { FontAwesomeIcon } from "@fortawesome/react-fontawesome";
import {
  faSitemap, faPenNib, faMagnifyingGlass, faHandHoldingHeart, faClipboardCheck, faLanguage, faSpellCheck, faShieldHeart,
  faBrain, faListCheck, faCircleNodes, faBookMedical, faGlobe, faUser, faUserDoctor, faUsers, faDatabase, faRobot, faArrowRight,
} from "@fortawesome/free-solid-svg-icons";
import { chamar } from "../api.js";

// Cada agente tem ícone e nome escritos (a cor só reforça). "externa" marca as APIs fora do computador.
const AGENTES = {
  orquestrador: { icone: faSitemap, classe: "orq" },
  "orquestrador (LangGraph)": { icone: faSitemap, classe: "orq", nome: "orquestrador (grafo LangGraph)" },
  seguranca: { icone: faShieldHeart, classe: "seg", nome: "segurança" },
  analista: { icone: faBrain, classe: "ia" },
  bat12: { icone: faListCheck, classe: "cod", nome: "BAT-12" },
  "questionário": { icone: faListCheck, classe: "cod" },
  "léxico regional": { icone: faLanguage, classe: "cod" },
  MCP: { icone: faCircleNodes, classe: "cod", nome: "ferramentas MCP" },
  ferramentas: { icone: faCircleNodes, classe: "cod" },
  n8n: { icone: faSitemap, classe: "ext", nome: "n8n (automação local)", externa: false },
  relator: { icone: faPenNib, classe: "ia" },
  pesquisador: { icone: faMagnifyingGlass, classe: "ia" },
  apoio: { icone: faHandHoldingHeart, classe: "ia" },
  revisor: { icone: faClipboardCheck, classe: "ia" },
  tradutor: { icone: faLanguage, classe: "ia" },
  "revisor de tradução": { icone: faSpellCheck, classe: "ia" },
  PubMed: { icone: faBookMedical, classe: "ext", externa: true },
  "n8n → PubMed": { icone: faGlobe, classe: "ext", externa: true },
  "banco local": { icone: faDatabase, classe: "cod" },
  paciente: { icone: faUser, classe: "pes" },
  profissional: { icone: faUserDoctor, classe: "pes" },
  todos: { icone: faUsers, classe: "orq" },
};

function Agente({ nome }) {
  const a = AGENTES[nome] || { icone: faRobot, classe: "cod" };
  return (
    <span className={`agente ${a.classe}`}>
      <FontAwesomeIcon icon={a.icone} aria-hidden="true" /> {a.nome || nome}
      {a.externa && <span className="externa">API externa</span>}
    </span>
  );
}

export default function LinhaDoTempo({ sid, atualizar }) {
  const [msgs, setMsgs] = useState(null);
  useEffect(() => {
    const ler = () => chamar(`/sessoes/${sid}/mensagens`).then(setMsgs).catch(() => setMsgs([]));
    ler();
    if (!atualizar) return;
    const t = setInterval(ler, 4000);
    return () => clearInterval(t);
  }, [sid, atualizar]);

  if (msgs === null) return <p className="vazio" role="status">Carregando…</p>;
  if (!msgs.length) return <p className="vazio">Nenhuma mensagem registrada nesta aplicação.</p>;
  const externas = msgs.filter((m) => AGENTES[m.para]?.externa).length;
  return (
    <div className="linha-tempo">
      <p className="ajuda">
        Como os agentes trabalharam juntos nesta aplicação: {msgs.length} mensagens
        {externas > 0 && `, ${externas} chamada(s) a APIs externas (só termos de busca e resumos de artigos públicos, nunca o relato)`}.
      </p>
      <ol>
        {msgs.map((m) => (
          <li key={m.id}>
            <span className="hora">{new Date(m.criado_em).toLocaleTimeString("pt-BR")}</span>
            <span className="quem">
              <Agente nome={m.de} />
              <FontAwesomeIcon icon={faArrowRight} aria-hidden="true" className="seta" />
              <span className="visivel-leitor"> para </span>
              <Agente nome={m.para} />
            </span>
            <span className="texto">{m.texto}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}
