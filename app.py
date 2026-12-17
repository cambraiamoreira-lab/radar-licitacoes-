import html
import json
import re
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import streamlit as st

# ---------------------------------------------------------------
# Configurações do radar
# ---------------------------------------------------------------
ARQUIVO_DADOS = Path(__file__).parent / "dados" / "editais.json"
FUSO = ZoneInfo("America/Sao_Paulo")
MAX_RESULTADOS_NA_TELA = 50
HORAS_PARA_AVISAR_DESATUALIZADO = 48

ESTADOS = [
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG",
    "MS", "MT", "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR",
    "RS", "SC", "SE", "SP", "TO",
]

# Endereço (parte dele) -> nome da plataforma. O que não estiver aqui
# aparece com o próprio endereço do site.
PLATAFORMAS = [
    ("comprasnet", "Compras.gov.br"),
    ("compras.gov.br", "Compras.gov.br"),
    ("licitardigital.com.br", "Licitar Digital"),
    ("ammlicita.org.br", "AMM Licita"),
    ("centraldecompras.pb.gov.br", "Central de Compras da Paraíba"),
    ("bll.org.br", "BLL Compras"),
    ("bnc.org.br", "BNC - Bolsa Nacional de Compras"),
    ("licitanet.com.br", "Licitanet"),
    ("portaldecompraspublicas.com.br", "Portal de Compras Públicas"),
    ("bbmnet.com.br", "BBMNET"),
    ("licitacoes-e.com.br", "Licitações-e (Banco do Brasil)"),
    ("compras.mg.gov.br", "Portal de Compras de Minas Gerais"),
]

PADRAO_DE_ENDERECO = re.compile(
    r"^(https?://)?([a-z0-9-]+\.)+[a-z]{2,}(:\d+)?([/?#].*)?$", re.IGNORECASE
)

# ---------------------------------------------------------------
# Visual (cores: azul-marinho, branco e laranja)
# ---------------------------------------------------------------
CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

.block-container, [data-testid="stMainBlockContainer"] {
  padding-top: 4.5rem !important;
  padding-bottom: 3rem !important;
  max-width: 720px !important;
}
footer { visibility: hidden; }

[data-testid="stForm"] {
  border: 1px solid rgba(128, 128, 128, 0.28) !important;
  border-radius: 18px !important;
  padding: 1.1rem 1.1rem 0.7rem !important;
}
[data-testid="stFormSubmitButton"] button {
  width: 100%;
  min-height: 3rem;
  border-radius: 12px;
  font-weight: 700;
}
[data-testid="stFormSubmitButton"], .stFormSubmitButton,
[data-testid="stFormSubmitButton"] > div {
  width: 100% !important;
}
[data-testid="stFormSubmitButton"] button, .stFormSubmitButton button {
  width: 100% !important;
}

