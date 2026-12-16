import json
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path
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
