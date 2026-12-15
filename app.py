import time
import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests
import streamlit as st

# ---------------------------------------------------------------
# Configurações do radar
# ---------------------------------------------------------------
URL_API = "https://pncp.gov.br/api/consulta/v1/contratacoes/proposta"
FUSO = ZoneInfo("America/Sao_Paulo")
TAMANHOS_DE_PAGINA = [500, 100, 50]
MAX_PAGINAS = 60
ESPERAS_ENTRE_TENTATIVAS = [3, 10, 25, 60]
PAUSA_ENTRE_PAGINAS = 1.0
SITUACAO_ATIVA = "Divulgada no PNCP"
MAX_RESULTADOS_NA_TELA = 50

CABECALHOS = {
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (compatible; RadarLicitacoes/1.0)",
}

ESTADOS = [
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG",
    "MS", "MT", "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR",
    "RS", "SC", "SE", "SP", "TO",
]


class ErroApi(Exception):
    def __init__(self, mensagem, status=None):
        super().__init__(mensagem)
        self.status = status


# ---------------------------------------------------------------
# Busca de dados no PNCP
# ---------------------------------------------------------------
def pedir_pagina(parametros):
    """Faz uma consulta ao PNCP. Se ele pedir calma (erro 429), espera e tenta de novo."""
    ultimo_erro = "erro desconhecido"
    ultimo_status = None
    for tentativa in range(len(ESPERAS_ENTRE_TENTATIVAS) + 1):
        espera = ESPERAS_ENTRE_TENTATIVAS[min(tentativa, len(ESPERAS_ENTRE_TENTATIVAS) - 1)]
        try:
            resposta = requests.get(
                URL_API, params=parametros, headers=CABECALHOS, timeout=60
            )
            if resposta.status_code == 204:
                return {"data": [], "totalPaginas": 0, "totalRegistros": 0}
            if resposta.status_code == 200:
                return resposta.json()
            ultimo_status = resposta.status_code
            ultimo_erro = "o PNCP respondeu com o código " + str(resposta.status_code)
            if resposta.status_code in (400, 404, 422):
                break
            aviso = resposta.headers.get("Retry-After", "")
            if aviso.isdigit():
                espera = max(espera, min(int(aviso), 90))
        except (requests.RequestException, ValueError) as erro:
            ultimo_erro = str(erro)
        if tentativa < len(ESPERAS_ENTRE_TENTATIVAS):
            time.sleep(espera)
    raise ErroApi(ultimo_erro, ultimo_status)


@st.cache_data(ttl=3600, show_spinner=False)
def buscar_editais(data_final):
    """Baixa todos os editais com proposta aberta até a data final (AAAAMMDD)."""
    primeira = None
    tamanho_usado = None
    for tamanho in TAMANHOS_DE_PAGINA:
        try:
            primeira = pedir_pagina(
                {"dataFinal": data_final, "pagina": 1, "tamanhoPagina": tamanho}
            )
            tamanho_usado = tamanho
            break
        except ErroApi as erro:
            if erro.status != 400:
                raise
    if primeira is None:
        raise ErroApi("o PNCP não aceitou nenhum tamanho de página", 400)

    editais = list(primeira.get("data", []))
    total_paginas = int(primeira.get("totalPaginas", 1) or 1)
    total_registros = int(primeira.get("totalRegistros", len(editais)) or 0)

    for pagina in range(2, min(total_paginas, MAX_PAGINAS) + 1):
        time.sleep(PAUSA_ENTRE_PAGINAS)
        dados = pedir_pagina(
            {"dataFinal": data_final, "pagina": pagina, "tamanhoPagina": tamanho_usado}
        )
        lote = dados.get("data", [])
        if not lote:
            break
        editais.extend(lote)

    return editais, total_registros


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


def filtrar(editais, palavras, uf, agora):
    resultado = []
    for edital in editais:
        if edital.get("situacaoCompraNome") != SITUACAO_ATIVA:
            continue
        unidade = edital.get("unidadeOrgao") or {}
        if uf != "Todos" and unidade.get("ufSigla") != uf:
            continue
        objeto = sem_acento(edital.get("objetoCompra"))
        if palavras and not any(p in objeto for p in palavras):
            continue
        prazo = ler_data(edital.get("dataEncerramentoProposta"))
        if prazo is None or prazo < agora:
            continue
        item = dict(edital)
        item["_prazo"] = prazo
        resultado.append(item)
    resultado.sort(key=lambda e: e["_prazo"])
    return resultado


def montar_link(edital):
    cnpj = (edital.get("orgaoEntidade") or {}).get("cnpj")
    ano = edital.get("anoCompra")
    sequencial = edital.get("sequencialCompra")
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


# ---------------------------------------------------------------
# Tela do app
# ---------------------------------------------------------------
def mostrar_edital(edital, agora):
    unidade = edital.get("unidadeOrgao") or {}
    orgao = (edital.get("orgaoEntidade") or {}).get("razaoSocial", "Órgão não informado")
    cidade = unidade.get("municipioNome", "")
    uf = unidade.get("ufSigla", "")
    objeto = (edital.get("objetoCompra") or "").strip()
    if len(objeto) > 400:
        objeto = objeto[:400] + "…"

    with st.container(border=True):
        st.markdown("**" + objeto + "**")
        st.write(orgao + " — " + cidade + "/" + uf)
        st.write("Modalidade: " + str(edital.get("modalidadeNome", "—")))
        st.write("Valor estimado: " + formatar_valor(edital.get("valorTotalEstimado")))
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

    agora = datetime.now(FUSO).replace(tzinfo=None)
    data_final = (agora + timedelta(days=dias)).strftime("%Y%m%d")

    with st.spinner("Consultando o PNCP. Isso pode levar alguns minutos na primeira busca…"):
        try:
            editais, total = buscar_editais(data_final)
        except ErroApi as erro:
            if erro.status == 429:
                st.error(
                    "O PNCP limitou o número de consultas (código 429). "
                    "Espere uns 2 minutos e toque em Buscar editais de novo."
                )
            else:
                st.error(
                    "Não consegui consultar o PNCP agora (" + str(erro) + "). "
                    "Tente de novo em alguns minutos."
                )
            return

    if len(editais) < total:
        st.warning(
            "O PNCP informou " + str(total) + " registros, mas só consegui ler "
            + str(len(editais)) + ". Alguns editais podem não aparecer."
        )

    palavras = separar_palavras(palavras_texto)
    achados = filtrar(editais, palavras, uf, agora)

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