.rd-banner, .rd-banner * , .rd-status, .rd-resultado, .rd-card, .rd-card * {
  font-family: 'Inter', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif;
  box-sizing: border-box;
}
.rd-banner {
  display: flex; align-items: center; gap: 14px;
  background: linear-gradient(135deg, #0B1F3A 0%, #16407A 100%);
  border-radius: 20px; padding: 18px 18px; margin-bottom: 12px;
}
.rd-banner-icone {
  font-size: 30px; width: 52px; height: 52px; flex: 0 0 52px;
  display: flex; align-items: center; justify-content: center;
  background: rgba(255, 255, 255, 0.12); border-radius: 14px;
}
.rd-titulo { color: #FFFFFF; font-size: 26px; font-weight: 800; line-height: 1.1; }
.rd-titulo span { color: #FF9A52; }
.rd-subtitulo { color: #C9D6EA; font-size: 13.5px; margin-top: 6px; line-height: 1.35; }

.rd-status {
  display: inline-flex; align-items: center; gap: 8px;
  background: #DCFCE7; color: #14532D;
  font-size: 12.5px; font-weight: 600;
  padding: 6px 12px; border-radius: 999px; margin-bottom: 14px;
}
.rd-ponto { width: 8px; height: 8px; border-radius: 50%; background: #16A34A; flex: 0 0 8px; }
.rd-status-alerta { background: #FDECEA; color: #B42318; }
.rd-status-alerta .rd-ponto { background: #B42318; }

.rd-resultado { color: inherit; font-size: 14px; margin: 18px 2px 4px; }
.rd-resultado b { font-size: 18px; }

.rd-card {
  background: #FFFFFF; color: #0B1F3A;
  border: 1px solid #E1E8F2; border-radius: 16px;
  padding: 14px 14px 12px; margin: 12px 0;
  box-shadow: 0 2px 10px rgba(11, 31, 58, 0.06);
}
.rd-topo { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-bottom: 10px; }
.rd-selo { font-size: 12px; font-weight: 700; padding: 4px 10px; border-radius: 999px; }
.rd-urgente { background: #FDECEA; color: #B42318; }
.rd-atencao { background: #FFEDD5; color: #9A3412; }
.rd-medio   { background: #FEF3C7; color: #854D0E; }
.rd-normal  { background: #E0E9FA; color: #1E3A8A; }
.rd-chip { font-size: 12px; font-weight: 600; padding: 4px 10px; border-radius: 999px; background: #EEF2F7; color: #334155; }
.rd-objeto {
  font-size: 15px; font-weight: 700; line-height: 1.35; margin: 2px 0 8px;
  display: -webkit-box; -webkit-line-clamp: 4; -webkit-box-orient: vertical; overflow: hidden;
}
.rd-local { font-size: 13.5px; color: #51627A; margin-bottom: 10px; }
.rd-valor { font-size: 20px; font-weight: 800; }
.rd-valor-vazio { font-size: 13.5px; color: #51627A; font-weight: 600; }
.rd-valor small { font-size: 12px; font-weight: 500; color: #51627A; margin-left: 6px; }
.rd-plataforma { font-size: 13.5px; margin: 10px 0 12px; padding: 9px 11px; background: #F4F6FA; border-radius: 10px; color: #0B1F3A; }
.rd-plataforma-vazia { color: #51627A; }
.rd-acoes { display: flex; gap: 8px; flex-wrap: wrap; }
.rd-botao {
  flex: 1 1 140px; text-align: center; text-decoration: none !important;
  font-size: 14px; font-weight: 700; padding: 12px 12px; border-radius: 12px;
}
.rd-botao-principal { background: #C2410C; color: #FFFFFF !important; }
.rd-botao-secundario { background: #E6ECF5; color: #0B1F3A !important; }
.rd-prazo { font-size: 12.5px; color: #51627A; margin-top: 10px; }
</style>
"""

CABECALHO_HTML = (
    '<div class="rd-banner">'
    '<div class="rd-banner-icone">📡</div>'
    "<div>"
    '<div class="rd-titulo">Radar de <span>licitações</span></div>'
    '<div class="rd-subtitulo">Editais abertos no PNCP, filtrados pelo que importa para você.</div>'
    "</div>"
    "</div>"
)


# ---------------------------------------------------------------
# Leitura dos dados (gerados todo dia pelo robô)
# ---------------------------------------------------------------
@st.cache_data(ttl=600, show_spinner=False)
def carregar_dados():
    if not ARQUIVO_DADOS.exists():
        raise FileNotFoundError("arquivo de dados não encontrado")
    with open(ARQUIVO_DADOS, encoding="utf-8") as arquivo:
        dados = json.load(arquivo)
    if "editais" not in dados:
        raise ValueError("arquivo de dados sem a lista de editais")
    return dados


# ---------------------------------------------------------------
# Filtros e formatação
# ---------------------------------------------------------------
def sem_acento(texto):
    texto = unicodedata.normalize("NFD", texto or "")
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return texto.lower()


def ler_data(texto):
    try:
        return datetime.fromisoformat(str(texto)[:19])
    except (ValueError, TypeError):
        return None


def separar_palavras(texto):
    partes = [sem_acento(p).strip() for p in (texto or "").split(",")]
    return [p for p in partes if p]


def filtrar(editais, palavras, uf, agora, limite):
    """Mantém os editais que combinam com a busca e vencem entre agora e o limite."""
    resultado = []
    for edital in editais:
        if uf != "Todos" and edital.get("uf") != uf:
            continue
        objeto = sem_acento(edital.get("objeto"))
        if palavras and not any(p in objeto for p in palavras):
            continue
        prazo = ler_data(edital.get("prazo"))
        if prazo is None or prazo < agora or prazo > limite:
            continue
        item = dict(edital)
        item["_prazo"] = prazo
        resultado.append(item)
    resultado.sort(key=lambda e: e["_prazo"])
    return resultado


def montar_link(edital):
    cnpj = edital.get("cnpj")
    ano = edital.get("ano")
    sequencial = edital.get("sequencial")
    if cnpj and ano and sequencial:
        return "https://pncp.gov.br/app/editais/" + str(cnpj) + "/" + str(ano) + "/" + str(sequencial)
    return None


def formatar_valor(valor):
    if valor is None or valor < 100:
        return "não informado"
    texto = f"{valor:,.2f}"
    texto = texto.replace(",", "X").replace(".", ",").replace("X", ".")
    return "R$ " + texto


def formatar_milhar(numero):
    return f"{numero:,}".replace(",", ".")


def classificar_urgencia(prazo, agora):
    """Devolve (texto do selo, classe de cor) conforme a proximidade do prazo."""
    dias = (prazo.date() - agora.date()).days
    hora = prazo.strftime("%H:%M")
    if dias <= 0:
        return "Vence hoje às " + hora, "rd-urgente"
    if dias == 1:
        return "Vence amanhã às " + hora, "rd-atencao"
    if dias == 2:
        return "Vence em 2 dias", "rd-atencao"
    if dias <= 5:
        return "Vence em " + str(dias) + " dias", "rd-medio"
    return "Vence em " + str(dias) + " dias", "rd-normal"


def normalizar_endereco(texto):
    """Devolve um endereço de site pronto para clicar, ou None se o texto não for um endereço."""
    if not isinstance(texto, str):
        return None
    texto = texto.strip()
    if not texto or " " in texto or not PADRAO_DE_ENDERECO.match(texto):
        return None
    if not texto.lower().startswith(("http://", "https://")):
        texto = "https://" + texto
    return texto.replace("(", "%28").replace(")", "%29")


def identificar_plataforma(edital):
    """Descobre onde a disputa acontece. Devolve nome, endereço e, se houver, um local escrito."""
    resposta = {"nome": None, "url": None, "local_escrito": None}

    for campo in ("link_origem", "link_eletronico"):
        endereco = normalizar_endereco(edital.get(campo))
        if not endereco:
            continue
        analise = urlparse(endereco)
        dominio = analise.netloc.lower().split(":")[0]
        if dominio.startswith("www."):
            dominio = dominio[4:]
        if dominio.endswith("pncp.gov.br"):
            continue  # é o próprio PNCP, não diz onde será a disputa
        referencia = (dominio + analise.path).lower()
        nome = dominio
        for pedaco, nome_amigavel in PLATAFORMAS:
            if pedaco in referencia:
                nome = nome_amigavel
                break
        resposta["nome"] = nome
        resposta["url"] = endereco
        return resposta

    texto = edital.get("link_eletronico")
    if isinstance(texto, str) and texto.strip() and not normalizar_endereco(texto):
        resposta["local_escrito"] = texto.strip()
    return resposta


def descrever_atualizacao(dados, agora):
    """Devolve (texto, desatualizado) sobre a última coleta do robô."""
    atualizado = ler_data(dados.get("atualizado_em"))
    if atualizado is None:
        return "Data da última atualização desconhecida", True
    texto = "Atualizado em " + atualizado.strftime("%d/%m às %H:%M")
    horas = (agora - atualizado).total_seconds() / 3600
    return texto, horas > HORAS_PARA_AVISAR_DESATUALIZADO


# ---------------------------------------------------------------
# Montagem dos cartões (todo texto vindo do PNCP passa por html.escape)
# ---------------------------------------------------------------
def esc(texto):
    return html.escape(str(texto), quote=True)


def montar_cartao_html(edital, agora):
    selo_texto, selo_classe = classificar_urgencia(edital["_prazo"], agora)

    objeto = (edital.get("objeto") or "").strip()
    if len(objeto) > 600:
        objeto = objeto[:600] + "…"
    orgao = edital.get("orgao") or "Órgão não informado"
    cidade = edital.get("cidade") or ""
    uf = edital.get("uf") or ""
    local = orgao + (" — " + cidade + "/" + uf if cidade or uf else "")

    partes = ['<div class="rd-card">']

    partes.append('<div class="rd-topo">')
    partes.append('<span class="rd-selo ' + selo_classe + '">' + esc(selo_texto) + "</span>")
    if edital.get("modalidade"):
        partes.append('<span class="rd-chip">' + esc(edital["modalidade"]) + "</span>")
    partes.append("</div>")

    partes.append('<div class="rd-objeto">' + esc(objeto) + "</div>")
    partes.append('<div class="rd-local">📍 ' + esc(local) + "</div>")
    valor_texto = formatar_valor(edital.get("valor"))
    if valor_texto == "não informado":
        partes.append('<div class="rd-valor-vazio">Valor estimado não informado</div>')
    else:
        partes.append(
            '<div class="rd-valor">' + esc(valor_texto) + "<small>valor estimado</small></div>"
        )

    plataforma = identificar_plataforma(edital)
    link_pncp = montar_link(edital)
    botoes = []

    if plataforma["nome"]:
        partes.append(
            '<div class="rd-plataforma">🖥️ Plataforma: <b>' + esc(plataforma["nome"]) + "</b></div>"
        )
        botoes.append(
            '<a class="rd-botao rd-botao-principal" href="' + esc(plataforma["url"])
            + '" target="_blank" rel="noopener noreferrer">Abrir na plataforma</a>'
        )
        if link_pncp:
            botoes.append(
                '<a class="rd-botao rd-botao-secundario" href="' + esc(link_pncp)
                + '" target="_blank" rel="noopener noreferrer">Ver no PNCP</a>'
            )
    else:
        if plataforma["local_escrito"]:
            texto_local = plataforma["local_escrito"]
            if len(texto_local) > 200:
                texto_local = texto_local[:200] + "…"
            partes.append(
                '<div class="rd-plataforma">📍 Local informado no edital: ' + esc(texto_local) + "</div>"
            )
        else:
            aviso = "Plataforma não informada no PNCP. Confira no edital."
            if edital.get("publicado_por"):
                aviso = (
                    "Plataforma não informada no PNCP (publicado por "
                    + edital["publicado_por"] + "). Confira no edital."
                )
            partes.append('<div class="rd-plataforma rd-plataforma-vazia">🖥️ ' + esc(aviso) + "</div>")
        if link_pncp:
            botoes.append(
                '<a class="rd-botao rd-botao-principal" href="' + esc(link_pncp)
                + '" target="_blank" rel="noopener noreferrer">Ver edital no PNCP</a>'
            )

    if botoes:
        partes.append('<div class="rd-acoes">' + "".join(botoes) + "</div>")

    prazo_texto = edital["_prazo"].strftime("%d/%m/%Y às %H:%M")
    partes.append('<div class="rd-prazo">⏰ Prazo para propostas: ' + esc(prazo_texto) + "</div>")
    partes.append("</div>")
    return "".join(partes)


def montar_status_html(texto, desatualizado, total_ativos):
    if desatualizado:
        return (
            '<div class="rd-status rd-status-alerta"><span class="rd-ponto"></span>'
            "Dados com mais de 2 dias. O robô diário pode ter falhado.</div>"
        )
    return (
        '<div class="rd-status"><span class="rd-ponto"></span>'
        + esc(texto) + " · " + esc(formatar_milhar(total_ativos)) + " editais ativos</div>"
    )


# ---------------------------------------------------------------
# Tela do app
# ---------------------------------------------------------------
def main():
    st.set_page_config(page_title="Radar de licitações", page_icon="📡")
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(CABECALHO_HTML, unsafe_allow_html=True)

    agora = datetime.now(FUSO).replace(tzinfo=None)

    try:
        dados = carregar_dados()
    except FileNotFoundError:
        st.error(
            "Ainda não existe nenhum arquivo de dados. Rode o robô em "
            "Actions > Coletar editais > Run workflow e espere ele terminar."
        )
        return
    except (ValueError, OSError):
        st.error("O arquivo de dados está com problema. Rode o robô de novo para refazê-lo.")
        return

    texto_atualizacao, desatualizado = descrever_atualizacao(dados, agora)
    st.markdown(
        montar_status_html(texto_atualizacao, desatualizado, len(dados["editais"])),
        unsafe_allow_html=True,
    )

    with st.form("filtros"):
        palavras_texto = st.text_input(
            "Palavras-chave (separe por vírgula)",
            placeholder="ex.: notebook, computador",
        )
        uf = st.selectbox("Estado", ["Todos"] + ESTADOS)
        dias = st.slider("Vencem nos próximos (dias)", 1, 15, 7)
        enviado = st.form_submit_button("Buscar editais", type="primary")

    if not enviado:
        st.info("Escolha as palavras-chave e toque em Buscar editais.")
        return

    limite = agora + timedelta(days=dias)
    palavras = separar_palavras(palavras_texto)
    achados = filtrar(dados["editais"], palavras, uf, agora, limite)

    if not achados:
        st.warning(
            "Nenhum edital encontrado com esses filtros. Tente outra palavra-chave, "
            "escolha Todos os estados ou aumente os dias."
        )
        return

    st.markdown(
        '<div class="rd-resultado"><b>' + str(len(achados)) + "</b> edital(is) encontrado(s) · "
        "do prazo mais curto ao mais longo</div>",
        unsafe_allow_html=True,
    )
    if len(achados) > MAX_RESULTADOS_NA_TELA:
        st.caption(
            "Mostrando os " + str(MAX_RESULTADOS_NA_TELA)
            + " primeiros. Use palavras-chave mais específicas para refinar."
        )

    for edital in achados[:MAX_RESULTADOS_NA_TELA]:
        st.markdown(montar_cartao_html(edital, agora), unsafe_allow_html=True)

    st.caption(
        "Dados do PNCP. Confira sempre o edital original antes de decidir: "
        "este radar ajuda a encontrar, não substitui a leitura do edital."
    )


if __name__ == "__main__":
    main()
