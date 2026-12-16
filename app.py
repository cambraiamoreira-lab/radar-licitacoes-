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


def formatar_prazo(prazo, agora):
    quando = prazo.strftime("%d/%m/%Y às %H:%M")
    dias = (prazo.date() - agora.date()).days
    if dias <= 0:
        faltam = "vence hoje"
    elif dias == 1:
        faltam = "vence amanhã"
    else:
        faltam = "vence em " + str(dias) + " dias"
    return quando + " (" + faltam + ")"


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
        return "Data da última atualização desconhecida.", True
    texto = "Dados atualizados em " + atualizado.strftime("%d/%m/%Y às %H:%M") + "."
    horas = (agora - atualizado).total_seconds() / 3600
    return texto, horas > HORAS_PARA_AVISAR_DESATUALIZADO


# ---------------------------------------------------------------
# Tela do app
# ---------------------------------------------------------------
def mostrar_edital(edital, agora):
    orgao = edital.get("orgao") or "Órgão não informado"
    cidade = edital.get("cidade") or ""
    uf = edital.get("uf") or ""
    objeto = (edital.get("objeto") or "").strip()
    if len(objeto) > 400:
        objeto = objeto[:400] + "…"

    with st.container(border=True):
        st.markdown("**" + objeto + "**")
        st.write(orgao + " — " + cidade + "/" + uf)
        st.write("Modalidade: " + str(edital.get("modalidade") or "—"))
        plataforma = identificar_plataforma(edital)
        if plataforma["nome"]:
            st.markdown(
                "Plataforma: **" + plataforma["nome"] + "** · [abrir na plataforma]("
                + plataforma["url"] + ")"
            )
        elif plataforma["local_escrito"]:
            texto_local = plataforma["local_escrito"]
            if len(texto_local) > 200:
                texto_local = texto_local[:200] + "…"
            st.write("Local informado no edital: " + texto_local)
        else:
            aviso = "Plataforma: não informada no PNCP. Confira no edital."
            if edital.get("publicado_por"):
                aviso = (
                    "Plataforma: não informada no PNCP (publicado por "
                    + edital["publicado_por"] + "). Confira no edital."
                )
            st.write(aviso)
        st.write("Valor estimado: " + formatar_valor(edital.get("valor")))
        st.write("Prazo para propostas: " + formatar_prazo(edital["_prazo"], agora))
        link = montar_link(edital)
        if link:
            st.markdown("[Abrir o edital no PNCP](" + link + ")")


def main():
    st.set_page_config(page_title="Radar de licitações", page_icon="📡")
    st.title("📡 Radar de licitações")
    st.caption(
        "Editais com proposta aberta no PNCP, filtrados pelo que importa "
        "para você e ordenados pelo prazo."
    )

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
    st.caption(
        texto_atualizacao + " O PNCP listava " + str(dados.get("total_informado", "?"))
        + " compras abertas na coleta; " + str(len(dados["editais"])) + " estão ativas na base."
    )
    if desatualizado:
        st.warning(
            "Os dados estão com mais de 2 dias. O robô diário pode ter falhado; "
            "confira em Actions no GitHub."
        )

    with st.form("filtros"):
        palavras_texto = st.text_input(
            "Palavras-chave (separe por vírgula)",
            placeholder="ex.: notebook, computador",
        )
        uf = st.selectbox("Estado", ["Todos"] + ESTADOS)
        dias = st.slider("Mostrar editais que vencem nos próximos (dias)", 1, 15, 7)
        enviado = st.form_submit_button("Buscar editais")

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

    st.success(str(len(achados)) + " edital(is) encontrado(s), do prazo mais curto ao mais longo.")
    if len(achados) > MAX_RESULTADOS_NA_TELA:
        st.caption("Mostrando os " + str(MAX_RESULTADOS_NA_TELA) + " primeiros. Use palavras-chave mais específicas para refinar.")

    for edital in achados[:MAX_RESULTADOS_NA_TELA]:
        mostrar_edital(edital, agora)

    st.caption(
        "Dados do PNCP. Confira sempre o edital original antes de decidir: "
        "este radar ajuda a encontrar, não substitui a leitura do edital."
    )


if __name__ == "__main__":
    main()
